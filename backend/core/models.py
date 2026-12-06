# backend/core/models.py
from enum import Enum
from typing import Any, Optional
from pydantic import BaseModel, Field


class MatchStatus(str, Enum):
    AUTO_MATCH = "AUTO_MATCH"
    AMBIGUOUS = "AMBIGUOUS"
    UNMATCHED = "UNMATCHED"


class NormalizedPack(BaseModel):
    amount: Optional[float] = None          # Canonical quantity (grams for weight, count for piece/bundle)
    canonical_unit: Optional[str] = None    # "g" | "piece" | "bundle" | None
    tolerance_ratio: float = 0.05           # 5% default; wider for ranges like "450-550 gm"


class CatalogItem(BaseModel):
    excel_row: int                          # 1-based Excel row index (preserves hidden row mapping)
    is_hidden: bool = False
    product_id: str
    parent_product_name: str
    child_product_name: str
    item_code: str = ""
    price: float = 0.0
    mrp_price: float = 0.0
    stock: float = 0.0
    quantity: Optional[float] = None
    unit: str = ""
    product_type: str = ""
    category: str = ""
    sub_category: str = ""
    brand: str = ""
    status: str = "Enabled"
    # Derived normalized fields
    canonical_name: str = ""
    aliases: list[str] = Field(default_factory=list)
    normalized_pack: NormalizedPack = Field(default_factory=NormalizedPack)


class FarmerItem(BaseModel):
    row_index: int
    product_name: str
    product_category: str = ""
    ordered_quantity: float = 0.0
    delivered_quantity: float = 0.0
    unit: str = ""
    cost_price: float = 0.0
    pack_size: float = 1.0
    count_of_pack: Optional[float] = None
    sale_price: float
    mrp: float
    # Derived normalized fields
    canonical_name: str = ""
    normalized_pack: NormalizedPack = Field(default_factory=NormalizedPack)
    packs_to_add: float = 0.0
    raw_row: dict[str, Any] = Field(default_factory=dict)


class MatchCandidate(BaseModel):
    product_id: str
    excel_row: int
    parent_product_name: str
    child_product_name: str
    unit_display: str
    status: str
    is_hidden: bool
    fuzzy_score: float
    pack_compatible: bool
    current_price: float
    current_mrp: float
    current_stock: float

class WorkbookDiffSummary(BaseModel):
    total_rows_checked: int
    total_cols_checked: int
    modified_cells_count: int
    updated_skus_count: int
    unexpected_modifications: list[str] = Field(default_factory=list)
    hidden_rows_before: int
    hidden_rows_after: int
    integrity_passed: bool

class SyncRecord(BaseModel):
    farmer_row_index: int
    farmer_product_name: str
    farmer_canonical_name: str = ""
    farmer_normalized_pack_display: str = ""
    farmer_pack_display: str
    delivered_quantity: float
    packs_to_add: float
    new_sale_price: float
    new_mrp: float
    status: MatchStatus
    confidence: float
    match_method: str
    reasoning: str
    matched_product_id: Optional[str] = None
    matched_excel_row: Optional[int] = None
    matched_catalog_name: Optional[str] = None
    matched_variant_name: Optional[str] = None
    catalog_status: Optional[str] = None
    is_hidden_row: bool = False
    old_price: Optional[float] = None
    old_mrp: Optional[float] = None
    old_stock: Optional[float] = None
    new_stock: Optional[float] = None
    candidates: list[MatchCandidate] = Field(default_factory=list)
    nearest_candidates: list[MatchCandidate] = Field(default_factory=list)
    raw_farmer_row: dict[str, Any] = Field(default_factory=dict)

class SyncSummary(BaseModel):
    total_farmer_rows: int
    auto_matched_count: int
    ambiguous_count: int
    unmatched_count: int
    hidden_rows_matched_count: int
    llm_used: bool


class SyncResult(BaseModel):
    summary: SyncSummary
    records: list[SyncRecord]
    diff_summary: Optional[WorkbookDiffSummary] = None
