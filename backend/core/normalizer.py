# backend/core/normalizer.py
import re
from typing import Optional
from .models import NormalizedPack

# Hindi weight & count expressions found in Indian quick-commerce catalogs
HINDI_PACK_MAP: dict[str, tuple[float, str]] = {
    "ढाई सौ ग्राम": (250.0, "g"),
    "ढाई सौ": (250.0, "g"),
    "आधा किलो": (500.0, "g"),
    "एक किलो": (1000.0, "g"),
    "सवा किलो": (1250.0, "g"),
    "डेढ़ किलो": (1500.0, "g"),
    "डेढ़ किलो": (1500.0, "g"),
    "दो किलो": (2000.0, "g"),
    "पाव किलो": (250.0, "g"),
    "एक": (1.0, "piece"),
}

NOISE_SUFFIXES = [
    r"\bnatural\b",
    r"\bfresh\b",
    r"\borganic\b",
    r"\bday after delivery\b",
    r"\bfor curry\b",
]


def clean_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def normalize_unit_token(unit_raw: str) -> Optional[str]:
    u = clean_whitespace(unit_raw).lower().rstrip(".")
    if u in {"kg", "kgs", "kilogram", "kilograms"}:
        return "kg"
    if u in {"g", "gm", "gms", "gram", "grams"}:
        return "g"
    if u in {"pc", "pcs", "piece", "pieces", "unit", "units", "nos", "no"}:
        return "piece"
    if u in {"bundle", "bundles", "bunch", "bunches", "pkt", "packet", "pack"}:
        return "bundle"
    return None


def parse_text_pack(text: str) -> Optional[NormalizedPack]:
    """Parses Hindi phrases or numeric/range weights like '450-550 gm' or 'ढाई सौ ग्राम'."""
    cleaned = clean_whitespace(text)
    if not cleaned or cleaned in {"-", "—", "na", "n/a"}:
        return None

    for phrase, (amount, unit) in HINDI_PACK_MAP.items():
        if phrase in cleaned:
            return NormalizedPack(amount=amount, canonical_unit=unit, tolerance_ratio=0.05)

    lowered = cleaned.lower()

    # Range match: e.g., "450-550 gm", "950 - 1050 gm", "1 - 1.5 kg"
    range_match = re.search(
        r"(\d+(?:\.\d+)?)\s*[-–to]+\s*(\d+(?:\.\d+)?)\s*(kg|kgs|gm|gms|g|gram|grams|pc|pcs|piece|bundle)\b",
        lowered,
    )
    if range_match:
        low = float(range_match.group(1))
        high = float(range_match.group(2))
        unit = normalize_unit_token(range_match.group(3))
        midpoint = (low + high) / 2.0
        spread_ratio = ((high - low) / 2.0) / midpoint if midpoint > 0 else 0.1
        if unit == "kg":
            return NormalizedPack(
                amount=midpoint * 1000.0,
                canonical_unit="g",
                tolerance_ratio=max(0.12, spread_ratio + 0.05),
            )
        if unit:
            return NormalizedPack(
                amount=midpoint,
                canonical_unit=unit,
                tolerance_ratio=max(0.12, spread_ratio + 0.05),
            )

    # Single value match: e.g., "250 gm", "0.25 kg", "1 pc"
    single_match = re.search(
        r"(\d+(?:\.\d+)?)\s*(kg|kgs|gm|gms|g|gram|grams|pc|pcs|piece|pieces|bundle|bundles)\b",
        lowered,
    )
    if single_match:
        val = float(single_match.group(1))
        unit = normalize_unit_token(single_match.group(2))
        if unit == "kg":
            return NormalizedPack(amount=val * 1000.0, canonical_unit="g", tolerance_ratio=0.05)
        if unit:
            return NormalizedPack(amount=val, canonical_unit=unit, tolerance_ratio=0.05)

    return None


def resolve_farmer_pack(pack_size: float, unit_raw: str, product_name: str) -> NormalizedPack:
    unit = normalize_unit_token(unit_raw)
    qty = pack_size if (pack_size and pack_size > 0) else 1.0

    if unit == "kg":
        return NormalizedPack(amount=qty * 1000.0, canonical_unit="g", tolerance_ratio=0.05)
    if unit in {"g", "piece", "bundle"}:
        return NormalizedPack(amount=qty, canonical_unit=unit, tolerance_ratio=0.05)

    parsed_from_name = parse_text_pack(product_name)
    if parsed_from_name:
        return parsed_from_name

    return NormalizedPack()


def resolve_catalog_pack(
    quantity: Optional[float], unit_raw: str, child_product_name: str
) -> NormalizedPack:
    unit = normalize_unit_token(unit_raw)
    child_pack = parse_text_pack(child_product_name)

    # Example: Papaya has quantity=1, unit="Piece", child_product_name="950 - 1050 gm"
    if unit == "piece" and child_pack and child_pack.canonical_unit == "g":
        return child_pack

    if quantity is not None and quantity > 0 and unit:
        if unit == "kg":
            return NormalizedPack(amount=quantity * 1000.0, canonical_unit="g", tolerance_ratio=0.05)
        return NormalizedPack(
            amount=quantity,
            canonical_unit=unit,
            tolerance_ratio=child_pack.tolerance_ratio if child_pack else 0.05,
        )

    if child_pack:
        return child_pack

    return NormalizedPack()


def packs_are_compatible(farmer_pack: NormalizedPack, catalog_pack: NormalizedPack) -> bool:
    if not farmer_pack.canonical_unit or not catalog_pack.canonical_unit:
        return True
    if farmer_pack.canonical_unit != catalog_pack.canonical_unit:
        return False
    if farmer_pack.amount is None or catalog_pack.amount is None:
        return True
    tolerance = max(farmer_pack.tolerance_ratio, catalog_pack.tolerance_ratio, 0.08)
    diff = abs(farmer_pack.amount - catalog_pack.amount)
    baseline = max(farmer_pack.amount, catalog_pack.amount, 1.0)
    return (diff / baseline) <= tolerance


def extract_aliases(raw_name: str) -> tuple[str, list[str]]:
    """
    Normalizes product names and splits '/' synonyms.
    Example: 'Palak / Spinach - Natural' -> ('palak spinach', ['palak', 'spinach'])
    """
    text = clean_whitespace(raw_name).lower()
    # Remove trailing pack hints in farmer names like "Cauliflower, 1 pc"
    text = re.sub(
        r",?\s*\b\d+(?:\.\d+)?\s*(?:pc|pcs|piece|kg|gm|g|bundle)\b", "", text
    ).strip()

    # Split bilingual/alias names on '/' before stripping parentheticals
    raw_parts = [p.strip() for p in text.split("/") if p.strip()]
    cleaned_aliases: list[str] = []

    for part in raw_parts:
        no_parens = re.sub(r"\([^)]*\)", " ", part)
        no_noise = no_parens
        for pattern in NOISE_SUFFIXES:
            no_noise = re.sub(pattern, " ", no_noise)
        no_punct = re.sub(r"[^a-z0-9\s]", " ", no_noise)
        final_alias = clean_whitespace(no_punct)
        if final_alias and final_alias not in cleaned_aliases:
            cleaned_aliases.append(final_alias)

    canonical = " ".join(cleaned_aliases) if cleaned_aliases else clean_whitespace(text)
    if canonical and canonical not in cleaned_aliases:
        cleaned_aliases.insert(0, canonical)

    return canonical, cleaned_aliases


def compute_packs_to_add(delivered_qty: float, pack_size: float, count_of_pack: Optional[float]) -> float:
    """
    Reconciles bulk Delivered Qnty (e.g., 2 kg) with discrete SKU packs (e.g., 0.25 kg -> 8 packs).
    """
    if count_of_pack is not None and count_of_pack > 0:
        return round(float(count_of_pack), 4)
    if pack_size and pack_size > 0:
        return round(float(delivered_qty) / float(pack_size), 4)
    return round(float(delivered_qty), 4)