"""One-worker CP-SAT feasibility test for full C10 coverage, week 2026-11-23.

Usage from the project directory:
  .venv/Scripts/python.exe -B experiments/controlled_20261119/reusable_weeks/feasibility_100.py
The candidate universe is the complete service-generated C10 assignment list.
An INFEASIBLE result applies only to that finite, generated shift universe.
"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from time import perf_counter
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))

from ortools.sat.python import cp_model
from restaurant_planning.optimization.c10_rules import profile, add_constraints
from restaurant_planning.optimization.domain import load_policy
from restaurant_planning.optimization.service import prepare, plan_rows
from restaurant_planning.optimization.partial import layouts, finish
from restaurant_planning.optimization.c10_audit import errors as audit_errors, coverage, verify_rows

HERE = Path(__file__).resolve().parent
DB = HERE.parent / "integration_20261121/run_final_30s/c10_test.sqlite"
SECONDS = 900

def main():
    start = datetime(2026, 11, 23)
    doc = json.loads((HERE / "context_23.json").read_text(encoding="utf-8"))
    problem = prepare(start, ["F01", "F02", "F03", "F04"],
        policy=profile(load_policy()), database=DB, week_document=doc,
        now=(start-timedelta(days=5, hours=-12)).replace(tzinfo=ZoneInfo("Europe/Berlin")))
    incumbent = json.loads((HERE / "result_23.json").read_text(encoding="utf-8"))
    from restaurant_planning.optimization.reporting32 import read_assignments
    incumbent_assignments = read_assignments({"plan": incumbent["plan"]})
    incumbent_issues = audit_errors(problem, incumbent_assignments, check_contract=True)
    if incumbent_issues:
        raise RuntimeError("Saved C10 incumbent failed independent audit: " + repr(incumbent_issues[:12]))

    assignments = problem["assignments"]
    slots = problem["slots"]
    by_slot, by_employee, _ = layouts(problem)
    model = cp_model.CpModel()
    x = [model.NewBoolVar(f"shift_{i}") for i in range(len(assignments))]
    for i, assignment in enumerate(assignments):
        model.AddHint(x[i], int(assignment.key in {a.key for a in incumbent_assignments}))
    for slot_id, slot in enumerate(slots):
        active = [x[i] for i in by_slot[slot_id]]
        model.Add(sum(active) >= slot.demand)
        model.Add(sum(active) >= slot.minimum)
        for role, minimum in slot.roles.items():
            model.Add(sum(x[i] for i in by_slot[slot_id] if assignments[i].role == role) >= minimum)

    add_constraints(model, x, problem, by_employee)
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_time_in_seconds = SECONDS
    solver.parameters.random_seed = 53
    solver.parameters.log_search_progress = True
    started = perf_counter()
    status = solver.Solve(model)
    elapsed = perf_counter() - started
    result = {"week_start": "2026-11-23", "budget_seconds": SECONDS,
        "elapsed_seconds": elapsed, "solver_status": solver.StatusName(status),
        "candidate_assignments": len(assignments), "distinct_geometries": sum(len(v) for v in by_employee.values()),
        "slots": len(slots), "employees": len(problem["employees"]),
        "reserve_hours": problem["personnel_basis"]["reserve_hours"],
        "boundary_complete": problem["personnel_basis"]["boundary_complete"],
        "incumbent_audit_errors": incumbent_issues}
    if status in (cp_model.FEASIBLE, cp_model.OPTIMAL):
        chosen = [a for i, a in enumerate(assignments) if solver.Value(x[i])]
        output = finish(problem, chosen, "c10_full_coverage_feasibility", elapsed,
                        {"solver_status": solver.StatusName(status)})
        independent = audit_errors(problem, chosen, check_contract=True)
        mismatch = verify_rows(problem, chosen, output["coverage"])
        complete = all(row["shortage"] == row["minimum_shortage"] == row["role_shortage"] == 0
                       for row in coverage(problem, chosen))
        result.update({"independent_personnel_errors": independent,
            "coverage_mismatches": mismatch, "all_slots_complete": complete,
            "metrics": output["metrics"]})
        if independent or mismatch or not complete:
            raise RuntimeError("Solver incumbent did not pass independent full-coverage verification")
        (HERE / "feasible_100_plan.json").write_text(json.dumps(
            {**output, "plan": plan_rows(problem, output)}, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8")
    report = HERE / "feasibility_100_result.json"
    report.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)

if __name__ == "__main__":
    main()

