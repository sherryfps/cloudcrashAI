# Dataset analysis

Re-inspected on 17 November 2026 (Asia/Calcutta) using `scripts/inspect_dataset.py`. The primary source, the separate NAB benchmark, and simulator-generated telemetry remain separate. Original source files were read only. The authoritative current profile is `data/processed/dataset_profile.json`.

## Discovery and primary trace

The recursive `data/` inventory contains 2,287 CSV, 21 JSON and 2 Parquet files, including benchmark results and generated processing outputs. These counts do not mean every discovered file was used for training. `config/dataset_mapping.yaml` explicitly selects `data/2013-8` as the primary corpus and NAB as a separate labelled anomaly benchmark. Discovery and parsing errors for the primary corpus: **0**.

| Primary-source item | Measured value |
| --- | ---: |
| CSV files | 1,250, named `1.csv` through `1250.csv` |
| Distinct observed schemas | 1 |
| Raw records | 11,221,800 |
| Duplicate entity/timestamp records removed | 452,577 |
| Cleaned records after deduplication | 10,769,223 |
| Empty raw fields | 0 |
| Timestamp minimum | 1,376,314,846, 12 August 2013 13:40:46 UTC |
| Timestamp maximum | 1,378,906,798, 11 September 2013 13:39:58 UTC |
| Span | 29.999 days |
| Rows per file | min 5; median 8,618; 90th percentile 8,640; max 23,692 |
| Files with fewer than 100 rows | 9 |
| Empty files | 0 |

The profile's legacy `bad_rows` key is 452,577: the current implementation uses that key for all dropped rows, including timestamp deduplication. It is not a count of malformed CSV records. The profile separately records duplicates and source errors.

Every primary file uses this semicolon-separated schema:

| Raw field | Observed dtype | Canonical field / interpretation |
| --- | --- | --- |
| Timestamp [ms] | int64 | `timestamp`, converted to Unix seconds using the inspected unit |
| CPU cores | int64 | `cpu_cores` |
| CPU capacity provisioned [MHZ] | float64 | `cpu_capacity_mhz` |
| CPU usage [MHZ] | float64 | `cpu_usage_mhz` |
| CPU usage [%] | float64 | `cpu_usage_pct` |
| Memory capacity provisioned [KB] | float64 | `memory_capacity_kb` |
| Memory usage [KB] | float64 | `memory_usage_kb` |
| Disk read throughput [KB/s] | float64 | `disk_read_kb_s` |
| Disk write throughput [KB/s] | float64 | `disk_write_kb_s` |
| Network received throughput [KB/s] | float64 | `net_rx_kb_s` |
| Network transmitted throughput [KB/s] | float64 | `net_tx_kb_s` |

Although the timestamp header says milliseconds, measured values are about 1.376 billion and the nominal step is 300. The configured interpretation is Unix seconds with a 300-second sample interval. Parsing follows that declared, inspected unit; the loader does not guess the unit from the header or rewrite source files.

## Time quality and preprocessing

| Gap measurement | Steps | Deviations from 300 seconds | Rate |
| --- | ---: | ---: | ---: |
| Consecutive rows in stored file order | 11,220,550 | 1,757,446 | 15.6627% |
| Sorted, deduplicated per-VM observations | 10,767,973 | 1,304,869 | 12.1181% |

Cleaning keeps the last measurement for each VM/timestamp and sorts by time. Missing or invalid resource measurements remain missing. Lag and rolling windows require regular intermediate steps; compensated gaps cannot create a valid lag merely by having the expected total endpoint difference. Targets require the configured number of regular future steps. No future value is used to fill current features.

## CPU and memory measurements

The following means and valid-row counts describe **cleaned, deduplicated** observations. Raw quality counts are explicitly labelled and therefore have a different denominator.

| CPU measurement | Value |
| --- | ---: |
| Cleaned observed rows | 10,769,223 |
| Minimum / maximum | 0 / 186.6% |
| Mean | 7.519% |
| Raw rows above 100% | 319,082 |
| Raw negative rows | 0 |

CPU values above 100% are preserved and disclosed. They are not silently clipped to improve model metrics.

Memory is stored as provisioned and used kilobytes. The derived target is `100 * memory_usage_kb / memory_capacity_kb` when capacity is positive. Percentages outside `[0, 150]` are marked missing.

| Memory measurement | Value |
| --- | ---: |
| Cleaned valid percentage rows | 9,630,460 |
| Valid minimum / maximum | 0 / 149.412% |
| Valid mean | 10.091% |
| Raw zero-capacity rows | 1,589,208 |
| Raw usage greater than capacity, including zero-capacity cases | 47,592 |
| Raw positive-capacity percentages above 150 | 537 |
| Raw negative valid-capacity percentages | 0 |

Every primary file has some CPU observations. Of 1,250 files, 1,249 have some valid derived memory observations. These are availability counts, not a guarantee that every file supplies enough regular history for model training.

| Other cleaned signal | Mean |
| --- | ---: |
| Disk read | 316.849 KB/s |
| Disk write | 70.620 KB/s |
| Network received | 57.419 KB/s |
| Network transmitted | 56.718 KB/s |

The current forecasting targets are CPU and memory percentages. Disk and network measurements are predictor features. The VM trace has no trustworthy incident-class or anomaly labels. Supervised failure classification is therefore unavailable; unsupervised anomaly scores must not be described as labelled incident accuracy.

## Source identification and limits

The `data/2013-8` folder contains no source README or provenance citation. Its schema, VM count and dates suggest a Bitbrains fastStorage-style trace; this is an inference from the local measurements, not verified provenance shipped with the copy. The project identifies the actual local path, filenames and measured units rather than asserting that an external publication proves this copy's origin or licensing.

## Configurable adaptation

The loader now reads the YAML mapping rather than a fixed raw header list. It recursively discovers CSV, JSON/JSONL, Parquet and XLSX tables and matching table members inside ZIP archives. ZIP members are read without filesystem extraction and are subject to a configurable size limit. `format: auto` and `file_pattern: "*"` allow mixed tables. Explicit format/pattern selection restricts the sources used for a task.

Mappings name canonical columns and may declare a source column, unit, scale and offset. Supported timestamp declarations include Unix seconds, milliseconds, microseconds, nanoseconds and ISO/datetime strings. Resource mappings can convert fractions to percent and bytes or MB into KB. XLSX parsing uses the pinned `openpyxl` dependency. These conversions are configured from inspection; percentages are not inferred from a column name alone.

A missing CPU or memory resource disables that task independently. Available features are selected from the training slice only; unsupported resource values are not fabricated. Missing timestamps are an actionable schema error. Multi-entity tables can specify `entity_column`; related tables are consolidated by entity/timestamp, and entire entities are held out. Ambiguous repeated filenames without an entity mapping are rejected rather than merged into false histories. Original source files are never overwritten.

Focused automated tests cover all supported formats, ZIP loading and size limits, mapping, units, numeric and ISO timestamps, missing CPU/memory, regular-step enforcement, purged temporal targets, real memory-only training, model reload and incompatible horizons.

## Separate NAB corpus

`data/NAB-master/data` contains 58 benchmark CSV series. Labels are read from `labels/combined_windows.json`; detector outputs under `results` are excluded from training. The benchmark uses anomaly time windows, not crash/leak/overload classes. These values are not assumed to share VM resource units.

The benchmark now uses eight development and 16 disjoint evaluation series from realAWSCloudwatch and realKnownCause. Each fits the first 60% and scores the last 40%. Configurations use development labels only; evaluation labels only compute scores. Negative evaluation series count toward false-positive rate. Optional label-guided candidates exclude fitting-prefix windows. This is not official NAB scoring; the selected model trades recall for fewer false alerts. See MODEL_EVALUATION.md.

## Training and held-out sample

Training uses 120 VMs spanning the supplied range, with chronological 70/15/15 splits and purged crossing targets. The original 8 holdout VMs and 12 audit VMs remain excluded. Another 20 unused VMs were reserved before expanded-training results for final confirmation. Grouped memory validation uses only chronological training rows, with disjoint VM identities. Fitting and selection never use evaluation labels. The main processed sample contains 1,223,868 cleaned rows across 140 VMs. The 20 confirmation sources are loaded separately by verify_accuracy.py. Exact IDs are fixed in config/dataset_mapping.yaml and saved bundles. Estimator seed is 42.

The earlier sampler assigned the highest-numbered eight of 38 evenly spaced sources to holdout, leaving that range absent from training. The expanded sampler covers the full range while excluding those original holdout identities.

The 132,206 purged rows include invalid future timestamps, gaps, series ends and boundary crossings, not that many leaked labels. CPU eligible counts: {'train': 361243, 'validation': 73434, 'test': 73752, 'holdout_vms': 33208, 'audit_vms': 43406}; memory: {'train': 361236, 'validation': 73432, 'test': 73752, 'holdout_vms': 33208, 'audit_vms': 43405}. Contextual anomaly features use strictly preceding regular observations, with no current/future baseline contamination. Complete scores and limitations are in MODEL_EVALUATION.md.
