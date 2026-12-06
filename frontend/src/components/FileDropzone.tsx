// frontend/src/components/FileDropzone.tsx
import React, { useRef, useState } from "react";
import {
  FileSpreadsheet,
  UploadCloud,
  CheckCircle2,
  Sparkles,
  Play,
  Loader2,
  X,
} from "lucide-react";

interface FileDropzoneProps {
  farmerFile: File | null;
  catalogFile: File | null;
  useLlm: boolean;
  isLoading: boolean;
  llmAvailableOnServer: boolean;
  onFarmerChange: (file: File | null) => void;
  onCatalogChange: (file: File | null) => void;
  onUseLlmChange: (val: boolean) => void;
  onSubmit: () => void;
}

interface SingleCardProps {
  title: string;
  subtitle: string;
  badge: string;
  file: File | null;
  onFileSelect: (file: File | null) => void;
}

const SingleUploadCard: React.FC<SingleCardProps> = ({
  title,
  subtitle,
  badge,
  file,
  onFileSelect,
}) => {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);

  const handleFiles = (files: FileList | null) => {
    if (!files || files.length === 0) return;
    const picked = files[0];
    const lower = picked.name.toLowerCase();
    if (lower.endsWith(".xls") || lower.endsWith(".xlsx")) {
      onFileSelect(picked);
    }
  };

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        handleFiles(e.dataTransfer.files);
      }}
      onClick={() => inputRef.current?.click()}
      className={`relative cursor-pointer rounded-xl border-2 border-dashed p-6 transition-all ${
        file
          ? "border-emerald-400 bg-emerald-50/40"
          : dragging
          ? "border-indigo-500 bg-indigo-50/50"
          : "border-slate-300 bg-white hover:border-indigo-400 hover:bg-slate-50/70"
      }`}
    >
      <input
        ref={inputRef}
        type="file"
        accept=".xls,.xlsx"
        className="hidden"
        onChange={(e) => handleFiles(e.target.files)}
      />

      <div className="flex items-start justify-between gap-3">
        <span className="inline-flex items-center rounded-md bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-700">
          {badge}
        </span>
        {file && (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onFileSelect(null);
            }}
            className="rounded-md p-1 text-slate-400 hover:bg-slate-200/70 hover:text-slate-700"
            title="Remove file"
          >
            <X className="h-4 w-4" />
          </button>
        )}
      </div>

      <div className="mt-4 flex items-center gap-3.5">
        <div
          className={`flex h-12 w-12 shrink-0 items-center justify-center rounded-lg ${
            file ? "bg-emerald-100 text-emerald-700" : "bg-indigo-50 text-indigo-600"
          }`}
        >
          {file ? (
            <FileSpreadsheet className="h-6 w-6" />
          ) : (
            <UploadCloud className="h-6 w-6" />
          )}
        </div>
        <div className="min-w-0 flex-1">
          <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
          {file ? (
            <div className="mt-1 flex items-center gap-1.5 text-xs font-medium text-emerald-700">
              <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
              <span className="truncate">{file.name}</span>
              <span className="text-emerald-600/80">
                ({(file.size / 1024).toFixed(1)} KB)
              </span>
            </div>
          ) : (
            <p className="mt-1 text-xs text-slate-500">{subtitle}</p>
          )}
        </div>
      </div>
    </div>
  );
};

export const FileDropzone: React.FC<FileDropzoneProps> = ({
  farmerFile,
  catalogFile,
  useLlm,
  isLoading,
  llmAvailableOnServer,
  onFarmerChange,
  onCatalogChange,
  onUseLlmChange,
  onSubmit,
}) => {
  const ready = Boolean(farmerFile && catalogFile) && !isLoading;

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="mb-5">
        <h2 className="text-base font-semibold text-slate-900">
          Upload Source Spreadsheets
        </h2>
        <p className="mt-0.5 text-sm text-slate-500">
          Supports both legacy <code className="rounded bg-slate-100 px-1 text-xs">.xls</code> and{" "}
          <code className="rounded bg-slate-100 px-1 text-xs">.xlsx</code> workbooks. Hidden Excel rows and multilingual pack sizes are preserved automatically.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <SingleUploadCard
          badge="1. Incoming Harvest"
          title="Farmer Extract Excel"
          subtitle="Drop Farmer Extract (.xls / .xlsx) or click to browse"
          file={farmerFile}
          onFileSelect={onFarmerChange}
        />
        <SingleUploadCard
          badge="2. Storefront Master"
          title="Product Details Catalog"
          subtitle="Drop Product Details (.xls / .xlsx) or click to browse"
          file={catalogFile}
          onFileSelect={onCatalogChange}
        />
      </div>

      <div className="mt-6 flex flex-col justify-between gap-4 border-t border-slate-100 pt-5 sm:flex-row sm:items-center">
        <label className="flex cursor-pointer items-center gap-3 select-none">
          <input
            type="checkbox"
            checked={useLlm}
            onChange={(e) => onUseLlmChange(e.target.checked)}
            className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
          />
          <div className="flex items-center gap-2 text-sm">
            <Sparkles className="h-4 w-4 text-indigo-600" />
            <span className="font-medium text-slate-800">
              Enable Groq AI Semantic Judge
            </span>
            {!llmAvailableOnServer && (
              <span className="rounded bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-700 border border-amber-200">
                No API key on server (will use RapidFuzz fallback)
              </span>
            )}
          </div>
        </label>

        <button
          type="button"
          disabled={!ready}
          onClick={onSubmit}
          className="inline-flex items-center justify-center gap-2 rounded-lg bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:bg-slate-300"
        >
          {isLoading ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              Reconciling Catalog...
            </>
          ) : (
            <>
              <Play className="h-4 w-4 fill-current" />
              Run Catalog Sync
            </>
          )}
        </button>
      </div>
    </div>
  );
};