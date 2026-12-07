NPMU Predictive Engine Intelligence — browser-only dashboard

GitHub Pages serves this static dashboard. Training files are parsed in the
browser and saved in IndexedDB for that browser and device. Analyses and vehicle
photos are stored there too; the app does not send them to an API or share them
with other visitors. Clearing site data or changing browser/device removes access
to that browser's saved records. Use Export local backup to keep a copy.

Excel support loads SheetJS from its official CDN. The workbook is parsed in the
browser; file contents are not uploaded to the CDN. An internet connection is
needed to load the Excel parser. CSV/TXT/TSV parsing is built in.

No backend URL or API key is needed for the Pages version.

