// frontend/src/api/client.ts
import { ResolveResponse, SyncResponse } from "../types";

// Uses Vite proxy (/api -> localhost:8000) locally, or VITE_API_BASE_URL when deployed separately
const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

export async function checkBackendHealth(): Promise<{
  status: string;
  groq_llm_enabled: boolean;
}> {
  const res = await fetch(`${API_BASE}/api/health`);
  if (!res.ok) {
    throw new Error("Backend API unreachable");
  }
  return res.json();
}

export async function runCatalogSync(
  farmerFile: File,
  catalogFile: File,
  useLlm: boolean
): Promise<SyncResponse> {
  const formData = new FormData();
  formData.append("farmer_file", farmerFile);
  formData.append("catalog_file", catalogFile);

  const url = `${API_BASE}/api/sync?use_llm=${encodeURIComponent(String(useLlm))}`;
  const res = await fetch(url, {
    method: "POST",
    body: formData,
  });

  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Sync failed" }));
    throw new Error(err.detail || `Server responded with ${res.status}`);
  }

  return res.json();
}

export async function applyManualResolutions(
  sessionId: string,
  resolutions: Record<number, string | null>
): Promise<ResolveResponse> {
  const res = await fetch(`${API_BASE}/api/sessions/${sessionId}/resolve`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ resolutions }),
  });

  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Resolution update failed" }));
    throw new Error(err.detail || `Server responded with ${res.status}`);
  }

  return res.json();
}

export function getDownloadUrl(
  sessionId: string,
  fileType: "catalog" | "report"
): string {
  return `${API_BASE}/api/sessions/${sessionId}/download/${fileType}`;
}