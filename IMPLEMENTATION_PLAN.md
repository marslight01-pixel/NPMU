# Implementation plan

1. Inventory the static dashboard, legacy Streamlit versions, workbook structure, dependencies and deployment notes. Completed; see `PROJECT_AUDIT.md` and `DATASET_ANALYSIS.md`.
2. Add persistent backend entities, safe upload parsing, parameter management, server-side feature extraction, grouped validation, unknown rejection, prediction history and report output. Core API implementation added; some schema entities do not yet have CRUD routes.
3. Connect existing dashboard pages and controls to backend APIs and remove localStorage as the source of truth. Not completed.
4. Add endpoint/data pipeline tests, run compilation and integration checks, fix failures, and report actual results. Five unit tests, compile checks and live health/parameter HTTP checks pass. Full endpoint workflow coverage remains pending.
5. Add production security, migrations, durable object storage and deployment instructions/configuration; make readiness claims only after those checks pass. Configuration and instructions added; authentication, migrations and object storage are not complete, so this project is not deployment-ready.
