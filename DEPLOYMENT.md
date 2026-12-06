# Deployment guide

## GitHub Pages dashboard

The repository includes `.github/workflows/pages.yml`. After pushing to `main`, set repository variable `NPMU_API_BASE` to the public HTTPS origin of the deployed FastAPI backend and enable GitHub Pages with GitHub Actions as the source. The workflow stops if the variable is missing or is not HTTPS. Add the Pages site origin to the backend's `NPMU_CORS_ORIGINS`. Pages hosts only static files; it does not run FastAPI or persist uploaded training data, photos, or models.

For managed HTTPS backend deployment, build `backend/Dockerfile`, provision PostgreSQL, and provide private durable storage for uploads and model bundles. `docker-compose.yml` demonstrates a local persistent-volume setup, not cloud object storage.

Before public deployment, configure exact CORS origins and environment secrets; add real user authentication/authorization; implement schema migrations; configure backups for database and files and test restore; run API/browser staging checks; and validate fault and machine rejection thresholds on independent real recordings. The dashboard can point to the API using `?api=...` or `window.NPMU_API_BASE`. Never put production API secrets in browser JavaScript.

`NPMU_API_KEY` is a shared write gate, not user identity or RBAC. Nothing has been deployed. The current project has no production authentication, cloud storage adapter or validated diagnostic model and is not ready for public operational use.
