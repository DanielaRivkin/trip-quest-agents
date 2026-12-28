"""How stable is the team? The same measurements on several runs of every scenario.

No AI here. Run 1 is the submitted one, in outputs/. The repeat runs are in stability/run2, stability/run3 and so on.

Usage, from the root of the repo:
  python your_solution/yourProjectCode/tools/compare_runs.py
Prints a Markdown table.
"""
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_plan import ROOT, check  # noqa: E402
from compare_destinations import v  # noqa: E402

SOLUTION = ROOT / "your_solution"
CITIES = {k: d["name"] for k, d in v.load(ROOT / "instructions_and_data" / "data" / "rules.json")["destinations"].items()}


def empty_days(result):
    """Days on which a traveler has nothing but a meal: all of them, and those when someone else has an activity."""
    active = {(i, date): any(x["category"] != "food" for x in items)
              for i, days in result["schedule"].items() for date, items in days.items()}
    empty = [date for (_, date), on in active.items() if not on]
    return len(empty), sum(any(active[j, date] for j in result["schedule"]) for date in empty)


def row(world, scenario, plan, trace):
    plans = sorted(plan.get("alternatives") or [plan], key=lambda p: p.get("relaxes", []))  # the same order in every run
    results = [check(scenario, p) for p in plans]
    errors, warnings = (a + b for a, b in zip(v.check_trip_plan(world, scenario, plan),
                                              v.check_trace(trace, scenario, plan["status"])))
    where = "; ".join(f"{CITIES[p['destination']]}{'' if len(p['traveler_ids']) == len(scenario['travelers']) else ' לארבעה'} "
                      f"{r['costs']['total']:,}" for p, r in zip(plans, results))
    return [("אין פתרון, חלופות: " if plan["status"] == "infeasible" else "") + where, max(e["round"] for e in trace),
            sum(e["action"] == "veto" for e in trace), sum(len(r["hard_violations"]) for r in results),
            "; ".join(str(empty_days(r)[0]) for r in results), sum(empty_days(r)[1] for r in results), sum(bool(a["could_join"]) for r in results for a in r["alone"]),
            sum(len(r["evenings_alone"]) for r in results),
            f"{len(errors)} / {len(warnings)}"]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    folders = [SOLUTION / "outputs", *sorted((SOLUTION / "stability").glob("run*"))]
    print("| תרחיש | הרצה | יעד ועלות בש\"ח | סבבים | פסילות | הפרות | ימים בלי פעילות | מתוכם, לאחרים הייתה | לבד בלי צורך | ערבים לבד | שגיאות / אזהרות בבודק |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for sid in ("s1", "s2", "s3", "s4"):
        scenario = v.load(ROOT / "instructions_and_data" / "scenarios" / f"{sid}.json")
        for n, folder in enumerate(folders, 1):
            world = v.World(str(ROOT / "instructions_and_data" / "data"))
            cells = row(world, scenario, v.load(folder / f"trip_plan_{sid}.json"), v.load(folder / f"trace_{sid}.json"))
            print(f"| {sid} | {n} | " + " | ".join(str(c) for c in cells) + " |")


if __name__ == "__main__":
    main()
