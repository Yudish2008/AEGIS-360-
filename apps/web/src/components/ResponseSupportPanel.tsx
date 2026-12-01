import { FormEvent, useState } from "react";
import type {
  AdvisoryResponsePackage,
  MissionGeographicContext,
  UserRole,
} from "../../../../packages/contracts/index.ts";

interface ResponseSupportPanelProps {
  missionId: string | null;
  userRole: UserRole | null;
  context: MissionGeographicContext | null;
  plans: AdvisoryResponsePackage[];
  isBusy: boolean;
  onLoadSyntheticContext: () => Promise<void>;
  onImportContextJson: (rawJson: string) => Promise<void>;
  onGeneratePlans: () => Promise<void>;
  onReviewPlan: (
    planId: string,
    decision: "approved" | "revision_requested" | "rejected",
    notes: string
  ) => Promise<void>;
}

export function ResponseSupportPanel({
  missionId,
  userRole,
  context,
  plans,
  isBusy,
  onLoadSyntheticContext,
  onImportContextJson,
  onGeneratePlans,
  onReviewPlan,
}: ResponseSupportPanelProps) {
  const [contextJson, setContextJson] = useState<string>("");
  const [showImport, setShowImport] = useState<boolean>(false);
  const [reviewDecision, setReviewDecision] = useState<
    "approved" | "revision_requested" | "rejected"
  >("approved");
  const [reviewNotes, setReviewNotes] = useState<string>("");

  const canWrite = userRole === "operator" || userRole === "admin";
  const canReview = userRole === "reviewer" || userRole === "admin";
  const latestPlan = plans.length > 0 ? plans[0] : null;

  if (!missionId) {
    return (
      <section className="card">
        <p className="muted">Select or create a mission first to configure response support.</p>
      </section>
    );
  }

  async function handleImportSubmit(event: FormEvent) {
    event.preventDefault();
    if (!contextJson.trim()) return;
    await onImportContextJson(contextJson);
    setContextJson("");
    setShowImport(false);
  }

  async function handleReviewSubmit(event: FormEvent) {
    event.preventDefault();
    if (!latestPlan || !reviewNotes.trim()) return;
    await onReviewPlan(latestPlan.id, reviewDecision, reviewNotes);
    setReviewNotes("");
  }

  return (
    <>
      <section className="card" aria-labelledby="gis-context-heading">
        <div className="card-header">
          <h2 id="gis-context-heading">Geographic Context (Roads, Facilities, Population, Resources)</h2>
          <div className="action-row">
            {canWrite && (
              <>
                <button
                  type="button"
                  className="btn-secondary"
                  disabled={isBusy}
                  onClick={() => void onLoadSyntheticContext()}
                >
                  Load Synthetic Demo Context
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  aria-expanded={showImport}
                  onClick={() => setShowImport((prev) => !prev)}
                >
                  {showImport ? "Hide GIS JSON Import" : "Import GIS Context JSON"}
                </button>
              </>
            )}
          </div>
        </div>

        {context ? (
          <>
            {context.is_synthetic_demo && (
              <div className="notice" role="status" style={{ marginBottom: "0.85rem" }}>
                <strong>Synthetic Demo Data Active:</strong> {context.context_label}
              </div>
            )}
            <dl className="meta-list">
              <div className="meta-item">
                <dt>Context Label</dt>
                <dd>{context.context_label}</dd>
              </div>
              <div className="meta-item">
                <dt>Roads / Corridors</dt>
                <dd>{context.roads.length}</dd>
              </div>
              <div className="meta-item">
                <dt>Facilities</dt>
                <dd>{context.facilities.length}</dd>
              </div>
              <div className="meta-item">
                <dt>Population Zones / Resources</dt>
                <dd>
                  {context.population_zones.length} zones &middot; {context.resources.length} units
                </dd>
              </div>
            </dl>
          </>
        ) : (
          <p className="muted">
            No geographic context loaded yet. Import real GIS JSON or load the clearly labeled
            synthetic hackathon demo context.
          </p>
        )}

        {showImport && canWrite && (
          <form
            className="form-grid"
            style={{ marginTop: "1rem" }}
            onSubmit={(e) => void handleImportSubmit(e)}
          >
            <div className="field">
              <label htmlFor="gis-json-input">
                MissionContextUpsertRequest JSON (roads, facilities, population_zones, resources)
              </label>
              <textarea
                id="gis-json-input"
                rows={6}
                required
                placeholder='{"context_label":"Local GIS","is_synthetic_demo":false,"roads":[],"facilities":[],"population_zones":[],"resources":[]}'
                value={contextJson}
                onChange={(e) => setContextJson(e.target.value)}
              />
            </div>
            <div>
              <button type="submit" className="btn-primary" disabled={isBusy}>
                Save GIS Context
              </button>
            </div>
          </form>
        )}
      </section>

      <section className="card" aria-labelledby="advisory-gen-heading">
        <div className="card-header">
          <h2 id="advisory-gen-heading">Traceable Advisory Response Workflow</h2>
          {canWrite && (
            <button
              type="button"
              className="btn-primary"
              disabled={isBusy}
              onClick={() => void onGeneratePlans()}
            >
              {isBusy ? "Generating..." : "Generate Advisory Response Plans"}
            </button>
          )}
        </div>

        <div className="notice" style={{ marginBottom: "1rem" }}>
          <strong>Advisory Decision Support Only:</strong> Generated plans are hypothetical
          comparisons for human review. AURA never certifies route safety or makes
          autonomous emergency dispatch decisions.
        </div>

        {!latestPlan ? (
          <p className="muted">
            No advisory response package generated for this mission yet.
          </p>
        ) : (
          <>
            <div className="card-header">
              <div>
                <strong>Package ID:</strong>{" "}
                <span className="mono">{latestPlan.id.slice(0, 8)}&hellip;</span>{" "}
                <span className="muted">({latestPlan.generation_mode})</span>
              </div>
              <span
                className={`badge ${
                  latestPlan.review_status === "approved"
                    ? "badge-ok"
                    : latestPlan.review_status === "rejected"
                      ? "badge-err"
                      : "badge-planned"
                }`}
              >
                Review: {latestPlan.review_status}
              </span>
            </div>

            {latestPlan.context_is_synthetic && (
              <div className="notice notice-err" style={{ marginBottom: "1rem" }}>
                <strong>Synthetic Context Warning:</strong> This package references synthetic
                demonstration GIS layers and must not be used for real-world decisions.
              </div>
            )}

            <h3>Workflow Trace ({latestPlan.workflow_trace.length} Steps)</h3>
            <ol className="record-list" style={{ marginBottom: "1.25rem" }}>
              {latestPlan.workflow_trace.map((step) => (
                <li key={step.step_number} className="record-row">
                  <div style={{ flex: 1 }}>
                    <strong>
                      Step {step.step_number}: {step.step_name}
                    </strong>
                    <ul style={{ margin: "0.35rem 0" }}>
                      {step.findings.map((f, idx) => (
                        <li key={idx}>{f}</li>
                      ))}
                    </ul>
                    <div className="muted" style={{ fontSize: "0.84rem" }}>
                      Assumptions: {step.assumptions.join(" ")}
                    </div>
                  </div>
                  <span
                    className={`badge ${
                      step.status === "completed" ? "badge-ok" : "badge-planned"
                    }`}
                  >
                    {step.status}
                  </span>
                </li>
              ))}
            </ol>

            <h3>Hypothetical Plan Comparison ({latestPlan.options.length} Options)</h3>
            <div className="grid-2" style={{ marginTop: "0.75rem" }}>
              {latestPlan.options.map((opt) => (
                <article key={opt.option_id} className="card" style={{ background: "var(--surface-alt)" }}>
                  <div className="card-header">
                    <h4>{opt.title}</h4>
                    <span className="badge badge-planned">{opt.priority_level}</span>
                  </div>
                  <p className="muted">{opt.strategy_focus}</p>
                  <strong>Advisory Actions:</strong>
                  <ul>
                    {opt.advisory_actions.map((a, i) => (
                      <li key={i}>{a}</li>
                    ))}
                  </ul>
                  <strong>Trade-Offs:</strong>
                  <ul>
                    {opt.tradeoffs.map((t, i) => (
                      <li key={i}>{t}</li>
                    ))}
                  </ul>
                  <div className="muted" style={{ fontSize: "0.84rem" }}>
                    <strong>Evidence Refs:</strong> {opt.evidence_refs.join(", ")}
                  </div>
                  <div className="muted" style={{ fontSize: "0.84rem", marginTop: "0.3rem" }}>
                    <strong>Assumptions:</strong> {opt.assumptions.join(" ")}
                  </div>
                  {opt.uncertainty_flags.length > 0 && (
                    <div className="muted" style={{ fontSize: "0.84rem", marginTop: "0.3rem" }}>
                      <strong>Uncertainty Flags:</strong> {opt.uncertainty_flags.join(" ")}
                    </div>
                  )}
                </article>
              ))}
            </div>

            <section
              className="card"
              style={{ marginTop: "1.25rem", background: "var(--surface-alt)" }}
              aria-labelledby="human-review-heading"
            >
              <div className="card-header">
                <h3 id="human-review-heading">Mandatory Human Review</h3>
                <span className="badge badge-planned">{latestPlan.review_status}</span>
              </div>

              {latestPlan.reviewed_by && (
                <p>
                  <strong>Reviewed by:</strong> {latestPlan.reviewed_by} &mdash;{" "}
                  {latestPlan.review_notes}
                </p>
              )}

              {!canReview ? (
                <p className="muted">
                  {userRole === null
                    ? "Viewing in public read-only mode. Sign in as a reviewer or admin from the top bar to submit a formal approval/rejection."
                    : "Separation of duties: sign in with a reviewer or admin account to approve, request revision, or reject this plan."}
                </p>
              ) : (
                <form className="form-grid" onSubmit={(e) => void handleReviewSubmit(e)}>
                  <div className="form-row-2">
                    <div className="field">
                      <label htmlFor="review-decision">Review Decision</label>
                      <select
                        id="review-decision"
                        value={reviewDecision}
                        onChange={(e) =>
                          setReviewDecision(
                            e.target.value as "approved" | "revision_requested" | "rejected"
                          )
                        }
                      >
                        <option value="approved">Approve Advisory Package</option>
                        <option value="revision_requested">Request Revision</option>
                        <option value="rejected">Reject Package</option>
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor="review-notes">Reviewer Notes (required)</label>
                      <input
                        id="review-notes"
                        type="text"
                        required
                        minLength={3}
                        placeholder="Document field verification / conditions..."
                        value={reviewNotes}
                        onChange={(e) => setReviewNotes(e.target.value)}
                      />
                    </div>
                  </div>
                  <div>
                    <button type="submit" className="btn-primary" disabled={isBusy}>
                      Submit Human Review Decision
                    </button>
                  </div>
                </form>
              )}
            </section>
          </>
        )}
      </section>
    </>
  );
}
