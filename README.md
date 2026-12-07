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

For GitHub Pages, the workflow publishes `npmu_website_deploy_package/npmu_website_deploy/` after changes are pushed to `main`. The Pages dashboard is browser-only: it stores recordings, labels, analyses, and photos in each visitor's browser using IndexedDB. Visitors do not see one another's records, and data does not sync across browsers or devices. No backend or API key is required for that version. See [DEPLOYMENT.md](DEPLOYMENT.md).

The FastAPI backend remains available for separate local development. To run its dashboard from `E:\Major Project`, execute `.\run_npmu.ps1` in PowerShell and open <http://127.0.0.1:8000>. API docs are at `/docs`; health is at `/api/health`.

Run tests from `backend/` with `python -m pytest` after installing the requirements.

## Data and model limitations

The `centuro*` and `centuto*` before-service captures are unlabelled and remain excluded from supervised fault training. Save confirmed engine vibration reference recordings in the Training Data tab; analysis compares new signals against those saved recordings. Vehicle photos can be attached in Analysis and are included in downloaded PDF reports. Lubrication workbook conditions are labelled, but they do not by themselves demonstrate independent recording coverage. The API refuses to report a validated score where the available recording groups do not support a meaningful split. No generated model is supplied as validated.

See [PROJECT_AUDIT.md](PROJECT_AUDIT.md), [DATASET_ANALYSIS.md](DATASET_ANALYSIS.md), [BACKEND_ARCHITECTURE.md](BACKEND_ARCHITECTURE.md), and [DEPLOYMENT.md](DEPLOYMENT.md).



