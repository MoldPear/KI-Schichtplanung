"""Content revisions for cached inputs; never cache plans or alter input files."""
import hashlib
from pathlib import Path


def revisions(paths):
    return tuple(hashlib.sha256(Path(path).read_bytes()).hexdigest() for path in paths)
