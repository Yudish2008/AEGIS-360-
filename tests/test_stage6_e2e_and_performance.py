"""Stage 6 end-to-end integration, production security, and bounded-latency tests."""

import importlib.util
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from services.api.app.config import Settings
from services.api.app.main import create_app


def _load_demo_generator():
    script_path = Path(__file__).resolve().parents[1] / "infra" / "generate_demo_samples.py"
    spec = importlib.util.spec_from_file_location("generate_demo_samples", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_production_settings_reject_placeholder_or_short_auth_secret() -> None:
    with pytest.raises(ValidationError):
        Settings(AEGIS_ENV="production", AEGIS_AUTH_SECRET="dev-only-change-before-production")

    with pytest.raises(ValidationError):
        Settings(AEGIS_ENV="production", AEGIS_AUTH_SECRET="too-short-secret")

    valid = Settings(
        AEGIS_ENV="production",
        AEGIS_AUTH_SECRET="a-strong-random-production-secret-32chars-min",
    )
    assert valid.environment == "production"


def test_end_to_end_demo_pipeline_static_serving_and_bounded_latency(tmp_path: Path) -> None:
    # Prepare minimal static UI directory to verify production static serving mount
    static_dir = tmp_path / "dist"
    static_dir.mkdir()
    (static_dir / "index.html").write_text("<html><body>AEGIS 360</body></html>", encoding="utf-8")

    settings = Settings(
        AEGIS_ENV="production",
        AEGIS_AUTH_SECRET="a-strong-random-production-secret-32chars-min",
        AEGIS_DB_PATH=tmp_path / "e2e.db",
        AEGIS_UPLOAD_DIR=tmp_path / "uploads",
        AEGIS_OUTPUT_DIR=tmp_path / "outputs",
        AEGIS_SERVE_STATIC=True,
        AEGIS_STATIC_DIR=static_dir,
        GEMINI_API_KEY=None,
    )
    client = TestClient(create_app(settings))

    # Static root serves UI while /health stays API JSON
    assert client.get("/").status_code == 200
    assert "AEGIS 360" in client.get("/").text
    assert client.get("/health").json()["stage"] == 6

    # Generate synthetic demo assets and verify full Stages 2 -> 5 pipeline
    demo_dir = tmp_path / "demo_samples"
    gen = _load_demo_generator()
    gen.generate_samples(demo_dir)

    op_token = client.post(
        "/api/v1/auth/login",
        json={"username": "operator", "password": "operator-demo-2026"},
    ).json()["access_token"]
    rev_token = client.post(
        "/api/v1/auth/login",
        json={"username": "reviewer", "password": "reviewer-demo-2026"},
    ).json()["access_token"]
    op_headers = {"Authorization": f"Bearer {op_token}"}
    rev_headers = {"Authorization": f"Bearer {rev_token}"}

    mission_id = client.post(
        "/api/v1/missions",
        headers=op_headers,
        json={"name": "E2E Demo Mission", "disaster_type": "flood", "region_label": "Sector 1"},
    ).json()["id"]

    clip_bytes = (demo_dir / "synthetic_uav_flood_clip.mp4").read_bytes()
    meta_raw = json.loads((demo_dir / "synthetic_metadata.json").read_text(encoding="utf-8"))
    meta_raw.pop("note", None)

    asset_id = client.post(
        f"/api/v1/missions/{mission_id}/media",
        headers=op_headers,
        files={"file": ("synthetic_uav_flood_clip.mp4", clip_bytes, "video/mp4")},
        data={"metadata_json": json.dumps(meta_raw)},
    ).json()["id"]

    t0 = time.perf_counter()
    analyze_res = client.post(
        f"/api/v1/media/{asset_id}/analyze",
        headers=op_headers,
        json={"frame_stride": 2, "max_frames": 4},
    )
    elapsed_sec = time.perf_counter() - t0
    assert analyze_res.status_code == 201
    analysis = analyze_res.json()
    assert analysis["frames_processed"] <= 4
    assert elapsed_sec < 10.0

    gt_payload = json.loads((demo_dir / "synthetic_ground_truth.json").read_text(encoding="utf-8"))
    eval_res = client.post(
        f"/api/v1/missions/{mission_id}/evaluate-accuracy",
        headers=op_headers,
        json={"points": gt_payload["points"]},
    )
    assert eval_res.status_code == 201
    assert eval_res.json()["meets_10m_target"] is True
    assert eval_res.json()["mean_error_m"] <= 10.0

    assert client.post(
        f"/api/v1/missions/{mission_id}/context/synthetic-demo",
        headers=op_headers,
    ).status_code == 201

    plan = client.post(
        f"/api/v1/missions/{mission_id}/response-plans/generate",
        headers=op_headers,
    ).json()
    assert plan["review_status"] == "pending_human_review"

    approved = client.post(
        f"/api/v1/response-plans/{plan['id']}/review",
        headers=rev_headers,
        json={"decision": "approved", "review_notes": "Verified synthetic E2E walkthrough."},
    )
    assert approved.status_code == 200
    assert approved.json()["review_status"] == "approved"
