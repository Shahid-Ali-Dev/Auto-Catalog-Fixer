# backend/core/matcher.py
import json
import os
from typing import Optional
from pydantic import BaseModel
from rapidfuzz import fuzz

from .models import (
    CatalogItem,
    FarmerItem,
    MatchCandidate,
    MatchStatus,
    SyncRecord,
)
from .normalizer import packs_are_compatible

try:
    from groq import Groq
except ImportError:
    Groq = None  # type: ignore


class LLMJudgeResponse(BaseModel):
    decision: str               # "AUTO_MATCH" | "AMBIGUOUS" | "UNMATCHED"
    matched_product_id: str     # Empty string "" if AMBIGUOUS or UNMATCHED
    confidence: float           # 0.0 to 1.0
    reasoning: str


LLM_STRICT_SCHEMA = {
    "type": "json_schema",
    "json_schema": {
        "name": "catalog_entity_resolution",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "decision": {
                    "type": "string",
                    "enum": ["AUTO_MATCH", "AMBIGUOUS", "UNMATCHED"],
                },
                "matched_product_id": {"type": "string"},
                "confidence": {"type": "number"},
                "reasoning": {"type": "string"},
            },
            "required": ["decision", "matched_product_id", "confidence", "reasoning"],
            "additionalProperties": False,
        },
    },
}


class HybridProductMatcher:
    def __init__(
        self,
        auto_match_threshold: float = 92.0,
        candidate_cutoff: float = 55.0,
        ambiguity_margin: float = 10.0,
        use_llm: bool = True,
        model: Optional[str] = None,
    ):
        self.auto_match_threshold = auto_match_threshold
        self.candidate_cutoff = candidate_cutoff
        self.ambiguity_margin = ambiguity_margin
        self.model = model or os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

        api_key = os.getenv("GROQ_API_KEY", "").strip()
        self.client = Groq(api_key=api_key) if (use_llm and Groq and api_key) else None

    @property
    def llm_enabled(self) -> bool:
        return self.client is not None

    def _score_pair(self, farmer: FarmerItem, catalog: CatalogItem) -> float:
        best_alias_score = 0.0
        for alias in catalog.aliases:
            s_ratio = fuzz.ratio(farmer.canonical_name, alias)
            s_token = fuzz.token_set_ratio(farmer.canonical_name, alias)
            # Blend strict ratio with token_set_ratio to avoid over-matching short substrings
            blended = (0.65 * s_ratio) + (0.35 * s_token)
            if blended > best_alias_score:
                best_alias_score = blended

        # Small tie-breaker bonus for Enabled SKUs over Disabled ones
        if catalog.status.strip().lower() == "enabled":
            best_alias_score = min(100.0, best_alias_score + 1.5)
        return round(best_alias_score, 2)

    def _rank_all_candidates(
        self, farmer: FarmerItem, catalog: list[CatalogItem]
    ) -> list[MatchCandidate]:
        scored: list[MatchCandidate] = []
        for item in catalog:
            compatible = packs_are_compatible(farmer.normalized_pack, item.normalized_pack)
            raw_score = self._score_pair(farmer, item)
            effective_score = raw_score if compatible else round(raw_score * 0.65, 2)
            unit_label = (
                f"{item.quantity:g} {item.unit}".strip()
                if item.quantity is not None
                else item.child_product_name
            )
            scored.append(
                MatchCandidate(
                    product_id=item.product_id,
                    excel_row=item.excel_row,
                    parent_product_name=item.parent_product_name,
                    child_product_name=item.child_product_name,
                    unit_display=unit_label,
                    status=item.status,
                    is_hidden=item.is_hidden,
                    fuzzy_score=effective_score,
                    pack_compatible=compatible,
                    current_price=item.price,
                    current_mrp=item.mrp_price,
                    current_stock=item.stock,
                )
            )
        scored.sort(key=lambda c: (c.pack_compatible, c.fuzzy_score), reverse=True)
        return scored

    def _judge_with_groq(
        self, farmer: FarmerItem, candidates: list[MatchCandidate]
    ) -> Optional[LLMJudgeResponse]:
        if not self.client or not candidates:
            return None

        candidate_payload = [
            {
                "product_id": c.product_id,
                "parent_product_name": c.parent_product_name,
                "variant": c.child_product_name,
                "catalog_unit": c.unit_display,
                "pack_compatible": c.pack_compatible,
                "status": c.status,
                "fuzzy_score": c.fuzzy_score,
            }
            for c in candidates
        ]

        prompt = (
            "You are an Indian grocery & fresh-produce e-commerce catalog matching engine.\n"
            "Decide whether the incoming Farmer Extract product matches one of the Catalog candidates.\n"
            "Rules:\n"
            "1. Match Indian produce synonyms (e.g., Palak=Spinach, Lauki=Bottle Gourd, Rose Apple=Panneer).\n"
            "2. Distinguish distinct produce (e.g., Rose Apple/Panneer is NOT Water Apple; Red Capsicum is NOT Yellow Capsicum).\n"
            "3. Enforce pack size compatibility (e.g., 0.25 kg = 250 gm = ढाई सौ ग्राम; 0.5 kg = 500 gm = आधा किलो; 1 kg = एक किलो).\n"
            "4. Return AUTO_MATCH only when one candidate clearly matches both produce identity and pack size.\n"
            "5. Return AMBIGUOUS if a candidate matches the same produce name/alias (e.g., Rose Apple -> Rose Apple/Panneer) but has a conflicting pack size (e.g., 0.25 kg vs 500 gm / 1 kg) or multiple variants.\n"
            "6. Return UNMATCHED only when none of the candidates represent the same vegetable/fruit.\n\n"
            f"Farmer Item: {json.dumps({'name': farmer.product_name, 'category': farmer.product_category, 'pack_size': farmer.pack_size, 'unit': farmer.unit}, ensure_ascii=False)}\n"
            f"Catalog Candidates: {json.dumps(candidate_payload, ensure_ascii=False)}"
        )

        try:
            completion = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": "Respond strictly in the requested JSON schema."},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.0,
                response_format=LLM_STRICT_SCHEMA,
            )
            content = completion.choices[0].message.content or "{}"
            return LLMJudgeResponse.model_validate_json(content)
        except Exception:
            return None

    def match_item(self, farmer: FarmerItem, catalog: list[CatalogItem]) -> SyncRecord:
        all_ranked = self._rank_all_candidates(farmer, catalog)
        nearest_candidates = all_ranked[:3]
        candidates = [
            c for c in all_ranked if c.fuzzy_score >= self.candidate_cutoff
        ][:5]

        norm_pack_str = (
            f"{farmer.normalized_pack.amount:g} {farmer.normalized_pack.canonical_unit}"
            if farmer.normalized_pack.amount and farmer.normalized_pack.canonical_unit
            else "unparsed"
        )
        pack_display = f"{farmer.pack_size:g} {farmer.unit}".strip()
        catalog_by_id = {c.product_id: c for c in catalog}

        def build_record(
            status: MatchStatus,
            confidence: float,
            method: str,
            reasoning: str,
            matched_id: Optional[str] = None,
        ) -> SyncRecord:
            matched_item = catalog_by_id.get(matched_id) if matched_id else None
            old_stock = matched_item.stock if matched_item else None
            new_stock = round(old_stock + farmer.packs_to_add, 4) if old_stock is not None else None
            return SyncRecord(
                farmer_canonical_name=farmer.canonical_name,
                farmer_normalized_pack_display=norm_pack_str,
                farmer_row_index=farmer.row_index,
                farmer_product_name=farmer.product_name,
                farmer_pack_display=pack_display,
                nearest_candidates=nearest_candidates,
                delivered_quantity=farmer.delivered_quantity,
                packs_to_add=farmer.packs_to_add,
                new_sale_price=farmer.sale_price,
                new_mrp=farmer.mrp,
                status=status,
                confidence=round(confidence, 3),
                match_method=method,
                reasoning=reasoning,
                matched_product_id=matched_item.product_id if matched_item else None,
                matched_excel_row=matched_item.excel_row if matched_item else None,
                matched_catalog_name=matched_item.parent_product_name if matched_item else None,
                matched_variant_name=matched_item.child_product_name if matched_item else None,
                catalog_status=matched_item.status if matched_item else None,
                is_hidden_row=matched_item.is_hidden if matched_item else False,
                old_price=matched_item.price if matched_item else None,
                old_mrp=matched_item.mrp_price if matched_item else None,
                old_stock=old_stock,
                new_stock=new_stock,
                candidates=candidates,
                raw_farmer_row=farmer.raw_row,
            )

        if not candidates:
            return build_record(
                status=MatchStatus.UNMATCHED,
                confidence=0.0,
                method="deterministic_filter",
                reasoning="No catalog SKU met minimum similarity threshold.",
            )

        top = candidates[0]
        runner_up = candidates[1] if len(candidates) > 1 else None
        margin = (top.fuzzy_score - runner_up.fuzzy_score) if runner_up else 100.0

        # Tier 1 Fast Path: High confidence + compatible pack + clear margin over runner-up
        if (
            top.pack_compatible
            and top.fuzzy_score >= self.auto_match_threshold
            and margin >= self.ambiguity_margin
        ):
            hidden_note = " (Note: target row is currently hidden/filtered in Excel)" if top.is_hidden else ""
            return build_record(
                status=MatchStatus.AUTO_MATCH,
                confidence=top.fuzzy_score / 100.0,
                method="rapidfuzz_fast_path",
                reasoning=f"High-confidence alias & pack-size match ({top.fuzzy_score}%){hidden_note}.",
                matched_id=top.product_id,
            )

        # Tier 2 Semantic Judge via Groq
        llm_verdict = self._judge_with_groq(farmer, candidates)
        if llm_verdict:
            valid_ids = {c.product_id for c in candidates}
            if llm_verdict.decision == "AUTO_MATCH" and llm_verdict.matched_product_id in valid_ids:
                return build_record(
                    status=MatchStatus.AUTO_MATCH,
                    confidence=llm_verdict.confidence,
                    method=f"groq_llm:{self.model}",
                    reasoning=llm_verdict.reasoning,
                    matched_id=llm_verdict.matched_product_id,
                )
            if llm_verdict.decision == "UNMATCHED":
                # Find the catalog item with the highest raw name similarity regardless of pack size
                best_name_item = max(
                    catalog, key=lambda item: self._score_pair(farmer, item), default=None
                )
                best_raw = self._score_pair(farmer, best_name_item) if best_name_item else 0.0
                if best_name_item and best_raw >= 85.0:
                    variant_label = best_name_item.child_product_name or best_name_item.unit
                    return build_record(
                        status=MatchStatus.AMBIGUOUS,
                        confidence=round(best_raw / 100.0, 3),
                        method=f"groq_llm:{self.model}+pack_guard",
                        reasoning=(
                            f"Produce name matches '{best_name_item.parent_product_name}' "
                            f"(ID: {best_name_item.product_id}, catalog pack: {variant_label}), "
                            f"but Farmer pack ({pack_display}) conflicts. Flagged for manual review."
                        ),
                    )
                return build_record(
                    status=MatchStatus.UNMATCHED,
                    confidence=llm_verdict.confidence,
                    method=f"groq_llm:{self.model}",
                    reasoning=llm_verdict.reasoning,
                )
            
            return build_record(
                status=MatchStatus.AMBIGUOUS,
                confidence=llm_verdict.confidence,
                method=f"groq_llm:{self.model}",
                reasoning=llm_verdict.reasoning,
            )

        # Tier 3 Offline / Fallback Heuristic when Groq is unavailable
        if top.pack_compatible and top.fuzzy_score >= 82.0 and margin >= 12.0:
            return build_record(
                status=MatchStatus.AUTO_MATCH,
                confidence=top.fuzzy_score / 100.0,
                method="rapidfuzz_fallback",
                reasoning=f"Matched via fuzzy alias & pack size ({top.fuzzy_score}%, LLM offline).",
                matched_id=top.product_id,
            )

        return build_record(
            status=MatchStatus.AMBIGUOUS,
            confidence=top.fuzzy_score / 100.0,
            method="rapidfuzz_ambiguous",
            reasoning=(
                f"Top candidate '{top.parent_product_name}' scored {top.fuzzy_score}% "
                f"(pack_compatible={top.pack_compatible}, margin={margin:.1f}). Flagged for manual review."
            ),
        )