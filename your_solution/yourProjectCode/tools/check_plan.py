"""Exact checks for a trip plan. No AI here: rules, sums and a per-traveler schedule.

Usage: python your_solution/yourProjectCode/tools/check_plan.py <scenario.json> <plan.json>
Prints JSON. The rules come from the quest's own validator, plus one it doesn't check: an activity
whose `notes` say it leaves once a day at a fixed hour.
"""
import copy
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "instructions_and_data" / "selfValidationTool"))
import validate as v  # noqa: E402

EVENING = "19:00"
WISH_CATEGORY = {"חיי לילה": "nightlife", "טבע": "nature"}


def starts_only_at(activity):
    """The only possible start time, for an activity with one departure a day. Otherwise None."""
    found = re.search(r"יציאה אחת ביום, (\d\d:\d\d)", activity.get("notes") or "")
    return found.group(1) if found else None


def minutes(clock):
    return int(clock[:2]) * 60 + int(clock[3:])


def money_for(traveler_id, remaining, released):
    """How much this traveler can still spend. A limit that the plan gives up doesn't count."""
    group = float("inf") if released["group"] else remaining["group"]
    personal = float("inf") if traveler_id in released["caps"] else remaining["personal"].get(traveler_id, float("inf"))
    return max(0, min(group, personal))


def travelers_alone(scenario, plan, world, schedule, remaining, released):
    """Every activity with a single participant, and who else could have joined it.

    Someone could join if they are free at that time with 30 minutes to spare on each side, the steps and the
    food suit them, there is enough money left for them and for the group, and the activity isn't a noisy one
    while they asked for quiet.
    """
    people = [t for t in scenario["travelers"] if t["id"] in schedule]
    found = []
    for day in plan.get("days", []):
        for item in day.get("items", []):
            act = world.acts.get(item["activity_id"])
            if act is None or len(item["traveler_ids"]) != 1:
                continue
            start, end, could_join = minutes(item["start"]), minutes(item["end"]), []
            for t in people:
                busy = any(minutes(x["start"]) < end + 30 and start < minutes(x["end"]) + 30
                           for x in schedule[t["id"]][day["date"]])
                too_many_steps = t["max_steps"] is not None and act["steps"] > t["max_steps"]
                wrong_food = t["dietary"] == "vegetarian" and act["category"] == "food" and not act["vegetarian_ok"]
                too_noisy = "שקט" in t["wishes"] and act["category"] != "food" and not act["quiet"]
                too_expensive = act["price_pp"] > money_for(t["id"], remaining, released)
                if t["id"] not in item["traveler_ids"] and not (busy or too_many_steps or wrong_food or too_noisy
                                                                or too_expensive):
                    could_join.append(t["id"])
            found.append({"date": day["date"], "activity_id": act["id"], "name": act["name"],
                          "traveler_id": item["traveler_ids"][0], "could_join": could_join})
    return found


def evenings_alone(scenario, schedule):
    """Every evening on which one traveler stays behind while all the others are out, and who could stay too.

    Someone could stay if nothing they do that evening is something they wished for.
    """
    wishes = {t["id"]: t["wishes"] for t in scenario["travelers"]}
    found = []
    for date in sorted({d for days in schedule.values() for d in days}):
        evening = {i: [x for x in days[date] if x["start"] >= EVENING] for i, days in schedule.items()}
        behind = [i for i, items in evening.items() if not items]
        if len(behind) == 1 and len(evening) > 1:
            could_stay = [i for i, items in evening.items() if items and not any(
                WISH_CATEGORY.get(w) == x["category"] for w in wishes[i] for x in items)]
            found.append({"date": date, "traveler_id": behind[0], "could_stay": could_stay})
    return found


def clock(total):
    return f"{total // 60:02d}:{total % 60:02d}"


def empty_daytime(scenario, plan, world, schedule, remaining, released):
    """Every day on which a traveler has nothing before the evening except meals, and what they could still do then.

    Something fits if adding it breaks no rule of the quest's validator, leaves 30 minutes on each side, fits the money
    that is left, and isn't a noisy activity for someone who asked for quiet.
    """
    people = {t["id"]: t for t in scenario["travelers"]}

    def broken(days):
        fails = []
        v.compute(world, scenario, {**plan, "days": days, "_relax": [*v.RELAX_KEYS]}, fails)
        return {f for f in fails if not f.startswith("budget:")}

    before, found = broken(plan["days"]), []
    for i, days in schedule.items():
        for date, items in days.items():
            if any(x["start"] < EVENING and x["category"] != "food" for x in items):
                continue
            weekday, could_do = v.dow(v.d_of(date)), []
            for act in world.acts.values():
                noisy = "שקט" in people[i]["wishes"] and not act["quiet"]
                if (act["city"] != plan["destination"] or act["category"] == "food" or weekday not in act["days"] or noisy
                        or act["price_pp"] > money_for(i, remaining, released)):
                    continue
                opens, closes = (minutes(x) for x in v.hours_for(act, weekday))
                only = starts_only_at(act)
                starts = [minutes(only)] if only else range(opens, closes - act["duration_min"] + 1, 30)
                for start in starts:
                    end = start + act["duration_min"]
                    if start >= minutes(EVENING) or any(minutes(x["start"]) < end + 30 and start < minutes(x["end"]) + 30
                                                        for x in items):
                        continue
                    extra = {"activity_id": act["id"], "start": clock(start), "end": clock(end), "traveler_ids": [i]}
                    if broken([{**d, "items": [*d["items"], extra]} if d["date"] == date else d for d in plan["days"]]) <= before:
                        could_do.append({"activity_id": act["id"], "name": act["name"]})
                        break
            found.append({"date": date, "traveler_id": i, "could_do": could_do})
    return found


def check(scenario, plan, released=None, daytime=True):
    """`released`: for an alternative that gives up the budget, exactly which limits it gives up (see handoff.py)."""
    world = v.World(str(ROOT / "instructions_and_data" / "data"))
    plan = copy.deepcopy(plan)
    plan["_relax"] = plan.get("relaxes", [])
    fails = []
    if released and "budget" in plan["_relax"]:
        # The validator skips every money rule here. Only the released limits are given up, so the others are put back.
        names = {t["id"]: t["name"] for t in scenario["travelers"]}
        skip = ["budget: העלות האישית של " + names[i] + " (" for i in released["caps"]]
        plan["_relax"] = [r for r in plan["_relax"] if r != "budget"]
        v.compute(world, scenario, plan, fails)
        fails = [f for f in fails if not f.startswith(tuple(skip))
                 and not (released["group"] and re.match(r"budget: העלות \d+ חורגת", f))]
    else:
        v.compute(world, scenario, plan, fails)
    released = released or {"group": "budget" in plan["_relax"], "caps": []}
    costs = plan.get("_computed", {})
    going = plan.get("traveler_ids") or [t["id"] for t in scenario["travelers"]]

    schedule = {i: {d["date"]: [] for d in plan.get("days", [])} for i in going}
    for day in plan.get("days", []):
        for item in sorted(day.get("items", []), key=lambda x: x["start"]):
            act = world.acts.get(item["activity_id"], {})
            only = starts_only_at(act)
            if only and item["start"] != only:
                fails.append(f"activity: {item['activity_id']} ({act['name']}) יוצא פעם אחת ביום ב-{only}, "
                             f"ובתוכנית הוא מתחיל ב-{item['start']} ({day['date']})")
            for i in item["traveler_ids"]:
                if i in schedule:
                    schedule[i][day["date"]].append({
                        "activity_id": item["activity_id"],
                        "name": act.get("name"),
                        "category": act.get("category"),
                        "quiet": act.get("quiet"),
                        "start": item["start"],
                        "end": item["end"],
                        "with": [x for x in item["traveler_ids"] if x != i],
                    })

    hotels = {i: [] for i in going}
    for stay in plan.get("lodging", []):
        hotel = world.hotels.get(stay["hotel_id"], {})
        for room in stay.get("rooms", []):
            for i in room["traveler_ids"]:
                if i in hotels:
                    hotels[i].append({
                        "hotel_id": stay["hotel_id"],
                        "quiet": hotel.get("quiet"),
                        "steps": hotel.get("steps"),
                        "room_type": room["room_type"],
                        "with": [x for x in room["traveler_ids"] if x != i],
                    })

    dates = {}
    for day in plan.get("days", []):
        for item in day.get("items", []):
            dates.setdefault(item["activity_id"], set()).add(day["date"])
    repeats = {a: sorted(ds) for a, ds in dates.items() if len(ds) > 1}

    per_traveler = costs.get("per_traveler", {})
    remaining = {
        "group": scenario["group_budget_ils"] - costs["total"] if costs else None,
        "personal": {t["id"]: t["personal_budget_ils"] - per_traveler[t["id"]]
                     for t in scenario["travelers"]
                     if t["personal_budget_ils"] is not None and t["id"] in per_traveler},
    }
    return {
        "hard_violations": fails,
        "costs": costs,
        "remaining": remaining,
        "hotels": hotels,
        "schedule": schedule,
        "repeats": repeats,
        "alone": travelers_alone(scenario, plan, world, schedule, remaining, released) if costs else [],
        "evenings_alone": evenings_alone(scenario, schedule),
        "empty_daytime": empty_daytime(scenario, plan, world, schedule, remaining, released) if costs and daytime else [],
    }


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    print(json.dumps(check(v.load(sys.argv[1]), v.load(sys.argv[2])), ensure_ascii=False, indent=2))
