# Test report

Date: 2026-12-06

## Automated checks

`backend/tests/test_api.py`: **10 passed**. Coverage: health and seed metadata, CSV/features, multi-sheet Excel labels, invalid upload, parameter status/deletion, machine registration with insufficient references, and synthetic fingerprint match/outlier, unlabelled training-recording baseline parsing, safe vehicle photo storage, and photo embedding in PDF reports. Python compilation passed. `node --check dashboard-api.js` and inline dashboard JavaScript syntax passed.

## Integration checks

Local Uvicorn started. `/api/health` reported connected SQLite; parameters, machines, datasets, history and unknown-recording endpoints returned successfully. Dashboard opened in Edge and showed backend-connected status and Machine Registry controls.

## Limits

Not a complete upload-to-diagnosis browser E2E test. Machine screening test vectors are synthetic. Tests used available Python 3.14; Docker targets Python 3.11 and was not independently exercised. PostgreSQL, public deployment, restore, authorization and real sensor integration were not tested.
