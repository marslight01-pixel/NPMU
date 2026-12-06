# Dataset analysis

Audit date: 2026-12-05. Workbook inspection used OpenPyXL in read-only mode and did not modify source workbooks.

| Workbook | Worksheets | Data rows (excluding header) | Label status | Notes |
| --- | --- | ---: | --- | --- |
| `best_lubrication_data.xlsx` | Best Lubrication | 1,563 | Labelled (`Best_Lubrication`) | Columns: Condition, X, Y, Z, Temperature, Vibration |
| `lubrication_fault_data.xlsx` | Lubrication Fault | 1,563 | Labelled (`Lubrication_Fault`) | Same six columns |
| `lubrication_best_vs_fault_training_data.xlsx` | Read Me; Best Lubrication; Lubrication Fault | 8; 1,563; 1,563 | Labelled on the two data sheets | The two classes live on separate sheets. |
| `centuro_before_service_1_2026-10-10_17-19-33.xlsx` | Vibration Data | 779 | Unlabelled | Time(s), X/Y/Z acceleration, magnitude, temperature. |
| `centuto_before_s2_2026-10-10_17-21-39.xlsx` | Vibration Data | 599 | Unlabelled | Same sensor structure. Keep unlabelled pending mechanical confirmation. |
| `centuro_before_s3_2026-10-10_17-25-42.xlsx` | Vibration Data | 363 | Unlabelled | Same sensor structure. Keep unlabelled pending mechanical confirmation. |

The vehicle workbook headers contain acceleration units, but the available recording metadata does not establish sample rate or mechanical ground truth. Dominant frequencies should not be reported in Hz until sample timing is verified. The two lubrication class sheets are useful prototyping data, but their origin and independent recording boundaries need confirmation before any reliability claims. The repository's existing small healthy CSV is a separate historical asset and is not automatically treated as representative training data.
