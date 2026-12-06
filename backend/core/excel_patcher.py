# backend/core/excel_patcher.py
import openpyxl
from pathlib import Path
from datetime import datetime
from rapidfuzz import fuzz
from openpyxl.utils import get_column_letter
from openpyxl.styles import Font, PatternFill
from .models import CatalogItem, FarmerItem, MatchStatus, SyncRecord, WorkbookDiffSummary

def verify_workbook_integrity(
    original_xlsx_path: str | Path,
    patched_xlsx_path: str | Path,
    records: list[SyncRecord],
) -> WorkbookDiffSummary:
    """
    Compares the source catalog and patched output cell-by-cell to prove:
    1. Only price, mrp_price, and stock changed on matched rows.
    2. All other columns, formulas, and hidden row states remained untouched.
    """
    wb_orig = openpyxl.load_workbook(original_xlsx_path, data_only=False)
    wb_patch = openpyxl.load_workbook(patched_xlsx_path, data_only=False)
    ws_orig = wb_orig.active
    ws_patch = wb_patch.active

    header_map: dict[int, str] = {}
    for col in range(1, ws_orig.max_column + 1):
        val = ws_orig.cell(row=1, column=col).value
        if val is not None:
            header_map[col] = str(val).strip().lower()

    allowed_cols = {"price", "mrp_price", "stock"}
    expected_rows = {
        r.matched_excel_row
        for r in records
        if r.status == MatchStatus.AUTO_MATCH and r.matched_excel_row is not None
    }

    modified_cells = 0
    unexpected: list[str] = []
    hidden_before = 0
    hidden_after = 0

    max_r = max(ws_orig.max_row, ws_patch.max_row)
    max_c = max(ws_orig.max_column, ws_patch.max_column)

    for r in range(1, max_r + 1):
        orig_hidden = bool(ws_orig.row_dimensions[r].hidden)
        patch_hidden = bool(ws_patch.row_dimensions[r].hidden)
        if orig_hidden:
            hidden_before += 1
        if patch_hidden:
            hidden_after += 1
        if orig_hidden != patch_hidden:
            unexpected.append(f"Row {r} hidden state changed ({orig_hidden} -> {patch_hidden})")

        for c in range(1, max_c + 1):
            v1 = ws_orig.cell(row=r, column=c).value
            v2 = ws_patch.cell(row=r, column=c).value
            if v1 != v2:
                # Normalize numeric equivalence (e.g., 55 vs 55.0)
                if isinstance(v1, (int, float)) and isinstance(v2, (int, float)) and float(v1) == float(v2):
                    continue
                modified_cells += 1
                col_name = header_map.get(c, f"col_{c}")
                if r not in expected_rows or col_name not in allowed_cols:
                    unexpected.append(
                        f"Unexpected edit at Row {r}, Col '{col_name}': {v1!r} -> {v2!r}"
                    )

    return WorkbookDiffSummary(
        total_rows_checked=max_r,
        total_cols_checked=max_c,
        modified_cells_count=modified_cells,
        updated_skus_count=len(expected_rows),
        unexpected_modifications=unexpected,
        hidden_rows_before=hidden_before,
        hidden_rows_after=hidden_after,
        integrity_passed=(len(unexpected) == 0 and hidden_before == hidden_after),
    )


def _format_sheet_table(ws, header_hex: str = "1E293B") -> None:
    """Applies header styling, freeze panes, AutoFilter, and bounded column widths."""
    header_fill = PatternFill(start_color=header_hex, end_color=header_hex, fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=10)

    for col_idx in range(1, ws.max_column + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font

        max_len = len(str(cell.value or ""))
        for row_idx in range(2, min(ws.max_row + 1, 250)):
            val = ws.cell(row=row_idx, column=col_idx).value
            if val is not None:
                max_len = max(max_len, len(str(val)))
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 3, 12), 46)

    if ws.max_row >= 1 and ws.max_column >= 1:
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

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

def generate_dev_audit_report(
    dev_report_path: str | Path,
    catalog: list[CatalogItem],
    farmer_items: list[FarmerItem],
    records: list[SyncRecord],
    diff_summary: WorkbookDiffSummary,
    llm_model: str,
    llm_enabled: bool,
) -> None:
    """
    Generates a comprehensive 5-tab developer inspection workbook covering every
    catalog row (visible & hidden), normalized tokens, candidate matrices, and cell diffs.
    """
    wb = openpyxl.Workbook()

    green_fill = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
    amber_fill = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
    rose_fill = PatternFill(start_color="FFE4E6", end_color="FFE4E6", fill_type="solid")
    slate_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")

    # -------------------------------------------------------------------------
    # TAB 1: Executive_Summary (Pipeline Metrics & Integrity Proof)
    # -------------------------------------------------------------------------
    ws_exec = wb.active
    ws_exec.title = "Executive_Summary"
    ws_exec.append(["Audit Metric", "Value", "Developer Notes"])

    visible_catalog = [c for c in catalog if not c.is_hidden]
    hidden_catalog = [c for c in catalog if c.is_hidden]
    enabled_catalog = [c for c in catalog if c.status.lower() == "enabled"]
    disabled_catalog = [c for c in catalog if c.status.lower() != "enabled"]

    exec_rows = [
        ("Generated At (UTC)", datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC"), "Run timestamp"),
        ("Groq LLM Judge", f"{'ENABLED' if llm_enabled else 'DISABLED'} ({llm_model})", "Tier-2 semantic disambiguation"),
        ("Farmer Extract Rows", len(farmer_items), "Total non-empty incoming harvest rows"),
        ("Auto-Matched SKUs", sum(1 for r in records if r.status == MatchStatus.AUTO_MATCH), "Patched in Updated_Product_Details.xlsx"),
        ("Ambiguous (Manual Review)", sum(1 for r in records if r.status == MatchStatus.AMBIGUOUS), "Held back from patching until resolved"),
        ("Unmatched / New Products", sum(1 for r in records if r.status == MatchStatus.UNMATCHED), "Not present in Product Details catalog"),
        ("Total Catalog Rows (Non-Empty)", len(catalog), f"Across {diff_summary.total_rows_checked} total Excel rows"),
        ("Catalog Visible Rows", len(visible_catalog), "Rows visible under saved Excel AutoFilter"),
        ("Catalog Hidden Rows", len(hidden_catalog), "Rows hidden by saved Excel AutoFilter (see Tab 4)"),
        ("Catalog Enabled vs Disabled", f"{len(enabled_catalog)} Enabled / {len(disabled_catalog)} Disabled", "Status column breakdown"),
        ("Integrity Check Passed?", "PASS" if diff_summary.integrity_passed else "FAIL", "Verifies zero unintended edits"),
        ("Total Cells Modified", diff_summary.modified_cells_count, f"Across {diff_summary.updated_skus_count} matched SKUs"),
        ("Unexpected Cell Edits", len(diff_summary.unexpected_modifications), "; ".join(diff_summary.unexpected_modifications[:5]) or "None"),
        ("Hidden Row Count Preserved", f"{diff_summary.hidden_rows_before} -> {diff_summary.hidden_rows_after}", "Exact row_dimensions.hidden match"),
    ]
    for row_data in exec_rows:
        ws_exec.append(list(row_data))
    _format_sheet_table(ws_exec, header_hex="0F172A")

    # -------------------------------------------------------------------------
    # TAB 2: Farmer_Match_Trace (Full Pipeline Debug Trace per Farmer Row)
    # -------------------------------------------------------------------------
    ws_trace = wb.create_sheet("Farmer_Match_Trace")
    ws_trace.append([
        "Farmer Row",
        "Raw Product Name",
        "Derived Canonical Name",
        "Raw Pack & Unit",
        "Normalized Pack",
        "Delivered Qty",
        "Computed Packs (+Stock)",
        "Decision Status",
        "Confidence",
        "Match Method",
        "Matched Product ID",
        "Catalog Excel Row",
        "Catalog Visibility",
        "Catalog Status",
        "Matched Catalog Name",
        "Matched Variant",
        "Price (Old -> New)",
        "MRP (Old -> New)",
        "Stock (Old -> New)",
        "Decision Reasoning",
        "Top 5 Candidates (ID | Name | Variant | Score | PackOK | Visibility)",
    ])

    for r in records:
        cand_summary = " || ".join(
            f"{c.product_id} | {c.parent_product_name} | {c.child_product_name or c.unit_display} | "
            f"{c.fuzzy_score}% | PackOK={c.pack_compatible} | {'HIDDEN' if c.is_hidden else 'VISIBLE'}"
            for c in r.candidates
        )
        price_str = f"{r.old_price} -> {r.new_sale_price}" if r.old_price is not None else f"N/A -> {r.new_sale_price}"
        mrp_str = f"{r.old_mrp} -> {r.new_mrp}" if r.old_mrp is not None else f"N/A -> {r.new_mrp}"
        stock_str = f"{r.old_stock} -> {r.new_stock}" if r.old_stock is not None else f"N/A (+{r.packs_to_add})"

        ws_trace.append([
            r.farmer_row_index,
            r.farmer_product_name,
            r.farmer_canonical_name,
            r.farmer_pack_display,
            r.farmer_normalized_pack_display,
            r.delivered_quantity,
            r.packs_to_add,
            r.status.value,
            r.confidence,
            r.match_method,
            r.matched_product_id or "-",
            r.matched_excel_row or "-",
            ("HIDDEN" if r.is_hidden_row else "VISIBLE") if r.matched_excel_row else "-",
            r.catalog_status or "-",
            r.matched_catalog_name or "-",
            r.matched_variant_name or "-",
            price_str,
            mrp_str,
            stock_str,
            r.reasoning,
            cand_summary or "None above cutoff",
        ])
        row_fill = (
            green_fill if r.status == MatchStatus.AUTO_MATCH
            else amber_fill if r.status == MatchStatus.AMBIGUOUS
            else rose_fill
        )
        for col_i in range(1, ws_trace.max_column + 1):
            ws_trace.cell(row=ws_trace.max_row, column=col_i).fill = row_fill

    _format_sheet_table(ws_trace, header_hex="1E3A8A")

    # -------------------------------------------------------------------------
    # TAB 3: Full_Catalog_Audit (Every Non-Empty Catalog Row: Visible + Hidden)
    # -------------------------------------------------------------------------
    ws_cat = wb.create_sheet("Full_Catalog_Audit")
    ws_cat.append([
        "Excel Row",
        "Row Visibility",
        "Status",
        "product_id",
        "item_code",
        "parent_product_name",
        "child_product_name",
        "Derived Canonical Name",
        "Extracted Aliases",
        "Raw Qty",
        "Raw Unit",
        "Normalized Pack",
        "Sync Action",
        "Matched Farmer Row(s)",
        "Matched Farmer Name(s)",
        "Old Price",
        "New Price",
        "Old MRP",
        "New MRP",
        "Old Stock",
        "New Stock",
    ])

    matched_by_row: dict[int, list[SyncRecord]] = {}
    for r in records:
        if r.status == MatchStatus.AUTO_MATCH and r.matched_excel_row is not None:
            matched_by_row.setdefault(r.matched_excel_row, []).append(r)

    for item in catalog:
        row_matches = matched_by_row.get(item.excel_row, [])
        is_updated = len(row_matches) > 0
        norm_pack_label = (
            f"{item.normalized_pack.amount:g} {item.normalized_pack.canonical_unit}"
            if item.normalized_pack.amount and item.normalized_pack.canonical_unit
            else "unparsed"
        )
        new_price = row_matches[-1].new_sale_price if is_updated else item.price
        new_mrp = row_matches[-1].new_mrp if is_updated else item.mrp_price
        added_total = sum(m.packs_to_add for m in row_matches)
        new_stock = round(item.stock + added_total, 4) if is_updated else item.stock

        ws_cat.append([
            item.excel_row,
            "HIDDEN (AutoFilter)" if item.is_hidden else "VISIBLE",
            item.status,
            item.product_id,
            item.item_code,
            item.parent_product_name,
            item.child_product_name,
            item.canonical_name,
            ", ".join(item.aliases),
            item.quantity if item.quantity is not None else "",
            item.unit,
            norm_pack_label,
            "UPDATED" if is_updated else "UNTOUCHED",
            ", ".join(str(m.farmer_row_index) for m in row_matches) or "-",
            ", ".join(m.farmer_product_name for m in row_matches) or "-",
            item.price,
            new_price,
            item.mrp_price,
            new_mrp,
            item.stock,
            new_stock,
        ])

        fill_to_use = green_fill if is_updated else (amber_fill if item.is_hidden else None)
        if fill_to_use:
            for col_i in range(1, ws_cat.max_column + 1):
                ws_cat.cell(row=ws_cat.max_row, column=col_i).fill = fill_to_use

    _format_sheet_table(ws_cat, header_hex="065F46")

    # -------------------------------------------------------------------------
    # TAB 4: Hidden_Rows_Inspector (Proves Whether Any Farmer Item Was Hidden)
    # -------------------------------------------------------------------------
    ws_hidden = wb.create_sheet("Hidden_Rows_Inspector")
    ws_hidden.append([
        "Excel Row",
        "Status",
        "product_id",
        "parent_product_name",
        "child_product_name",
        "Derived Canonical Name",
        "Normalized Pack",
        "Price",
        "MRP",
        "Stock",
        "Closest Farmer Item",
        "Closest Farmer Similarity (%)",
        "Was Updated?",
    ])

    for item in hidden_catalog:
        best_farmer_name = "-"
        best_sim = 0.0
        for f in farmer_items:
            for alias in item.aliases:
                sim = (0.65 * fuzz.ratio(f.canonical_name, alias)) + (
                    0.35 * fuzz.token_set_ratio(f.canonical_name, alias)
                )
                if sim > best_sim:
                    best_sim = round(sim, 2)
                    best_farmer_name = f"{f.product_name} ({f.pack_size:g} {f.unit})"

        norm_pack_label = (
            f"{item.normalized_pack.amount:g} {item.normalized_pack.canonical_unit}"
            if item.normalized_pack.amount and item.normalized_pack.canonical_unit
            else "unparsed"
        )
        was_updated = item.excel_row in matched_by_row

        ws_hidden.append([
            item.excel_row,
            item.status,
            item.product_id,
            item.parent_product_name,
            item.child_product_name,
            item.canonical_name,
            norm_pack_label,
            item.price,
            item.mrp_price,
            item.stock,
            best_farmer_name,
            best_sim,
            "YES" if was_updated else "NO",
        ])
        if best_sim >= 65.0 or was_updated:
            for col_i in range(1, ws_hidden.max_column + 1):
                ws_hidden.cell(row=ws_hidden.max_row, column=col_i).fill = amber_fill

    _format_sheet_table(ws_hidden, header_hex="92400E")

    # -------------------------------------------------------------------------
    # TAB 5: Ambiguous_And_Unmatched (Nearest Neighbor Proof for Unmatched Rows)
    # -------------------------------------------------------------------------
    ws_unm = wb.create_sheet("Ambiguous_And_Unmatched")
    ws_unm.append([
        "Farmer Row",
        "Status",
        "Farmer Product Name",
        "Canonical Name",
        "Farmer Pack",
        "Delivered Qty",
        "Packs Computed",
        "Sale Price",
        "MRP",
        "Reason",
        "Nearest Catalog #1 (Even Below Cutoff)",
        "Nearest Catalog #2",
        "Nearest Catalog #3",
    ])

    for r in records:
        if r.status in {MatchStatus.AMBIGUOUS, MatchStatus.UNMATCHED}:
            near_cols = [
                f"[{c.fuzzy_score}% | {'HIDDEN' if c.is_hidden else 'VISIBLE'} | {c.status}] "
                f"ID:{c.product_id} {c.parent_product_name} ({c.child_product_name or c.unit_display})"
                for c in r.nearest_candidates[:3]
            ]
            while len(near_cols) < 3:
                near_cols.append("-")

            ws_unm.append([
                r.farmer_row_index,
                r.status.value,
                r.farmer_product_name,
                r.farmer_canonical_name,
                r.farmer_pack_display,
                r.delivered_quantity,
                r.packs_to_add,
                r.new_sale_price,
                r.new_mrp,
                r.reasoning,
                *near_cols,
            ])
            row_fill = amber_fill if r.status == MatchStatus.AMBIGUOUS else slate_fill
            for col_i in range(1, ws_unm.max_column + 1):
                ws_unm.cell(row=ws_unm.max_row, column=col_i).fill = row_fill

    _format_sheet_table(ws_unm, header_hex="881337")

    Path(dev_report_path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(dev_report_path)