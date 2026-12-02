"""Evaluate the fixed causal NAB union using saved out-of-series predictions."""
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ml.training.nab_hybrid import evaluate_nab_hybrid

if __name__ == "__main__":
    result=evaluate_nab_hybrid(ROOT,42)
    for name,block in [("pooled47",result), ("primary39",result['nondevelopment39_cross_validation']),
                       ("original16",result['original16_cross_validation']), ("prior23",result['prior23_cross_validation']),
                       ("artificial11",result['artificial_validation'])]:
        print(name,json.dumps({key:block[key] for key in ['macro_precision','macro_recall','macro_f1','micro','events']}),flush=True)
