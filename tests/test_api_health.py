"""Smoke tests for the AEGIS 360 API health, capabilities, and contracts."""

import json
from pathlib import Path
from fastapi.testclient import TestClient

from services.api.app.main import app

client = TestClient(app)
CONTRACTS_PATH = Path(__file__).resolve().parents[1] / "packages" / "contracts" / "system.schema.json"


def test_health_endpoint_returns_current_stage_and_security_headers() -> None:
    response = client.get("/health")
    assert response.status_code == 200

    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["stage"] == 6
    assert payload["worker_ready"] is True
    assert "timestamp_utc" in payload

    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"


def test_capabilities_endpoint_matches_contract_fields() -> None:
    schema = json.loads(CONTRACTS_PATH.read_text(encoding="utf-8"))
    required_top = set(schema["definitions"]["CapabilitiesResponse"]["required"])
    required_item = set(schema["definitions"]["CapabilityItem"]["required"])

    response = client.get("/api/v1/system/capabilities")
    assert response.status_code == 200

    payload = response.json()
    assert required_top.issubset(payload.keys())
    assert payload["current_stage"] == 6

    capabilities = {item["id"]: item for item in payload["capabilities"]}
    assert set(capabilities["foundation"].keys()) == required_item
    assert capabilities["foundation"]["implemented"] is True
    assert capabilities["data-security"]["implemented"] is True
    assert capabilities["media-analysis"]["implemented"] is True
    assert capabilities["geospatial-assessment"]["implemented"] is True
    assert capabilities["response-support"]["implemented"] is True
    assert capabilities["review-demo-readiness"]["implemented"] is True
    assert capabilities["review-demo-readiness"]["mode"] == "live"
