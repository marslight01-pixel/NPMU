# Unknown detection report

Date: 2026-12-06

## Engine signal profile screening

Independent recordings saved under the selected Training Data parameter form the engine reference profile. Screening requires at least three captures and compares robust normalized feature fingerprints. Insufficient references are reported separately because the system cannot screen the input in that case. When at least one eligible profile exists but the capture lies outside all engine reference envelopes, it is flagged as `OUT-OF-ENGINE-PROFILE SIGNAL` and fault diagnosis is stopped. This means the signal may be non-engine vibration, another engine, or a sensor/operating mismatch; it does not identify the physical source. Ambiguous profiles also stop diagnosis. This similarity is exploratory, not a calibrated probability; sensor placement, operating state and mounting changes can affect it. RPM/load are not inferred.

A synthetic unit test covers a near-reference match and extreme outlier; an API test checks insufficient-reference rejection. There is no real independently identified engine cohort, so field false-accept and false-reject rates are unknown.

## Unknown faults

When an eligible trained fault model is unavailable, an engine-profile-recognized/unknown-fault status is returned instead of a diagnosis. An Isolation Forest path exists after training, but no independent confirmed unknown-fault evaluation set or calibrated detector is available. Sensitivity and false alarm rates are unknown. Treat outputs as engineering triage, not maintenance clearance or a safety decision.
