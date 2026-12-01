"""Traceable agentic response support workflow and synthetic demo GIS context builder."""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone

from services.api.app.schemas import (
    AccuracyEvaluationRecord,
    AdvisoryResponsePackage,
    AnalysisRunRecord,
    EvidenceSummary,
    FacilityRecord,
    GeoreferencedDetectionRecord,
    MediaAssetRecord,
    MissionContextUpsertRequest,
    MissionGeographicContext,
    PopulationZone,
    ResponsePlanOption,
    ResourceUnit,
    RoadSegment,
    WorkflowTraceStep,
)
from services.worker.georef import haversine_distance_m

ADVISORY_DISCLAIMER = (
    "ADVISORY ONLY — HYPOTHETICAL DECISION SUPPORT: This package does NOT certify route safety, "
    "bridge integrity, or emergency dispatch clearance. All recommendations require independent "
    "human verification and official field confirmation before action."
)


def build_synthetic_demo_context(
    mission_id: str,
    anchor_lat: float,
    anchor_lon: float,
    actor: str,
) -> MissionGeographicContext:
    """Create a clearly labeled synthetic GIS demo dataset anchored near the mission."""
    d_lat_150m = math.degrees(150.0 / 6_378_137.0)
    d_lon_180m = math.degrees(180.0 / (6_378_137.0 * max(0.1, math.cos(math.radians(anchor_lat)))))

    return MissionGeographicContext(
        mission_id=mission_id,
        is_synthetic_demo=True,
        context_label="SYNTHETIC HACKATHON DEMO CONTEXT — NOT REAL GIS DATA",
        roads=[
            RoadSegment(
                id="road-demo-1",
                name="Demo Corridor Alpha (Synthetic)",
                lat=round(anchor_lat + d_lat_150m * 0.4, 6),
                lon=round(anchor_lon - d_lon_180m * 0.3, 6),
                road_class="arterial",
                status_note="Synthetic demo road; passability unverified in field.",
            ),
            RoadSegment(
                id="road-demo-2",
                name="Demo Bypass Ridge (Synthetic)",
                lat=round(anchor_lat - d_lat_150m * 1.6, 6),
                lon=round(anchor_lon + d_lon_180m * 1.4, 6),
                road_class="secondary",
                status_note="Synthetic demo road; elevation/passability unverified.",
            ),
        ],
        facilities=[
            FacilityRecord(
                id="fac-demo-hosp",
                name="Demo District Clinic (Synthetic)",
                facility_type="hospital",
                lat=round(anchor_lat - d_lat_150m * 1.2, 6),
                lon=round(anchor_lon - d_lon_180m * 1.1, 6),
                capacity=40,
            ),
            FacilityRecord(
                id="fac-demo-shelter",
                name="Demo Community Shelter (Synthetic)",
                facility_type="shelter",
                lat=round(anchor_lat + d_lat_150m * 1.8, 6),
                lon=round(anchor_lon + d_lon_180m * 0.9, 6),
                capacity=180,
            ),
        ],
        population_zones=[
            PopulationZone(
                id="pop-demo-1",
                name="Demo Lowland Settlement (Synthetic)",
                lat=round(anchor_lat + d_lat_150m * 0.2, 6),
                lon=round(anchor_lon + d_lon_180m * 0.2, 6),
                estimated_population=320,
                radius_m=220.0,
            )
        ],
        resources=[
            ResourceUnit(
                id="res-demo-boat",
                name="Demo Inflatable Boat Team A (Synthetic)",
                resource_type="rescue_boat",
                quantity=2,
                lat=round(anchor_lat - d_lat_150m, 6),
                lon=round(anchor_lon - d_lon_180m, 6),
                availability="available",
            ),
            ResourceUnit(
                id="res-demo-uav",
                name="Demo Mapping UAV Team B (Synthetic)",
                resource_type="uav_team",
                quantity=1,
                lat=round(anchor_lat - d_lat_150m * 0.8, 6),
                lon=round(anchor_lon + d_lon_180m * 1.2, 6),
                availability="staged",
            ),
            ResourceUnit(
                id="res-demo-amb",
                name="Demo Ambulance Unit C (Synthetic)",
                resource_type="ambulance",
                quantity=2,
                lat=round(anchor_lat - d_lat_150m * 1.2, 6),
                lon=round(anchor_lon - d_lon_180m * 1.1, 6),
                availability="limited",
            ),
        ],
        updated_by=actor,
        updated_at_utc=datetime.now(timezone.utc),
    )


def context_from_upsert(
    mission_id: str,
    payload: MissionContextUpsertRequest,
    actor: str,
) -> MissionGeographicContext:
    """Construct a stored MissionGeographicContext from a validated API request."""
    return MissionGeographicContext(
        mission_id=mission_id,
        is_synthetic_demo=payload.is_synthetic_demo,
        context_label=payload.context_label.strip(),
        roads=payload.roads,
        facilities=payload.facilities,
        population_zones=payload.population_zones,
        resources=payload.resources,
        updated_by=actor,
        updated_at_utc=datetime.now(timezone.utc),
    )


def _proximity_matches(
    records: list[GeoreferencedDetectionRecord],
    context: MissionGeographicContext | None,
    threshold_m: float = 350.0,
) -> tuple[list[str], list[str], list[str]]:
    """Return (affected_roads, affected_pop_zones, nearby_facilities) within threshold_m."""
    if context is None:
        return [], [], []
    located = [r for r in records if r.location is not None]
    if not located:
        return [], [], []

    road_hits: list[str] = []
    for road in context.roads:
        min_d = min(
            haversine_distance_m(road.lat, road.lon, r.location.lat, r.location.lon)  # type: ignore[union-attr]
            for r in located
        )
        if min_d <= threshold_m:
            road_hits.append(
                f"{road.id}: {road.name} (~{min_d:.0f} m from detection; passability unverified)"
            )

    pop_hits: list[str] = []
    for zone in context.population_zones:
        min_d = min(
            haversine_distance_m(zone.lat, zone.lon, r.location.lat, r.location.lon)  # type: ignore[union-attr]
            for r in located
        )
        if min_d <= max(threshold_m, zone.radius_m):
            pop_hits.append(
                f"{zone.id}: {zone.name} (~{zone.estimated_population} est. residents, ~{min_d:.0f} m)"
            )

    fac_hits: list[str] = []
    for fac in context.facilities:
        min_d = min(
            haversine_distance_m(fac.lat, fac.lon, r.location.lat, r.location.lon)  # type: ignore[union-attr]
            for r in located
        )
        fac_hits.append(f"{fac.id}: {fac.name} ({fac.facility_type}, ~{min_d:.0f} m)")

    return road_hits, pop_hits, fac_hits


def _optional_gemini_synthesis(
    *,
    api_key: str,
    model_name: str,
    evidence_summary: EvidenceSummary,
    trace_findings: list[str],
) -> str | None:
    """Optionally synthesize a concise comparison note using Gemini when backend key is set."""
    from google import genai

    prompt = (
        "You are assisting a human emergency planner with strictly hypothetical, advisory-only "
        "observations. Never claim a route is safe. Given this verified evidence summary:\n"
        f"{evidence_summary.model_dump_json()}\n"
        f"Findings: {trace_findings}\n"
        "Provide 2 concise sentences summarizing key operational trade-offs and telemetry gaps."
    )
    client = genai.Client(api_key=api_key)
    interaction = client.interactions.create(
        model=model_name,
        input=prompt,
        store=False,
    )
    return interaction.output_text.strip() if interaction.output_text else None


def generate_advisory_response_package(
    *,
    mission_id: str,
    assets: list[MediaAssetRecord],
    analyses: list[tuple[MediaAssetRecord, AnalysisRunRecord]],
    georef_records: list[GeoreferencedDetectionRecord],
    context: MissionGeographicContext | None,
    latest_accuracy_eval: AccuracyEvaluationRecord | None,
    actor: str,
    gemini_api_key: str | None = None,
    gemini_model: str = "gemini-4-hydrogen",
) -> AdvisoryResponsePackage:
    """Execute the 4-step traceable workflow and produce comparative advisory options."""
    flood_obs = [
        obs
        for _, analysis in analyses
        for obs in analysis.damage_observations
        if obs.category == "flood_water_extent"
    ]
    person_dets = [r for r in georef_records if r.label == "person"]
    flood_dets = [r for r in georef_records if r.label in ("flooded_area", "damage_indicator")]
    located_dets = [r for r in georef_records if r.location is not None]
    uncalibrated_dets = [r for r in georef_records if r.location is None]

    evidence_summary = EvidenceSummary(
        total_assets=len(assets),
        analyzed_assets=len(analyses),
        total_detections=len(georef_records),
        georeferenced_detections=len(located_dets),
        uncalibrated_detections=len(uncalibrated_dets),
        flood_observations=len(flood_obs),
    )

    # Step 1: Evidence Aggregation
    step1_findings = [
        f"Analyzed {len(analyses)} of {len(assets)} uploaded media asset(s).",
        f"Recorded {len(georef_records)} detection(s): {len(person_dets)} person, {len(flood_dets)} flood/damage.",
        f"Georeferenced {len(located_dets)} detection(s); {len(uncalibrated_dets)} remain uncalibrated.",
    ]
    if not analyses:
        step1_findings.append("No analyzed media runs exist yet; evidence base is incomplete.")

    step1 = WorkflowTraceStep(
        step_number=1,
        step_name="Evidence Aggregation",
        status="completed" if analyses else "partial",
        inputs_used=[f"asset:{a.id}" for a in assets] or ["none"],
        findings=step1_findings,
        assumptions=[
            "Only stored model detections and rule-based flood heuristics are treated as observations.",
            "Model confidence scores are not equated with physical location accuracy.",
        ],
    )

    # Step 2: Spatial Exposure & Geographic Context Intersection
    road_hits, pop_hits, fac_hits = _proximity_matches(georef_records, context)
    step2_inputs = [f"georef_count:{len(located_dets)}"]
    step2_findings: list[str] = []
    if context is None:
        step2_findings.append(
            "No geographic context (roads, facilities, population, resources) loaded for this mission."
        )
    else:
        step2_inputs.append(
            f"context:{'synthetic_demo' if context.is_synthetic_demo else 'imported_gis'}"
        )
        if context.is_synthetic_demo:
            step2_findings.append(
                f"Context warning: {context.context_label} — do not use for real dispatch."
            )
        step2_findings.append(
            f"Roads near detections: {len(road_hits)} | Populated zones near detections: {len(pop_hits)} | Facilities: {len(fac_hits)}"
        )
        step2_findings.extend(road_hits[:3])
        step2_findings.extend(pop_hits[:3])

    step2 = WorkflowTraceStep(
        step_number=2,
        step_name="Spatial Exposure & Context Intersection",
        status="completed" if (context is not None and located_dets) else "partial",
        inputs_used=step2_inputs,
        findings=step2_findings,
        assumptions=[
            "Proximity checks use flat Haversine surface distance (<= 350 m) and do not verify road passability.",
            "Road segments near flood detections are flagged as unverified hazards, never marked safe.",
        ],
    )

    # Step 3: Hypothetical Plan Comparison
    available_resources = (
        [f"{r.id}: {r.name} ({r.resource_type} x{r.quantity}, {r.availability})" for r in context.resources]
        if context is not None
        else ["No resource inventory supplied."]
    )
    person_refs = [f"det:{r.detection_id}" for r in person_dets[:5]]
    flood_refs = [f"det:{r.detection_id}" for r in flood_dets[:5]] + [
        f"obs:{obs.id}" for obs in flood_obs[:3]
    ]
    facility_refs = [f"fac:{f.id}" for f in context.facilities[:3]] if context else []

    shared_uncertainty: list[str] = []
    if uncalibrated_dets:
        shared_uncertainty.append(
            f"{len(uncalibrated_dets)} detection(s) lack GNSS/altitude/focal calibration and are excluded from spatial routing."
        )
    if context is None:
        shared_uncertainty.append("Geographic context (roads/facilities/resources) is missing.")
    elif context.is_synthetic_demo:
        shared_uncertainty.append("Geographic context is synthetic demonstration data.")
    if latest_accuracy_eval is None:
        shared_uncertainty.append("Georeferencing positional error has not been measured against ground truth yet.")
    elif latest_accuracy_eval.meets_10m_target is False:
        shared_uncertainty.append(
            f"Measured mean positional error ({latest_accuracy_eval.mean_error_m} m) exceeds the 10 m target."
        )

    gemini_note: str | None = None
    generation_mode: str = "rule_based_workflow"
    if gemini_api_key and gemini_api_key.strip():
        try:
            gemini_note = _optional_gemini_synthesis(
                api_key=gemini_api_key.strip(),
                model_name=gemini_model,
                evidence_summary=evidence_summary,
                trace_findings=step1_findings + step2_findings,
            )
            if gemini_note:
                generation_mode = "hybrid_gemini_and_rules"
        except Exception:
            gemini_note = None

    options = [
        ResponsePlanOption(
            option_id="opt-a-triage",
            title="Option A (Hypothetical): Targeted Life-Safety & Welfare Check",
            strategy_focus="Prioritize populated zones and human detections nearest staging facilities.",
            priority_level="high" if (person_dets or pop_hits) else "medium",
            advisory_actions=[
                "Dispatch field verification teams only along locally confirmed access corridors toward priority zones.",
                "Coordinate staging with nearest listed medical/shelter facilities before mobilizing transport.",
                "Require radio/visual confirmation of water depth before any vehicle entry.",
            ],
            evidence_refs=person_refs + facility_refs or ["none (no person/facility links yet)"],
            matched_resources=available_resources[:2],
            tradeoffs=[
                "Fastest focus on potential human presence, but higher exposure to unmapped road flooding.",
                "Relies on timely accuracy of person detections and population zone estimates.",
            ],
            assumptions=[
                "Assumes staging facilities listed in context remain operational and reachable.",
                "Assumes detections reflect current conditions at time of review.",
            ],
            uncertainty_flags=list(shared_uncertainty),
        ),
        ResponsePlanOption(
            option_id="opt-b-corridor",
            title="Option B (Hypothetical): Corridor & Critical Facility Verification",
            strategy_focus="Verify access roads and flooded corridors before committing heavy rescue assets.",
            priority_level="medium",
            advisory_actions=[
                "Cross-check all roadways within 350 m of rule-based flood detections using local civil authorities.",
                "Stage shallow-water or multi-terrain units at verified high-ground depots.",
                "Update mission status before routing ambulances or supply trucks.",
            ],
            evidence_refs=flood_refs + [f"road:{r.id}" for r in (context.roads[:2] if context else [])]
            or ["none (no flood/road links yet)"],
            matched_resources=available_resources,
            tradeoffs=[
                "Reduces risk of stranding ambulances/heavy vehicles, at the cost of slower initial outreach.",
                "Depends on rule-based flood indicators that may over-flag shadows or wet roofs.",
            ],
            assumptions=[
                "Assumes secondary/elevated corridors exist beyond the analyzed camera footprint.",
            ],
            uncertainty_flags=list(shared_uncertainty),
        ),
        ResponsePlanOption(
            option_id="opt-c-recon",
            title="Option C (Hypothetical): Staged Reconnaissance & Calibration First",
            strategy_focus="Close telemetry, vision, and ground-truth accuracy gaps before dispatch.",
            priority_level="reconnaissance_first"
            if (len(located_dets) == 0 or len(uncalibrated_dets) > 0)
            else "medium",
            advisory_actions=[
                "Re-fly or ingest calibrated UAV/satellite imagery with complete GNSS, altitude AGL, and IMU orientation.",
                "Collect at least 1–3 ground-truth checkpoints to verify <= 10 m positional error.",
                "Import authoritative local GIS layers (roads, hospitals, shelters) to replace any demo/missing context.",
            ],
            evidence_refs=[f"asset:{a.id}" for a in assets[:4]] or ["none"],
            matched_resources=[r for r in available_resources if "uav" in r.lower()]
            or available_resources[:1],
            tradeoffs=[
                "Minimizes decisions on uncalibrated or synthetic data, but delays immediate field mobilization.",
            ],
            assumptions=[
                "Assumes an additional reconnaissance pass or authoritative GIS import is feasible.",
            ],
            uncertainty_flags=list(shared_uncertainty)
            + (["Gemini synthesis note: " + gemini_note] if gemini_note else []),
        ),
    ]

    step3 = WorkflowTraceStep(
        step_number=3,
        step_name="Hypothetical Plan Comparison",
        status="completed",
        inputs_used=["step1_evidence", "step2_context_intersection"],
        findings=[
            f"Generated {len(options)} comparative hypothetical options ({generation_mode}).",
            "Every option lists supporting evidence IDs, resource matches, trade-offs, and assumptions.",
        ],
        assumptions=[
            "All options are non-binding proposals for human comparison and cannot authorize dispatch.",
        ],
    )

    # Step 4: Uncertainty & Mandatory Human Review Gate
    step4_findings = list(shared_uncertainty) or [
        "All detections are georeferenced with authoritative context and measured <= 10 m checkpoint error."
    ]
    step4_findings.append("Package initialized in 'pending_human_review' state; human sign-off required.")

    step4 = WorkflowTraceStep(
        step_number=4,
        step_name="Uncertainty & Human Review Gate",
        status="completed",
        inputs_used=[
            f"accuracy_eval:{latest_accuracy_eval.id if latest_accuracy_eval else 'none'}",
            "human_review_policy",
        ],
        findings=step4_findings,
        assumptions=[
            "A qualified reviewer/admin must explicitly approve, request revision, or reject before operational use.",
        ],
    )

    return AdvisoryResponsePackage(
        id=str(uuid.uuid4()),
        mission_id=mission_id,
        advisory_disclaimer=ADVISORY_DISCLAIMER,
        generation_mode=generation_mode,  # type: ignore[arg-type]
        context_is_synthetic=context.is_synthetic_demo if context is not None else False,
        evidence_summary=evidence_summary,
        workflow_trace=[step1, step2, step3, step4],
        options=options,
        review_status="pending_human_review",
        reviewed_by=None,
        review_notes=None,
        reviewed_at_utc=None,
        created_by=actor,
        created_at_utc=datetime.now(timezone.utc),
    )
