import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))
_db = Path(tempfile.gettempdir()) / "cloudpilot_pytest.db"
if _db.exists():
    try:
        _db.unlink()
    except OSError:
        pass
os.environ["DATABASE_URL"] = "sqlite:///" + _db.as_posix()
