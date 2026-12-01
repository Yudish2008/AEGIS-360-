"""Stage 4 tests for pinhole georeferencing, <=10m evaluation, and GeoJSON/CSV exports."""

import csv
import io
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
from fastapi.testclient import TestClient

from services.api.app.config import Settings
from services.api.app.main import create_app
from services.api.app.schemas import (
    AnalysisRunRecord,
    BoundingBoxPx,
    CameraIntrinsics,
    CameraOrientation,
    DetectionRecord,
    GnssFix,
    MediaAssetRecord,
    MediaMetadata,
)
from services.worker.georef import georeference_detection, haversine_distance_m


def _make_test_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        AEGIS_ENV="development",
        AEGIS_AUTH_SECRET="test-signing-secret-at-least-32-chars",
        AEGIS_DB_PATH=tmp_path / "test.db",
        AEGIS_UPLOAD_DIR=tmp_path / "uploads",
        AEGIS_OUTPUT_DIR=tmp_path / "outputs",
        GEMINI_API_KEY=None,
    )
    return TestClient(create_app(settings))


def _login(client: TestClient, username: str, password: str) -> str:
    res = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200
    return res.json()["access_token"]


def _make_dummy_asset_and_analysis(
    *,
    gnss: GnssFix | None,
    orientation: CameraOrientation | None,
    intrinsics: CameraIntrinsics | None,
    bbox_center: tuple[float, float],
) -> tuple[MediaAssetRecord, AnalysisRunRecord, DetectionRecord]:
    now = datetime.now(timezone.utc)
    asset = MediaAssetRecord(
        id="asset-1",
        mission_id="mission-1",
        original_filename="uav.png",
        media_kind="image",
        content_type="image/png",
        size_bytes=1234,
        sha256="abc",
        metadata=MediaMetadata(
            source_type="uav",
            captured_at_utc=now,
            gnss=gnss,
            orientation=orientation,
            intrinsics=intrinsics,
            missing_fields=[],
            metadata_status="complete",
        ),
        uploaded_by="operator",
        created_at_utc=now,
    )
    cx, cy = bbox_center
    det = DetectionRecord(
        id="det-1",
        frame_index=0,
        timestamp_sec=0.0,
        label="person",
        raw_label="person",
        confidence=0.9,
        method="model",
        model_name="test-model",
        bbox_px=BoundingBoxPx(x_min=cx - 5, y_min=cy - 5, x_max=cx + 5, y_max=cy + 5),
        notes="test",
    )
    analysis = AnalysisRunRecord(
        id="analysis-1",
        asset_id="asset-1",
        mission_id="mission-1",
        detector_backend="test",
        supported_classes=["person"],
        unsupported_classes=[],
        model_limits=[],
        frames_processed=1,
        total_frames_sampled=1,
        frame_width_px=640,
        frame_height_px=480,
        annotated_media_kind="image",
        annotated_content_type="image/png",
        exif_summary={},
        detections=[det],
        damage_observations=[],
        created_by="operator",
        created_at_utc=now,
    )
    return asset, analysis, det


def test_pinhole_georef_nadir_and_oblique_math_and_missing_gnss() -> None:
    lat0, lon0, alt = 12.9716, 77.5946, 100.0
    # 1. Nadir camera: 100px right and 100px up at f=1000px, alt=100m => +10m East, +10m North
    asset, analysis, det = _make_dummy_asset_and_analysis(
        gnss=GnssFix(lat=lat0, lon=lon0, altitude_m=alt, horizontal_accuracy_m=2.0),
        orientation=CameraOrientation(yaw_deg=0.0, pitch_deg=-90.0, roll_deg=0.0),
        intrinsics=CameraIntrinsics(focal_length_px=1000.0),
        bbox_center=(420.0, 140.0),
    )
    rec = georeference_detection(det, asset, analysis)
    assert rec.georef_status == "georeferenced"
    assert rec.location is not None
    expected_lat = lat0 + math.degrees(10.0 / 6_378_137.0)
    expected_lon = lon0 + math.degrees(10.0 / (6_378_137.0 * math.cos(math.radians(lat0))))
    assert haversine_distance_m(rec.location.lat, rec.location.lon, expected_lat, expected_lon) < 0.2

    # 2. Oblique camera: pitch=-60° (30° from nadir), yaw=90° East, center pixel => +57.735m East
    asset_ob, analysis_ob, det_ob = _make_dummy_asset_and_analysis(
        gnss=GnssFix(lat=lat0, lon=lon0, altitude_m=alt, horizontal_accuracy_m=2.0),
        orientation=CameraOrientation(yaw_deg=90.0, pitch_deg=-60.0, roll_deg=0.0),
        intrinsics=CameraIntrinsics(focal_length_px=1000.0),
        bbox_center=(320.0, 240.0),
    )
    rec_ob = georeference_detection(det_ob, asset_ob, analysis_ob)
    assert rec_ob.location is not None
    expected_east_m = alt * math.tan(math.radians(30.0))
    expected_lon_ob = lon0 + math.degrees(
        expected_east_m / (6_378_137.0 * math.cos(math.radians(lat0)))
    )
    assert haversine_distance_m(rec_ob.location.lat, rec_ob.location.lon, lat0, expected_lon_ob) < 0.2

    # 3. Missing GNSS must never invent coordinates
    asset_missing, analysis_missing, det_missing = _make_dummy_asset_and_analysis(
        gnss=None,
        orientation=CameraOrientation(yaw_deg=0.0, pitch_deg=-90.0, roll_deg=0.0),
        intrinsics=CameraIntrinsics(focal_length_px=1000.0),
        bbox_center=(320.0, 240.0),
    )
    rec_missing = georeference_detection(det_missing, asset_missing, analysis_missing)
    assert rec_missing.georef_status == "uncalibrated"
    assert rec_missing.location is None
    assert rec_missing.uncertainty_m is None


def test_geospatial_api_ground_truth_eval_and_geojson_csv_exports(tmp_path: Path) -> None:
    client = _make_test_client(tmp_path)
    token = _login(client, "operator", "operator-demo-2026")
    headers = {"Authorization": f"Bearer {token}"}

    mission_id = client.post(
        "/api/v1/missions",
        headers=headers,
        json={"name": "Georef Flood Survey", "disaster_type": "flood", "region_label": "Delta"},
    ).json()["id"]

    img = np.full((240, 320, 3), (45, 90, 60), dtype=np.uint8)
    img[110:230, 10:310] = (180, 130, 30)
    ok, encoded = cv2.imencode(".png", img)
    assert ok

    meta = json.dumps(
        {
            "source_type": "uav",
            "captured_at_utc": "2026-12-01T05:00:00Z",
            "gnss": {"lat": 12.9716, "lon": 77.5946, "altitude_m": 60.0, "horizontal_accuracy_m": 1.5},
            "orientation": {"yaw_deg": 0.0, "pitch_deg": -90.0, "roll_deg": 0.0},
            "intrinsics": {"focal_length_px": 800.0},
        }
    )
    asset_id = client.post(
        f"/api/v1/missions/{mission_id}/media",
        headers=headers,
        files={"file": ("flood_geo.png", encoded.tobytes(), "image/png")},
        data={"metadata_json": meta},
    ).json()["id"]

    assert client.post(f"/api/v1/media/{asset_id}/analyze", headers=headers).status_code == 201

    geo_res = client.get(f"/api/v1/missions/{mission_id}/geospatial", headers=headers)
    assert geo_res.status_code == 200
    geo_data = geo_res.json()
    assert geo_data["georeferenced_count"] >= 1
    first_rec = geo_data["records"][0]
    pred_lat = first_rec["location"]["lat"]
    pred_lon = first_rec["location"]["lon"]

    # Evaluate against a ground-truth point 2 meters north -> should pass <= 10m target
    gt_pass = client.post(
        f"/api/v1/missions/{mission_id}/evaluate-accuracy",
        headers=headers,
        json={
            "points": [
                {
                    "label": first_rec["label"],
                    "detection_id": first_rec["detection_id"],
                    "true_lat": pred_lat + math.degrees(2.0 / 6_378_137.0),
                    "true_lon": pred_lon,
                }
            ]
        },
    )
    assert gt_pass.status_code == 201
    pass_data = gt_pass.json()
    assert pass_data["meets_10m_target"] is True
    assert pass_data["mean_error_m"] <= 10.0

    # Evaluate against a ground-truth point ~500m away -> should fail <= 10m target honestly
    gt_fail = client.post(
        f"/api/v1/missions/{mission_id}/evaluate-accuracy",
        headers=headers,
        json={
            "points": [
                {
                    "label": first_rec["label"],
                    "detection_id": first_rec["detection_id"],
                    "true_lat": pred_lat + math.degrees(500.0 / 6_378_137.0),
                    "true_lon": pred_lon,
                }
            ]
        },
    )
    assert gt_fail.status_code == 201
    assert gt_fail.json()["meets_10m_target"] is False

    # GeoJSON export
    geojson_res = client.get(f"/api/v1/missions/{mission_id}/export.geojson", headers=headers)
    assert geojson_res.status_code == 200
    gj = geojson_res.json()
    assert gj["type"] == "FeatureCollection"
    assert len(gj["features"]) == geo_data["georeferenced_count"]
    assert gj["features"][0]["geometry"]["type"] == "Point"

    # CSV export
    csv_res = client.get(f"/api/v1/missions/{mission_id}/export.csv", headers=headers)
    assert csv_res.status_code == 200
    rows = list(csv.reader(io.StringIO(csv_res.text)))
    assert rows[0][0] == "detection_id"
    assert len(rows) == 1 + geo_data["total_detections"]
