import type {
  AccuracyEvaluationRecord,
  AdvisoryResponsePackage,
  AnalysisRunRecord,
  AuditEventRecord,
  CapabilitiesResponse,
  GroundTruthPointInput,
  HealthResponse,
  LoginResponse,
  MediaAssetRecord,
  MissionCreateRequest,
  MissionGeographicContext,
  MissionGeospatialSummary,
  MissionRecord,
  RegisterRequest,
  SessionUser,
} from "../../../packages/contracts/index.ts";

export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL !== undefined
    ? import.meta.env.VITE_API_BASE_URL.replace(/\/$/, "")
    : import.meta.env.DEV
      ? "http://127.0.0.1:8000"
      : "";

async function parseJsonOrThrow<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") {
        detail = body.detail;
      }
    } catch {
      // Ignore non-JSON error body
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

function authHeaders(token: string | null): HeadersInit {
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export async function fetchHealth(): Promise<HealthResponse> {
  const res = await fetch(`${API_BASE_URL}/health`);
  return parseJsonOrThrow<HealthResponse>(res);
}

export async function fetchCapabilities(): Promise<CapabilitiesResponse> {
  const res = await fetch(`${API_BASE_URL}/api/v1/system/capabilities`);
  return parseJsonOrThrow<CapabilitiesResponse>(res);
}

export async function login(username: string, password: string): Promise<LoginResponse> {
  const res = await fetch(`${API_BASE_URL}/api/v1/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  return parseJsonOrThrow<LoginResponse>(res);
}

export async function registerAccount(payload: RegisterRequest): Promise<LoginResponse> {
  const res = await fetch(`${API_BASE_URL}/api/v1/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<LoginResponse>(res);
}

export async function fetchCurrentUser(token: string): Promise<SessionUser> {
  const res = await fetch(`${API_BASE_URL}/api/v1/auth/me`, {
    headers: authHeaders(token),
  });
  return parseJsonOrThrow<SessionUser>(res);
}

export async function fetchMissions(): Promise<MissionRecord[]> {
  const res = await fetch(`${API_BASE_URL}/api/v1/missions`);
  return parseJsonOrThrow<MissionRecord[]>(res);
}

export async function createMission(
  token: string,
  payload: MissionCreateRequest
): Promise<MissionRecord> {
  const res = await fetch(`${API_BASE_URL}/api/v1/missions`, {
    method: "POST",
    headers: {
      ...authHeaders(token),
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<MissionRecord>(res);
}

export async function fetchMissionMedia(missionId: string): Promise<MediaAssetRecord[]> {
  const res = await fetch(`${API_BASE_URL}/api/v1/missions/${missionId}/media`);
  return parseJsonOrThrow<MediaAssetRecord[]>(res);
}

export async function uploadMissionMedia(
  token: string,
  missionId: string,
  file: File,
  metadataJson: string | null
): Promise<MediaAssetRecord> {
  const form = new FormData();
  form.append("file", file);
  if (metadataJson !== null) {
    form.append("metadata_json", metadataJson);
  }
  const res = await fetch(`${API_BASE_URL}/api/v1/missions/${missionId}/media`, {
    method: "POST",
    headers: authHeaders(token),
    body: form,
  });
  return parseJsonOrThrow<MediaAssetRecord>(res);
}

export async function runMediaAnalysis(
  token: string,
  assetId: string,
  frameStride = 10,
  maxFrames = 24
): Promise<AnalysisRunRecord> {
  const res = await fetch(`${API_BASE_URL}/api/v1/media/${assetId}/analyze`, {
    method: "POST",
    headers: {
      ...authHeaders(token),
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ frame_stride: frameStride, max_frames: maxFrames }),
  });
  return parseJsonOrThrow<AnalysisRunRecord>(res);
}

export async function fetchMediaAnalysis(assetId: string): Promise<AnalysisRunRecord> {
  const res = await fetch(`${API_BASE_URL}/api/v1/media/${assetId}/analysis`);
  return parseJsonOrThrow<AnalysisRunRecord>(res);
}

export async function fetchPublicBlob(path: string): Promise<Blob> {
  const res = await fetch(`${API_BASE_URL}${path}`);
  if (!res.ok) {
    throw new Error(`HTTP ${res.status} while fetching media output`);
  }
  return res.blob();
}

export async function fetchAuditEvents(token: string): Promise<AuditEventRecord[]> {
  const res = await fetch(`${API_BASE_URL}/api/v1/audit?limit=50`, {
    headers: authHeaders(token),
  });
  return parseJsonOrThrow<AuditEventRecord[]>(res);
}

export async function fetchMissionGeospatial(
  missionId: string
): Promise<MissionGeospatialSummary> {
  const res = await fetch(`${API_BASE_URL}/api/v1/missions/${missionId}/geospatial`);
  return parseJsonOrThrow<MissionGeospatialSummary>(res);
}

export async function evaluateMissionAccuracy(
  token: string,
  missionId: string,
  points: GroundTruthPointInput[]
): Promise<AccuracyEvaluationRecord> {
  const res = await fetch(`${API_BASE_URL}/api/v1/missions/${missionId}/evaluate-accuracy`, {
    method: "POST",
    headers: {
      ...authHeaders(token),
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ points }),
  });
  return parseJsonOrThrow<AccuracyEvaluationRecord>(res);
}

export async function fetchMissionContext(
  missionId: string
): Promise<MissionGeographicContext | null> {
  const res = await fetch(`${API_BASE_URL}/api/v1/missions/${missionId}/context`);
  if (res.status === 404) {
    return null;
  }
  return parseJsonOrThrow<MissionGeographicContext>(res);
}

export async function loadSyntheticMissionContext(
  token: string,
  missionId: string
): Promise<MissionGeographicContext> {
  const res = await fetch(
    `${API_BASE_URL}/api/v1/missions/${missionId}/context/synthetic-demo`,
    {
      method: "POST",
      headers: authHeaders(token),
    }
  );
  return parseJsonOrThrow<MissionGeographicContext>(res);
}

export async function upsertMissionContextJson(
  token: string,
  missionId: string,
  rawJson: string
): Promise<MissionGeographicContext> {
  const res = await fetch(`${API_BASE_URL}/api/v1/missions/${missionId}/context`, {
    method: "PUT",
    headers: {
      ...authHeaders(token),
      "Content-Type": "application/json",
    },
    body: rawJson,
  });
  return parseJsonOrThrow<MissionGeographicContext>(res);
}

export async function generateAdvisoryPlans(
  token: string,
  missionId: string
): Promise<AdvisoryResponsePackage> {
  const res = await fetch(
    `${API_BASE_URL}/api/v1/missions/${missionId}/response-plans/generate`,
    {
      method: "POST",
      headers: authHeaders(token),
    }
  );
  return parseJsonOrThrow<AdvisoryResponsePackage>(res);
}

export async function fetchAdvisoryPlans(
  missionId: string
): Promise<AdvisoryResponsePackage[]> {
  const res = await fetch(`${API_BASE_URL}/api/v1/missions/${missionId}/response-plans`);
  return parseJsonOrThrow<AdvisoryResponsePackage[]>(res);
}

export async function submitHumanReview(
  token: string,
  planId: string,
  decision: "approved" | "revision_requested" | "rejected",
  reviewNotes: string
): Promise<AdvisoryResponsePackage> {
  const res = await fetch(`${API_BASE_URL}/api/v1/response-plans/${planId}/review`, {
    method: "POST",
    headers: {
      ...authHeaders(token),
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ decision, review_notes: reviewNotes }),
  });
  return parseJsonOrThrow<AdvisoryResponsePackage>(res);
}
