"""Pydantic schemas aligned with packages/contracts/."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

UserRole = Literal["operator", "reviewer", "admin"]
SourceType = Literal["uav", "satellite"]
MediaKind = Literal["image", "video"]
MetadataStatus = Literal["complete", "partial", "missing"]
DetectionMethod = Literal["model", "rule_based"]
TargetClass = Literal["person", "vehicle", "building", "flooded_area", "damage_indicator", "other"]
GeorefStatus = Literal["georeferenced", "partial_orientation", "uncalibrated"]
FacilityType = Literal["hospital", "shelter", "command_post", "depot"]
ResourceType = Literal["rescue_boat", "ambulance", "uav_team", "medical_kit", "engineering_crew"]
ReviewStatus = Literal["pending_human_review", "approved", "revision_requested", "rejected"]


class HealthResponse(BaseModel):
    """Service health payload."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok", "degraded"]
    service: str
    version: str
    stage: int = Field(ge=1)
    worker_ready: bool
    timestamp_utc: datetime


class CapabilityItem(BaseModel):
    """Describes whether an application stage capability is implemented."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    stage: int = Field(ge=1)
    implemented: bool
    mode: Literal["live", "planned"]
    notes: str


class CapabilitiesResponse(BaseModel):
    """Lists all planned and implemented capabilities across build stages."""

    model_config = ConfigDict(extra="forbid")

    current_stage: int = Field(ge=1)
    capabilities: list[CapabilityItem]


class LoginRequest(BaseModel):
    """Credentials payload for token authentication."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=4, max_length=128)


class RegisterRequest(BaseModel):
    """Self-registration payload (admin role cannot be self-assigned)."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(
        min_length=3,
        max_length=32,
        pattern=r"^[A-Za-z0-9_.-]+$",
    )
    display_name: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=8, max_length=128)
    role: Literal["operator", "reviewer"] = "operator"


class SessionUser(BaseModel):
    """Authenticated user identity."""

    model_config = ConfigDict(extra="forbid")

    username: str
    role: UserRole
    display_name: str


class LoginResponse(BaseModel):
    """Issued bearer session token and user profile."""

    model_config = ConfigDict(extra="forbid")

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_at_utc: datetime
    user: SessionUser


class GnssFix(BaseModel):
    """Observed GNSS coordinate metadata without fabricated defaults."""

    model_config = ConfigDict(extra="forbid")

    lat: float = Field(ge=-90.0, le=90.0)
    lon: float = Field(ge=-180.0, le=180.0)
    altitude_m: float | None = Field(default=None, ge=-500.0, le=100000.0)
    horizontal_accuracy_m: float | None = Field(default=None, ge=0.0, le=50000.0)


class CameraOrientation(BaseModel):
    """Camera attitude angles in degrees."""

    model_config = ConfigDict(extra="forbid")

    yaw_deg: float | None = Field(default=None, ge=-360.0, le=360.0)
    pitch_deg: float | None = Field(default=None, ge=-180.0, le=180.0)
    roll_deg: float | None = Field(default=None, ge=-180.0, le=180.0)


class CameraIntrinsics(BaseModel):
    """Camera optical calibration parameters."""

    model_config = ConfigDict(extra="forbid")

    focal_length_px: float | None = Field(default=None, gt=0.0, le=1000000.0)
    sensor_width_mm: float | None = Field(default=None, gt=0.0, le=1000.0)
    principal_point_x: float | None = Field(default=None, ge=0.0, le=100000.0)
    principal_point_y: float | None = Field(default=None, ge=0.0, le=100000.0)


class MediaMetadataInput(BaseModel):
    """Client-supplied telemetry and camera metadata (optional fields stay None if absent)."""

    model_config = ConfigDict(extra="forbid")

    source_type: SourceType = "uav"
    captured_at_utc: datetime | None = None
    gnss: GnssFix | None = None
    orientation: CameraOrientation | None = None
    intrinsics: CameraIntrinsics | None = None


class MediaMetadata(BaseModel):
    """Stored media metadata with explicit missing-field reporting."""

    model_config = ConfigDict(extra="forbid")

    source_type: SourceType
    captured_at_utc: datetime | None
    gnss: GnssFix | None
    orientation: CameraOrientation | None
    intrinsics: CameraIntrinsics | None
    missing_fields: list[str]
    metadata_status: MetadataStatus


class MissionCreateRequest(BaseModel):
    """Request body to register a disaster assessment mission."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=3, max_length=120)
    disaster_type: str = Field(min_length=2, max_length=60)
    region_label: str = Field(min_length=2, max_length=120)


class MissionRecord(BaseModel):
    """Persisted mission metadata."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    disaster_type: str
    region_label: str
    created_by: str
    created_at_utc: datetime
    asset_count: int = Field(ge=0)


class MediaAssetRecord(BaseModel):
    """Validated and stored satellite/UAV media asset record."""

    model_config = ConfigDict(extra="forbid")

    id: str
    mission_id: str
    original_filename: str
    media_kind: MediaKind
    content_type: str
    size_bytes: int = Field(ge=1)
    sha256: str
    metadata: MediaMetadata
    uploaded_by: str
    created_at_utc: datetime


class AuditEventRecord(BaseModel):
    """Security and access audit log entry."""

    model_config = ConfigDict(extra="forbid")

    id: int
    actor: str
    role: str
    action: str
    resource_type: str
    resource_id: str
    outcome: Literal["success", "denied", "error"]
    details: str
    timestamp_utc: datetime


class BoundingBoxPx(BaseModel):
    """Axis-aligned pixel bounding box inside an analyzed frame."""

    model_config = ConfigDict(extra="forbid")

    x_min: float = Field(ge=0.0)
    y_min: float = Field(ge=0.0)
    x_max: float = Field(ge=0.0)
    y_max: float = Field(ge=0.0)


class DetectionRecord(BaseModel):
    """Single model-backed or rule-based detection record."""

    model_config = ConfigDict(extra="forbid")

    id: str
    frame_index: int = Field(ge=0)
    timestamp_sec: float = Field(ge=0.0)
    label: TargetClass
    raw_label: str
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    method: DetectionMethod
    model_name: str
    bbox_px: BoundingBoxPx
    notes: str


class DamageObservation(BaseModel):
    """Visible flood or damage observation for a frame."""

    model_config = ConfigDict(extra="forbid")

    id: str
    frame_index: int = Field(ge=0)
    category: Literal["flood_water_extent", "structural_damage", "road_obstruction", "other"]
    severity: Literal["low", "moderate", "severe", "unknown"]
    coverage_ratio: float | None = Field(default=None, ge=0.0, le=1.0)
    method: DetectionMethod
    description: str


class AnalysisRequest(BaseModel):
    """Optional parameters controlling video frame sampling."""

    model_config = ConfigDict(extra="forbid")

    frame_stride: int = Field(default=10, ge=1, le=300)
    max_frames: int = Field(default=24, ge=1, le=120)


class AnalysisRunRecord(BaseModel):
    """Stored Stage 3 analysis output and annotated artifact metadata."""

    model_config = ConfigDict(extra="forbid")

    id: str
    asset_id: str
    mission_id: str
    detector_backend: str
    supported_classes: list[str]
    unsupported_classes: list[str]
    model_limits: list[str]
    frames_processed: int = Field(ge=1)
    total_frames_sampled: int = Field(ge=1)
    frame_width_px: int = Field(ge=1)
    frame_height_px: int = Field(ge=1)
    annotated_media_kind: MediaKind
    annotated_content_type: str
    exif_summary: dict[str, str | float | None]
    detections: list[DetectionRecord]
    damage_observations: list[DamageObservation]
    created_by: str
    created_at_utc: datetime


class GeoPoint(BaseModel):
    """WGS84 geographic coordinate."""

    model_config = ConfigDict(extra="forbid")

    lat: float = Field(ge=-90.0, le=90.0)
    lon: float = Field(ge=-180.0, le=180.0)


class GeoreferencedDetectionRecord(BaseModel):
    """Detection paired with estimated WGS84 coordinates and uncertainty (or missing-telemetry reason)."""

    model_config = ConfigDict(extra="forbid")

    detection_id: str
    asset_id: str
    analysis_id: str
    frame_index: int = Field(ge=0)
    timestamp_sec: float = Field(ge=0.0)
    label: TargetClass
    method: DetectionMethod
    model_name: str
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    georef_status: GeorefStatus
    location: GeoPoint | None
    uncertainty_m: float | None = Field(default=None, ge=0.0)
    missing_telemetry: list[str]
    projection_notes: str


class GroundTruthPointInput(BaseModel):
    """User-provided ground-truth checkpoint for positional error evaluation."""

    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=60)
    detection_id: str | None = None
    true_lat: float = Field(ge=-90.0, le=90.0)
    true_lon: float = Field(ge=-180.0, le=180.0)


class AccuracyEvaluationRequest(BaseModel):
    """Batch of ground-truth checkpoints to evaluate against georeferenced detections."""

    model_config = ConfigDict(extra="forbid")

    points: list[GroundTruthPointInput] = Field(min_length=1, max_length=200)


class GroundTruthMatchResult(BaseModel):
    """Measured positional error between a predicted detection and ground truth."""

    model_config = ConfigDict(extra="forbid")

    label: str
    detection_id: str
    predicted_lat: float
    predicted_lon: float
    true_lat: float
    true_lon: float
    error_m: float = Field(ge=0.0)
    within_target_10m: bool


class AccuracyEvaluationRecord(BaseModel):
    """Measured positional accuracy evaluation summary."""

    model_config = ConfigDict(extra="forbid")

    id: str
    mission_id: str
    evaluated_count: int = Field(ge=0)
    target_threshold_m: float = 10.0
    mean_error_m: float | None
    max_error_m: float | None
    rmse_m: float | None
    meets_10m_target: bool | None
    matches: list[GroundTruthMatchResult]
    notes: str
    created_by: str
    created_at_utc: datetime


class MissionGeospatialSummary(BaseModel):
    """Aggregated Stage 4 geospatial findings and latest ground-truth accuracy check."""

    model_config = ConfigDict(extra="forbid")

    mission_id: str
    total_detections: int = Field(ge=0)
    georeferenced_count: int = Field(ge=0)
    uncalibrated_count: int = Field(ge=0)
    records: list[GeoreferencedDetectionRecord]
    latest_accuracy_eval: AccuracyEvaluationRecord | None


class RoadSegment(BaseModel):
    """Roadway corridor reference point."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    lat: float = Field(ge=-90.0, le=90.0)
    lon: float = Field(ge=-180.0, le=180.0)
    road_class: str = Field(min_length=1, max_length=60)
    status_note: str = Field(default="Unverified", max_length=200)


class FacilityRecord(BaseModel):
    """Critical facility such as hospital, shelter, command post, or depot."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    facility_type: FacilityType
    lat: float = Field(ge=-90.0, le=90.0)
    lon: float = Field(ge=-180.0, le=180.0)
    capacity: int = Field(ge=0)


class PopulationZone(BaseModel):
    """Estimated population cluster in the mission area."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    lat: float = Field(ge=-90.0, le=90.0)
    lon: float = Field(ge=-180.0, le=180.0)
    estimated_population: int = Field(ge=0)
    radius_m: float = Field(gt=0.0, le=100000.0)


class ResourceUnit(BaseModel):
    """Available response team or equipment unit."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    resource_type: ResourceType
    quantity: int = Field(ge=0)
    lat: float = Field(ge=-90.0, le=90.0)
    lon: float = Field(ge=-180.0, le=180.0)
    availability: Literal["available", "staged", "limited"]


class MissionContextUpsertRequest(BaseModel):
    """Geographic context input for a mission (roads, facilities, population, resources)."""

    model_config = ConfigDict(extra="forbid")

    is_synthetic_demo: bool = False
    context_label: str = Field(min_length=2, max_length=160)
    roads: list[RoadSegment] = Field(default_factory=list, max_length=200)
    facilities: list[FacilityRecord] = Field(default_factory=list, max_length=200)
    population_zones: list[PopulationZone] = Field(default_factory=list, max_length=200)
    resources: list[ResourceUnit] = Field(default_factory=list, max_length=200)


class MissionGeographicContext(BaseModel):
    """Stored geographic context for a mission."""

    model_config = ConfigDict(extra="forbid")

    mission_id: str
    is_synthetic_demo: bool
    context_label: str
    roads: list[RoadSegment]
    facilities: list[FacilityRecord]
    population_zones: list[PopulationZone]
    resources: list[ResourceUnit]
    updated_by: str
    updated_at_utc: datetime


class WorkflowTraceStep(BaseModel):
    """Single auditable step in the Stage 5 assessment workflow."""

    model_config = ConfigDict(extra="forbid")

    step_number: int = Field(ge=1)
    step_name: str
    status: Literal["completed", "partial"]
    inputs_used: list[str]
    findings: list[str]
    assumptions: list[str]


class ResponsePlanOption(BaseModel):
    """Single hypothetical advisory response option for human comparison."""

    model_config = ConfigDict(extra="forbid")

    option_id: str
    title: str
    strategy_focus: str
    priority_level: Literal["high", "medium", "reconnaissance_first"]
    advisory_actions: list[str]
    evidence_refs: list[str]
    matched_resources: list[str]
    tradeoffs: list[str]
    assumptions: list[str]
    uncertainty_flags: list[str]


class EvidenceSummary(BaseModel):
    """Summary of mission media and geospatial evidence feeding the planner."""

    model_config = ConfigDict(extra="forbid")

    total_assets: int = Field(ge=0)
    analyzed_assets: int = Field(ge=0)
    total_detections: int = Field(ge=0)
    georeferenced_detections: int = Field(ge=0)
    uncalibrated_detections: int = Field(ge=0)
    flood_observations: int = Field(ge=0)


class AdvisoryResponsePackage(BaseModel):
    """Traceable, advisory-only response package requiring human review."""

    model_config = ConfigDict(extra="forbid")

    id: str
    mission_id: str
    advisory_disclaimer: str
    generation_mode: Literal["rule_based_workflow", "hybrid_gemini_and_rules"]
    context_is_synthetic: bool
    evidence_summary: EvidenceSummary
    workflow_trace: list[WorkflowTraceStep]
    options: list[ResponsePlanOption]
    review_status: ReviewStatus
    reviewed_by: str | None = None
    review_notes: str | None = None
    reviewed_at_utc: datetime | None = None
    created_by: str
    created_at_utc: datetime


class HumanReviewRequest(BaseModel):
    """Reviewer decision on an advisory response package."""

    model_config = ConfigDict(extra="forbid")

    decision: Literal["approved", "revision_requested", "rejected"]
    review_notes: str = Field(min_length=3, max_length=500)
