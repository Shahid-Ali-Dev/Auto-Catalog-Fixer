# backend/api.py
import shutil
import uuid
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from core.excel_converter import ensure_xlsx
from core.models import SyncRecord, SyncResult
from core.pipeline import CatalogSyncPipeline

load_dotenv()

app = FastAPI(title="Catalog Sync AI API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

WORKSPACE_DIR = Path("workspaces")
WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)

# In-memory session store (backed by files on disk in workspaces/<session_id>/)
SESSION_RECORDS: dict[str, list[SyncRecord]] = {}


class ResolutionRequest(BaseModel):
    # Maps farmer_row_index -> chosen catalog product_id (or null/empty to mark UNMATCHED)
    resolutions: dict[int, Optional[str]]


@app.get("/api/health")
def health_check():
    pipeline = CatalogSyncPipeline(use_llm=True)
    return {"status": "ok", "groq_llm_enabled": pipeline.matcher.llm_enabled}


@app.post("/api/sync")
async def sync_catalog_files(
    farmer_file: UploadFile = File(...),
    catalog_file: UploadFile = File(...),
    use_llm: bool = True,
):
    allowed_exts = (".xlsx", ".xls")
    for f in (farmer_file, catalog_file):
        if not f.filename or not f.filename.lower().endswith(allowed_exts):
            raise HTTPException(
                status_code=400,
                detail=f"Only .xls and .xlsx files are supported: {f.filename}",
            )

    session_id = uuid.uuid4().hex[:12]
    session_dir = WORKSPACE_DIR / session_id
    session_dir.mkdir(parents=True, exist_ok=True)

    farmer_ext = Path(farmer_file.filename).suffix.lower()
    catalog_ext = Path(catalog_file.filename).suffix.lower()

    farmer_path = session_dir / f"farmer_extract{farmer_ext}"
    catalog_path = session_dir / f"product_details{catalog_ext}"
    safe_catalog_path = session_dir / "_normalized_catalog.xlsx"
    output_catalog_path = session_dir / "Updated_Product_Details.xlsx"
    output_report_path = session_dir / "Sync_Audit_Report.xlsx"
    dev_report_path = session_dir / "Dev_Detailed_Audit_Report.xlsx"

    with farmer_path.open("wb") as buffer:
        shutil.copyfileobj(farmer_file.file, buffer)
    with catalog_path.open("wb") as buffer:
        shutil.copyfileobj(catalog_file.file, buffer)

    try:
        # Persist a normalized .xlsx copy in session_dir for dropdowns & later manual resolutions
        ensure_xlsx(catalog_path, safe_catalog_path)

        pipeline = CatalogSyncPipeline(use_llm=use_llm)
        result: SyncResult = pipeline.run(
            farmer_path=farmer_path,
            catalog_path=safe_catalog_path,
            output_catalog_path=output_catalog_path,
            output_report_path=output_report_path,
            dev_report_path=dev_report_path,
        )
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Failed to process workbooks: {exc}") from exc

    SESSION_RECORDS[session_id] = result.records

    catalog_items = [
        {
            "product_id": c.product_id,
            "label": f"{c.parent_product_name} — {c.child_product_name or c.unit} ({c.status})",
        }
        for c in pipeline.load_catalog(safe_catalog_path)
    ]

    return {
        "session_id": session_id,
        "summary": result.summary,
        "records": result.records,
        "catalog_options": catalog_items,
    }


@app.post("/api/sessions/{session_id}/resolve")
def resolve_ambiguous_matches(session_id: str, payload: ResolutionRequest):
    session_dir = WORKSPACE_DIR / session_id
    if not session_dir.exists() or session_id not in SESSION_RECORDS:
        raise HTTPException(status_code=404, detail="Sync session not found.")

    safe_catalog_path = session_dir / "_normalized_catalog.xlsx"
    output_catalog_path = session_dir / "Updated_Product_Details.xlsx"
    output_report_path = session_dir / "Sync_Audit_Report.xlsx"

    farmer_matches = list(session_dir.glob("farmer_extract.*"))
    farmer_path = farmer_matches[0] if farmer_matches else None
    dev_report_path = session_dir / "Dev_Detailed_Audit_Report.xlsx"

    pipeline = CatalogSyncPipeline(use_llm=False)
    updated_result = pipeline.apply_manual_resolutions(
        catalog_path=safe_catalog_path,
        output_catalog_path=output_catalog_path,
        output_report_path=output_report_path,
        existing_records=SESSION_RECORDS[session_id],
        resolutions=payload.resolutions,
        farmer_path=farmer_path,
        dev_report_path=dev_report_path,
    )
    SESSION_RECORDS[session_id] = updated_result.records

    return {
        "session_id": session_id,
        "summary": updated_result.summary,
        "records": updated_result.records,
    }


@app.get("/api/sessions/{session_id}/download/{file_type}")
def download_output_file(session_id: str, file_type: str):
    session_dir = WORKSPACE_DIR / session_id
    if not session_dir.exists():
        raise HTTPException(status_code=404, detail="Sync session not found.")

    if file_type == "catalog":
        file_path = session_dir / "Updated_Product_Details.xlsx"
    elif file_type == "report":
        file_path = session_dir / "Sync_Audit_Report.xlsx"
    elif file_type == "dev-report":
        file_path = session_dir / "Dev_Detailed_Audit_Report.xlsx"
    else:
        raise HTTPException(
            status_code=400,
            detail="file_type must be 'catalog', 'report', or 'dev-report'",
        )

    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Output file not generated yet.")

    return FileResponse(
        path=file_path,
        filename=file_path.name,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )