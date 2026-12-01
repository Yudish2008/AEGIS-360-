# AEGIS 360 Architecture (Stage 1)

## Goals & Design Principles

AEGIS 360 follows an incremental, verifiable architecture aligned with six core criteria:

- **Code Quality:** Modular separation between UI (`apps/web`), HTTP validation/orchestration (`services/api`), heavy processing (`services/worker`), and shared schemas (`packages/contracts`).
- **Security:** Input validation at API boundaries, strict CORS configuration, no secrets in frontend bundles, and planned authentication/upload constraints in Stage 2.
- **Efficiency:** Lightweight hackathon-friendly stack (Vite + React, FastAPI, Python worker modules) without heavy cluster dependencies.
- **Testing:** Automated API and contract tests alongside frontend type-checking and build verification.
- **Accessibility:** Keyboard-navigable semantic layout, visible focus rings, ARIA live regions for status updates, and clear contrast.
- **Problem Alignment:** Explicit separation between verified model/georeferencing outputs and unimplemented placeholders—no fabricated detections, coordinates, or accuracy metrics.

## Component Overview (Stage 1)

```text
+-----------------------+        HTTP/JSON         +-------------------------+
|   apps/web            | -----------------------> |   services/api          |
|   React + TS + Vite   |   /health                |   FastAPI + Pydantic    |
|   Accessible UI Shell |   /api/v1/system/...     |   CORS & Validation     |
+-----------------------+                          +------------+------------+
                                                                |
                                                   Python import / worker call
                                                                v
                                                   +-------------------------+
                                                   |   services/worker       |
                                                   |   Capability Stub (S1)  |
                                                   +-------------------------+
```

## Shared Contracts

`packages/contracts/` holds JSON Schema (`system.schema.json`) and TypeScript types (`index.ts`) describing `/health` and `/api/v1/system/capabilities` so the frontend and backend agree on field names and status semantics.
