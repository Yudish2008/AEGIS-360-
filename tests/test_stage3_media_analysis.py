"""Stage 3 tests for image/video analysis, rule-based flood detection, and annotated outputs."""

from pathlib import Path
import cv2
import numpy as np
from fastapi.testclient import TestClient

from services.api.app.config import Settings
from services.api.app.main import create_app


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


def _make_flood_scene_png_bytes() -> bytes:
    """Create a synthetic image with a large blue-teal water region for deterministic testing."""
    img = np.full((240, 320, 3), (45, 90, 60), dtype=np.uint8)
    # Paint lower half in BGR water hue (blue/cyan)
    img[110:230, 10:310] = (180, 130, 30)
    ok, encoded = cv2.imencode(".png", img)
    assert ok
    return encoded.tobytes()


def _make_synthetic_mp4_bytes(tmp_path: Path) -> bytes:
    """Create a short synthetic MP4 clip containing 6 frames with a water region."""
    clip_path = tmp_path / "sample_clip.mp4"
    writer = cv2.VideoWriter(
        str(clip_path),
        cv2.VideoWriter_fourcc(*"mp4v"),
        4.0,
        (240, 180),
    )
    assert writer.isOpened()
    try:
        for i in range(6):
            frame = np.full((180, 240, 3), (50, 85, 55), dtype=np.uint8)
            frame[80:170, 20:220] = (185, 135, 35)
            cv2.putText(frame, f"F{i}", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
            writer.write(frame)
    finally:
        writer.release()
    return clip_path.read_bytes()


def test_image_analysis_produces_rule_flood_observations_limits_and_annotated_png(
    tmp_path: Path,
) -> None:
    client = _make_test_client(tmp_path)
    op_token = _login(client, "operator", "operator-demo-2026")
    rev_token = _login(client, "reviewer", "reviewer-demo-2026")
    op_headers = {"Authorization": f"Bearer {op_token}"}
    rev_headers = {"Authorization": f"Bearer {rev_token}"}

    mission_id = client.post(
        "/api/v1/missions",
        headers=op_headers,
        json={"name": "Stage 3 Flood Check", "disaster_type": "flood", "region_label": "Basin"},
    ).json()["id"]

    asset_id = client.post(
        f"/api/v1/missions/{mission_id}/media",
        headers=op_headers,
        files={"file": ("flood_frame.png", _make_flood_scene_png_bytes(), "image/png")},
    ).json()["id"]

    # Reviewer cannot trigger new analysis
    assert (
        client.post(f"/api/v1/media/{asset_id}/analyze", headers=rev_headers).status_code == 403
    )

    res = client.post(f"/api/v1/media/{asset_id}/analyze", headers=op_headers)
    assert res.status_code == 201
    data = res.json()

    assert data["detector_backend"] == "opencv-hog-pedestrian+rule-flood"
    assert data["frames_processed"] == 1
    assert data["annotated_media_kind"] == "image"
    assert data["exif_summary"]["exif_present"] == "false"
    assert "vehicle" in data["unsupported_classes"]
    assert "building" in data["unsupported_classes"]
    assert len(data["model_limits"]) >= 3

    # Rule-based flood observation and region detection should be recorded
    assert any(obs["category"] == "flood_water_extent" and obs["method"] == "rule_based" for obs in data["damage_observations"])
    assert any(det["label"] == "flooded_area" and det["method"] == "rule_based" and det["confidence"] is None for det in data["detections"])

    # Reviewer can fetch analysis and annotated artifacts
    assert client.get(f"/api/v1/media/{asset_id}/analysis", headers=rev_headers).status_code == 200
    ann_res = client.get(f"/api/v1/media/{asset_id}/annotated", headers=rev_headers)
    assert ann_res.status_code == 200
    assert ann_res.headers["content-type"] == "image/png"
    assert ann_res.content.startswith(b"\x89PNG\r\n\x1a\n")


def test_video_analysis_samples_frames_and_writes_annotated_mp4(tmp_path: Path) -> None:
    client = _make_test_client(tmp_path)
    op_token = _login(client, "operator", "operator-demo-2026")
    headers = {"Authorization": f"Bearer {op_token}"}

    mission_id = client.post(
        "/api/v1/missions",
        headers=headers,
        json={"name": "UAV Video Run", "disaster_type": "flood", "region_label": "River"},
    ).json()["id"]

    mp4_bytes = _make_synthetic_mp4_bytes(tmp_path)
    asset_id = client.post(
        f"/api/v1/missions/{mission_id}/media",
        headers=headers,
        files={"file": ("uav_pass.mp4", mp4_bytes, "video/mp4")},
    ).json()["id"]

    res = client.post(
        f"/api/v1/media/{asset_id}/analyze",
        headers=headers,
        json={"frame_stride": 2, "max_frames": 3},
    )
    assert res.status_code == 201
    data = res.json()
    assert data["frames_processed"] == 3
    assert data["annotated_media_kind"] == "video"
    assert data["annotated_content_type"] == "video/mp4"

    mp4_res = client.get(f"/api/v1/media/{asset_id}/annotated", headers=headers)
    assert mp4_res.status_code == 200
    assert mp4_res.headers["content-type"] == "video/mp4"
    assert len(mp4_res.content) > 200

    preview_res = client.get(f"/api/v1/media/{asset_id}/annotated-preview", headers=headers)
    assert preview_res.status_code == 200
    assert preview_res.content.startswith(b"\x89PNG\r\n\x1a\n")
