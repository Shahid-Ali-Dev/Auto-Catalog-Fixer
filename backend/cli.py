# backend/cli.py
import argparse
from pathlib import Path
from dotenv import load_dotenv
from core.pipeline import CatalogSyncPipeline

load_dotenv()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Automated E-Commerce Catalog Sync (Farmer Extract -> Product Details)"
    )
    parser.add_argument("--farmer", required=True, help="Path to Farmer Extract .xls/.xlsx file")
    parser.add_argument("--catalog", required=True, help="Path to Product Details .xls/.xlsx file")
    parser.add_argument(
        "--output",
        default="output/Updated_Product_Details.xlsx",
        help="Destination path for patched Product Details .xlsx",
    )
    parser.add_argument(
        "--report",
        default="output/Sync_Audit_Report.xlsx",
        help="Destination path for 3-tab Sync Audit Report .xlsx",
    )
    parser.add_argument(
        "--dev-report",
        default="output/Dev_Detailed_Audit_Report.xlsx",
        help="Destination path for 5-tab Developer Inspection Report .xlsx",
    )
    parser.add_argument(
        "--no-llm",
        action="store_true",
        help="Disable Groq LLM semantic judge and run purely offline",
    )
    args = parser.parse_args()

    pipeline = CatalogSyncPipeline(use_llm=not args.no_llm)
    result = pipeline.run(
        farmer_path=Path(args.farmer),
        catalog_path=Path(args.catalog),
        output_catalog_path=Path(args.output),
        output_report_path=Path(args.report),
        dev_report_path=Path(args.dev_report),
    )

    s = result.summary
    print("\n=== Catalog Sync Complete ===")
    print(f"Total Farmer Rows : {s.total_farmer_rows}")
    print(f"Auto-Matched      : {s.auto_matched_count} (Hidden Excel rows: {s.hidden_rows_matched_count})")
    print(f"Ambiguous Review  : {s.ambiguous_count}")
    print(f"Unmatched / New   : {s.unmatched_count}")
    print(f"Groq LLM Active   : {s.llm_used}")
    if result.diff_summary:
        d = result.diff_summary
        print(
            f"Integrity Check   : {'PASS' if d.integrity_passed else 'FAIL'} "
            f"({d.modified_cells_count} cells edited across {d.updated_skus_count} SKUs; "
            f"Hidden rows preserved: {d.hidden_rows_before} -> {d.hidden_rows_after})"
        )
    print(f"Patched Catalog   : {args.output}")
    print(f"Audit Report      : {args.report}")
    print(f"Dev Audit Report  : {args.dev_report}\n")


if __name__ == "__main__":
    main()