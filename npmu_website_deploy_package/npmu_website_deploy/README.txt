NPMU Predictive Engine Intelligence — static dashboard client

This folder contains the dashboard frontend only. It depends on the NPMU FastAPI
backend for parameter management, labelled recordings, analysis, saved history,
photo uploads and PDF reports. GitHub Pages can serve these static files, but it
cannot run the API or persist backend data.

The GitHub Pages workflow writes `api-config.js` from the repository variable
`NPMU_API_BASE` at deployment time. For local static testing, set
`window.NPMU_API_BASE` in `api-config.js` before `dashboard-api.js` loads.

The API host must use HTTPS, allow the frontend origin through CORS, and provide
persistent storage for the database, uploaded vibration files, photos and models.
Do not commit `.env` files, credentials, vehicle photos, reports, databases or
training workbooks to the repository.
