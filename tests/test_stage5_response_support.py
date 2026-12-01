"""Stage 5 tests for GIS context, traceable response plans, and mandatory human review."""

import json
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


def test_traceable_response_workflow_and_mandatory_human_review(tmp_path: Path) -> None:
    client = _make_test_client(tmp_path)
    op_token = _login(client, "operator", "operator-demo-2026")
    rev_token = _login(client, "reviewer", "reviewer-demo-2026")
    op_headers = {"Authorization": f"Bearer {op_token}"}
    rev_headers = {"Authorization": f"Bearer {rev_token}"}

    mission_id = client.post(
        "/api/v1/missions",
        headers=op_headers,
        json={"name": "Stage 5 Response Test", "disaster_type": "flood", "region_label": "Valley"},
    ).json()["id"]

    # Upload calibrated image and analyze
    img = np.full((240, 320, 3), (45, 90, 60), dtype=np.uint8)
    img[110:230, 10:310] = (180, 130, 30)
    ok, encoded = cv2.imencode(".png", img)
    assert ok

    meta = json.dumps(
        {
            "source_type": "uav",
            "captured_at_utc": "2026-12-01T05:30:00Z",
            "gnss": {"lat": 12.9716, "lon": 77.5946, "altitude_m": 60.0},
            "orientation": {"yaw_deg": 0.0, "pitch_deg": -90.0, "roll_deg": 0.0},
            "intrinsics": {"focal_length_px": 800.0},
        }
    )
    asset_id = client.post(
        f"/api/v1/missions/{mission_id}/media",
        headers=op_headers,
        files={"file": ("flood_scene.png", encoded.tobytes(), "image/png")},
        data={"metadata_json": meta},
    ).json()["id"]
    assert client.post(f"/api/v1/media/{asset_id}/analyze", headers=op_headers).status_code == 201

    # Load clearly labeled synthetic demo GIS context
    ctx_res = client.post(
        f"/api/v1/missions/{mission_id}/context/synthetic-demo",
        headers=op_headers,
    )
    assert ctx_res.status_code == 201
    ctx_data = ctx_res.json()
    assert ctx_data["is_synthetic_demo"] is True
    assert "SYNTHETIC" in ctx_data["context_label"].upper()

    # Generate traceable advisory response package
    plan_res = client.post(
        f"/api/v1/missions/{mission_id}/response-plans/generate",
        headers=op_headers,
    )
    assert plan_res.status_code == 201
    pkg = plan_res.json()

    assert pkg["review_status"] == "pending_human_review"
    assert pkg["context_is_synthetic"] is True
    assert "does not certify route safety" in pkg["advisory_disclaimer"].lower()
    assert len(pkg["workflow_trace"]) == 4
    assert len(pkg["options"]) == 3
    assert pkg["evidence_summary"]["georeferenced_detections"] >= 1
    assert any("det:" in ref for opt in pkg["options"] for ref in opt["evidence_refs"])

    # Separation of duties: operator cannot self-approve
    assert (
        client.post(
            f"/api/v1/response-plans/{pkg['id']}/review",
            headers=op_headers,
            json={"decision": "approved", "review_notes": "Self approval attempt"},
        ).status_code
        == 403
    )

    # Reviewer submits human review decision
    rev_res = client.post(
        f"/api/v1/response-plans/{pkg['id']}/review",
        headers=rev_headers,
        json={
            "decision": "revision_requested",
            "review_notes": "Replace synthetic GIS context with municipal road layer before dispatch.",
        },
    )
    assert rev_res.status_code == 200
    reviewed = rev_res.json()
    assert reviewed["review_status"] == "revision_requested"
    assert reviewed["reviewed_by"] == "reviewer"

    # Audit log records generation and human review
    audit_events = client.get("/api/v1/audit", headers=rev_headers).json()
    actions = {ev["action"] for ev in audit_events}
    assert "response.plan_generate" in actions
    assert "response.plan_review" in actions
