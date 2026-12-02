"""Read mapped telemetry without modifying source files.

Mappings declare units; missing resources remain unavailable instead of being
invented. ZIP members are read in memory and never extracted to the filesystem.
"""
from __future__ import annotations

import fnmatch
import io
from dataclasses import dataclass
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd
import yaml

COLUMN_MAP = {
    "Timestamp [ms]": "timestamp", "CPU cores": "cpu_cores",
    "CPU capacity provisioned [MHZ]": "cpu_capacity_mhz", "CPU usage [MHZ]": "cpu_usage_mhz",
    "CPU usage [%]": "cpu_usage_pct", "Memory capacity provisioned [KB]": "memory_capacity_kb",
    "Memory usage [KB]": "memory_usage_kb", "Disk read throughput [KB/s]": "disk_read_kb_s",
    "Disk write throughput [KB/s]": "disk_write_kb_s", "Network received throughput [KB/s]": "net_rx_kb_s",
    "Network transmitted throughput [KB/s]": "net_tx_kb_s",
}
CANONICAL_COLUMNS = list(COLUMN_MAP.values()) + ["memory_usage_pct"]
SUPPORTED_FORMATS = {".csv", ".json", ".jsonl", ".parquet", ".xlsx"}
MAX_MEMORY_PERCENT = 150.0


@dataclass(frozen=True)
class DatasetSource:
    archive: Path
    member: str

    @property
    def name(self):
        return f"{self.archive.name}!{self.member}"

    @property
    def stem(self):
        return Path(self.member).stem

    @property
    def suffix(self):
        return Path(self.member).suffix.lower()

    def __str__(self):
        return f"{self.archive}!{self.member}"


def repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "config" / "dataset_mapping.yaml").exists():
            return parent
    raise RuntimeError("Could not find the CloudPilot repository root.")


def load_mapping(root: Path | None = None) -> dict:
    with ((root or repo_root()) / "config" / "dataset_mapping.yaml").open(encoding="utf-8") as handle:
        mapping = yaml.safe_load(handle)
    if not isinstance(mapping, dict) or not isinstance(mapping.get("primary_dataset"), dict):
        raise ValueError("dataset_mapping.yaml must define primary_dataset.")
    return mapping


def _primary(mapping: dict | None) -> dict:
    mapping = mapping or load_mapping()
    return mapping.get("primary_dataset", mapping)


def list_vm_files(directory: Path, mapping: dict | None = None) -> list[Path | DatasetSource]:
    """Recursively discover configured table formats, including ZIP members."""
    primary = _primary(mapping)
    patterns = primary.get("file_patterns", [primary.get("file_pattern", "*")])
    if isinstance(patterns, str):
        patterns = [patterns]
    configured = primary.get("format", "auto").lower()
    suffixes = SUPPORTED_FORMATS if configured in {"auto", "mixed", "zip"} else {"." + configured.lstrip(".")}
    if ".json" in suffixes:
        suffixes.add(".jsonl")
    def wanted(name):
        return Path(name).suffix.lower() in suffixes and any(fnmatch.fnmatch(Path(name).name, pattern) or fnmatch.fnmatch(name, pattern) for pattern in patterns)
    files = [directory] if directory.is_file() else list(directory.rglob("*")) if directory.exists() else []
    selected = []
    for path in files:
        if not path.is_file():
            continue
        if path.suffix.lower() == ".zip":
            with ZipFile(path) as archive:
                selected.extend(DatasetSource(path, member.filename) for member in archive.infolist() if not member.is_dir() and wanted(member.filename))
        elif wanted(path.name):
            selected.append(path)
    return sorted(selected, key=lambda path: (0, int(path.stem), str(path)) if path.stem.isdigit() else (1, path.stem, str(path)))


def discover_dataset_files(root: Path | None = None, mapping: dict | None = None):
    root = root or repo_root()
    mapping = mapping or load_mapping(root)
    return list_vm_files(root / _primary(mapping)["path"], mapping)


def select_vm_files(files, max_train: int, holdout: int):
    needed = max_train + holdout
    if len(files) <= needed:
        chosen = list(files)
    else:
        chosen = [files[int(index)] for index in np.linspace(0, len(files) - 1, needed, dtype=int)]
    return chosen[:max_train], chosen[max_train:max_train + holdout]


def read_source_table(source: Path | DatasetSource, mapping: dict | None = None) -> pd.DataFrame:
    primary = _primary(mapping)
    handle = source
    if isinstance(source, DatasetSource):
        with ZipFile(source.archive) as archive:
            member = archive.getinfo(source.member)
            limit = int(primary.get("max_zip_member_bytes", 256 * 1024 * 1024))
            if member.file_size > limit:
                raise ValueError(f"ZIP member exceeds configured {limit} byte limit: {source.name}")
            handle = io.BytesIO(archive.read(source.member))
    suffix = source.suffix.lower()
    if suffix == ".csv":
        frame = pd.read_csv(handle, sep=primary.get("delimiter", ","), encoding=primary.get("encoding", "utf-8"))
    elif suffix in {".json", ".jsonl"}:
        frame = pd.read_json(handle, lines=primary.get("json_lines", suffix == ".jsonl"), convert_dates=False)
    elif suffix == ".parquet":
        frame = pd.read_parquet(handle)
    elif suffix == ".xlsx":
        try:
            frame = pd.read_excel(handle, sheet_name=primary.get("sheet_name", 0), engine="openpyxl")
        except ImportError as error:
            raise ValueError("XLSX input requires openpyxl. Install backend/requirements.txt.") from error
    else:
        raise ValueError(f"Unsupported dataset format: {suffix}")
    frame.columns = [str(column).strip() for column in frame.columns]
    return frame


def mapped_columns(mapping: dict | None = None) -> dict[str, str]:
    return {name: value["column"] if isinstance(value, dict) else value for name, value in _primary(mapping).get("columns", {}).items()}


def _timestamp_seconds(values: pd.Series, unit: str) -> pd.Series:
    units = {"unix_seconds": "s", "unix_milliseconds": "ms", "unix_microseconds": "us", "unix_nanoseconds": "ns", "seconds": "s", "milliseconds": "ms"}
    unit = units.get(unit, unit)
    if unit in {"s", "ms", "us", "ns"}:
        stamps = pd.to_datetime(pd.to_numeric(values, errors="coerce"), unit=unit, errors="coerce", utc=True)
    elif unit in {"datetime", "iso8601", "iso", "auto"}:
        stamps = pd.to_datetime(values, format="mixed", errors="coerce", utc=True)
    else:
        raise ValueError(f"Unsupported timestamp interpreted_unit: {unit}")
    return pd.Series(np.where(stamps.notna(), stamps.astype("int64") / 1e9, np.nan), index=values.index)


def load_vm_csv(path: Path | DatasetSource, vm_id: str | None = None, mapping: dict | None = None) -> pd.DataFrame:
    """Compatibility name for the mapped CSV/JSON/Parquet/XLSX/ZIP loader."""
    mapping = mapping or load_mapping()
    primary = _primary(mapping)
    raw = read_source_table(path, mapping)
    columns = mapped_columns(mapping)
    time_cfg = primary.get("timestamp", {})
    timestamp_source = columns.get("timestamp", time_cfg.get("column"))
    if not timestamp_source or timestamp_source not in raw:
        raise ValueError(f"{path.name}: mapped timestamp column {timestamp_source!r} is missing.")
    frame = pd.DataFrame(index=raw.index)
    missing = []
    for canonical, source in columns.items():
        if source not in raw:
            missing.append(canonical)
            frame[canonical] = np.nan
            continue
        if canonical == "timestamp":
            continue
        spec = primary.get("columns", {}).get(canonical)
        spec = spec if isinstance(spec, dict) else {}
        numeric = pd.to_numeric(raw[source], errors="coerce")
        unit = spec.get("unit", primary.get("units", {}).get(canonical))
        if unit == "fraction" and canonical.endswith("_pct"):
            numeric = numeric * 100
        elif unit == "bytes" and (canonical.endswith("_kb") or canonical.endswith("_kb_s")):
            numeric = numeric / 1024
        elif unit in {"mb", "mb/s"} and (canonical.endswith("_kb") or canonical.endswith("_kb_s")):
            numeric = numeric * 1024
        frame[canonical] = numeric * float(spec.get("scale", 1)) + float(spec.get("offset", 0))
    frame["timestamp"] = _timestamp_seconds(raw[timestamp_source], time_cfg.get("interpreted_unit", "datetime"))
    for column in CANONICAL_COLUMNS:
        if column not in frame:
            frame[column] = np.nan
    if "cpu_usage_pct" not in columns and frame["cpu_capacity_mhz"].notna().any():
        frame["cpu_usage_pct"] = (100 * frame["cpu_usage_mhz"] / frame["cpu_capacity_mhz"]).where(frame["cpu_capacity_mhz"] > 0)
    if "memory_usage_pct" not in columns:
        frame["memory_usage_pct"] = (100 * frame["memory_usage_kb"] / frame["memory_capacity_kb"]).where(frame["memory_capacity_kb"] > 0)
    frame.loc[frame["cpu_usage_pct"] < 0, "cpu_usage_pct"] = np.nan
    frame.loc[~frame["memory_usage_pct"].between(0, MAX_MEMORY_PERCENT), "memory_usage_pct"] = np.nan
    identity = primary.get("entity_column")
    frame["vm_id"] = raw[identity].astype(str) if identity and identity in raw else str(vm_id or path.stem)
    frame["source_file"] = path.name
    before = len(frame)
    frame = frame.dropna(subset=["timestamp"]).drop_duplicates(subset=["vm_id", "timestamp"], keep="last").sort_values(["vm_id", "timestamp"]).reset_index(drop=True)
    frame.attrs.update(rows_dropped=before - len(frame), missing_mapped_columns=missing, tasks=task_availability(frame))
    return frame


def task_availability(frame: pd.DataFrame) -> dict:
    cpu = "cpu_usage_pct" in frame and bool(frame["cpu_usage_pct"].notna().any())
    memory = "memory_usage_pct" in frame and bool(frame["memory_usage_pct"].notna().any())
    return {"cpu_forecast": cpu, "memory_forecast": memory, "anomaly_detection": cpu or memory, "failure_classification": False}


def load_vm_set(paths, mapping: dict | None = None) -> pd.DataFrame:
    stems = [path.stem for path in paths]
    if len(stems) != len(set(stems)) and not _primary(mapping).get("entity_column"):
        raise ValueError("Duplicate source names would merge unrelated entities. Configure entity_column or use unique filenames.")
    frames = [load_vm_csv(path, path.stem, mapping) for path in paths]
    if not frames:
        return pd.DataFrame(columns=CANONICAL_COLUMNS + ["vm_id", "source_file"])
    frame = pd.concat(frames, ignore_index=True)
    return frame.drop_duplicates(["vm_id", "timestamp"], keep="last").sort_values(["vm_id", "timestamp"]).reset_index(drop=True)


def inspect_source(source, mapping: dict | None = None) -> dict:
    mapping = mapping or load_mapping()
    raw = read_source_table(source, mapping)
    canonical = {source_name: name for name, source_name in mapped_columns(mapping).items()}
    clean = load_vm_csv(source, mapping=mapping)
    steps = clean.groupby("vm_id")["timestamp"].diff().dropna()
    return {"file": source.name, "format": source.suffix.lstrip("."), "rows": len(raw), "clean_rows": len(clean),
            "columns": [{"name": name, "dtype": str(raw[name].dtype), "canonical": canonical.get(name), "missing": int(raw[name].isna().sum())} for name in raw],
            "missing_mapped_columns": clean.attrs["missing_mapped_columns"], "supported_tasks": task_availability(clean),
            "observed_interval_seconds": None if steps.empty else float(steps.median()),
            "configured_interval_seconds": _primary(mapping).get("timestamp", {}).get("sample_interval_seconds"),
            "timestamp_interpretation": _primary(mapping).get("timestamp", {}).get("interpreted_unit"), "original_files_modified": False}
