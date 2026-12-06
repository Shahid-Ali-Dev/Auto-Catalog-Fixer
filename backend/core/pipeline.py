# backend/core/pipeline.py
import tempfile
from pathlib import Path
from typing import Optional
import openpyxl
import pandas as pd

from .excel_converter import ensure_xlsx
from .excel_patcher import (
    generate_audit_report,
    generate_dev_audit_report,
    patch_product_workbook,
    verify_workbook_integrity,
)
from .matcher import HybridProductMatcher
from .models import (
    CatalogItem,
    FarmerItem,
    MatchStatus,
    SyncRecord,
    SyncResult,
    SyncSummary,
)
from .normalizer import (
    clean_whitespace,
    compute_packs_to_add,
    extract_aliases,
    resolve_catalog_pack,
    resolve_farmer_pack,
)


def _safe_float(val, default: Optional[float] = 0.0) -> Optional[float]:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return default
    text = str(val).strip()
    if text == "" or text.lower() in {"nan", "none", "null", "-"}:
        return default
    try:
        return float(text)
    except ValueError:
        return default


class CatalogSyncPipeline:
    def __init__(self, use_llm: bool = True, model: Optional[str] = None):
        self.matcher = HybridProductMatcher(use_llm=use_llm, model=model)

    def load_catalog(self, catalog_path: str | Path) -> list[CatalogItem]:
        """Reads all rows (including hidden/filtered Excel rows) and tracks exact 1-based Excel row numbers."""
        wb = openpyxl.load_workbook(catalog_path, data_only=True)
        ws = wb.active

        headers = [
            clean_whitespace(ws.cell(row=1, column=col).value or "")
            for col in range(1, ws.max_column + 1)
        ]
        col_idx = {h.lower(): i for i, h in enumerate(headers) if h}

        items: list[CatalogItem] = []
        for excel_row in range(2, ws.max_row + 1):
            row_vals = [ws.cell(row=excel_row, column=c).value for c in range(1, ws.max_column + 1)]
            if all(v is None or str(v).strip() == "" for v in row_vals):
                continue

            def get_col(name: str, default=""):
                idx = col_idx.get(name.lower())
                if idx is None or idx >= len(row_vals) or row_vals[idx] is None:
                    return default
                return row_vals[idx]

            product_id = clean_whitespace(str(get_col("product_id", "")))
            parent_name = clean_whitespace(str(get_col("parent_product_name", "")))
            if not product_id and not parent_name:
                continue

            child_name = clean_whitespace(str(get_col("child_product_name", "")))
            qty = _safe_float(get_col("quantity", None), default=None)
            unit = clean_whitespace(str(get_col("unit", "")))
            is_hidden = bool(ws.row_dimensions[excel_row].hidden)

            canonical_name, aliases = extract_aliases(parent_name)
            norm_pack = resolve_catalog_pack(qty, unit, child_name)

            items.append(
                CatalogItem(
                    excel_row=excel_row,
                    is_hidden=is_hidden,
                    product_id=product_id,
                    parent_product_name=parent_name,
                    child_product_name=child_name,
                    item_code=clean_whitespace(str(get_col("item_code", ""))),
                    price=_safe_float(get_col("price", 0.0), 0.0) or 0.0,
                    mrp_price=_safe_float(get_col("mrp_price", 0.0), 0.0) or 0.0,
                    stock=_safe_float(get_col("stock", 0.0), 0.0) or 0.0,
                    quantity=qty,
                    unit=unit,
                    product_type=clean_whitespace(str(get_col("type", ""))),
                    category=clean_whitespace(str(get_col("category", ""))),
                    sub_category=clean_whitespace(str(get_col("sub-category", ""))),
                    brand=clean_whitespace(str(get_col("brand", ""))),
                    status=clean_whitespace(str(get_col("status", "Enabled"))) or "Enabled",
                    canonical_name=canonical_name,
                    aliases=aliases,
                    normalized_pack=norm_pack,
                )
            )
        return items

    def load_farmer_extract(self, farmer_path: str | Path) -> list[FarmerItem]:
        df = pd.read_excel(farmer_path, dtype=str)
        df = df.dropna(how="all")

        col_lookup = {clean_whitespace(c).lower(): c for c in df.columns}

        def pick(row: pd.Series, *candidates: str, default=""):
            for cand in candidates:
                actual = col_lookup.get(cand.lower())
                if actual is not None and pd.notna(row[actual]):
                    return row[actual]
            return default

        farmer_items: list[FarmerItem] = []
        for idx, row in df.iterrows():
            name = clean_whitespace(str(pick(row, "Product name", "product_name")))
            if not name:
                continue

            delivered_qty = _safe_float(pick(row, "Delivered Qnty", "Delivered Quantity"), 0.0) or 0.0
            pack_size = _safe_float(pick(row, "Pack Size"), 1.0) or 1.0
            count_of_pack = _safe_float(pick(row, "Count of Pack"), default=None)
            sale_price = _safe_float(pick(row, "Sale Price"), 0.0) or 0.0
            mrp = _safe_float(pick(row, "MRP"), sale_price) or sale_price
            unit = clean_whitespace(str(pick(row, "Unit")))

            canonical_name, _ = extract_aliases(name)
            norm_pack = resolve_farmer_pack(pack_size, unit, name)
            packs_to_add = compute_packs_to_add(delivered_qty, pack_size, count_of_pack)

            raw_dict = {
                str(k): ("" if pd.isna(v) else str(v).strip()) for k, v in row.to_dict().items()
            }

            farmer_items.append(
                FarmerItem(
                    row_index=int(idx) + 2,
                    product_name=name,
                    product_category=clean_whitespace(str(pick(row, "Product Category"))),
                    ordered_quantity=_safe_float(pick(row, "Ordered Quantity"), 0.0) or 0.0,
                    delivered_quantity=delivered_qty,
                    unit=unit,
                    cost_price=_safe_float(pick(row, "Cost Price"), 0.0) or 0.0,
                    pack_size=pack_size,
                    count_of_pack=count_of_pack,
                    sale_price=sale_price,
                    mrp=mrp,
                    canonical_name=canonical_name,
                    normalized_pack=norm_pack,
                    packs_to_add=packs_to_add,
                    raw_row=raw_dict,
                )
            )
        return farmer_items

    def run(
        self,
        farmer_path: str | Path,
        catalog_path: str | Path,
        output_catalog_path: str | Path,
        output_report_path: str | Path,
        dev_report_path: Optional[str | Path] = None,
    ) -> SyncResult:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            safe_farmer = ensure_xlsx(farmer_path, tmp_path / "_normalized_farmer.xlsx")
            safe_catalog = ensure_xlsx(catalog_path, tmp_path / "_normalized_catalog.xlsx")

            catalog = self.load_catalog(safe_catalog)
            farmer_items = self.load_farmer_extract(safe_farmer)

            records: list[SyncRecord] = [
                self.matcher.match_item(f_item, catalog) for f_item in farmer_items
            ]

            patch_product_workbook(safe_catalog, output_catalog_path, records)
            generate_audit_report(output_report_path, records)
            diff_summary = verify_workbook_integrity(safe_catalog, output_catalog_path, records)

            if dev_report_path:
                generate_dev_audit_report(
                    dev_report_path=dev_report_path,
                    catalog=catalog,
                    farmer_items=farmer_items,
                    records=records,
                    diff_summary=diff_summary,
                    llm_model=self.matcher.model,
                    llm_enabled=self.matcher.llm_enabled,
                )

        res = self._build_result(records)
        res.diff_summary = diff_summary
        return res

    def apply_manual_resolutions(
        self,
        catalog_path: str | Path,
        output_catalog_path: str | Path,
        output_report_path: str | Path,
        existing_records: list[SyncRecord],
        resolutions: dict[int, Optional[str]],
        farmer_path: Optional[str | Path] = None,
        dev_report_path: Optional[str | Path] = None,
    ) -> SyncResult:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            safe_catalog = ensure_xlsx(catalog_path, tmp_path / "_normalized_catalog.xlsx")
            catalog = self.load_catalog(safe_catalog)
            catalog_by_id = {c.product_id: c for c in catalog}

            updated_records: list[SyncRecord] = []
            for rec in existing_records:
                if rec.farmer_row_index not in resolutions:
                    updated_records.append(rec)
                    continue

                chosen_id = resolutions[rec.farmer_row_index]
                if not chosen_id:
                    rec.status = MatchStatus.UNMATCHED
                    rec.match_method = "manual_review_unmatched"
                    rec.reasoning = "Marked as new/unmatched product during manual review."
                    rec.matched_product_id = None
                    rec.matched_excel_row = None
                    rec.matched_catalog_name = None
                    rec.matched_variant_name = None
                    rec.catalog_status = None
                    rec.is_hidden_row = False
                    rec.old_price = None
                    rec.old_mrp = None
                    rec.old_stock = None
                    rec.new_stock = None
                    updated_records.append(rec)
                    continue

                target = catalog_by_id.get(chosen_id)
                if not target:
                    raise ValueError(f"Selected product_id '{chosen_id}' does not exist in catalog.")

                rec.status = MatchStatus.AUTO_MATCH
                rec.confidence = 1.0
                rec.match_method = "manual_review_approved"
                rec.reasoning = "Manually mapped to catalog SKU via review UI."
                rec.matched_product_id = target.product_id
                rec.matched_excel_row = target.excel_row
                rec.matched_catalog_name = target.parent_product_name
                rec.matched_variant_name = target.child_product_name
                rec.catalog_status = target.status
                rec.is_hidden_row = target.is_hidden
                rec.old_price = target.price
                rec.old_mrp = target.mrp_price
                rec.old_stock = target.stock
                rec.new_stock = round(target.stock + rec.packs_to_add, 4)
                updated_records.append(rec)

            patch_product_workbook(safe_catalog, output_catalog_path, updated_records)
            generate_audit_report(output_report_path, updated_records)
            diff_summary = verify_workbook_integrity(safe_catalog, output_catalog_path, updated_records)

            if dev_report_path and farmer_path:
                safe_farmer = ensure_xlsx(farmer_path, tmp_path / "_normalized_farmer.xlsx")
                farmer_items = self.load_farmer_extract(safe_farmer)
                generate_dev_audit_report(
                    dev_report_path=dev_report_path,
                    catalog=catalog,
                    farmer_items=farmer_items,
                    records=updated_records,
                    diff_summary=diff_summary,
                    llm_model=self.matcher.model,
                    llm_enabled=self.matcher.llm_enabled,
                )

        res = self._build_result(updated_records)
        res.diff_summary = diff_summary
        return res

    def _build_result(self, records: list[SyncRecord]) -> SyncResult:
        summary = SyncSummary(
            total_farmer_rows=len(records),
            auto_matched_count=sum(1 for r in records if r.status == MatchStatus.AUTO_MATCH),
            ambiguous_count=sum(1 for r in records if r.status == MatchStatus.AMBIGUOUS),
            unmatched_count=sum(1 for r in records if r.status == MatchStatus.UNMATCHED),
            hidden_rows_matched_count=sum(
                1 for r in records if r.status == MatchStatus.AUTO_MATCH and r.is_hidden_row
            ),
            llm_used=self.matcher.llm_enabled,
        )
        return SyncResult(summary=summary, records=records)