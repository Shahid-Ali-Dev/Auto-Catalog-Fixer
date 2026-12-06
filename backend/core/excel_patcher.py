# backend/core/excel_patcher.py
from pathlib import Path
import openpyxl
from openpyxl.styles import Font, PatternFill
from .models import MatchStatus, SyncRecord


def patch_product_workbook(
    source_catalog_path: str | Path,
    output_catalog_path: str | Path,
    records: list[SyncRecord],
) -> int:
    """
    Opens the original Product Details workbook with openpyxl and updates ONLY
    price, mrp_price, and stock on matched rows—preserving hidden rows & AutoFilters.
    """
    wb = openpyxl.load_workbook(source_catalog_path)
    ws = wb.active

    # Map header names -> 1-based column indices dynamically
    header_map: dict[str, int] = {}
    for col_idx in range(1, ws.max_column + 1):
        val = ws.cell(row=1, column=col_idx).value
        if val is not None:
            header_map[str(val).strip().lower()] = col_idx

    required_cols = ["price", "mrp_price", "stock"]
    missing = [c for c in required_cols if c not in header_map]
    if missing:
        raise ValueError(f"Catalog Excel is missing expected columns: {missing}")

    # Aggregate multiple Farmer rows if two rows map to the same SKU
    aggregated_updates: dict[int, dict[str, float]] = {}
    for rec in records:
        if rec.status != MatchStatus.AUTO_MATCH or rec.matched_excel_row is None:
            continue
        row_num = rec.matched_excel_row
        if row_num not in aggregated_updates:
            current_stock_val = ws.cell(row=row_num, column=header_map["stock"]).value
            base_stock = float(current_stock_val) if current_stock_val not in (None, "") else 0.0
            aggregated_updates[row_num] = {
                "price": rec.new_sale_price,
                "mrp_price": rec.new_mrp,
                "stock": base_stock + rec.packs_to_add,
            }
        else:
            aggregated_updates[row_num]["price"] = rec.new_sale_price
            aggregated_updates[row_num]["mrp_price"] = rec.new_mrp
            aggregated_updates[row_num]["stock"] += rec.packs_to_add

    for row_num, vals in aggregated_updates.items():
        ws.cell(row=row_num, column=header_map["price"]).value = vals["price"]
        ws.cell(row=row_num, column=header_map["mrp_price"]).value = vals["mrp_price"]
        final_stock = int(vals["stock"]) if vals["stock"].is_integer() else round(vals["stock"], 3)
        ws.cell(row=row_num, column=header_map["stock"]).value = final_stock

    Path(output_catalog_path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_catalog_path)
    return len(aggregated_updates)


def generate_audit_report(
    output_report_path: str | Path,
    records: list[SyncRecord],
) -> None:
    """Creates a 3-sheet Excel report: Updated_Products, Ambiguous_Manual_Review, Unmatched_New_Products."""
    wb = openpyxl.Workbook()
    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)

    def style_header(ws, headers: list[str]) -> None:
        ws.append(headers)
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font

    # Tab 1: Updated Products
    ws_updated = wb.active
    ws_updated.title = "Updated_Products"
    style_header(
        ws_updated,
        [
            "Farmer Row",
            "Farmer Product Name",
            "Farmer Pack",
            "Matched Product ID",
            "Catalog Excel Row",
            "Catalog Product Name",
            "Catalog Variant",
            "Catalog Status",
            "Hidden Row?",
            "Old Price",
            "New Price",
            "Old MRP",
            "New MRP",
            "Old Stock",
            "Added Packs",
            "New Stock",
            "Confidence",
            "Match Method",
            "Reasoning",
        ],
    )
    for r in records:
        if r.status == MatchStatus.AUTO_MATCH:
            ws_updated.append(
                [
                    r.farmer_row_index,
                    r.farmer_product_name,
                    r.farmer_pack_display,
                    r.matched_product_id,
                    r.matched_excel_row,
                    r.matched_catalog_name,
                    r.matched_variant_name,
                    r.catalog_status,
                    "Yes" if r.is_hidden_row else "No",
                    r.old_price,
                    r.new_sale_price,
                    r.old_mrp,
                    r.new_mrp,
                    r.old_stock,
                    r.packs_to_add,
                    r.new_stock,
                    r.confidence,
                    r.match_method,
                    r.reasoning,
                ]
            )

    # Tab 2: Ambiguous Matches for Manual Review
    ws_amb = wb.create_sheet("Ambiguous_Manual_Review")
    style_header(
        ws_amb,
        [
            "Farmer Row",
            "Farmer Product Name",
            "Farmer Pack",
            "Delivered Qty",
            "Sale Price",
            "MRP",
            "Flagged Reason",
            "Candidate 1 (ID | Name | Variant | Score)",
            "Candidate 2 (ID | Name | Variant | Score)",
            "Candidate 3 (ID | Name | Variant | Score)",
        ],
    )
    for r in records:
        if r.status == MatchStatus.AMBIGUOUS:
            cand_strings = [
                f"{c.product_id} | {c.parent_product_name} | {c.child_product_name} ({c.unit_display}) | {c.fuzzy_score}%"
                for c in r.candidates[:3]
            ]
            while len(cand_strings) < 3:
                cand_strings.append("")
            ws_amb.append(
                [
                    r.farmer_row_index,
                    r.farmer_product_name,
                    r.farmer_pack_display,
                    r.delivered_quantity,
                    r.new_sale_price,
                    r.new_mrp,
                    r.reasoning,
                    *cand_strings,
                ]
            )

    # Tab 3: Unmatched / Additional Products
    ws_unmatched = wb.create_sheet("Unmatched_New_Products")
    unmatched_records = [r for r in records if r.status == MatchStatus.UNMATCHED]
    if unmatched_records and unmatched_records[0].raw_farmer_row:
        raw_cols = list(unmatched_records[0].raw_farmer_row.keys())
        style_header(ws_unmatched, raw_cols + ["Packs Computed", "Reason"])
        for r in unmatched_records:
            ws_unmatched.append(
                [r.raw_farmer_row.get(c, "") for c in raw_cols] + [r.packs_to_add, r.reasoning]
            )
    else:
        style_header(
            ws_unmatched,
            ["Farmer Row", "Product Name", "Pack", "Delivered Qty", "Sale Price", "MRP", "Reason"],
        )

    Path(output_report_path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_report_path)