# backend/core/excel_converter.py
import shutil
from pathlib import Path
import openpyxl
import pandas as pd
import xlrd


def ensure_xlsx(input_path: str | Path, target_xlsx_path: str | Path) -> Path:
    """
    Ensures a spreadsheet is in valid .xlsx format.
    - If already a zip-based .xlsx (even if named .xls), copies it directly.
    - If legacy binary .xls (BIFF), converts to .xlsx while preserving hidden rows.
    - Falls back to HTML/CSV parsing if an ERP exported a disguised text/HTML .xls.
    """
    src = Path(input_path)
    dst = Path(target_xlsx_path)
    dst.parent.mkdir(parents=True, exist_ok=True)

    with src.open("rb") as f:
        header = f.read(8)

    # Case 1: Already an OpenXML (.xlsx) zip archive
    if header.startswith(b"PK\x03\x04"):
        if src.resolve() != dst.resolve():
            shutil.copy2(src, dst)
        return dst

    # Case 2: True legacy binary .xls (OLE2 Compound Document)
    if header.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        try:
            book = xlrd.open_workbook(src, formatting_info=True)
            has_row_info = True
        except NotImplementedError:
            book = xlrd.open_workbook(src)
            has_row_info = False

        out_wb = openpyxl.Workbook()
        # Remove default empty sheet once we populate real sheets
        default_ws = out_wb.active

        for sheet_idx in range(book.nsheets):
            in_ws = book.sheet_by_index(sheet_idx)
            out_ws = default_ws if sheet_idx == 0 else out_wb.create_sheet()
            out_ws.title = in_ws.name[:31]

            for r in range(in_ws.nrows):
                if has_row_info and r in in_ws.rowinfo_map and in_ws.rowinfo_map[r].hidden:
                    out_ws.row_dimensions[r + 1].hidden = True

                for c in range(in_ws.ncols):
                    cell = in_ws.cell(r, c)
                    val = cell.value
                    if cell.ctype == xlrd.XL_CELL_DATE:
                        val = xlrd.xldate_as_datetime(val, book.datemode)
                    elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                        val = bool(val)
                    elif cell.ctype == xlrd.XL_CELL_EMPTY:
                        val = None
                    out_ws.cell(row=r + 1, column=c + 1, value=val)

        out_wb.save(dst)
        return dst

    # Case 3: Disguised HTML or Tab-Separated file saved with .xls extension
    try:
        tables = pd.read_html(src)
        if tables:
            tables[0].to_excel(dst, index=False)
            return dst
    except Exception:
        pass

    df = pd.read_csv(src, sep=None, engine="python")
    df.to_excel(dst, index=False)
    return dst