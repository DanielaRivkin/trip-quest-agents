"""Stage 1 against the team: the same measurements on the single agent's plan and on the team's plan.

No AI here. Both plans go through the same check_plan.py, so the numbers can be compared.

Usage, from the root of the repo:
  python your_solution/yourProjectCode/tools/compare_stages.py
Prints a Markdown table for s2 and for s3, the two scenarios that the single agent ran on.
"""
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_plan import ROOT, check  # noqa: E402
from compare_destinations import WORLD, v  # noqa: E402

BEFORE = ROOT / "your_solution" / "stage1-single-agent" / "raw-output"
AFTER = ROOT / "your_solution" / "outputs"


def measure(scenario, plan):
    """Rows of (label, value). An activity here is anything that isn't a meal."""
    result = check(scenario, plan)
    schedule, costs = result["schedule"], result["costs"]
    names = {t["id"]: t["name"] for t in scenario["travelers"]}
    active = {(i, date): [x["activity_id"] for x in items if x["category"] != "food"]
              for i, days in schedule.items() for date, items in days.items()}
    dates = sorted({date for _, date in active})
    idle = [(i, date) for (i, date), items in active.items() if not items]
    forgotten = [(i, date) for i, date in idle if any(active[j, date] for j in schedule)]

    rows = [
        ("עלות כוללת", f"{costs['total']:,} ש\"ח"),
        ("מתוכה לינה", f"{costs['by_category']['lodging']:,} ש\"ח"),
        ("מתוכה פעילויות וארוחות", f"{costs['by_category']['activities']:,} ש\"ח"),
        ("הפרות של כללים", len(result["hard_violations"])),
        ("ימים של מטייל בלי פעילות מלבד ארוחה", f"{len(idle)} מתוך {len(active)}"),
        ("מתוכם, ימים שבהם לאחרים הייתה פעילות", len(forgotten)),
        ("פעמים שמטייל לבד, אף שמישהו יכול להצטרף", sum(1 for a in result["alone"] if a["could_join"])),
        ("ערבים שמטייל אחד נשאר לבד, וכל השאר יוצאים", len(result["evenings_alone"])),
    ]
    variety = {i: len({a for date in dates for a in active[i, date]}) for i in schedule}
    rows.append(("פעילויות שונות לכל מטייל", ", ".join(f"{names[i]} {n}" for i, n in variety.items())))
    daytime = {}
    for day in plan["days"]:
        for item in day["items"]:
            activity = WORLD.acts[item["activity_id"]]
            if activity["category"] not in ("food", "nightlife"):
                daytime.setdefault(activity["name"], set()).add(day["date"])
    repeats = {name: len(on) for name, on in daytime.items() if len(on) > 1}
    rows.append(("פעילויות יום שחוזרות", ", ".join(f"{name} ({n})" for name, n in repeats.items()) or "אין"))
    return rows


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    for sid in ("s2", "s3"):
        scenario = v.load(ROOT / "instructions_and_data" / "scenarios" / f"{sid}.json")
        before, after = (measure(scenario, v.load(folder / f"trip_plan_{sid}.json")) for folder in (BEFORE, AFTER))
        print(f"### {scenario['title']} ({sid})\n\n| מה מדדנו | סוכן אחד | הצוות |\n|---|---|---|")
        for (label, old), (_, new) in zip(before, after):
            print(f"| {label} | {old} | {new} |")
        print()


if __name__ == "__main__":
    main()
