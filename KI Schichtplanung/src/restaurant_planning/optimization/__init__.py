"""CP-SAT-Szenarioplanung, gemeinsame Restriktionen und regelbasierte Baseline."""
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class VerifiedRule:
    name: str
    value: float
    source: str
    verified_by: str
    valid_from: str


class ShiftPlanner(Protocol):
    def plan(self, demand, employees, rules: list[VerifiedRule]): ...
