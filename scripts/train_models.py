"""Train the VM-trace models and the separate simulator model."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ml.training.train import train_dataset_models


if __name__ == "__main__":
    train_dataset_models(ROOT)
