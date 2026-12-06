# Implementation report

Date: 2026-12-06

## Delivered

FastAPI REST service with persistence, tabular import, feature extraction, recording-group training gate, model/prediction endpoints, history and PDF output. The Training Data tab is the only engine-reference intake. Analysis screens new signals against independent recordings saved there before running an eligible fault classifier. Analysis accepts a vehicle photo and embeds it in the PDF report. When the evidence is insufficient, the API returns an unknown/insufficient status.

The static dashboard calls the API through `dashboard-api.js`; updated assets are copied into the deployment package. Root `.env.example` and implementation/deployment documentation are present.

## Behavior and limits

Training Data engine screening needs at least three independent saved recordings. Robust median/MAD-normalized feature distance is exploratory, not a calibrated probability, and cannot infer RPM, load or sensor mounting. Fault classification requires sufficient independent recording groups. The three vehicle recordings remain unlabelled unless independently reviewed and explicitly labelled. No fault model has validated performance metrics.

Not included: sensor streaming, accounts/RBAC, audit trail, async jobs, complete report-history storage, cloud object storage, schema migration framework, calibrated OOD thresholds, or public deployment. API-key middleware is only a shared write gate.
