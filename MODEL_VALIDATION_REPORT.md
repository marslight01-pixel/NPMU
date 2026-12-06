# Model validation report

Date: 2026-12-06

The combined lubrication workbook has two labelled class worksheets, but does not establish sufficient independent recording groups or verified collection provenance. The three before-service vehicle files have no confirmed condition labels and are excluded from supervised ground truth.

**No validated model metrics are reported.** The backend compares candidate classifiers only when a recording-group holdout supports all classes; it may correctly refuse training with current evidence. No external holdout, calibration, confidence interval, prospective test or field validation is established.

Collect multiple independent runs per confirmed condition with machine identity, sensor location/orientation, sensor type/units, sampling rate, RPM/load/temperature, service history and inspection ground truth. Split by session and ideally engine. Keep before-service files unlabelled pending authorized mechanical review.
