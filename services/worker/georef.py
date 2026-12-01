"""Georeferencing, ground-truth error evaluation, and GeoJSON/CSV export helpers."""

from __future__ import annotations

import csv
import io
import json
import math
from typing import Iterable

from services.api.app.schemas import (
    AnalysisRunRecord,
    DetectionRecord,
    GeoPoint,
    GeoreferencedDetectionRecord,
    GeorefStatus,
    GroundTruthMatchResult,
    GroundTruthPointInput,
    MediaAssetRecord,
)

_EARTH_RADIUS_M = 6_378_137.0


def haversine_distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in meters between two WGS84 points."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * (math.sin(d_lambda / 2.0) ** 2)
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return _EARTH_RADIUS_M * c


def _resolve_gnss(
    asset: MediaAssetRecord,
    analysis: AnalysisRunRecord,
) -> tuple[float | None, float | None, float | None, float | None, str]:
    """Return (lat, lon, alt_m, horizontal_acc_m, source_label) without inventing values."""
    gnss = asset.metadata.gnss
    if gnss is not None:
        return (
            gnss.lat,
            gnss.lon,
            gnss.altitude_m,
            gnss.horizontal_accuracy_m,
            "uploaded_gnss",
        )

    exif = analysis.exif_summary
    exif_lat = exif.get("exif_lat")
    exif_lon = exif.get("exif_lon")
    exif_alt = exif.get("exif_altitude_m")
    if isinstance(exif_lat, (int, float)) and isinstance(exif_lon, (int, float)):
        alt_val = float(exif_alt) if isinstance(exif_alt, (int, float)) else None
        return float(exif_lat), float(exif_lon), alt_val, None, "exif_gps"

    return None, None, None, None, "missing"


def georeference_detection(
    detection: DetectionRecord,
    asset: MediaAssetRecord,
    analysis: AnalysisRunRecord,
) -> GeoreferencedDetectionRecord:
    """Project a pixel bounding-box center onto a local flat ground plane in WGS84."""
    lat0, lon0, alt_m, horiz_acc_m, gnss_source = _resolve_gnss(asset, analysis)
    intrinsics = asset.metadata.intrinsics
    orientation = asset.metadata.orientation

    missing: list[str] = []
    if lat0 is None or lon0 is None:
        missing.append("gnss.lat/lon")
    if alt_m is None or alt_m <= 0.0:
        missing.append("gnss.altitude_m (>0m AGL required)")
    if intrinsics is None or intrinsics.focal_length_px is None:
        missing.append("intrinsics.focal_length_px")

    if missing:
        return GeoreferencedDetectionRecord(
            detection_id=detection.id,
            asset_id=asset.id,
            analysis_id=analysis.id,
            frame_index=detection.frame_index,
            timestamp_sec=detection.timestamp_sec,
            label=detection.label,
            method=detection.method,
            model_name=detection.model_name,
            confidence=detection.confidence,
            georef_status="uncalibrated",
            location=None,
            uncertainty_m=None,
            missing_telemetry=missing,
            projection_notes=(
                "Cannot estimate ground coordinates without GNSS position, positive altitude AGL, "
                "and focal length calibration."
            ),
        )

    assert lat0 is not None and lon0 is not None and alt_m is not None
    assert intrinsics is not None and intrinsics.focal_length_px is not None

    focal_px = float(intrinsics.focal_length_px)
    cx = (
        float(intrinsics.principal_point_x)
        if intrinsics.principal_point_x is not None
        else analysis.frame_width_px / 2.0
    )
    cy = (
        float(intrinsics.principal_point_y)
        if intrinsics.principal_point_y is not None
        else analysis.frame_height_px / 2.0
    )

    u = (detection.bbox_px.x_min + detection.bbox_px.x_max) / 2.0
    v = (detection.bbox_px.y_min + detection.bbox_px.y_max) / 2.0
    x_cam = (u - cx) / focal_px
    y_cam = (v - cy) / focal_px
    z_cam = 1.0

    has_orientation = (
        orientation is not None
        and orientation.pitch_deg is not None
        and orientation.yaw_deg is not None
    )
    if has_orientation:
        assert orientation is not None
        yaw_deg = float(orientation.yaw_deg or 0.0)
        pitch_deg = float(orientation.pitch_deg if orientation.pitch_deg is not None else -90.0)
        roll_deg = float(orientation.roll_deg or 0.0)
        georef_status: GeorefStatus = "georeferenced"
        orientation_note = f"full orientation (yaw={yaw_deg}°, pitch={pitch_deg}°, roll={roll_deg}°)"
    else:
        yaw_deg = float(orientation.yaw_deg) if orientation and orientation.yaw_deg is not None else 0.0
        pitch_deg = (
            float(orientation.pitch_deg) if orientation and orientation.pitch_deg is not None else -90.0
        )
        roll_deg = float(orientation.roll_deg) if orientation and orientation.roll_deg is not None else 0.0
        georef_status = "partial_orientation"
        missing.append("orientation (assumed nadir pitch=-90°, yaw=0°)")
        orientation_note = "partial orientation; defaulted missing attitude angles to nadir"

    roll_rad = math.radians(roll_deg)
    xr = x_cam * math.cos(roll_rad) - y_cam * math.sin(roll_rad)
    yr = x_cam * math.sin(roll_rad) + y_cam * math.cos(roll_rad)
    zr = z_cam

    # alpha = 0 when pitch_deg == -90 (nadir); positive alpha tilts optical axis toward North
    alpha_rad = math.radians(90.0 + pitch_deg)
    east_b = xr
    north_b = -yr * math.cos(alpha_rad) + zr * math.sin(alpha_rad)
    up_b = -yr * math.sin(alpha_rad) - zr * math.cos(alpha_rad)

    if up_b >= -0.05:
        return GeoreferencedDetectionRecord(
            detection_id=detection.id,
            asset_id=asset.id,
            analysis_id=analysis.id,
            frame_index=detection.frame_index,
            timestamp_sec=detection.timestamp_sec,
            label=detection.label,
            method=detection.method,
            model_name=detection.model_name,
            confidence=detection.confidence,
            georef_status="uncalibrated",
            location=None,
            uncertainty_m=None,
            missing_telemetry=missing,
            projection_notes=(
                "Camera ray points near or above the horizon (flat-ground intersection invalid)."
            ),
        )

    scale = alt_m / (-up_b)
    yaw_rad = math.radians(yaw_deg)
    d_east_m = (east_b * math.cos(yaw_rad) + north_b * math.sin(yaw_rad)) * scale
    d_north_m = (-east_b * math.sin(yaw_rad) + north_b * math.cos(yaw_rad)) * scale

    cos_lat = max(0.05, math.cos(math.radians(lat0)))
    pred_lat = round(lat0 + math.degrees(d_north_m / _EARTH_RADIUS_M), 7)
    pred_lon = round(lon0 + math.degrees(d_east_m / (_EARTH_RADIUS_M * cos_lat)), 7)

    # Combine GNSS horizontal accuracy, attitude jitter (2° or 10° if unmeasured), and bbox span
    slant_range_m = math.hypot(scale * math.hypot(east_b, north_b), alt_m)
    gnss_sigma = float(horiz_acc_m) if horiz_acc_m is not None else 5.0
    angle_sigma_deg = 2.0 if georef_status == "georeferenced" else 10.0
    attitude_sigma_m = slant_range_m * math.radians(angle_sigma_deg)
    bbox_radius_px = 0.5 * max(
        detection.bbox_px.x_max - detection.bbox_px.x_min,
        detection.bbox_px.y_max - detection.bbox_px.y_min,
    )
    footprint_sigma_m = (bbox_radius_px / focal_px) * slant_range_m * 0.25
    total_uncertainty_m = round(
        math.hypot(gnss_sigma, attitude_sigma_m) + footprint_sigma_m,
        2,
    )

    notes = (
        f"Projected via {gnss_source} + {orientation_note}; "
        f"GNSS σ={gnss_sigma:.1f}m{' (default conservative estimate)' if horiz_acc_m is None else ''}."
    )
    return GeoreferencedDetectionRecord(
        detection_id=detection.id,
        asset_id=asset.id,
        analysis_id=analysis.id,
        frame_index=detection.frame_index,
        timestamp_sec=detection.timestamp_sec,
        label=detection.label,
        method=detection.method,
        model_name=detection.model_name,
        confidence=detection.confidence,
        georef_status=georef_status,
        location=GeoPoint(lat=pred_lat, lon=pred_lon),
        uncertainty_m=total_uncertainty_m,
        missing_telemetry=missing,
        projection_notes=notes,
    )


def evaluate_against_ground_truth(
    georef_records: Iterable[GeoreferencedDetectionRecord],
    ground_truth_points: list[GroundTruthPointInput],
) -> tuple[list[GroundTruthMatchResult], float | None, float | None, float | None, bool | None, str]:
    """Measure positional errors against user-supplied ground-truth coordinates."""
    located = [r for r in georef_records if r.location is not None]
    if not located:
        return (
            [],
            None,
            None,
            None,
            None,
            "No georeferenced detections available to evaluate against ground truth.",
        )

    by_id = {r.detection_id: r for r in located}
    matches: list[GroundTruthMatchResult] = []
    unmatched = 0

    for gt in ground_truth_points:
        target: GeoreferencedDetectionRecord | None = None
        if gt.detection_id and gt.detection_id in by_id:
            target = by_id[gt.detection_id]
        else:
            candidates = [r for r in located if r.label == gt.label] or located
            target = min(
                candidates,
                key=lambda r: haversine_distance_m(
                    r.location.lat, r.location.lon, gt.true_lat, gt.true_lon  # type: ignore[union-attr]
                ),
            )

        if target is None or target.location is None:
            unmatched += 1
            continue

        err_m = round(
            haversine_distance_m(
                target.location.lat,
                target.location.lon,
                gt.true_lat,
                gt.true_lon,
            ),
            3,
        )
        matches.append(
            GroundTruthMatchResult(
                label=gt.label,
                detection_id=target.detection_id,
                predicted_lat=target.location.lat,
                predicted_lon=target.location.lon,
                true_lat=gt.true_lat,
                true_lon=gt.true_lon,
                error_m=err_m,
                within_target_10m=err_m <= 10.0,
            )
        )

    if not matches:
        return [], None, None, None, None, "No ground-truth points matched georeferenced detections."

    errors = [m.error_m for m in matches]
    mean_err = round(sum(errors) / len(errors), 3)
    max_err = round(max(errors), 3)
    rmse = round(math.sqrt(sum(e * e for e in errors) / len(errors)), 3)
    meets_target = mean_err <= 10.0
    note = (
        f"Measured across {len(matches)} ground-truth checkpoint(s). "
        f"Target <= 10.0 m mean error: {'MET' if meets_target else 'NOT MET'}."
    )
    if unmatched:
        note += f" ({unmatched} point(s) unmatched.)"
    return matches, mean_err, max_err, rmse, meets_target, note


def records_to_geojson(
    mission_id: str,
    records: list[GeoreferencedDetectionRecord],
) -> str:
    """Serialize georeferenced detections into a valid RFC 7946 GeoJSON FeatureCollection."""
    features = []
    uncalibrated_count = 0
    for rec in records:
        if rec.location is None:
            uncalibrated_count += 1
            continue
        features.append(
            {
                "type": "Feature",
                "id": rec.detection_id,
                "geometry": {
                    "type": "Point",
                    "coordinates": [rec.location.lon, rec.location.lat],
                },
                "properties": {
                    "mission_id": mission_id,
                    "asset_id": rec.asset_id,
                    "analysis_id": rec.analysis_id,
                    "frame_index": rec.frame_index,
                    "timestamp_sec": rec.timestamp_sec,
                    "label": rec.label,
                    "method": rec.method,
                    "model_name": rec.model_name,
                    "confidence": rec.confidence,
                    "georef_status": rec.georef_status,
                    "uncertainty_m": rec.uncertainty_m,
                    "missing_telemetry": rec.missing_telemetry,
                    "projection_notes": rec.projection_notes,
                },
            }
        )

    collection = {
        "type": "FeatureCollection",
        "properties": {
            "mission_id": mission_id,
            "exported_features": len(features),
            "excluded_uncalibrated_detections": uncalibrated_count,
        },
        "features": features,
    }
    return json.dumps(collection, indent=2)


def records_to_csv(records: list[GeoreferencedDetectionRecord]) -> str:
    """Serialize all detection georeferencing records (including uncalibrated) as CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "detection_id",
            "asset_id",
            "analysis_id",
            "frame_index",
            "timestamp_sec",
            "label",
            "method",
            "model_name",
            "confidence",
            "georef_status",
            "lat",
            "lon",
            "uncertainty_m",
            "missing_telemetry",
            "projection_notes",
        ]
    )
    for rec in records:
        writer.writerow(
            [
                rec.detection_id,
                rec.asset_id,
                rec.analysis_id,
                rec.frame_index,
                rec.timestamp_sec,
                rec.label,
                rec.method,
                rec.model_name,
                "" if rec.confidence is None else rec.confidence,
                rec.georef_status,
                "" if rec.location is None else rec.location.lat,
                "" if rec.location is None else rec.location.lon,
                "" if rec.uncertainty_m is None else rec.uncertainty_m,
                "; ".join(rec.missing_telemetry),
                rec.projection_notes,
            ]
        )
    return buf.getvalue()
