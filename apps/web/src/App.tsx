import { FormEvent, useCallback, useEffect, useState } from "react";
import type {
  AdvisoryResponsePackage,
  AnalysisRunRecord,
  AuditEventRecord,
  CapabilitiesResponse,
  HealthResponse,
  MediaAssetRecord,
  MissionGeographicContext,
  MissionGeospatialSummary,
  MissionRecord,
  SessionUser,
  SourceType,
} from "../../../packages/contracts/index.ts";
import {
  API_BASE_URL,
  createMission,
  evaluateMissionAccuracy,
  fetchAdvisoryPlans,
  fetchAuditEvents,
  fetchCapabilities,
  fetchHealth,
  fetchMediaAnalysis,
  fetchMissionContext,
  fetchMissionGeospatial,
  fetchMissionMedia,
  fetchMissions,
  fetchPublicBlob,
  generateAdvisoryPlans,
  loadSyntheticMissionContext,
  login,
  registerAccount,
  runMediaAnalysis,
  submitHumanReview,
  uploadMissionMedia,
  upsertMissionContextJson,
} from "./api";
import { PostMissionMap } from "./components/PostMissionMap";
import { ResponseSupportPanel } from "./components/ResponseSupportPanel";

type ViewSection =
  | "workspace"
  | "geospatial"
  | "response"
  | "register"
  | "audit"
  | "pipeline"
  | "limits";

export function App() {
  const [activeSection, setActiveSection] = useState<ViewSection>("workspace");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [capabilities, setCapabilities] = useState<CapabilitiesResponse | null>(null);
  const [apiError, setApiError] = useState<string | null>(null);
  const [isLoadingStatus, setIsLoadingStatus] = useState<boolean>(true);

  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<SessionUser | null>(null);
  const [showSignIn, setShowSignIn] = useState<boolean>(false);
  const [username, setUsername] = useState<string>("admin");
  const [password, setPassword] = useState<string>("");
  const [authError, setAuthError] = useState<string | null>(null);
  const [isSigningIn, setIsSigningIn] = useState<boolean>(false);

  const [regUsername, setRegUsername] = useState<string>("");
  const [regDisplayName, setRegDisplayName] = useState<string>("");
  const [regRole, setRegRole] = useState<"operator" | "reviewer">("operator");
  const [regPassword, setRegPassword] = useState<string>("");
  const [regConfirmPassword, setRegConfirmPassword] = useState<string>("");
  const [regError, setRegError] = useState<string | null>(null);
  const [isRegistering, setIsRegistering] = useState<boolean>(false);

  const [missions, setMissions] = useState<MissionRecord[]>([]);
  const [selectedMissionId, setSelectedMissionId] = useState<string | null>(null);
  const [assets, setAssets] = useState<MediaAssetRecord[]>([]);
  const [auditEvents, setAuditEvents] = useState<AuditEventRecord[]>([]);
  const [geoSummary, setGeoSummary] = useState<MissionGeospatialSummary | null>(null);
  const [selectedGeoDetId, setSelectedGeoDetId] = useState<string | null>(null);
  const [missionContext, setMissionContext] = useState<MissionGeographicContext | null>(null);
  const [advisoryPlans, setAdvisoryPlans] = useState<AdvisoryResponsePackage[]>([]);

  const [selectedAssetId, setSelectedAssetId] = useState<string | null>(null);
  const [activeAnalysis, setActiveAnalysis] = useState<AnalysisRunRecord | null>(null);
  const [previewObjectUrl, setPreviewObjectUrl] = useState<string | null>(null);
  const [annotatedDownloadUrl, setAnnotatedDownloadUrl] = useState<string | null>(null);

  const [missionName, setMissionName] = useState<string>("");
  const [disasterType, setDisasterType] = useState<string>("flood");
  const [regionLabel, setRegionLabel] = useState<string>("");

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [sourceType, setSourceType] = useState<SourceType>("uav");
  const [capturedAt, setCapturedAt] = useState<string>("");
  const [latInput, setLatInput] = useState<string>("");
  const [lonInput, setLonInput] = useState<string>("");
  const [altInput, setAltInput] = useState<string>("");
  const [yawInput, setYawInput] = useState<string>("");
  const [pitchInput, setPitchInput] = useState<string>("");
  const [focalInput, setFocalInput] = useState<string>("");

  const [gtLabel, setGtLabel] = useState<string>("flooded_area");
  const [gtLat, setGtLat] = useState<string>("");
  const [gtLon, setGtLon] = useState<string>("");

  const [actionMessage, setActionMessage] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [isBusy, setIsBusy] = useState<boolean>(false);

  const clearPreviewUrls = useCallback(() => {
    setPreviewObjectUrl((prev) => {
      if (prev) URL.revokeObjectURL(prev);
      return null;
    });
    setAnnotatedDownloadUrl((prev) => {
      if (prev) URL.revokeObjectURL(prev);
      return null;
    });
  }, []);

  useEffect(() => {
    return () => {
      clearPreviewUrls();
    };
  }, [clearPreviewUrls]);

  const refreshMissions = useCallback(async () => {
    const list = await fetchMissions();
    setMissions(list);
    setSelectedMissionId((prev) => {
      if (prev && list.some((m) => m.id === prev)) {
        return prev;
      }
      return list.length > 0 ? list[0].id : null;
    });
  }, []);

  const loadSystemStatus = useCallback(async () => {
    setIsLoadingStatus(true);
    setApiError(null);
    try {
      const [h, c] = await Promise.all([fetchHealth(), fetchCapabilities()]);
      setHealth(h);
      setCapabilities(c);
      await refreshMissions();
    } catch (err) {
      setHealth(null);
      setCapabilities(null);
      setApiError(
        err instanceof Error ? err.message : "Unable to reach the AEGIS 360 API service."
      );
    } finally {
      setIsLoadingStatus(false);
    }
  }, [refreshMissions]);

  const refreshAssets = useCallback(async (missionId: string | null) => {
    if (!missionId) {
      setAssets([]);
      return;
    }
    const items = await fetchMissionMedia(missionId);
    setAssets(items);
  }, []);

  const refreshGeospatial = useCallback(async (missionId: string | null) => {
    if (!missionId) {
      setGeoSummary(null);
      return;
    }
    const summary = await fetchMissionGeospatial(missionId);
    setGeoSummary(summary);
  }, []);

  const refreshResponseSupport = useCallback(async (missionId: string | null) => {
    if (!missionId) {
      setMissionContext(null);
      setAdvisoryPlans([]);
      return;
    }
    const [ctx, plans] = await Promise.all([
      fetchMissionContext(missionId),
      fetchAdvisoryPlans(missionId),
    ]);
    setMissionContext(ctx);
    setAdvisoryPlans(plans);
  }, []);

  const loadAnnotatedBlobs = useCallback(
    async (assetId: string) => {
      clearPreviewUrls();
      const [previewBlob, annotatedBlob] = await Promise.all([
        fetchPublicBlob(`/api/v1/media/${assetId}/annotated-preview`),
        fetchPublicBlob(`/api/v1/media/${assetId}/annotated`),
      ]);
      setPreviewObjectUrl(URL.createObjectURL(previewBlob));
      setAnnotatedDownloadUrl(URL.createObjectURL(annotatedBlob));
    },
    [clearPreviewUrls]
  );

  useEffect(() => {
    void loadSystemStatus();
  }, [loadSystemStatus]);

  useEffect(() => {
    setSelectedAssetId(null);
    setActiveAnalysis(null);
    setSelectedGeoDetId(null);
    clearPreviewUrls();
    if (!selectedMissionId) {
      setAssets([]);
      setGeoSummary(null);
      setMissionContext(null);
      setAdvisoryPlans([]);
      return;
    }
    void Promise.all([
      refreshAssets(selectedMissionId),
      refreshGeospatial(selectedMissionId),
      refreshResponseSupport(selectedMissionId),
    ]).catch((err) => {
      setActionError(err instanceof Error ? err.message : "Failed to load mission data.");
    });
  }, [
    selectedMissionId,
    refreshAssets,
    refreshGeospatial,
    refreshResponseSupport,
    clearPreviewUrls,
  ]);

  useEffect(() => {
    if (!token || !user || activeSection !== "audit") {
      return;
    }
    if (user.role !== "reviewer" && user.role !== "admin") {
      return;
    }
    void fetchAuditEvents(token)
      .then(setAuditEvents)
      .catch((err) => {
        setActionError(err instanceof Error ? err.message : "Failed to load audit events.");
      });
  }, [token, user, activeSection]);

  async function handleLogin(event: FormEvent) {
    event.preventDefault();
    setAuthError(null);
    setActionError(null);
    setActionMessage(null);
    setIsSigningIn(true);
    try {
      const result = await login(username, password);
      setToken(result.access_token);
      setUser(result.user);
      setPassword("");
      setShowSignIn(false);
      await refreshMissions();
      setActionMessage(`Signed in as ${result.user.username} (${result.user.role}).`);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Sign-in failed.");
    } finally {
      setIsSigningIn(false);
    }
  }

  async function handleRegister(event: FormEvent) {
    event.preventDefault();
    setRegError(null);
    setActionError(null);
    setActionMessage(null);

    if (regPassword.length < 8) {
      setRegError("Password must be at least 8 characters long.");
      return;
    }
    if (regPassword !== regConfirmPassword) {
      setRegError("Passwords do not match.");
      return;
    }

    setIsRegistering(true);
    try {
      const result = await registerAccount({
        username: regUsername.trim(),
        display_name: regDisplayName.trim(),
        password: regPassword,
        role: regRole,
      });
      setToken(result.access_token);
      setUser(result.user);
      setRegUsername("");
      setRegDisplayName("");
      setRegPassword("");
      setRegConfirmPassword("");
      setShowSignIn(false);
      setActiveSection("workspace");
      await refreshMissions();
      setActionMessage(
        `Account created! Signed in as ${result.user.display_name} (${result.user.username}: ${result.user.role}).`
      );
    } catch (err) {
      setRegError(err instanceof Error ? err.message : "Account creation failed.");
    } finally {
      setIsRegistering(false);
    }
  }

  function handleSignOut() {
    setToken(null);
    setUser(null);
    setAuditEvents([]);
    setActionMessage("Signed out. Switched back to public read-only mission view.");
    setActionError(null);
  }

  async function handleCreateMission(event: FormEvent) {
    event.preventDefault();
    if (!token) return;
    setIsBusy(true);
    setActionError(null);
    setActionMessage(null);
    try {
      const created = await createMission(token, {
        name: missionName,
        disaster_type: disasterType,
        region_label: regionLabel,
      });
      setMissionName("");
      setRegionLabel("");
      await refreshMissions();
      setSelectedMissionId(created.id);
      setActionMessage(`Mission "${created.name}" created.`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not create mission.");
    } finally {
      setIsBusy(false);
    }
  }

  async function handleUploadMedia(event: FormEvent) {
    event.preventDefault();
    if (!token || !selectedMissionId || !selectedFile) return;

    setIsBusy(true);
    setActionError(null);
    setActionMessage(null);

    try {
      const metadataPayload: Record<string, unknown> = {
        source_type: sourceType,
      };
      if (capturedAt.trim()) {
        metadataPayload.captured_at_utc = new Date(capturedAt).toISOString();
      }
      if (latInput.trim() || lonInput.trim()) {
        const lat = Number(latInput);
        const lon = Number(lonInput);
        if (!Number.isFinite(lat) || !Number.isFinite(lon)) {
          throw new Error("Both GNSS latitude and longitude must be valid numbers.");
        }
        metadataPayload.gnss = {
          lat,
          lon,
          altitude_m: altInput.trim() ? Number(altInput) : null,
        };
      }
      if (yawInput.trim() || pitchInput.trim()) {
        metadataPayload.orientation = {
          yaw_deg: yawInput.trim() ? Number(yawInput) : null,
          pitch_deg: pitchInput.trim() ? Number(pitchInput) : null,
        };
      }
      if (focalInput.trim()) {
        metadataPayload.intrinsics = {
          focal_length_px: Number(focalInput),
        };
      }

      const uploaded = await uploadMissionMedia(
        token,
        selectedMissionId,
        selectedFile,
        JSON.stringify(metadataPayload)
      );
      setSelectedFile(null);
      await Promise.all([refreshMissions(), refreshAssets(selectedMissionId)]);
      setActionMessage(
        `Uploaded "${uploaded.original_filename}" (${uploaded.metadata.metadata_status} metadata).`
      );
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setIsBusy(false);
    }
  }

  async function handleAnalyzeAsset(assetId: string) {
    if (!token) return;
    setIsBusy(true);
    setActionError(null);
    setActionMessage(null);
    setSelectedAssetId(assetId);
    try {
      const analysis = await runMediaAnalysis(token, assetId);
      setActiveAnalysis(analysis);
      await Promise.all([
        loadAnnotatedBlobs(assetId),
        refreshGeospatial(selectedMissionId),
      ]);
      setActionMessage(
        `Analysis complete (${analysis.detector_backend}): ${analysis.detections.length} detection(s), ${analysis.damage_observations.length} observation(s).`
      );
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Analysis failed.");
    } finally {
      setIsBusy(false);
    }
  }

  async function handleViewAnalysis(assetId: string) {
    setIsBusy(true);
    setActionError(null);
    setSelectedAssetId(assetId);
    try {
      const analysis = await fetchMediaAnalysis(assetId);
      setActiveAnalysis(analysis);
      await loadAnnotatedBlobs(assetId);
    } catch (err) {
      setActiveAnalysis(null);
      clearPreviewUrls();
      setActionError(err instanceof Error ? err.message : "No saved analysis yet.");
    } finally {
      setIsBusy(false);
    }
  }

  async function handleExportMission(format: "geojson" | "csv") {
    if (!selectedMissionId) return;
    setActionError(null);
    try {
      const blob = await fetchPublicBlob(
        `/api/v1/missions/${selectedMissionId}/export.${format}`
      );
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `aegis360-${selectedMissionId}.${format}`;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : `Export ${format} failed.`);
    }
  }

  async function handleEvaluateAccuracy(event: FormEvent) {
    event.preventDefault();
    if (!token || !selectedMissionId) return;
    const trueLat = Number(gtLat);
    const trueLon = Number(gtLon);
    if (!Number.isFinite(trueLat) || !Number.isFinite(trueLon)) {
      setActionError("Ground-truth latitude and longitude must be valid numbers.");
      return;
    }

    setIsBusy(true);
    setActionError(null);
    setActionMessage(null);
    try {
      const evalResult = await evaluateMissionAccuracy(token, selectedMissionId, [
        {
          label: gtLabel.trim() || "checkpoint",
          detection_id: selectedGeoDetId,
          true_lat: trueLat,
          true_lon: trueLon,
        },
      ]);
      await refreshGeospatial(selectedMissionId);
      setActionMessage(evalResult.notes);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Accuracy evaluation failed.");
    } finally {
      setIsBusy(false);
    }
  }

  async function handleLoadSyntheticContext() {
    if (!token || !selectedMissionId) return;
    setIsBusy(true);
    setActionError(null);
    setActionMessage(null);
    try {
      const ctx = await loadSyntheticMissionContext(token, selectedMissionId);
      setMissionContext(ctx);
      setActionMessage(`Loaded ${ctx.context_label}.`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to load demo context.");
    } finally {
      setIsBusy(false);
    }
  }

  async function handleImportContextJson(rawJson: string) {
    if (!token || !selectedMissionId) return;
    setIsBusy(true);
    setActionError(null);
    setActionMessage(null);
    try {
      const ctx = await upsertMissionContextJson(token, selectedMissionId, rawJson);
      setMissionContext(ctx);
      setActionMessage(`Saved GIS context "${ctx.context_label}".`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to import GIS context.");
    } finally {
      setIsBusy(false);
    }
  }

  async function handleGeneratePlans() {
    if (!token || !selectedMissionId) return;
    setIsBusy(true);
    setActionError(null);
    setActionMessage(null);
    try {
      const pkg = await generateAdvisoryPlans(token, selectedMissionId);
      await refreshResponseSupport(selectedMissionId);
      setActionMessage(
        `Generated ${pkg.options.length} hypothetical advisory plans (${pkg.review_status}).`
      );
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to generate plans.");
    } finally {
      setIsBusy(false);
    }
  }

  async function handleReviewPlan(
    planId: string,
    decision: "approved" | "revision_requested" | "rejected",
    notes: string
  ) {
    if (!token) return;
    setIsBusy(true);
    setActionError(null);
    setActionMessage(null);
    try {
      const updated = await submitHumanReview(token, planId, decision, notes);
      await refreshResponseSupport(selectedMissionId);
      setActionMessage(`Human review recorded: ${updated.review_status}.`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Review submission failed.");
    } finally {
      setIsBusy(false);
    }
  }

  const canWrite = user?.role === "operator" || user?.role === "admin";
  const canAudit = user?.role === "reviewer" || user?.role === "admin";

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">
        Skip to main content
      </a>

      <header className="topbar">
        <div className="topbar-inner">
          <div>
            <h1 className="brand-title">AURA</h1>
            <p className="brand-subtitle">
              Disaster Assessment &amp; Advisory Response Prototype
            </p>
          </div>

          <nav aria-label="Workspace sections" className="nav-tabs">
            <button
              type="button"
              className="nav-btn"
              aria-current={activeSection === "workspace" ? "page" : undefined}
              onClick={() => setActiveSection("workspace")}
            >
              Mission &amp; Vision
            </button>
            <button
              type="button"
              className="nav-btn"
              aria-current={activeSection === "geospatial" ? "page" : undefined}
              onClick={() => setActiveSection("geospatial")}
            >
              Map View
            </button>
            <button
              type="button"
              className="nav-btn"
              aria-current={activeSection === "response" ? "page" : undefined}
              onClick={() => setActiveSection("response")}
            >
              Response Support
            </button>
            {!user && (
              <button
                type="button"
                className="nav-btn"
                aria-current={activeSection === "register" ? "page" : undefined}
                onClick={() => {
                  setShowSignIn(false);
                  setActiveSection("register");
                }}
              >
                Create Account
              </button>
            )}
            {canAudit && (
              <button
                type="button"
                className="nav-btn"
                aria-current={activeSection === "audit" ? "page" : undefined}
                onClick={() => setActiveSection("audit")}
              >
                Audit Log
              </button>
            )}
            <button
              type="button"
              className="nav-btn"
              aria-current={activeSection === "pipeline" ? "page" : undefined}
              onClick={() => setActiveSection("pipeline")}
            >
              Stage Roadmap
            </button>
            <button
              type="button"
              className="nav-btn"
              aria-current={activeSection === "limits" ? "page" : undefined}
              onClick={() => setActiveSection("limits")}
            >
              Safety &amp; Limits
            </button>
          </nav>
        </div>
      </header>

      <main id="main-content" className="main-content" tabIndex={-1}>
        <section className="card" aria-labelledby="api-status-heading">
          <div className="card-header">
            <h2 id="api-status-heading">Service &amp; Session Status</h2>
            <div className="action-row">
              <span
                className={`badge ${
                  health?.status === "ok"
                    ? "badge-ok"
                    : apiError
                      ? "badge-err"
                      : "badge-planned"
                }`}
                aria-live="polite"
              >
                {isLoadingStatus
                  ? "Checking API..."
                  : health?.status === "ok"
                    ? `API Connected (Stage ${health.stage})`
                    : "API Offline"}
              </span>
              {user ? (
                <button type="button" className="btn-secondary" onClick={handleSignOut}>
                  Sign Out ({user.username}: {user.role})
                </button>
              ) : (
                <>
                  <button
                    type="button"
                    className="btn-primary"
                    aria-expanded={showSignIn}
                    onClick={() => setShowSignIn((prev) => !prev)}
                  >
                    {showSignIn ? "Hide Sign-In" : "Sign In"}
                  </button>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => {
                      setShowSignIn(false);
                      setActiveSection("register");
                    }}
                  >
                    Create Account
                  </button>
                </>
              )}
              <button
                type="button"
                className="btn-secondary"
                onClick={() => void loadSystemStatus()}
                disabled={isLoadingStatus}
              >
                Refresh
              </button>
            </div>
          </div>

          {!user && (
            <p className="muted" style={{ margin: 0, fontSize: "0.88rem" }}>
              Public Viewer Mode active: anyone can inspect missions, Map View, analyses, and
              Response Plans without signing in. Sign in only to create/upload/analyze missions or
              submit formal review approvals.
            </p>
          )}

          {apiError && (
            <div role="alert" className="notice notice-err" style={{ marginTop: "0.75rem" }}>
              <strong>API unreachable at {API_BASE_URL}:</strong> {apiError}
            </div>
          )}
        </section>

        {activeSection === "register" && !user && (
          <section className="card" aria-labelledby="register-heading">
            <div className="card-header">
              <h2 id="register-heading">Create AURA Account</h2>
              <span className="badge badge-ok">Operator or Reviewer</span>
            </div>
            <p className="muted">
              Create your own local account to upload/analyze disaster media (Operator) or
              formally approve/reject response plans (Reviewer). Viewing missions and maps does
              not require an account.
            </p>
            <form className="form-grid" onSubmit={(e) => void handleRegister(e)}>
              <div className="form-row-2">
                <div className="field">
                  <label htmlFor="reg-username">Username (letters, numbers, _, ., -)</label>
                  <input
                    id="reg-username"
                    type="text"
                    required
                    minLength={3}
                    maxLength={32}
                    pattern="[A-Za-z0-9_.-]+"
                    placeholder="e.g., yudish"
                    autoComplete="username"
                    value={regUsername}
                    onChange={(e) => setRegUsername(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor="reg-display-name">Full / Display Name</label>
                  <input
                    id="reg-display-name"
                    type="text"
                    required
                    minLength={2}
                    maxLength={64}
                    placeholder="e.g., Yudish"
                    autoComplete="name"
                    value={regDisplayName}
                    onChange={(e) => setRegDisplayName(e.target.value)}
                  />
                </div>
              </div>

              <div className="field">
                <label htmlFor="reg-role">Account Role</label>
                <select
                  id="reg-role"
                  value={regRole}
                  onChange={(e) => setRegRole(e.target.value as "operator" | "reviewer")}
                >
                  <option value="operator">
                    Operator (Create missions, upload &amp; analyze media, generate plans)
                  </option>
                  <option value="reviewer">
                    Reviewer (Inspect missions &amp; audit logs, approve/reject plans)
                  </option>
                </select>
              </div>

              <div className="form-row-2">
                <div className="field">
                  <label htmlFor="reg-password">Password (min 8 characters)</label>
                  <input
                    id="reg-password"
                    type="password"
                    required
                    minLength={8}
                    maxLength={128}
                    autoComplete="new-password"
                    value={regPassword}
                    onChange={(e) => setRegPassword(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor="reg-confirm-password">Confirm Password</label>
                  <input
                    id="reg-confirm-password"
                    type="password"
                    required
                    minLength={8}
                    maxLength={128}
                    autoComplete="new-password"
                    value={regConfirmPassword}
                    onChange={(e) => setRegConfirmPassword(e.target.value)}
                  />
                </div>
              </div>

              {regError && (
                <div role="alert" className="notice notice-err">
                  {regError}
                </div>
              )}

              <div className="action-row">
                <button type="submit" className="btn-primary" disabled={isRegistering}>
                  {isRegistering ? "Creating Account..." : "Create Account & Sign In"}
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => {
                    setActiveSection("workspace");
                    setShowSignIn(true);
                  }}
                >
                  Already have an account? Sign In
                </button>
              </div>
            </form>
          </section>
        )}

        {showSignIn && !user && (
          <section className="card" aria-labelledby="signin-heading">
            <div className="card-header">
              <h2 id="signin-heading">Operator / Reviewer Sign-In</h2>
              <span className="badge badge-planned">Required Only For Write &amp; Approval Actions</span>
            </div>
            <p className="muted">
              Sign in with <code>admin</code>, <code>operator</code>, or{" "}
              <code>reviewer</code> (see <code>docs/setup.md</code> for dev passwords).
            </p>
            <form className="form-grid" onSubmit={(e) => void handleLogin(e)}>
              <div className="form-row-2">
                <div className="field">
                  <label htmlFor="login-username">Username</label>
                  <input
                    id="login-username"
                    type="text"
                    required
                    autoComplete="username"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor="login-password">Password</label>
                  <input
                    id="login-password"
                    type="password"
                    required
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                </div>
              </div>
              {authError && (
                <div role="alert" className="notice notice-err">
                  {authError}
                </div>
              )}
              <div className="action-row">
                <button type="submit" className="btn-primary" disabled={isSigningIn}>
                  {isSigningIn ? "Signing In..." : "Sign In"}
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => {
                    setShowSignIn(false);
                    setActiveSection("register");
                  }}
                >
                  Need an account? Create Account
                </button>
              </div>
            </form>
          </section>
        )}

        {actionError && (
          <div role="alert" className="notice notice-err">
            {actionError}
          </div>
        )}
        {actionMessage && (
          <div role="status" className="notice notice-ok">
            {actionMessage}
          </div>
        )}

        {activeSection === "workspace" && (
          <>
            <div className="grid-2">
              <section className="card" aria-labelledby="missions-heading">
                <div className="card-header">
                  <h2 id="missions-heading">Missions</h2>
                  <span className="badge badge-ok">{missions.length} Recorded</span>
                </div>

                {canWrite && (
                  <form className="form-grid" onSubmit={(e) => void handleCreateMission(e)}>
                    <div className="field">
                      <label htmlFor="mission-name">Mission Name</label>
                      <input
                        id="mission-name"
                        type="text"
                        required
                        minLength={3}
                        placeholder="e.g., River Basin Flood Survey"
                        value={missionName}
                        onChange={(e) => setMissionName(e.target.value)}
                      />
                    </div>
                    <div className="form-row-2">
                      <div className="field">
                        <label htmlFor="disaster-type">Disaster Type</label>
                        <input
                          id="disaster-type"
                          type="text"
                          required
                          value={disasterType}
                          onChange={(e) => setDisasterType(e.target.value)}
                        />
                      </div>
                      <div className="field">
                        <label htmlFor="region-label">Region Label</label>
                        <input
                          id="region-label"
                          type="text"
                          required
                          placeholder="e.g., Sector 4 North"
                          value={regionLabel}
                          onChange={(e) => setRegionLabel(e.target.value)}
                        />
                      </div>
                    </div>
                    <div>
                      <button type="submit" className="btn-primary" disabled={isBusy}>
                        Create Mission
                      </button>
                    </div>
                  </form>
                )}

                <ul className="record-list" aria-label="Available missions">
                  {missions.length === 0 ? (
                    <li className="muted">
                      No missions created yet. Sign in as <code>operator</code> or{" "}
                      <code>admin</code> to create one.
                    </li>
                  ) : (
                    missions.map((mission) => (
                      <li key={mission.id}>
                        <button
                          type="button"
                          className="mission-btn"
                          aria-pressed={selectedMissionId === mission.id}
                          onClick={() => setSelectedMissionId(mission.id)}
                        >
                          <span>
                            <strong>{mission.name}</strong>
                            <br />
                            <span className="muted">
                              {mission.disaster_type} &middot; {mission.region_label}
                            </span>
                          </span>
                          <span className="badge badge-ok">
                            {mission.asset_count} files
                          </span>
                        </button>
                      </li>
                    ))
                  )}
                </ul>
              </section>

              <section className="card" aria-labelledby="upload-heading">
                <div className="card-header">
                  <h2 id="upload-heading">Validated Media Upload</h2>
                  <span className="badge badge-ok">Magic-Byte Checked</span>
                </div>

                {!selectedMissionId ? (
                  <p className="muted">Select or create a mission to view or upload media.</p>
                ) : !canWrite ? (
                  <p className="muted">
                    {user
                      ? `Signed in as ${user.role} (read-only for uploads).`
                      : "Read-only viewer mode: click Sign In or Create Account above to upload new media."}
                  </p>
                ) : (
                  <form className="form-grid" onSubmit={(e) => void handleUploadMedia(e)}>
                    <div className="field">
                      <label htmlFor="media-file">
                        Image or Video (.jpg, .png, .tif, .mp4, .mov)
                      </label>
                      <input
                        id="media-file"
                        type="file"
                        required
                        accept=".jpg,.jpeg,.png,.tif,.tiff,.mp4,.mov"
                        onChange={(e) =>
                          setSelectedFile(e.target.files ? e.target.files[0] : null)
                        }
                      />
                    </div>

                    <div className="form-row-2">
                      <div className="field">
                        <label htmlFor="source-type">Source Platform</label>
                        <select
                          id="source-type"
                          value={sourceType}
                          onChange={(e) => setSourceType(e.target.value as SourceType)}
                        >
                          <option value="uav">UAV / Drone</option>
                          <option value="satellite">Satellite</option>
                        </select>
                      </div>
                      <div className="field">
                        <label htmlFor="captured-at">Capture Time (optional)</label>
                        <input
                          id="captured-at"
                          type="datetime-local"
                          value={capturedAt}
                          onChange={(e) => setCapturedAt(e.target.value)}
                        />
                      </div>
                    </div>

                    <div className="form-row-2">
                      <div className="field">
                        <label htmlFor="gnss-lat">GNSS Lat (optional)</label>
                        <input
                          id="gnss-lat"
                          type="number"
                          step="any"
                          min={-90}
                          max={90}
                          placeholder="Leave blank if unknown"
                          value={latInput}
                          onChange={(e) => setLatInput(e.target.value)}
                        />
                      </div>
                      <div className="field">
                        <label htmlFor="gnss-lon">GNSS Lon (optional)</label>
                        <input
                          id="gnss-lon"
                          type="number"
                          step="any"
                          min={-180}
                          max={180}
                          placeholder="Leave blank if unknown"
                          value={lonInput}
                          onChange={(e) => setLonInput(e.target.value)}
                        />
                      </div>
                      <div className="field">
                        <label htmlFor="gnss-alt">Altitude m AGL (optional)</label>
                        <input
                          id="gnss-alt"
                          type="number"
                          step="any"
                          value={altInput}
                          onChange={(e) => setAltInput(e.target.value)}
                        />
                      </div>
                    </div>

                    <div className="form-row-2">
                      <div className="field">
                        <label htmlFor="cam-yaw">Yaw deg (optional)</label>
                        <input
                          id="cam-yaw"
                          type="number"
                          step="any"
                          value={yawInput}
                          onChange={(e) => setYawInput(e.target.value)}
                        />
                      </div>
                      <div className="field">
                        <label htmlFor="cam-pitch">Pitch deg (e.g. -90 nadir)</label>
                        <input
                          id="cam-pitch"
                          type="number"
                          step="any"
                          value={pitchInput}
                          onChange={(e) => setPitchInput(e.target.value)}
                        />
                      </div>
                      <div className="field">
                        <label htmlFor="cam-focal">Focal px (optional)</label>
                        <input
                          id="cam-focal"
                          type="number"
                          step="any"
                          min={0.01}
                          value={focalInput}
                          onChange={(e) => setFocalInput(e.target.value)}
                        />
                      </div>
                    </div>

                    <p className="muted" style={{ margin: 0, fontSize: "0.85rem" }}>
                      Missing GNSS or calibration fields are recorded explicitly rather
                      than guessed.
                    </p>
                    <div>
                      <button
                        type="submit"
                        className="btn-primary"
                        disabled={isBusy || !selectedFile}
                      >
                        Upload &amp; Validate Asset
                      </button>
                    </div>
                  </form>
                )}
              </section>
            </div>

            <section className="card" aria-labelledby="assets-heading">
              <div className="card-header">
                <h2 id="assets-heading">Mission Media Assets &amp; Analysis</h2>
                <span className="badge badge-ok">Stage 3 Vision Active</span>
              </div>

              {assets.length === 0 ? (
                <p className="muted">
                  No uploaded assets for the selected mission yet.
                </p>
              ) : (
                <ul className="record-list">
                  {assets.map((asset) => (
                    <li key={asset.id} className="record-row">
                      <div>
                        <strong>{asset.original_filename}</strong>{" "}
                        <span className="muted">
                          ({asset.media_kind}, {asset.metadata.source_type},{" "}
                          {asset.size_bytes.toLocaleString()} bytes)
                        </span>
                        <div className="mono muted">
                          SHA-256: {asset.sha256.slice(0, 16)}&hellip;
                        </div>
                        {asset.metadata.missing_fields.length > 0 && (
                          <div className="muted" style={{ fontSize: "0.85rem" }}>
                            Missing metadata: {asset.metadata.missing_fields.join(", ")}
                          </div>
                        )}
                      </div>
                      <div className="action-row">
                        <span
                          className={`badge ${
                            asset.metadata.metadata_status === "complete"
                              ? "badge-ok"
                              : asset.metadata.metadata_status === "partial"
                                ? "badge-planned"
                                : "badge-err"
                          }`}
                        >
                          Metadata: {asset.metadata.metadata_status}
                        </span>
                        {canWrite && (
                          <button
                            type="button"
                            className="btn-primary"
                            disabled={isBusy}
                            onClick={() => void handleAnalyzeAsset(asset.id)}
                          >
                            {isBusy && selectedAssetId === asset.id
                              ? "Analyzing..."
                              : "Run Analysis"}
                          </button>
                        )}
                        <button
                          type="button"
                          className="btn-secondary"
                          disabled={isBusy}
                          onClick={() => void handleViewAnalysis(asset.id)}
                        >
                          View Results
                        </button>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            {activeAnalysis && (
              <section className="card" aria-labelledby="analysis-results-heading">
                <div className="card-header">
                  <h2 id="analysis-results-heading">Analysis &amp; Annotated Output</h2>
                  <span className="badge badge-ok">
                    {activeAnalysis.detector_backend}
                  </span>
                </div>

                <dl className="meta-list">
                  <div className="meta-item">
                    <dt>Frames Processed</dt>
                    <dd>
                      {activeAnalysis.frames_processed} ({activeAnalysis.frame_width_px}x
                      {activeAnalysis.frame_height_px})
                    </dd>
                  </div>
                  <div className="meta-item">
                    <dt>Detections</dt>
                    <dd>{activeAnalysis.detections.length}</dd>
                  </div>
                  <div className="meta-item">
                    <dt>Damage / Flood Obs</dt>
                    <dd>{activeAnalysis.damage_observations.length}</dd>
                  </div>
                  <div className="meta-item">
                    <dt>Unsupported Classes</dt>
                    <dd>
                      {activeAnalysis.unsupported_classes.length > 0
                        ? activeAnalysis.unsupported_classes.join(", ")
                        : "None"}
                    </dd>
                  </div>
                </dl>

                <div className="notice" style={{ marginTop: "1rem" }}>
                  <strong>Model &amp; Rule Limits:</strong>
                  <ul style={{ margin: "0.35rem 0 0" }}>
                    {activeAnalysis.model_limits.map((limit, i) => (
                      <li key={i}>{limit}</li>
                    ))}
                  </ul>
                </div>

                {previewObjectUrl && (
                  <div style={{ marginTop: "1rem" }}>
                    <div className="card-header">
                      <h3>Annotated Preview Frame</h3>
                      {annotatedDownloadUrl && (
                        <a
                          className="btn-secondary"
                          href={annotatedDownloadUrl}
                          download={`aegis360-${activeAnalysis.id}.${
                            activeAnalysis.annotated_media_kind === "video" ? "mp4" : "png"
                          }`}
                        >
                          Download Annotated{" "}
                          {activeAnalysis.annotated_media_kind === "video"
                            ? "MP4 Video"
                            : "PNG Image"}
                        </a>
                      )}
                    </div>
                    <img
                      className="preview-frame"
                      src={previewObjectUrl}
                      alt={`Annotated disaster assessment output for ${activeAnalysis.asset_id}`}
                    />
                  </div>
                )}

                <div className="grid-2" style={{ marginTop: "1rem" }}>
                  <div>
                    <h3>Detections ({activeAnalysis.detections.length})</h3>
                    {activeAnalysis.detections.length === 0 ? (
                      <p className="muted">No objects detected in sampled frames.</p>
                    ) : (
                      <ul className="record-list">
                        {activeAnalysis.detections.map((det) => (
                          <li key={det.id} className="record-row">
                            <div>
                              <strong>{det.label}</strong>{" "}
                              <span className="muted">
                                ({det.method}, frame {det.frame_index}, t={det.timestamp_sec}s)
                              </span>
                              <div className="muted" style={{ fontSize: "0.85rem" }}>
                                {det.model_name}: {det.notes}
                              </div>
                            </div>
                            <span
                              className={`badge ${
                                det.method === "model" ? "badge-ok" : "badge-planned"
                              }`}
                            >
                              {det.confidence !== null
                                ? `Conf: ${(det.confidence * 100).toFixed(0)}%`
                                : "Rule-Based"}
                            </span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  <div>
                    <h3>
                      Visible Damage &amp; Flood Observations (
                      {activeAnalysis.damage_observations.length})
                    </h3>
                    {activeAnalysis.damage_observations.length === 0 ? (
                      <p className="muted">No damage or flood indicators flagged.</p>
                    ) : (
                      <ul className="record-list">
                        {activeAnalysis.damage_observations.map((obs) => (
                          <li key={obs.id} className="record-row">
                            <div>
                              <strong>{obs.category}</strong>{" "}
                              <span className="muted">
                                ({obs.method}, frame {obs.frame_index})
                              </span>
                              <div className="muted" style={{ fontSize: "0.85rem" }}>
                                {obs.description}
                              </div>
                            </div>
                            <span className="badge badge-planned">
                              Severity: {obs.severity}
                            </span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>
              </section>
            )}

            <section className="card" aria-labelledby="home-map-heading">
              <div className="card-header">
                <h2 id="home-map-heading">Interactive Map View</h2>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => setActiveSection("geospatial")}
                >
                  Open Accuracy Check &amp; GeoJSON/CSV Exports
                </button>
              </div>
              <PostMissionMap
                records={geoSummary?.records ?? []}
                evaluation={geoSummary?.latest_accuracy_eval ?? null}
                context={missionContext}
                selectedDetectionId={selectedGeoDetId}
                onSelectDetection={setSelectedGeoDetId}
              />
            </section>
          </>
        )}

        {activeSection === "geospatial" && (
          <>
            <section className="card" aria-labelledby="geo-map-heading">
              <div className="card-header">
                <h2 id="geo-map-heading">Map View &amp; Geospatial Exports</h2>
                <div className="action-row">
                  <button
                    type="button"
                    className="btn-secondary"
                    disabled={!selectedMissionId}
                    onClick={() => void handleExportMission("geojson")}
                  >
                    Export GeoJSON
                  </button>
                  <button
                    type="button"
                    className="btn-secondary"
                    disabled={!selectedMissionId}
                    onClick={() => void handleExportMission("csv")}
                  >
                    Export CSV
                  </button>
                </div>
              </div>

              {!geoSummary ? (
                <PostMissionMap
                  records={[]}
                  evaluation={null}
                  context={null}
                  selectedDetectionId={null}
                  onSelectDetection={setSelectedGeoDetId}
                />
              ) : (
                <>
                  <dl className="meta-list" style={{ marginBottom: "1rem" }}>
                    <div className="meta-item">
                      <dt>Total Detections</dt>
                      <dd>{geoSummary.total_detections}</dd>
                    </div>
                    <div className="meta-item">
                      <dt>Georeferenced</dt>
                      <dd>{geoSummary.georeferenced_count}</dd>
                    </div>
                    <div className="meta-item">
                      <dt>Uncalibrated (No Invented Coords)</dt>
                      <dd>{geoSummary.uncalibrated_count}</dd>
                    </div>
                    <div className="meta-item">
                      <dt>Measured Mean Error (&le; 10 m Target)</dt>
                      <dd>
                        {geoSummary.latest_accuracy_eval?.mean_error_m !== null &&
                        geoSummary.latest_accuracy_eval?.mean_error_m !== undefined
                          ? `${geoSummary.latest_accuracy_eval.mean_error_m.toFixed(2)} m (${
                              geoSummary.latest_accuracy_eval.meets_10m_target
                                ? "MET"
                                : "NOT MET"
                            })`
                          : "Not Measured Yet"}
                      </dd>
                    </div>
                  </dl>

                  <PostMissionMap
                    records={geoSummary.records}
                    evaluation={geoSummary.latest_accuracy_eval}
                    context={missionContext}
                    selectedDetectionId={selectedGeoDetId}
                    onSelectDetection={setSelectedGeoDetId}
                  />
                </>
              )}
            </section>

            {geoSummary && (
              <div className="grid-2">
                <section className="card" aria-labelledby="gt-eval-heading">
                  <div className="card-header">
                    <h2 id="gt-eval-heading">Ground-Truth Error Evaluation</h2>
                    <span className="badge badge-planned">Target &le; 10 m</span>
                  </div>

                  {!canWrite ? (
                    <p className="muted">
                      Sign in as <code>operator</code> or <code>admin</code> to record new
                      ground-truth checks.
                    </p>
                  ) : (
                    <form
                      className="form-grid"
                      onSubmit={(e) => void handleEvaluateAccuracy(e)}
                    >
                      <div className="field">
                        <label htmlFor="gt-label">Checkpoint Label / Class</label>
                        <input
                          id="gt-label"
                          type="text"
                          required
                          value={gtLabel}
                          onChange={(e) => setGtLabel(e.target.value)}
                        />
                      </div>
                      <div className="form-row-2">
                        <div className="field">
                          <label htmlFor="gt-lat">Ground-Truth Lat</label>
                          <input
                            id="gt-lat"
                            type="number"
                            step="any"
                            required
                            value={gtLat}
                            onChange={(e) => setGtLat(e.target.value)}
                          />
                        </div>
                        <div className="field">
                          <label htmlFor="gt-lon">Ground-Truth Lon</label>
                          <input
                            id="gt-lon"
                            type="number"
                            step="any"
                            required
                            value={gtLon}
                            onChange={(e) => setGtLon(e.target.value)}
                          />
                        </div>
                      </div>
                      <p className="muted" style={{ margin: 0, fontSize: "0.85rem" }}>
                        {selectedGeoDetId
                          ? `Matching against selected detection ${selectedGeoDetId.slice(0, 8)}…`
                          : "Matches against nearest georeferenced detection of the same label."}
                      </p>
                      <div>
                        <button
                          type="submit"
                          className="btn-primary"
                          disabled={isBusy || geoSummary.georeferenced_count === 0}
                        >
                          Measure Positional Error
                        </button>
                      </div>
                    </form>
                  )}

                  {geoSummary.latest_accuracy_eval && (
                    <div
                      className={`notice ${
                        geoSummary.latest_accuracy_eval.meets_10m_target
                          ? "notice-ok"
                          : "notice-err"
                      }`}
                      style={{ marginTop: "1rem" }}
                    >
                      <strong>{geoSummary.latest_accuracy_eval.notes}</strong>
                      {geoSummary.latest_accuracy_eval.rmse_m !== null && (
                        <div>
                          Mean: {geoSummary.latest_accuracy_eval.mean_error_m} m | Max:{" "}
                          {geoSummary.latest_accuracy_eval.max_error_m} m | RMSE:{" "}
                          {geoSummary.latest_accuracy_eval.rmse_m} m
                        </div>
                      )}
                    </div>
                  )}
                </section>

                <section className="card" aria-labelledby="geo-records-heading">
                  <div className="card-header">
                    <h2 id="geo-records-heading">Georeferenced Detection Records</h2>
                    <span className="badge badge-ok">{geoSummary.records.length} Total</span>
                  </div>
                  {geoSummary.records.length === 0 ? (
                    <p className="muted">No analyzed detections in this mission yet.</p>
                  ) : (
                    <ul className="record-list">
                      {geoSummary.records.map((rec) => (
                        <li key={rec.detection_id} className="record-row">
                          <div>
                            <strong>{rec.label}</strong>{" "}
                            <span className="muted">({rec.georef_status})</span>
                            {rec.location ? (
                              <div className="mono">
                                {rec.location.lat.toFixed(6)}, {rec.location.lon.toFixed(6)} (&plusmn;
                                {rec.uncertainty_m ?? "?"} m)
                              </div>
                            ) : (
                              <div className="muted" style={{ fontSize: "0.85rem" }}>
                                Missing: {rec.missing_telemetry.join(", ")}
                              </div>
                            )}
                            <div className="muted" style={{ fontSize: "0.82rem" }}>
                              {rec.projection_notes}
                            </div>
                          </div>
                          <span
                            className={`badge ${
                              rec.georef_status === "georeferenced"
                                ? "badge-ok"
                                : rec.georef_status === "partial_orientation"
                                  ? "badge-planned"
                                  : "badge-err"
                            }`}
                          >
                            {rec.confidence !== null
                              ? `Conf ${(rec.confidence * 100).toFixed(0)}%`
                              : rec.method}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>
              </div>
            )}
          </>
        )}

        {activeSection === "response" && (
          <ResponseSupportPanel
            missionId={selectedMissionId}
            userRole={user?.role ?? null}
            context={missionContext}
            plans={advisoryPlans}
            isBusy={isBusy}
            onLoadSyntheticContext={handleLoadSyntheticContext}
            onImportContextJson={handleImportContextJson}
            onGeneratePlans={handleGeneratePlans}
            onReviewPlan={handleReviewPlan}
          />
        )}

        {activeSection === "audit" && canAudit && (
          <section className="card" aria-labelledby="audit-heading">
            <div className="card-header">
              <h2 id="audit-heading">Security &amp; Ingestion Audit Trail</h2>
              <span className="badge badge-ok">{auditEvents.length} Recent Events</span>
            </div>
            {auditEvents.length === 0 ? (
              <p className="muted">No audit events recorded yet.</p>
            ) : (
              <ul className="record-list">
                {auditEvents.map((ev) => (
                  <li key={ev.id} className="record-row">
                    <div>
                      <strong>{ev.action}</strong> &mdash; {ev.actor} ({ev.role})
                      <div className="muted" style={{ fontSize: "0.85rem" }}>
                        {ev.details}
                      </div>
                    </div>
                    <span
                      className={`badge ${
                        ev.outcome === "success" ? "badge-ok" : "badge-err"
                      }`}
                    >
                      {ev.outcome}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}

        {activeSection === "pipeline" && (
          <section className="card" aria-labelledby="capabilities-heading">
            <div className="card-header">
              <h2 id="capabilities-heading">Build Stage Capabilities</h2>
              <span className="badge badge-ok">
                Stage {capabilities?.current_stage ?? 6} Active
              </span>
            </div>

            {capabilities ? (
              <ul className="capability-list">
                {capabilities.capabilities.map((item) => (
                  <li key={item.id} className="capability-row">
                    <div>
                      <strong>
                        Stage {item.stage}: {item.name}
                      </strong>
                      <p className="muted" style={{ margin: "0.25rem 0 0" }}>
                        {item.notes}
                      </p>
                    </div>
                    <span
                      className={`badge ${
                        item.implemented ? "badge-ok" : "badge-planned"
                      }`}
                    >
                      {item.implemented ? "Live" : "Planned"}
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="muted">Connect the FastAPI backend to load capability status.</p>
            )}
          </section>
        )}

        {activeSection === "limits" && (
          <section className="card" aria-labelledby="limits-heading">
            <h2 id="limits-heading">Operational Boundaries &amp; Honesty Policy</h2>
            <ul>
              <li>
                <strong>No fabricated outputs:</strong> Missing GNSS, altitude, EXIF, or
                calibration parameters leave coordinates <code>null</code> rather than
                guessing locations.
              </li>
              <li>
                <strong>Confidence is not accuracy:</strong> Model classification confidence
                is displayed separately from spatial positional uncertainty (meters).
              </li>
              <li>
                <strong>Target &le; 10 m only when measured:</strong> Positional accuracy is
                reported strictly from measured ground-truth checkpoints.
              </li>
              <li>
                <strong>Advisory only:</strong> Future response plans require human review
                and never certify route safety.
              </li>
            </ul>
          </section>
        )}
      </main>

      <footer className="footer">
        AURA Prototype &middot; Advisory Decision Support Only &middot; Stages 1&ndash;6
        Complete
      </footer>
    </div>
  );
}
