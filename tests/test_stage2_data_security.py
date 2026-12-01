"""Stage 2 tests for authentication, RBAC, upload validation, and metadata checks."""

import json
from pathlib import Path
from fastapi.testclient import TestClient

from services.api.app.config import Settings
from services.api.app.main import create_app


def _make_test_client(tmp_path: Path, max_upload_bytes: int = 1024 * 1024) -> TestClient:
    settings = Settings(
        AEGIS_ENV="development",
        AEGIS_AUTH_SECRET="test-signing-secret-at-least-32-chars",
        AEGIS_DB_PATH=tmp_path / "test.db",
        AEGIS_UPLOAD_DIR=tmp_path / "uploads",
        AEGIS_MAX_UPLOAD_BYTES=max_upload_bytes,
    )
    return TestClient(create_app(settings))


def _login(client: TestClient, username: str, password: str) -> str:
    res = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200
    return res.json()["access_token"]


def test_unauthenticated_requests_are_rejected(tmp_path: Path) -> None:
    client = _make_test_client(tmp_path)
    # Public read-only mission browsing is open without sign-in
    assert client.get("/api/v1/missions").status_code == 200
    # Auth, audit logs, and write/approval operations still require bearer authentication
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/audit").status_code == 401
    assert client.post(
        "/api/v1/missions",
        json={"name": "Flood Check", "disaster_type": "flood", "region_label": "Zone A"},
    ).status_code == 401
    assert client.post(
        "/api/v1/response-plans/nonexistent/review",
        json={"decision": "approved", "review_notes": "Unauthorized attempt"},
    ).status_code == 401


def test_rbac_enforces_operator_vs_reviewer_permissions(tmp_path: Path) -> None:
    client = _make_test_client(tmp_path)
    operator_token = _login(client, "operator", "operator-demo-2026")
    reviewer_token = _login(client, "reviewer", "reviewer-demo-2026")

    # Reviewer cannot create missions
    res_create_denied = client.post(
        "/api/v1/missions",
        headers={"Authorization": f"Bearer {reviewer_token}"},
        json={"name": "Flood Check", "disaster_type": "flood", "region_label": "Zone A"},
    )
    assert res_create_denied.status_code == 403

    # Operator creates a mission, cannot read audit trail
    res_create_ok = client.post(
        "/api/v1/missions",
        headers={"Authorization": f"Bearer {operator_token}"},
        json={"name": "Flood Check", "disaster_type": "flood", "region_label": "Zone A"},
    )
    assert res_create_ok.status_code == 201
    assert client.get(
        "/api/v1/audit",
        headers={"Authorization": f"Bearer {operator_token}"},
    ).status_code == 403

    # Reviewer can list missions and inspect audit log
    assert client.get(
        "/api/v1/missions",
        headers={"Authorization": f"Bearer {reviewer_token}"},
    ).status_code == 200
    audit_res = client.get(
        "/api/v1/audit",
        headers={"Authorization": f"Bearer {reviewer_token}"},
    )
    assert audit_res.status_code == 200
    assert any(ev["action"] == "mission.create" for ev in audit_res.json())


def test_upload_validates_magic_bytes_size_paths_and_missing_metadata(tmp_path: Path) -> None:
    client = _make_test_client(tmp_path, max_upload_bytes=2048)
    token = _login(client, "operator", "operator-demo-2026")
    headers = {"Authorization": f"Bearer {token}"}

    mission_id = client.post(
        "/api/v1/missions",
        headers=headers,
        json={"name": "Delta Survey", "disaster_type": "flood", "region_label": "North"},
    ).json()["id"]

    # 1. Spoofed extension rejected
    spoof_res = client.post(
        f"/api/v1/missions/{mission_id}/media",
        headers=headers,
        files={"file": ("fake.jpg", b"plain text not a jpeg", "image/jpeg")},
    )
    assert spoof_res.status_code == 400

    # 2. Path traversal filename rejected
    traversal_res = client.post(
        f"/api/v1/missions/{mission_id}/media",
        headers=headers,
        files={"file": ("../../evil.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 32, "image/png")},
    )
    assert traversal_res.status_code == 400

    # 3. Oversized file rejected
    oversize_res = client.post(
        f"/api/v1/missions/{mission_id}/media",
        headers=headers,
        files={"file": ("big.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 3000, "image/png")},
    )
    assert oversize_res.status_code == 413

    # 4. Valid PNG with no metadata flags missing fields honestly without inventing coordinates
    png_res = client.post(
        f"/api/v1/missions/{mission_id}/media",
        headers=headers,
        files={"file": ("frame_01.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 32, "image/png")},
    )
    assert png_res.status_code == 201
    png_data = png_res.json()
    assert png_data["metadata"]["metadata_status"] == "missing"
    assert png_data["metadata"]["gnss"] is None
    assert "gnss" in png_data["metadata"]["missing_fields"]

    # 5. Valid MP4 with partial GNSS metadata preserves exact inputs and flags missing calibration
    mp4_bytes = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 32
    partial_meta = json.dumps(
        {
            "source_type": "uav",
            "captured_at_utc": "2026-12-01T04:00:00Z",
            "gnss": {"lat": 12.9716, "lon": 77.5946},
        }
    )
    mp4_res = client.post(
        f"/api/v1/missions/{mission_id}/media",
        headers=headers,
        files={"file": ("flight_clip.mp4", mp4_bytes, "video/mp4")},
        data={"metadata_json": partial_meta},
    )
    assert mp4_res.status_code == 201
    mp4_data = mp4_res.json()
    assert mp4_data["media_kind"] == "video"
    assert mp4_data["metadata"]["metadata_status"] == "partial"
    assert mp4_data["metadata"]["gnss"]["lat"] == 12.9716
    assert "orientation" in mp4_data["metadata"]["missing_fields"]
    assert "intrinsics.focal_length_px" in mp4_data["metadata"]["missing_fields"]


def test_user_registration_persistence_and_role_restrictions(tmp_path: Path) -> None:
    client = _make_test_client(tmp_path)

    # Cannot self-register as admin
    admin_attempt = client.post(
        "/api/v1/auth/register",
        json={
            "username": "newadmin",
            "display_name": "New Admin",
            "password": "strong-password-123",
            "role": "admin",
        },
    )
    assert admin_attempt.status_code == 422

    # Short password rejected
    short_pw = client.post(
        "/api/v1/auth/register",
        json={
            "username": "yudish",
            "display_name": "Yudish",
            "password": "short",
            "role": "operator",
        },
    )
    assert short_pw.status_code == 422

    # Valid registration succeeds, returns token, and persists for future login
    reg_res = client.post(
        "/api/v1/auth/register",
        json={
            "username": "Yudish",
            "display_name": "Yudish",
            "password": "aura-password-2026",
            "role": "operator",
        },
    )
    assert reg_res.status_code == 201
    reg_data = reg_res.json()
    assert reg_data["user"]["username"] == "yudish"
    assert reg_data["user"]["role"] == "operator"

    # Token from registration works immediately for creating missions
    mission_res = client.post(
        "/api/v1/missions",
        headers={"Authorization": f"Bearer {reg_data['access_token']}"},
        json={"name": "AURA River Check", "disaster_type": "flood", "region_label": "East"},
    )
    assert mission_res.status_code == 201

    # Duplicate username (including built-in demo accounts) rejected with 409
    assert (
        client.post(
            "/api/v1/auth/register",
            json={
                "username": "yudish",
                "display_name": "Duplicate",
                "password": "aura-password-2026",
                "role": "reviewer",
            },
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/v1/auth/register",
            json={
                "username": "operator",
                "display_name": "Demo Conflict",
                "password": "aura-password-2026",
                "role": "operator",
            },
        ).status_code
        == 409
    )

    # Subsequent login with the registered credentials succeeds
    login_token = _login(client, "yudish", "aura-password-2026")
    me_res = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {login_token}"})
    assert me_res.status_code == 200
    assert me_res.json()["display_name"] == "Yudish"
