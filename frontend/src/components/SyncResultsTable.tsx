// frontend/src/components/SyncResultsTable.tsx
import React, { useMemo, useState } from "react";
import {
  CheckCircle2,
  AlertTriangle,
  XCircle,
  Search,
  ArrowRight,
  EyeOff,
  Save,
  Loader2,
} from "lucide-react";
import { CatalogOption, MatchStatus, SyncRecord } from "../types";

interface SyncResultsTableProps {
  records: SyncRecord[];
  catalogOptions: CatalogOption[];
  isResolving: boolean;
  onApplyResolutions: (resolutions: Record<number, string | null>) => Promise<void>;
}

type FilterTab = "ALL" | MatchStatus;

export const SyncResultsTable: React.FC<SyncResultsTableProps> = ({
  records,
  catalogOptions,
  isResolving,
  onApplyResolutions,
}) => {
  const hasAmbiguous = records.some((r) => r.status === "AMBIGUOUS");
  const [activeTab, setActiveTab] = useState<FilterTab>(
    hasAmbiguous ? "AMBIGUOUS" : "ALL"
  );
  const [searchQuery, setSearchQuery] = useState("");
  // Maps farmer_row_index -> selected product_id ("__UNMATCHED__" represents null)
  const [draftSelections, setDraftSelections] = useState<Record<number, string>>({});

  const counts = useMemo(() => {
    return {
      ALL: records.length,
      AUTO_MATCH: records.filter((r) => r.status === "AUTO_MATCH").length,
      AMBIGUOUS: records.filter((r) => r.status === "AMBIGUOUS").length,
      UNMATCHED: records.filter((r) => r.status === "UNMATCHED").length,
    };
  }, [records]);

  const filteredRecords = useMemo(() => {
    return records.filter((rec) => {
      if (activeTab !== "ALL" && rec.status !== activeTab) return false;
      if (!searchQuery.trim()) return true;
      const q = searchQuery.toLowerCase();
      return (
        rec.farmer_product_name.toLowerCase().includes(q) ||
        (rec.matched_catalog_name || "").toLowerCase().includes(q) ||
        (rec.matched_product_id || "").toLowerCase().includes(q)
      );
    });
  }, [records, activeTab, searchQuery]);

  const pendingCount = Object.keys(draftSelections).length;

  const handleSelectChange = (rowIdx: number, value: string) => {
    setDraftSelections((prev) => {
      const next = { ...prev };
      if (!value) {
        delete next[rowIdx];
      } else {
        next[rowIdx] = value;
      }
      return next;
    });
  };

  const handleCommitResolutions = async () => {
    const payload: Record<number, string | null> = {};
    for (const [rowKey, selectedVal] of Object.entries(draftSelections)) {
      payload[Number(rowKey)] = selectedVal === "__UNMATCHED__" ? null : selectedVal;
    }
    await onApplyResolutions(payload);
    setDraftSelections({});
    setActiveTab("ALL");
  };

  const renderStatusBadge = (status: MatchStatus) => {
    if (status === "AUTO_MATCH") {
      return (
        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-emerald-700 border border-emerald-200">
          <CheckCircle2 className="h-3.5 w-3.5" />
          Auto-Matched
        </span>
      );
    }
    if (status === "AMBIGUOUS") {
      return (
        <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2.5 py-1 text-xs font-semibold text-amber-800 border border-amber-300">
          <AlertTriangle className="h-3.5 w-3.5" />
          Review Needed
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2.5 py-1 text-xs font-semibold text-rose-700 border border-rose-200">
        <XCircle className="h-3.5 w-3.5" />
        Unmatched
      </span>
    );
  };

  const tabs: { key: FilterTab; label: string }[] = [
    { key: "ALL", label: `All Rows (${counts.ALL})` },
    { key: "AMBIGUOUS", label: `Manual Review (${counts.AMBIGUOUS})` },
    { key: "AUTO_MATCH", label: `Auto-Matched (${counts.AUTO_MATCH})` },
    { key: "UNMATCHED", label: `Unmatched (${counts.UNMATCHED})` },
  ];

  return (
    <div className="rounded-2xl border border-slate-200 bg-white shadow-sm overflow-hidden">
      {/* Toolbar */}
      <div className="flex flex-col justify-between gap-4 border-b border-slate-200 bg-slate-50/70 p-4 lg:flex-row lg:items-center">
        <div className="flex flex-wrap gap-1.5">
          {tabs.map((tab) => {
            const isActive = activeTab === tab.key;
            return (
              <button
                key={tab.key}
                type="button"
                onClick={() => setActiveTab(tab.key)}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                  isActive
                    ? "bg-indigo-600 text-white shadow-sm"
                    : "bg-white text-slate-600 border border-slate-200 hover:bg-slate-100"
                }`}
              >
                {tab.label}
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Filter product or SKU ID..."
              className="w-60 rounded-lg border border-slate-300 bg-white py-1.5 pl-9 pr-3 text-xs text-slate-800 placeholder:text-slate-400 focus:border-indigo-500 focus:outline-none"
            />
          </div>

          {pendingCount > 0 && (
            <button
              type="button"
              disabled={isResolving}
              onClick={handleCommitResolutions}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-emerald-700 disabled:opacity-60"
            >
              {isResolving ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Save className="h-3.5 w-3.5" />
              )}
              Apply {pendingCount} Manual Resolution{pendingCount > 1 ? "s" : ""}
            </button>
          )}
        </div>
      </div>

      {/* Table */}
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left text-sm">
          <thead>
            <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
              <th className="px-4 py-3">Farmer Extract Item</th>
              <th className="px-4 py-3">Status & Method</th>
              <th className="px-4 py-3">Matched Catalog SKU / Action</th>
              <th className="px-4 py-3">Sale Price & MRP</th>
              <th className="px-4 py-3">Stock Delta</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {filteredRecords.length === 0 ? (
              <tr>
                <td
                  colSpan={5}
                  className="px-4 py-10 text-center text-sm text-slate-500"
                >
                  No records match the current filter.
                </td>
              </tr>
            ) : (
              filteredRecords.map((rec) => {
                const candidateIds = new Set(
                  rec.candidates.map((c) => c.product_id)
                );
                const otherCatalogOptions = catalogOptions.filter(
                  (opt) => !candidateIds.has(opt.product_id)
                );

                return (
                  <tr
                    key={rec.farmer_row_index}
                    className={`align-top transition hover:bg-slate-50/80 ${
                      rec.status === "AMBIGUOUS" ? "bg-amber-50/25" : ""
                    }`}
                  >
                    {/* Column 1: Farmer Item */}
                    <td className="px-4 py-3.5">
                      <div className="flex items-center gap-2">
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-600">
                          Row {rec.farmer_row_index}
                        </span>
                        <span className="font-semibold text-slate-900">
                          {rec.farmer_product_name}
                        </span>
                      </div>
                      <div className="mt-1 text-xs text-slate-500">
                        Pack: <strong className="text-slate-700">{rec.farmer_pack_display}</strong>{" "}
                        • Delivered:{" "}
                        <strong className="text-slate-700">{rec.delivered_quantity}</strong>{" "}
                        ({rec.packs_to_add} SKU pack{rec.packs_to_add === 1 ? "" : "s"})
                      </div>
                    </td>

                    {/* Column 2: Status & Reasoning */}
                    <td className="px-4 py-3.5 max-w-xs">
                      <div className="flex flex-wrap items-center gap-1.5">
                        {renderStatusBadge(rec.status)}
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-600">
                          {Math.round(rec.confidence * 100)}%
                        </span>
                      </div>
                      <div className="mt-1 text-[11px] font-mono text-slate-400">
                        {rec.match_method}
                      </div>
                      <p className="mt-1 text-xs leading-relaxed text-slate-600">
                        {rec.reasoning}
                      </p>
                    </td>

                    {/* Column 3: Matched SKU or Interactive Dropdown */}
                    <td className="px-4 py-3.5 min-w-[270px]">
                      {rec.status === "AUTO_MATCH" && rec.matched_product_id ? (
                        <div>
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="rounded bg-indigo-50 px-1.5 py-0.5 font-mono text-xs font-semibold text-indigo-700 border border-indigo-200">
                              ID: {rec.matched_product_id}
                            </span>
                            <span className="text-xs text-slate-400">
                              (Excel Row {rec.matched_excel_row})
                            </span>
                            {rec.is_hidden_row && (
                              <span
                                className="inline-flex items-center gap-1 rounded bg-amber-100 px-1.5 py-0.5 text-[11px] font-medium text-amber-800"
                                title="This row was hidden by a saved Excel AutoFilter"
                              >
                                <EyeOff className="h-3 w-3" />
                                Hidden Row ({rec.catalog_status})
                              </span>
                            )}
                          </div>
                          <div className="mt-1 font-medium text-slate-900">
                            {rec.matched_catalog_name}
                          </div>
                          {rec.matched_variant_name && (
                            <div className="text-xs text-slate-500">
                              Variant: {rec.matched_variant_name}
                            </div>
                          )}
                        </div>
                      ) : (
                        <div className="space-y-2">
                          <select
                            value={draftSelections[rec.farmer_row_index] || ""}
                            onChange={(e) =>
                              handleSelectChange(rec.farmer_row_index, e.target.value)
                            }
                            className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-800 shadow-sm focus:border-indigo-500 focus:outline-none"
                          >
                            <option value="">
                              -- Select resolution action --
                            </option>
                            <option value="__UNMATCHED__">
                              Confirm as New / Unmatched Product
                            </option>

                            {rec.candidates.length > 0 && (
                              <optgroup label="Top Suggested Candidates">
                                {rec.candidates.map((cand) => (
                                  <option
                                    key={cand.product_id}
                                    value={cand.product_id}
                                  >
                                    [{cand.fuzzy_score}%] {cand.parent_product_name} —{" "}
                                    {cand.child_product_name || cand.unit_display} (ID:{" "}
                                    {cand.product_id}
                                    {cand.pack_compatible ? "" : " • Pack Mismatch"})
                                  </option>
                                ))}
                              </optgroup>
                            )}

                            {otherCatalogOptions.length > 0 && (
                              <optgroup label="All Other Catalog SKUs">
                                {otherCatalogOptions.map((opt) => (
                                  <option key={opt.product_id} value={opt.product_id}>
                                    {opt.label} [ID: {opt.product_id}]
                                  </option>
                                ))}
                              </optgroup>
                            )}
                          </select>

                          {rec.candidates.length > 0 && (
                            <div className="text-[11px] text-slate-500">
                              Top candidate:{" "}
                              <span className="font-medium text-slate-700">
                                {rec.candidates[0].parent_product_name}
                              </span>{" "}
                              ({rec.candidates[0].child_product_name || rec.candidates[0].unit_display})
                            </div>
                          )}
                        </div>
                      )}
                    </td>

                    {/* Column 4: Price & MRP */}
                    <td className="px-4 py-3.5 whitespace-nowrap text-xs">
                      <div className="flex items-center gap-1.5">
                        <span className="text-slate-400">Sale:</span>
                        {rec.old_price !== null ? (
                          <>
                            <span className="text-slate-500 line-through">
                              ₹{rec.old_price}
                            </span>
                            <ArrowRight className="h-3 w-3 text-slate-400" />
                            <span className="font-semibold text-slate-900">
                              ₹{rec.new_sale_price}
                            </span>
                          </>
                        ) : (
                          <span className="font-medium text-slate-700">
                            ₹{rec.new_sale_price}
                          </span>
                        )}
                      </div>
                      <div className="mt-1 flex items-center gap-1.5">
                        <span className="text-slate-400">MRP:</span>
                        {rec.old_mrp !== null ? (
                          <>
                            <span className="text-slate-500 line-through">
                              ₹{rec.old_mrp}
                            </span>
                            <ArrowRight className="h-3 w-3 text-slate-400" />
                            <span className="font-semibold text-slate-900">
                              ₹{rec.new_mrp}
                            </span>
                          </>
                        ) : (
                          <span className="font-medium text-slate-700">
                            ₹{rec.new_mrp}
                          </span>
                        )}
                      </div>
                    </td>

                    {/* Column 5: Stock Delta */}
                    <td className="px-4 py-3.5 whitespace-nowrap text-xs">
                      {rec.old_stock !== null && rec.new_stock !== null ? (
                        <div>
                          <div className="flex items-center gap-1.5">
                            <span className="text-slate-500">{rec.old_stock}</span>
                            <ArrowRight className="h-3 w-3 text-slate-400" />
                            <span className="rounded bg-emerald-50 px-1.5 py-0.5 font-bold text-emerald-700">
                              {rec.new_stock}
                            </span>
                          </div>
                          <div className="mt-1 text-[11px] text-emerald-600 font-medium">
                            +{rec.packs_to_add} added
                          </div>
                        </div>
                      ) : (
                        <span className="text-slate-400">
                          +{rec.packs_to_add} pending match
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};