"""Prices every allowed destination for one scenario. No AI here: only sums and rules.

Usage: python your_solution/yourProjectCode/tools/compare_destinations.py <scenario.json>
Prints JSON. For each destination: what blocks it, priced packages (transport + hotel),
and which activities each traveler can join. The budget agent chooses between the packages.
"""
import datetime as dt
import itertools
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "instructions_and_data" / "selfValidationTool"))
import validate as v  # noqa: E402

WORLD = v.World(str(ROOT / "instructions_and_data" / "data"))
QUIET = "שקט"


def clock(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def transport_options(scenario, dest, ids):
    """Every sensible outbound + return pair: no other pair is both cheaper and longer."""
    start, end = scenario["trip"]["start_date"], scenario["trip"]["end_date"]
    info, timing = WORLD.rules["destinations"][dest], WORLD.rules["timing"]

    def running(direction, date):
        return [t for t in WORLD.transport.values() if t["city"] == dest
                and t["direction"] == direction and v.dow(v.d_of(date)) in t["days"]]

    pairs = []
    for out, back in itertools.product(running("outbound", start), running("return", end)):
        buffer = timing["flight_checkin_buffer_min"] if back["mode"] == "flight" else timing["bus_buffer_min"]
        first = v.tmin(out["arrive"]) + info["transfer_min"]
        last = v.tmin(back["depart"]) - buffer - info["transfer_min"]
        pairs.append({"price_pp": out["price_pp"] + back["price_pp"], "minutes": last - first,
                      "first_activity_from": clock(first), "last_activity_until": clock(last),
                      "transport": [{"transport_id": out["id"], "date": start, "traveler_ids": ids},
                                    {"transport_id": back["id"], "date": end, "traveler_ids": ids}]})
    best = []
    for p in sorted(pairs, key=lambda p: (p["price_pp"], -p["minutes"])):
        if not best or p["minutes"] > best[-1]["minutes"]:
            best.append(p)
    for p in best:
        del p["minutes"]
    return best


def lodging_options(scenario, dest, ids):
    """Cheapest layout for each goal: price, one hotel, quiet for whoever asked, nobody alone in a hotel."""
    people = {t["id"]: t for t in scenario["travelers"]}
    start, end = scenario["trip"]["start_date"], scenario["trip"]["end_date"]
    hotels = [h for h in WORLD.hotels.values() if h["city"] == dest]
    layouts = []
    for combo in itertools.product(hotels, repeat=len(ids)):
        if any(people[i]["max_steps"] is not None and h["steps"] > people[i]["max_steps"]
               for i, h in zip(ids, combo)):
            continue
        lodging, nightly, alone = [], 0, []
        for hotel in hotels:
            guests = [i for i, h in zip(ids, combo) if h is hotel]
            if not guests:
                continue
            if len(guests) == 1:
                alone += guests
            # Rooms follow the order of the scenario. With an odd number someone is alone in a room, and that
            # isn't a traveler with a personal cap whenever somebody else can take it.
            free = [i for i in guests if people[i]["personal_budget_ils"] is None]
            if len(guests) % 2 and guests[-1] not in free and free:
                guests.remove(free[-1])
                guests.append(free[-1])
            rooms = [guests[n:n + 2] for n in range(0, len(guests), 2)]
            rooms = [{"room_type": "double" if len(r) == 2 else "single", "traveler_ids": r} for r in rooms]
            nightly += sum(hotel["room_price_per_night"][r["room_type"]] for r in rooms)
            lodging.append({"hotel_id": hotel["id"], "check_in": start, "check_out": end, "rooms": rooms})
        layouts.append({
            "nightly": nightly, "lodging": lodging, "alone_in_hotel": alone,
            "quiet_wish_met": all(h["quiet"] for i, h in zip(ids, combo) if QUIET in people[i]["wishes"]),
        })
    goals = {
        "cheapest": lambda x: True,
        "cheapest_one_hotel": lambda x: len(x["lodging"]) == 1,
        "cheapest_quiet": lambda x: x["quiet_wish_met"],
        "cheapest_quiet_nobody_alone": lambda x: x["quiet_wish_met"] and not x["alone_in_hotel"],
        "cheapest_quiet_one_hotel": lambda x: x["quiet_wish_met"] and len(x["lodging"]) == 1,
    }
    chosen = []
    for goal, fits in goals.items():
        match = min(filter(fits, layouts), key=lambda x: (x["nightly"], len(x["alone_in_hotel"]), len(x["lodging"])), default=None)
        if match is None:
            continue
        if match in [c["layout"] for c in chosen]:
            next(c for c in chosen if c["layout"] == match)["goals"].append(goal)
        else:
            chosen.append({"goals": [goal], "layout": match})
    return [{"goals": c["goals"], **{k: x for k, x in c["layout"].items() if k != "nightly"}} for c in chosen]


def packages(scenario, dest, ids, reserve_pp, relaxes=()):
    everyone = [t["id"] for t in scenario["travelers"]]
    documents = [{"doc_id": d, "traveler_ids": ids} for d in WORLD.rules["destinations"][dest]["documents"]]
    transports, lodgings = transport_options(scenario, dest, ids), lodging_options(scenario, dest, ids)
    rows, blockers = [], {}
    suffix = "" if ids == everyone else "-PART"
    for (tn, t), (ln, l) in itertools.product(enumerate(transports, 1), enumerate(lodgings, 1)):
        plan = {"destination": dest, "traveler_ids": ids, "transport": t["transport"], "lodging": l["lodging"],
                "days": [], "documents": documents, "_relax": list(relaxes)}
        fails = []
        v.compute(WORLD, scenario, plan, fails)
        cost = plan["_computed"]
        over = []
        for f in fails:
            key = f.split(":")[0]
            if key == "budget" and "budget.total" in f:
                continue
            if key == "budget":
                over.append(f)
            elif key in ("passport", "abroad_only"):
                blockers[key] = f
            else:
                raise RuntimeError(f"unexpected violation in {dest}: {f}")
        left = scenario["group_budget_ils"] - cost["total"]
        personal = {p["id"]: p["personal_budget_ils"] - cost["per_traveler"][p["id"]]
                    for p in scenario["travelers"] if p["personal_budget_ils"] is not None and p["id"] in ids}
        rows.append({
            "package_id": f"{dest}{suffix}-T{tn}-L{ln}",
            "base_cost": cost["total"],
            "by_category": cost["by_category"],
            "remaining_group": left,
            "remaining_personal": personal,
            "covers_reserve": left >= reserve_pp * len(ids) and all(x >= reserve_pp for x in personal.values()),
            "per_traveler": cost["per_traveler"],
            "over_budget": over,
        })
    return {
        "blockers": [{"relax_key": k, "reason": r} for k, r in blockers.items()],
        "transport_options": {f"T{n}": t for n, t in enumerate(transports, 1)},
        "lodging_options": {f"L{n}": l for n, l in enumerate(lodgings, 1)},
        "documents": documents,
        "packages": sorted(rows, key=lambda r: r["base_cost"]),
    }


def activities(scenario, dest):
    start, end = v.d_of(scenario["trip"]["start_date"]), v.d_of(scenario["trip"]["end_date"])
    dates = [start + dt.timedelta(days=n) for n in range((end - start).days + 1)]
    rows = []
    for a in WORLD.acts.values():
        if a["city"] != dest:
            continue
        cannot = [t["id"] for t in scenario["travelers"]
                  if (t["max_steps"] is not None and a["steps"] > t["max_steps"])
                  or (t["dietary"] == "vegetarian" and a["category"] == "food" and not a["vegetarian_ok"])]
        rows.append({"activity_id": a["id"], "name": a["name"], "category": a["category"], "price_pp": a["price_pp"],
                     "quiet": a["quiet"], "open_dates": [str(d) for d in dates if v.dow(d) in a["days"]],
                     "cannot_join": cannot})
    # Yardstick: on every date, the cheapest meal plus a mid-priced activity that everyone can join.
    reserve = 0
    for date in map(str, dates):
        fits = [r for r in rows if date in r["open_dates"] and not r["cannot_join"]]
        meals = [r["price_pp"] for r in fits if r["category"] == "food"]
        other = [r["price_pp"] for r in fits if r["category"] != "food"]
        reserve += (min(meals) if meals else 0) + (statistics.median(other) if other else 0)
    return {"suitable_for_everyone": sum(not r["cannot_join"] and bool(r["open_dates"]) for r in rows),
            "reserve_pp": round(reserve), "list": rows}


def add_plans_without_capped_travelers(scenario, everyone, result):
    """Nothing is possible. Where a personal cap is lower than every package, price the trip without that traveler too."""
    for dest, found in result.items():
        too_low = [t["id"] for t in scenario["travelers"] if t["personal_budget_ils"] is not None
                   and all(p["remaining_personal"][t["id"]] < 0 for p in found["packages"])]
        home = set(too_low) | set(found.get("without_blocked_travelers", {}).get("staying_home", []))
        going = [i for i in everyone if i not in home]
        if too_low and going:
            found["without_blocked_travelers"] = {
                "staying_home": [i for i in everyone if i in home], "relax_key": "everyone_travels",
                **packages(scenario, dest, going, found["activity_reserve"]["per_traveler"], ["everyone_travels"])}


def compare(scenario):
    everyone = [t["id"] for t in scenario["travelers"]]
    result = {}
    for dest in scenario["destinations_allowed"]:
        todo = activities(scenario, dest)
        reserve = todo.pop("reserve_pp")
        found = packages(scenario, dest, everyone, reserve)
        within = [p for p in found["packages"] if not p["over_budget"]]
        found = {"name": WORLD.rules["destinations"][dest]["name"],
                 "possible": not found["blockers"] and bool(within),
                 "all_packages_over_budget": not within,
                 "activity_reserve": {"per_traveler": reserve, "group": reserve * len(everyone)},
                 **found, "activities": todo}
        blocked = [t["id"] for t in scenario["travelers"]
                   if any(b["relax_key"] == "passport" and t["name"] in b["reason"] for b in found["blockers"])]
        if blocked:
            found["without_blocked_travelers"] = {
                "staying_home": blocked, "relax_key": "everyone_travels",
                **packages(scenario, dest, [i for i in everyone if i not in blocked], reserve, ["everyone_travels"])}
        result[dest] = found
    if not any(x["possible"] for x in result.values()):
        add_plans_without_capped_travelers(scenario, everyone, result)
    return {"scenario_id": scenario["scenario_id"], "group_budget_ils": scenario["group_budget_ils"], "destinations": result}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    print(json.dumps(compare(v.load(sys.argv[1])), ensure_ascii=False, indent=2))
