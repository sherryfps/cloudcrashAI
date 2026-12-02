"""Write a cleaned sample of the VM traces. Original files are not changed."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ml.preprocessing.dataset import list_vm_files, load_mapping, load_vm_set, select_vm_files


def main() -> None:
    mapping = load_mapping(ROOT)
    training = mapping["training"]
    files = list_vm_files(ROOT / mapping["primary_dataset"]["path"], mapping)
    train_files, hold_files = select_vm_files(files, int(training["max_train_vms"]), int(training["holdout_vms"]))
    frame = load_vm_set(train_files + hold_files, mapping)
    train_ids = [path.stem for path in train_files]
    hold_ids = [path.stem for path in hold_files]
    if mapping["primary_dataset"].get("entity_column"):
        identities = sorted(frame["vm_id"].unique())
        count = int(training["max_train_vms"])
        train_ids = identities[:count]
        hold_ids = identities[count:count + int(training["holdout_vms"])]
        frame = frame[frame["vm_id"].isin(train_ids + hold_ids)]
    out = ROOT / "data" / "processed"
    out.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(out / "vm_sample.parquet", index=False)
    meta = {
        "rows": int(len(frame)),
        "train_vms": train_ids,
        "holdout_vms": hold_ids,
        "source": mapping["primary_dataset"]["path"],
        "mapping": mapping["primary_dataset"],
        "modified_source": False,
    }
    (out / "vm_sample_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
