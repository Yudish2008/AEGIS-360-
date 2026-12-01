# AEGIS 360

AEGIS 360 is a prototype disaster assessment and advisory response application built incrementally for a college hackathon. It is designed to ingest multi-source satellite and UAV/drone imagery, extract detections, georeference observations (targeting <= 10 m mean positional error when measured against ground truth), combine findings with geographic context, and produce explainable, human-reviewed response recommendations.

> **Current Status — Stage 6 Complete (Prototype Ready for Review & Demo):**
> All 6 build stages are implemented and verified: foundation, signed-token RBAC & magic-byte validation, OpenCV/rule-based (+ optional Gemini Vision) media analysis & annotated PNG/MP4 outputs, pinhole+GNSS georeferencing with GeoJSON/CSV exports & ground-truth error measurement, 4-step traceable advisory response planning with mandatory human review, and Docker/demo packaging.

## Directory Structure

```text
aegis-360/
├── apps/web/              # React + TypeScript (Vite) interface
├── services/api/          # FastAPI endpoints and validation
├── services/worker/       # Python image, video, and geospatial processing
├── packages/contracts/    # Shared API types and JSON schemas
├── infra/                 # Local development configuration and scripts
├── docs/                  # Architecture, setup, and demo notes
├── tests/                 # Automated checks
└── README.md
```

## Quick Start (Stage 1)

See [docs/setup.md](docs/setup.md) for full setup instructions.

1. **Backend API** (from `aegis-360/`):
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn services.api.app.main:app --reload --port 8000
   ```
2. **Frontend Web App** (from `aegis-360/apps/web/`):
   ```powershell
   npm run dev
   ```
3. **Run Tests** (from `aegis-360/`):
   ```powershell
   .\.venv\Scripts\python.exe -m pytest tests
   ```

## Build Roadmap

1. **Stage 1 — Project foundation** *(done)*
2. **Stage 2 — Data and security** *(done)*
3. **Stage 3 — Image and video analysis** *(done)*
4. **Stage 4 — Geospatial assessment** *(done)*
5. **Stage 5 — Response support** *(done)*
6. **Stage 6 — Review and demo readiness** *(done)*

See [docs/demo.md](docs/demo.md) for the hackathon walkthrough and [docs/setup.md](docs/setup.md) for local and Docker setup.
