# NPMU Predictive Engine Intelligence

NPMU is an engineering prototype for vibration-based engine health monitoring. The workspace now includes a FastAPI backend in `backend/` alongside the original static dashboard and legacy Streamlit experiments.

## Run locally on Windows

Use Python 3.11 (the project Docker image is pinned to Python 3.11). From PowerShell:

```powershell
cd "E:\Major Project\backend"
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
$env:NPMU_DATABASE_URL = "sqlite:///./data/npmu.db"
$env:NPMU_STORAGE_DIR = ".\data\uploads"
$env:NPMU_MODEL_DIR = ".\data\models"
uvicorn app.main:app --reload
```

Keep the API running: from `E:\Major Project`, execute `.\run_npmu.ps1` in PowerShell. Open <http://127.0.0.1:8000> for the dashboard, `/docs` for OpenAPI, and `/api/health` for health. Parameter creation and dataset upload are unavailable while the API is offline. For GitHub Pages, this repository includes a workflow that publishes `npmu_website_deploy_package/npmu_website_deploy/` after a push to `main`. Set `window.NPMU_API_BASE` in the package's `api-config.js` to the public HTTPS FastAPI origin and configure backend `NPMU_CORS_ORIGINS` to include the Pages origin. Pages hosts the dashboard only; it does not host the API or persist uploaded recordings, photos, or models. Do not put production secrets in frontend JavaScript. See [DEPLOYMENT.md](DEPLOYMENT.md).

Run tests from `backend/` with `python -m pytest` after installing the requirements.

## Data and model limitations

The `centuro*` and `centuto*` before-service captures are unlabelled and remain excluded from supervised fault training. Save confirmed engine vibration reference recordings in the Training Data tab; analysis compares new signals against those saved recordings. Vehicle photos can be attached in Analysis and are included in downloaded PDF reports. Lubrication workbook conditions are labelled, but they do not by themselves demonstrate independent recording coverage. The API refuses to report a validated score where the available recording groups do not support a meaningful split. No generated model is supplied as validated.

See [PROJECT_AUDIT.md](PROJECT_AUDIT.md), [DATASET_ANALYSIS.md](DATASET_ANALYSIS.md), [BACKEND_ARCHITECTURE.md](BACKEND_ARCHITECTURE.md), and [DEPLOYMENT.md](DEPLOYMENT.md).
