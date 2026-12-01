# Local Development Setup

## Prerequisites

- **Node.js** `>= 20` and **npm**
- **Python** `>= 3.11` (verified locally with Python `3.14.5`)
- **Git**

> **Windows Note:** If `python` on your `PATH` invokes a Windows Store alias that fails, use the direct Python binary (for example, `C:\Users\DELL\AppData\Local\Python\bin\python.exe`) when creating `.venv`, and then run commands via `.\.venv\Scripts\python.exe`.

## 1. Environment Configuration

Copy `infra/.env.example` to `.env` if you need custom ports or CORS origins:

```powershell
Copy-Item infra/.env.example .env
```

Never place API keys or secrets in `apps/web/.env*` with `VITE_` prefixes; frontend code only receives public configuration such as `VITE_API_BASE_URL`.

### Local Demo Accounts (Stage 2)

For local hackathon testing, the backend enables three demo accounts (override passwords via `AEGIS_USER_<ROLE>_PASSWORD` in `.env`):

| Username | Role | Default Dev Password | Permissions |
| --- | --- | --- | --- |
| `operator` | `operator` | `operator-demo-2026` | Create missions, upload media, view missions/media |
| `reviewer` | `reviewer` | `reviewer-demo-2026` | Read missions/media and audit events (cannot upload) |
| `admin` | `admin` | `admin-demo-2026` | Full mission, upload, and audit access |

## 2. Backend Setup (`services/api` + `services/worker`)

From `aegis-360/`:

```powershell
# Create virtual environment (if not already created)
C:\Users\DELL\AppData\Local\Python\bin\python.exe -m venv .venv

# Install API and test dependencies
.\.venv\Scripts\python.exe -m pip install -r services/api/requirements.txt

# Start the FastAPI server
.\.venv\Scripts\python.exe -m uvicorn services.api.app.main:app --reload --host 127.0.0.1 --port 8000
```

Verify the API in a browser or terminal:
- `http://127.0.0.1:8000/health`
- `http://127.0.0.1:8000/api/v1/system/capabilities`

## 3. Frontend Setup (`apps/web`)

From `aegis-360/apps/web/`:

```powershell
npm install
npm run dev
```

The Vite dev server runs by default on `http://127.0.0.1:5173`.

## 4. Convenience Script (Windows PowerShell)

From `aegis-360/`:

```powershell
.\infra\dev.ps1
```

This launches the FastAPI server and Vite dev server in separate PowerShell windows.

## 5. Verification Checks

From `aegis-360/`:

```powershell
# Backend tests
.\.venv\Scripts\python.exe -m pytest tests

# Frontend typecheck & production build
npm --prefix apps/web run typecheck
npm --prefix apps/web run build
```

## 6. Containerized Deployment (Docker / Compose)

From `aegis-360/`, set a strong 32+ character `AEGIS_AUTH_SECRET` and build/run:

```powershell
$env:AEGIS_AUTH_SECRET="replace-with-a-random-secret-at-least-32-chars"
docker compose -f infra/docker-compose.yml up --build
```

The container builds `apps/web/dist` and serves both the UI and FastAPI API on `http://127.0.0.1:8000` with persistent volumes for `/app/data`, `/app/uploads`, and `/app/outputs`.
