"""Worker status and Stage 5 capability reporting."""

from dataclasses import dataclass


@dataclass(frozen=True)
class WorkerStatus:
    """Represents the runtime readiness of the processing worker."""

    ready: bool
    active_stage: int
    supported_pipelines: tuple[str, ...]


def get_worker_status() -> WorkerStatus:
    """Return honest worker readiness for Stage 5 (full analysis + advisory planning)."""
    return WorkerStatus(
        ready=True,
        active_stage=6,
        supported_pipelines=(
            "upload_magic_byte_validation",
            "metadata_completeness_check",
            "exif_extraction",
            "opencv_hog_pedestrian_detection",
            "rule_based_flood_extent",
            "annotated_png_mp4_rendering",
            "pinhole_gnss_georeferencing",
            "haversine_ground_truth_evaluation",
            "geojson_csv_export",
            "traceable_advisory_response_workflow",
        ),
    )
