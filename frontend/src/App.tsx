// frontend/src/App.tsx
import React, { useEffect, useState } from "react";
import {
  Download,
  FileSpreadsheet,
  FileCheck2,
  RotateCcw,
  Cpu,
  AlertCircle,
} from "lucide-react";
import {
  applyManualResolutions,
  checkBackendHealth,
  getDownloadUrl,
  runCatalogSync,
} from "./api/client";
import { FileDropzone } from "./components/FileDropzone";
import { MatchSummaryCards } from "./components/MatchSummaryCards";
import { SyncResultsTable } from "./components/SyncResultsTable";
import { SyncResponse } from "./types";

export default function App() {
  const [farmerFile, setFarmerFile] = useState<File | null>(null);
  const [catalogFile, setCatalogFile] = useState<File | null>(null);
  const [useLlm, setUseLlm] = useState<boolean>(true);

  const [backendOnline, setBackendOnline] = useState<boolean | null>(null);
  const [llmAvailableOnServer, setLlmAvailableOnServer] = useState<boolean>(true);

  const [isSyncing, setIsSyncing] = useState<boolean>(false);
  const [isResolving, setIsResolving] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [syncData, setSyncData] = useState<SyncResponse | null>(null);

  useEffect(() => {
    checkBackendHealth()
      .then((res) => {
        setBackendOnline(true);
        setLlmAvailableOnServer(res.groq_llm_enabled);
      })
      .catch(() => {
        setBackendOnline(false);
      });
  }, []);

  const handleRunSync = async () => {
    if (!farmerFile || !catalogFile) return;
    setError(null);
    setIsSyncing(true);
    try {
      const response = await runCatalogSync(farmerFile, catalogFile, useLlm);
      setSyncData(response);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Unexpected error syncing spreadsheets."
      );
    } finally {
      setIsSyncing(false);
    }
  };

  const handleApplyResolutions = async (
    resolutions: Record<number, string | null>
  ) => {
    if (!syncData) return;
    setError(null);
    setIsResolving(true);
    try {
      const updated = await applyManualResolutions(
        syncData.session_id,
        resolutions
      );
      setSyncData({
        ...syncData,
        summary: updated.summary,
        records: updated.records,
      });
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to apply manual resolutions."
      );
    } finally {
      setIsResolving(false);
    }
  };

  const handleReset = () => {
    setSyncData(null);
    setFarmerFile(null);
    setCatalogFile(null);
    setError(null);
  };

  return (
    <div className="min-h-screen flex flex-col">
      {/* Top Navbar */}
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-4 sm:px-6 lg:px-8">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-sm">
              <Cpu className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-lg font-bold tracking-tight text-slate-900">
                CatalogSync AI
              </h1>
              <p className="text-xs text-slate-500">
                Hybrid Entity Resolution & In-Place Excel Reconciliation
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ${
                backendOnline === true
                  ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                  : backendOnline === false
                  ? "bg-rose-50 text-rose-700 border border-rose-200"
                  : "bg-slate-100 text-slate-600"
              }`}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  backendOnline === true
                    ? "bg-emerald-500"
                    : backendOnline === false
                    ? "bg-rose-500"
                    : "bg-slate-400"
                }`}
              />
              {backendOnline === true
                ? "API Connected"
                : backendOnline === false
                ? "API Offline"
                : "Checking API..."}
            </span>

            {syncData && (
              <button
                type="button"
                onClick={handleReset}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                New Sync
              </button>
            )}
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="mx-auto w-full max-w-7xl flex-1 space-y-6 px-4 py-8 sm:px-6 lg:px-8">
        {error && (
          <div className="flex items-start gap-3 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
            <AlertCircle className="h-5 w-5 shrink-0 text-rose-600 mt-0.5" />
            <div>
              <p className="font-semibold">Synchronization Error</p>
              <p className="mt-0.5 text-xs text-rose-700">{error}</p>
            </div>
          </div>
        )}

        {!syncData ? (
          <FileDropzone
            farmerFile={farmerFile}
            catalogFile={catalogFile}
            useLlm={useLlm}
            isLoading={isSyncing}
            llmAvailableOnServer={llmAvailableOnServer}
            onFarmerChange={setFarmerFile}
            onCatalogChange={setCatalogFile}
            onUseLlmChange={setUseLlm}
            onSubmit={handleRunSync}
          />
        ) : (
          <>
            {/* Export Action Banner */}
            <div className="flex flex-col justify-between gap-4 rounded-2xl border border-indigo-200 bg-indigo-50/60 p-5 sm:flex-row sm:items-center">
              <div>
                <h2 className="text-base font-bold text-slate-900">
                  Reconciliation Complete
                </h2>
                <p className="mt-0.5 text-xs text-slate-600">
                  Session <code className="font-mono">{syncData.session_id}</code> • Download the patched catalog workbook or the 3-tab audit report below.
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-3">
                <a
                  href={getDownloadUrl(syncData.session_id, "catalog")}
                  download="Updated_Product_Details.xlsx"
                  className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2.5 text-xs font-semibold text-white shadow-sm hover:bg-indigo-700"
                >
                  <FileSpreadsheet className="h-4 w-4" />
                  Updated Product Excel
                  <Download className="h-3.5 w-3.5 opacity-80" />
                </a>

                <a
                  href={getDownloadUrl(syncData.session_id, "report")}
                  download="Sync_Audit_Report.xlsx"
                  className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2.5 text-xs font-semibold text-slate-800 shadow-sm hover:bg-slate-50"
                >
                  <FileCheck2 className="h-4 w-4 text-emerald-600" />
                  3-Tab Audit Report
                  <Download className="h-3.5 w-3.5 opacity-70" />
                </a>
              </div>
            </div>

            <MatchSummaryCards summary={syncData.summary} />

            <SyncResultsTable
              records={syncData.records}
              catalogOptions={syncData.catalog_options}
              isResolving={isResolving}
              onApplyResolutions={handleApplyResolutions}
            />
          </>
        )}
      </main>
    </div>
  );
}