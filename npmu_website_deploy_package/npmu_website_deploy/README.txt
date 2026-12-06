NPMU Predictive Engine Intelligence — static dashboard client

This folder contains the dashboard frontend only. It depends on the NPMU FastAPI
backend for parameter management, labelled recordings, analysis, saved history,
photo uploads and PDF reports. GitHub Pages can serve these static files, but it
cannot run the API or persist backend data.

Set `window.NPMU_API_BASE` in the tracked `api-config.js` to the public HTTPS
FastAPI origin before publishing. GitHub Pages then republishes on push.

The API host must use HTTPS, allow the frontend origin through CORS, and provide
persistent storage for the database, uploaded vibration files, photos and models.
Do not commit `.env` files, credentials, vehicle photos, reports, databases or
training workbooks to the repository.
