// frontend/src/types.ts
export type MatchStatus = "AUTO_MATCH" | "AMBIGUOUS" | "UNMATCHED";

export interface MatchCandidate {
  product_id: string;
  excel_row: number;
  parent_product_name: string;
  child_product_name: string;
  unit_display: string;
  status: string;
  is_hidden: boolean;
  fuzzy_score: number;
  pack_compatible: boolean;
  current_price: number;
  current_mrp: number;
  current_stock: number;
}

export interface SyncRecord {
  farmer_row_index: number;
  farmer_product_name: string;
  farmer_pack_display: string;
  delivered_quantity: number;
  packs_to_add: number;
  new_sale_price: number;
  new_mrp: number;
  status: MatchStatus;
  confidence: number;
  match_method: string;
  reasoning: string;
  matched_product_id: string | null;
  matched_excel_row: number | null;
  matched_catalog_name: string | null;
  matched_variant_name: string | null;
  catalog_status: string | null;
  is_hidden_row: boolean;
  old_price: number | null;
  old_mrp: number | null;
  old_stock: number | null;
  new_stock: number | null;
  candidates: MatchCandidate[];
}

export interface SyncSummary {
  total_farmer_rows: number;
  auto_matched_count: number;
  ambiguous_count: number;
  unmatched_count: number;
  hidden_rows_matched_count: number;
  llm_used: boolean;
}

export interface CatalogOption {
  product_id: string;
  label: string;
}

export interface SyncResponse {
  session_id: string;
  summary: SyncSummary;
  records: SyncRecord[];
  catalog_options: CatalogOption[];
}

export interface ResolveResponse {
  session_id: string;
  summary: SyncSummary;
  records: SyncRecord[];
}