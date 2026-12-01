export type HealthStatus = "ok" | "degraded";

export interface HealthResponse {
  status: HealthStatus;
  service: string;
  version: string;
  stage: number;
  worker_ready: boolean;
  timestamp_utc: string;
}

export type CapabilityMode = "live" | "planned";

export interface CapabilityItem {
  id: string;
  name: string;
  stage: number;
  implemented: boolean;
  mode: CapabilityMode;
  notes: string;
}

export interface CapabilitiesResponse {
  current_stage: number;
  capabilities: CapabilityItem[];
}

export type UserRole = "operator" | "reviewer" | "admin";

export interface SessionUser {
  username: string;
  role: UserRole;
  display_name: string;
}

export interface RegisterRequest {
  username: string;
  display_name: string;
  password: string;
  role: "operator" | "reviewer";
}

export interface LoginResponse {
  access_token: string;
  token_type: "bearer";
  expires_at_utc: string;
  user: SessionUser;
}

export type SourceType = "uav" | "satellite";
export type MediaKind = "image" | "video";
export type MetadataStatus = "complete" | "partial" | "missing";

export interface GnssFix {
  lat: number;
  lon: number;
  altitude_m?: number | null;
  horizontal_accuracy_m?: number | null;
}

export interface CameraOrientation {
  yaw_deg?: number | null;
  pitch_deg?: number | null;
  roll_deg?: number | null;
}

export interface CameraIntrinsics {
  focal_length_px?: number | null;
  sensor_width_mm?: number | null;
  principal_point_x?: number | null;
  principal_point_y?: number | null;
}

export interface MediaMetadata {
  source_type: SourceType;
  captured_at_utc: string | null;
  gnss: GnssFix | null;
  orientation: CameraOrientation | null;
  intrinsics: CameraIntrinsics | null;
  missing_fields: string[];
  metadata_status: MetadataStatus;
}

export interface MissionCreateRequest {
  name: string;
  disaster_type: string;
  region_label: string;
}

export interface MissionRecord {
  id: string;
  name: string;
  disaster_type: string;
  region_label: string;
  created_by: string;
  created_at_utc: string;
  asset_count: number;
}

export interface MediaAssetRecord {
  id: string;
  mission_id: string;
  original_filename: string;
  media_kind: MediaKind;
  content_type: string;
  size_bytes: number;
  sha256: string;
  metadata: MediaMetadata;
  uploaded_by: string;
  created_at_utc: string;
}

export interface AuditEventRecord {
  id: number;
  actor: string;
  role: string;
  action: string;
  resource_type: string;
  resource_id: string;
  outcome: "success" | "denied" | "error";
  details: string;
  timestamp_utc: string;
}

export type DetectionMethod = "model" | "rule_based";
export type TargetClass =
  | "person"
  | "vehicle"
  | "building"
  | "flooded_area"
  | "damage_indicator"
  | "other";

export interface BoundingBoxPx {
  x_min: number;
  y_min: number;
  x_max: number;
  y_max: number;
}

export interface DetectionRecord {
  id: string;
  frame_index: number;
  timestamp_sec: number;
  label: TargetClass;
  raw_label: string;
  confidence: number | null;
  method: DetectionMethod;
  model_name: string;
  bbox_px: BoundingBoxPx;
  notes: string;
}

export interface DamageObservation {
  id: string;
  frame_index: number;
  category: "flood_water_extent" | "structural_damage" | "road_obstruction" | "other";
  severity: "low" | "moderate" | "severe" | "unknown";
  coverage_ratio: number | null;
  method: DetectionMethod;
  description: string;
}

export interface AnalysisRunRecord {
  id: string;
  asset_id: string;
  mission_id: string;
  detector_backend: string;
  supported_classes: string[];
  unsupported_classes: string[];
  model_limits: string[];
  frames_processed: number;
  total_frames_sampled: number;
  frame_width_px: number;
  frame_height_px: number;
  annotated_media_kind: MediaKind;
  annotated_content_type: string;
  exif_summary: Record<string, string | number | null>;
  detections: DetectionRecord[];
  damage_observations: DamageObservation[];
  created_by: string;
  created_at_utc: string;
}

export type GeorefStatus = "georeferenced" | "partial_orientation" | "uncalibrated";

export interface GeoPoint {
  lat: number;
  lon: number;
}

export interface GeoreferencedDetectionRecord {
  detection_id: string;
  asset_id: string;
  analysis_id: string;
  frame_index: number;
  timestamp_sec: number;
  label: TargetClass;
  method: DetectionMethod;
  model_name: string;
  confidence: number | null;
  georef_status: GeorefStatus;
  location: GeoPoint | null;
  uncertainty_m: number | null;
  missing_telemetry: string[];
  projection_notes: string;
}

export interface GroundTruthPointInput {
  label: string;
  detection_id?: string | null;
  true_lat: number;
  true_lon: number;
}

export interface GroundTruthMatchResult {
  label: string;
  detection_id: string;
  predicted_lat: number;
  predicted_lon: number;
  true_lat: number;
  true_lon: number;
  error_m: number;
  within_target_10m: boolean;
}

export interface AccuracyEvaluationRecord {
  id: string;
  mission_id: string;
  evaluated_count: number;
  target_threshold_m: number;
  mean_error_m: number | null;
  max_error_m: number | null;
  rmse_m: number | null;
  meets_10m_target: boolean | null;
  matches: GroundTruthMatchResult[];
  notes: string;
  created_by: string;
  created_at_utc: string;
}

export interface MissionGeospatialSummary {
  mission_id: string;
  total_detections: number;
  georeferenced_count: number;
  uncalibrated_count: number;
  records: GeoreferencedDetectionRecord[];
  latest_accuracy_eval: AccuracyEvaluationRecord | null;
}

export type FacilityType = "hospital" | "shelter" | "command_post" | "depot";
export type ResourceType =
  | "rescue_boat"
  | "ambulance"
  | "uav_team"
  | "medical_kit"
  | "engineering_crew";
export type ReviewStatus =
  | "pending_human_review"
  | "approved"
  | "revision_requested"
  | "rejected";

export interface RoadSegment {
  id: string;
  name: string;
  lat: number;
  lon: number;
  road_class: string;
  status_note: string;
}

export interface FacilityRecord {
  id: string;
  name: string;
  facility_type: FacilityType;
  lat: number;
  lon: number;
  capacity: number;
}

export interface PopulationZone {
  id: string;
  name: string;
  lat: number;
  lon: number;
  estimated_population: number;
  radius_m: number;
}

export interface ResourceUnit {
  id: string;
  name: string;
  resource_type: ResourceType;
  quantity: number;
  lat: number;
  lon: number;
  availability: "available" | "staged" | "limited";
}

export interface MissionGeographicContext {
  mission_id: string;
  is_synthetic_demo: boolean;
  context_label: string;
  roads: RoadSegment[];
  facilities: FacilityRecord[];
  population_zones: PopulationZone[];
  resources: ResourceUnit[];
  updated_by: string;
  updated_at_utc: string;
}

export interface WorkflowTraceStep {
  step_number: number;
  step_name: string;
  status: "completed" | "partial";
  inputs_used: string[];
  findings: string[];
  assumptions: string[];
}

export interface ResponsePlanOption {
  option_id: string;
  title: string;
  strategy_focus: string;
  priority_level: "high" | "medium" | "reconnaissance_first";
  advisory_actions: string[];
  evidence_refs: string[];
  matched_resources: string[];
  tradeoffs: string[];
  assumptions: string[];
  uncertainty_flags: string[];
}

export interface EvidenceSummary {
  total_assets: number;
  analyzed_assets: number;
  total_detections: number;
  georeferenced_detections: number;
  uncalibrated_detections: number;
  flood_observations: number;
}

export interface AdvisoryResponsePackage {
  id: string;
  mission_id: string;
  advisory_disclaimer: string;
  generation_mode: "rule_based_workflow" | "hybrid_gemini_and_rules";
  context_is_synthetic: boolean;
  evidence_summary: EvidenceSummary;
  workflow_trace: WorkflowTraceStep[];
  options: ResponsePlanOption[];
  review_status: ReviewStatus;
  reviewed_by: string | null;
  review_notes: string | null;
  reviewed_at_utc: string | null;
  created_by: string;
  created_at_utc: string;
}
