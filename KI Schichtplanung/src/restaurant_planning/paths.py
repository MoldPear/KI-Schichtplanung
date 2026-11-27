"""Read local imports when present, otherwise use the curated Git demo inputs."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def planning_database():
    local = ROOT / 'data/processed/planning.sqlite'
    return local if local.is_file() else ROOT / 'data/demo/planning.sqlite'


def c10_database():
    local = ROOT / 'experiments/controlled_20261119/integration_20261121/run_final_30s/c10_test.sqlite'
    return local if local.is_file() else ROOT / 'data/demo/c10.sqlite'
