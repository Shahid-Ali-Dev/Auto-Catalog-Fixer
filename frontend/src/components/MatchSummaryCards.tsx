// frontend/src/components/MatchSummaryCards.tsx
import React from "react";
import {
  CheckCircle2,
  AlertTriangle,
  FilePlus2,
  Layers,
  EyeOff,
} from "lucide-react";
import { SyncSummary } from "../types";

interface MatchSummaryCardsProps {
  summary: SyncSummary;
}

export const MatchSummaryCards: React.FC<MatchSummaryCardsProps> = ({
  summary,
}) => {
  const cards = [
    {
      label: "Total Farmer Rows",
      value: summary.total_farmer_rows,
      sub: summary.llm_used ? "Hybrid RapidFuzz + Groq AI" : "Deterministic + RapidFuzz",
      icon: Layers,
      accent: "text-slate-700 bg-slate-100",
      border: "border-slate-200",
    },
    {
      label: "Auto-Matched SKUs",
      value: summary.auto_matched_count,
      sub:
        summary.hidden_rows_matched_count > 0
          ? `Includes ${summary.hidden_rows_matched_count} hidden Excel row(s)`
          : "Price, MRP & stock patched",
      icon: CheckCircle2,
      accent: "text-emerald-700 bg-emerald-100",
      border: "border-emerald-200",
    },
    {
      label: "Needs Manual Review",
      value: summary.ambiguous_count,
      sub:
        summary.ambiguous_count > 0
          ? "Resolve below before download"
          : "Zero ambiguous collisions",
      icon: AlertTriangle,
      accent: "text-amber-700 bg-amber-100",
      border: summary.ambiguous_count > 0 ? "border-amber-300" : "border-slate-200",
    },
    {
      label: "Unmatched / New Items",
      value: summary.unmatched_count,
      sub: "Exported to Audit Report Tab 3",
      icon: FilePlus2,
      accent: "text-rose-700 bg-rose-100",
      border: "border-slate-200",
    },
  ];

  return (
    <div className="space-y-3">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {cards.map((card) => {
          const Icon = card.icon;
          return (
            <div
              key={card.label}
              className={`rounded-xl border ${card.border} bg-white p-5 shadow-sm`}
            >
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  {card.label}
                </span>
                <div className={`rounded-lg p-2 ${card.accent}`}>
                  <Icon className="h-4 w-4" />
                </div>
              </div>
              <div className="mt-3 text-3xl font-bold text-slate-900">
                {card.value}
              </div>
              <div className="mt-1 flex items-center gap-1.5 text-xs text-slate-500">
                {card.label === "Auto-Matched SKUs" &&
                  summary.hidden_rows_matched_count > 0 && (
                    <EyeOff className="h-3.5 w-3.5 text-amber-600 shrink-0" />
                  )}
                <span>{card.sub}</span>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};