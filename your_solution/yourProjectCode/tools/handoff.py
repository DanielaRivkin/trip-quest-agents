"""Builds what moves between the agents. No AI here: it only copies, joins and adds up.

- planner_input: what the itinerary planner gets, for a package the budget agent chose
- build_plan:    package + days + tradeoffs = a full trip_plan with the exact total
"""
import datetime as dt
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_plan import check, starts_only_at  # noqa: E402
from compare_destinations import WORLD, compare, v  # noqa: E402


def trip_dates(scenario):
    start, end = v.d_of(scenario["trip"]["start_date"]), v.d_of(scenario["trip"]["end_date"])
    return [start + dt.timedelta(days=n) for n in range((end - start).days + 1)]


def find_package(scenario, package_id):
    """Returns the package with its transport, lodging and documents spelled out."""
    for dest, data in compare(scenario)["destinations"].items():
        for group in (data, data.get("without_blocked_travelers")):
            for row in (group or {}).get("packages", []):
                if row["package_id"] == package_id:
                    t, l = package_id.split("-")[-2:]
                    transport, lodging = group["transport_options"][t], group["lodging_options"][l]
                    return {**row, "destination": dest, "documents": group["documents"],
                            "transport": transport["transport"], "lodging": lodging["lodging"],
                            "lodging_goals": lodging["goals"],
                            "first_activity_from": transport["first_activity_from"],
                            "last_activity_until": transport["last_activity_until"]}
    raise KeyError(f"no such package: {package_id}")


def released_limits(scenario, package, relaxes):
    """What an alternative that gives up the budget really gives up: the limits its package breaks before any activity.

    Every other limit still counts. If the package breaks none, it's the group budget that is released.
    """
    if "budget" not in relaxes:
        return {"group": False, "caps": []}
    caps = [i for i, left in package["remaining_personal"].items() if left < 0]
    return {"group": package["remaining_group"] < 0 or not caps, "caps": caps}


def planner_input(scenario, package_id, round_number=1, current=None, issues=()):
    package = find_package(scenario, package_id)
    going = list(package["per_traveler"])
    travelers = [t for t in scenario["travelers"] if t["id"] in going]
    dates = trip_dates(scenario)
    activities = []
    for a in WORLD.acts.values():
        if a["city"] != package["destination"]:
            continue
        activities.append({
            "activity_id": a["id"], "name": a["name"], "category": a["category"], "quiet": a["quiet"],
            "price_pp": a["price_pp"], "duration_min": a["duration_min"], "steps": a["steps"],
            "cannot_join": [t["id"] for t in travelers
                            if (t["max_steps"] is not None and a["steps"] > t["max_steps"])
                            or (t["dietary"] == "vegetarian" and a["category"] == "food" and not a["vegetarian_ok"])],
            "starts_only_at": starts_only_at(a), "notes": a["notes"],
            "open_hours": {str(d): list(v.hours_for(a, v.dow(d))) for d in dates if v.dow(d) in a["days"]},
        })
    hotels = [{"hotel_id": s["hotel_id"], "quiet": WORLD.hotels[s["hotel_id"]]["quiet"], "rooms": s["rooms"]}
              for s in package["lodging"]]
    current = current or {}
    return {
        "scenario_id": scenario["scenario_id"],
        "round": round_number,
        "alternative": None,
        "travelers": travelers,
        "dates": [{"date": str(d), "weekday": v.dow(d)} for d in dates],
        "package": {"package_id": package_id, "destination": package["destination"], "hotels": hotels,
                    "first_activity_from": package["first_activity_from"],
                    "last_activity_until": package["last_activity_until"]},
        "money_left": {"group": package["remaining_group"], "personal": package["remaining_personal"]},
        "activities": activities,
        "current_days": current.get("days", []),
        "current_tradeoffs": current.get("tradeoffs", []),
        "previous_issues": list(issues),
    }


def merge_tradeoffs(rows):
    """The planner writes one entry for each traveler. Entries of different travelers about the same issue become one."""
    merged, seen = [], {}
    for row in rows:
        who, first = row.get("traveler_id"), seen.get(row["issue"])
        if who is None or first is None or who in first["traveler_ids"]:
            entry = {**row, "traveler_ids": [who]} if who else dict(row)
            merged.append(entry)
            if who:
                seen.setdefault(row["issue"], entry)
            continue
        first["traveler_ids"].append(who)
        for key in ("decision", "reason"):
            if row[key].rstrip(".") not in first[key]:
                first[key] = row[key] if first[key].rstrip(".") in row[key] else f"{first[key].rstrip('.')}; {row[key]}"
    for entry in merged:
        if len(entry.get("traveler_ids", [])) > 1:
            entry["traveler_id"] = None
        else:
            entry.pop("traveler_ids", None)
    return merged


def build_plan(scenario, package_id, proposal, relaxes=(), extra_tradeoffs=()):
    package = find_package(scenario, package_id)
    plan = {
        "scenario_id": scenario["scenario_id"],
        "status": "feasible",
        "destination": package["destination"],
        "traveler_ids": list(package["per_traveler"]),
        "transport": package["transport"],
        "lodging": package["lodging"],
        "days": proposal["days"],
        "documents": package["documents"],
        "tradeoffs": merge_tradeoffs([*extra_tradeoffs, *proposal["tradeoffs"]]),
    }
    if relaxes:
        plan["relaxes"] = list(relaxes)
    costs = check(scenario, plan, daytime=False)["costs"]
    plan["budget"] = {"total": costs["total"], "by_category": costs["by_category"]}
    return plan
