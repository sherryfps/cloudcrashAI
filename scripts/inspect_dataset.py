"""Inspect configured telemetry and recursively inventory user-provided formats."""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ml.preprocessing.dataset import (CANONICAL_COLUMNS, SUPPORTED_FORMATS, discover_dataset_files, load_mapping, load_vm_csv, mapped_columns, read_source_table, task_availability)


def main() -> None:
    mapping = load_mapping(ROOT)
    primary = mapping["primary_dataset"]
    sources = discover_dataset_files(ROOT, mapping)
    if not sources:
        raise SystemExit("No supported mapped dataset files were found. Update config/dataset_mapping.yaml after adding data.")
    interval = float(primary["timestamp"]["sample_interval_seconds"])
    rows = clean_rows = dropped = duplicates = 0
    file_order_steps = file_order_gaps = sorted_steps = sorted_gaps = 0
    lengths, errors, schemas, headers = [], [], {}, []
    missing = Counter()
    enabled = Counter()
    stats = {column: {"n": 0, "sum": 0.0, "min": None, "max": None} for column in CANONICAL_COLUMNS if column != "timestamp"}
    raw_missing = Counter()
    cpu_above = cpu_negative = zero_capacity = usage_above = memory_above = memory_negative = 0
    timestamp_min = timestamp_max = None
    for index, source in enumerate(sources, 1):
        try:
            raw = read_source_table(source, mapping)
            frame = load_vm_csv(source, mapping=mapping)
        except (ValueError, OSError, ImportError) as error:
            errors.append({"file": source.name, "error": str(error)})
            continue
        rows += len(raw)
        clean_rows += len(frame)
        lengths.append(len(raw))
        dropped += frame.attrs["rows_dropped"]
        missing.update(frame.attrs["missing_mapped_columns"])
        enabled.update({name: int(value) for name, value in task_availability(frame).items()})
        raw_missing.update({str(name): int(raw[name].isna().sum()) for name in raw})
        key = tuple((str(name), str(raw[name].dtype)) for name in raw)
        schemas[str(key)] = {"columns": [{"name": name, "dtype": dtype} for name, dtype in key], "example_file": source.name}
        if not headers:
            headers = list(raw.columns)
        if len(frame):
            low, high = float(frame.timestamp.min()), float(frame.timestamp.max())
            timestamp_min = low if timestamp_min is None else min(timestamp_min, low)
            timestamp_max = high if timestamp_max is None else max(timestamp_max, high)
            differences = frame.groupby("vm_id")["timestamp"].diff().dropna()
            sorted_steps += len(differences)
            sorted_gaps += int((~np.isclose(differences, interval)).sum())
        time_source = mapped_columns(mapping).get("timestamp", primary["timestamp"].get("column"))
        if time_source in raw:
            stamps = raw[time_source]
            duplicates += int(raw.duplicated([primary["entity_column"], time_source]).sum()) if primary.get("entity_column") in raw else int(stamps.duplicated().sum())
            # The configured loader is authoritative for units. File-order gaps
            # are only reported for numeric time fields with a declared unit.
            numeric = __import__("pandas").to_numeric(stamps, errors="coerce")
            unit = primary["timestamp"].get("interpreted_unit", "")
            factors = {"unix_seconds": 1, "s": 1, "unix_milliseconds": .001, "ms": .001, "unix_microseconds": .000001, "us": .000001}
            if unit in factors:
                differences = numeric.diff().dropna() * factors[unit]
                file_order_steps += len(differences)
                file_order_gaps += int((~np.isclose(differences, interval)).sum())
        for column in stats:
            values = frame[column].dropna()
            record = stats[column]
            record["n"] += len(values)
            record["sum"] += float(values.sum())
            if len(values):
                record["min"] = float(values.min()) if record["min"] is None else min(record["min"], float(values.min()))
                record["max"] = float(values.max()) if record["max"] is None else max(record["max"], float(values.max()))
        cols = mapped_columns(mapping)
        def raw_numeric(name):
            source_name = cols.get(name)
            return __import__("pandas").to_numeric(raw[source_name], errors="coerce") if source_name in raw else __import__("pandas").Series(dtype=float)
        cpu = raw_numeric("cpu_usage_pct")
        cpu_above += int((cpu > 100).sum())
        cpu_negative += int((cpu < 0).sum())
        capacity, usage = raw_numeric("memory_capacity_kb"), raw_numeric("memory_usage_kb")
        if len(capacity) and len(usage):
            zero_capacity += int((capacity == 0).sum())
            usage_above += int((usage > capacity).sum())
            ratio = (100 * usage / capacity).where(capacity > 0)
            memory_above += int((ratio > 150).sum())
            memory_negative += int((ratio < 0).sum())
        if index % 100 == 0:
            print(f"profiled {index}/{len(sources)} sources", flush=True)
    for record in stats.values():
        total = record.pop("sum")
        record["mean"] = total / record["n"] if record["n"] else None
    inventory = Counter(path.suffix.lower() for path in (ROOT / "data").rglob("*") if path.is_file() and path.suffix.lower() in SUPPORTED_FORMATS | {".zip"})
    profile = {"source": primary["path"], "files": len(sources), "rows": rows, "clean_rows": clean_rows,
               "bad_rows": dropped, "duplicate_timestamps": duplicates, "empty_fields": int(sum(raw_missing.values())),
               "expected_header": headers, "delimiter": primary.get("delimiter"), "schemas": list(schemas.values()),
               "recursive_data_inventory": dict(inventory), "source_errors": errors, "missing_values": dict(raw_missing),
               "missing_mapped_columns_by_file_count": dict(missing), "supported_tasks_by_file_count": dict(enabled),
               "timestamp": {"min": timestamp_min, "max": timestamp_max, "span_days": None if timestamp_min is None else (timestamp_max - timestamp_min) / 86400,
                             "measured_unit": "unix_seconds after configured conversion", "interpreted_source_unit": primary["timestamp"].get("interpreted_unit"), "nominal_step_seconds": interval},
               "gaps": {"file_order_steps": file_order_steps, "file_order_non_300": file_order_gaps, "file_order_non_300_rate": file_order_gaps / file_order_steps if file_order_steps else None,
                        "sorted_unique_steps": sorted_steps, "sorted_unique_non_300": sorted_gaps, "sorted_unique_non_300_rate": sorted_gaps / sorted_steps if sorted_steps else None,
                        "duplicate_timestamps": duplicates, "configured_interval_seconds": interval,
                        "note": "Legacy non_300 keys mean deviations from configured_interval_seconds; sorted steps use canonical deduplicated per-entity timestamps."},
               "rows_per_file": {"min": min(lengths) if lengths else None, "max": max(lengths) if lengths else None, "p50": float(np.percentile(lengths, 50)) if lengths else None,
                                 "p90": float(np.percentile(lengths, 90)) if lengths else None, "files_under_100_rows": sum(value < 100 for value in lengths), "empty_files": lengths.count(0)},
               **stats, "memory_usage_pct_when_valid": {**stats["memory_usage_pct"], "valid_range": [0, 150], "zero_capacity_rows": zero_capacity,
                "usage_above_capacity_rows": usage_above, "rows_above_150": memory_above, "rows_negative": memory_negative},
               "original_files_modified": False}
    profile["cpu_usage_pct"].update(rows_above_100=cpu_above, rows_negative=cpu_negative)
    output = ROOT / "data" / "processed" / "dataset_profile.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(profile, indent=2), encoding="utf-8")
    print(json.dumps({key: profile[key] for key in ("files", "rows", "clean_rows", "source_errors", "gaps", "supported_tasks_by_file_count")}, indent=2))
    print(f"Wrote {output}")


if __name__ == "__main__":
    main()
