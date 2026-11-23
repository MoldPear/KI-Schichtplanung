"""Run the Phase-5 evaluation without importing, training or changing rules."""
import argparse
import os
from pathlib import Path

# Set before importing numpy/sklearn/OR-Tools in the evaluation module.
for name in ['OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS']:
    os.environ[name] = '1'

from restaurant_planning.analysis.evaluation import run
from diagnose_solver import keep_awake


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--repeats', type=int, default=3)
    args = parser.parse_args()
    with keep_awake():
        result = run(args.output, args.repeats)
    print(f'Phase 5 complete: {result["seconds"]:.2f}s', flush=True)
