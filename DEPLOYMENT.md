# Deployment guide

## GitHub Pages browser-only dashboard

The workflow in `.github/workflows/pages.yml` publishes `npmu_website_deploy_package/npmu_website_deploy/` to GitHub Pages. The Pages version does not call the FastAPI backend. It stores parameters, source recordings, analysis history, and vehicle photos in IndexedDB in each visitor's browser. Visitors do not share that data with one another or with the site owner. Data is not synchronized across browsers or devices; clearing site data removes it.

CSV, TXT, and TSV parsing is built in. Excel parsing uses SheetJS from its official CDN; spreadsheet contents remain in the browser. The browser's print dialog is used to save reports as PDF.

The FastAPI source under `backend/` remains available for a separate local/server deployment, but GitHub Pages does not run it. Do not put production API keys, private vehicle data, or training files in frontend code or the public repository.

