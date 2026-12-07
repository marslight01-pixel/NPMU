# NPMU browser-only local website

Run `run_local.ps1` in PowerShell and open http://127.0.0.1:5501. This site uses only this browser's IndexedDB; it does not connect to the NPMU API or ask for an API key. Each browser profile/device has separate data. Clear site data only if you want to erase the local records.
Analysis compares a new recording with saved labelled references, shows the closest trained condition and a relative similarity percentage (not a probability), and keeps out-of-range signals marked Unrecognized.

Files are parsed and analysed in the browser. XLSX/XLS support loads the SheetJS parser from its official CDN; CSV/TXT/TSV parsing is built in. Vehicle report output opens the browser print dialog; choose Save as PDF.

