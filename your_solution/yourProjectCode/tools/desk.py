"""The travel agent's desk: keeps the order of work, the 3-round limit and the trace.

No AI here. The travel agent calls the other agents and makes the decisions. This script tells
it who is next, builds every agent's input, reads the answers and writes each message to the trace,
so a proposal, a veto or a round can't be skipped or forgotten.

Usage, from the root of the repo:
  python your_solution/yourProjectCode/tools/desk.py start <scenario_id>   begin (replaces an earlier run)
  python your_solution/yourProjectCode/tools/desk.py next <scenario_id>    read the answers, get the next step
"""
import json
import shutil
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_plan import ROOT, check  # noqa: E402
from compare_destinations import WORLD, compare, v  # noqa: E402
from handoff import build_plan, find_package, planner_input, released_limits  # noqa: E402

RUNS = ROOT / "your_solution" / "yourProjectCode" / "runs"
OUTPUTS = ROOT / "your_solution" / "outputs"
NEW = ROOT / "your_solution" / "new-scenarios"  # scenarios that we wrote ourselves, with their results next to them
MAX_ROUNDS = 3
WRITE_ATTEMPTS = 5
MAX_ALTERNATIVES = 3
RELAX_NAMES = {"budget": "הגדלת התקציב", "passport": "חידוש דרכון", "abroad_only": "ויתור על חו\"ל",
               "everyone_travels": "לא כולם נוסעים"}
REQUIRED = {
    "compare": ["status", "comparison"], "revise": ["status", "comparison"],
    "planner": ["days", "tradeoffs", "issue_responses"],
    "money": ["verdict", "issues"], "people": ["verdict", "issues"],
    "choose": ["package_ids"], "question": ["question_for_human"],
}
AGENTS = {"compare": "budget-destinations", "revise": "budget-destinations", "money": "budget-destinations",
          "planner": "itinerary-planner", "people": "traveler-advocate"}


def shekels(amount):
    return f"{amount:,.0f} ש\"ח"


def join(names):
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} ו{names[-1]}"


def city(dest):
    return WORLD.rules["destinations"][dest]["name"]


class Desk:
    def __init__(self, scenario_id):
        self.sid = scenario_id
        ours = NEW / f"{scenario_id}.json"
        self.scenario = v.load(ours if ours.exists() else ROOT / "instructions_and_data" / "scenarios" / f"{scenario_id}.json")
        self.outputs = NEW if ours.exists() else OUTPUTS
        self.names = {t["id"]: t["name"] for t in self.scenario["travelers"]}
        self.dir = RUNS / scenario_id
        self.state = v.load(self.dir / "state.json") if (self.dir / "state.json").exists() else None

    # ---------- files and trace ----------

    def write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        for attempt in range(WRITE_ATTEMPTS):
            try:
                path.write_text(text, encoding="utf-8", newline="\n")
                return
            except OSError:  # on Windows another program can hold a file for a moment
                if attempt == WRITE_ATTEMPTS - 1:
                    raise
                time.sleep(0.5)

    def log(self, agent, action, summary, round_number=1, track=None):
        if track and track["relaxes"]:
            summary = f"[חלופה: {city(track['destination'])}, {self.relax_name(track)}] {summary}"
        trace = self.state["trace"]
        trace.append({"step": len(trace) + 1, "agent": agent, "action": action, "summary": summary, "round": round_number})

    def released(self, option):
        """`option` is a track or one of the budget agent's alternatives."""
        return released_limits(self.scenario, find_package(self.scenario, option["package_id"]), option["relaxes"])

    def relax_name(self, option):
        limits = self.released(option)
        names = [f"הגדלת התקרה האישית של {self.names[i]}" for i in limits["caps"]]
        if "budget" not in option["relaxes"] or limits["group"]:
            names.insert(0, RELAX_NAMES[option["relaxes"][0]])
        return join(names)

    def ask(self, kind, payload, track=None, **extra):
        """Queues one answer we need: from an agent, or a decision of the travel agent itself."""
        self.state["counter"] += 1
        parts = [f"{self.state['counter']:02d}", track["id"] if track else None, kind,
                 f"r{track['round']}" if track else None]
        stem = "_".join(p for p in parts if p)
        self.write(self.dir / f"{stem}_input.json", payload)
        self.state["pending"].append({"kind": kind, "track": track["id"] if track else None,
                                      "input": f"{stem}_input.json", "output": f"{stem}_output.json", **extra})

    # ---------- what each agent gets ----------

    def money_payload(self, task, **extra):
        s = self.scenario
        return {"scenario_id": self.sid, "task": task, "trip": s["trip"], "group_budget_ils": s["group_budget_ils"],
                "abroad_only": s["abroad_only"], "travelers": s["travelers"], **extra}

    def ask_planner(self, track, issues=()):
        payload = planner_input(self.scenario, track["package_id"], track["round"], track["proposal"], issues)
        if track["relaxes"]:
            payload["alternative"] = {"relaxes": self.relax_name(track), "explanation": track["explanation"]}
        limits = self.released(track)
        if limits["group"] or limits["caps"]:
            # This is what the alternative releases, so plan a normal program instead.
            reserve = compare(self.scenario)["destinations"][track["destination"]]["activity_reserve"]
            if limits["group"]:
                payload["money_left"]["group"] = reserve["group"]
            payload["money_left"]["personal"].update({i: reserve["per_traveler"] for i in limits["caps"]})
        self.ask("planner", payload, track)

    def group_tradeoffs(self, track):
        """Decisions of the budget agent that belong in the plan's tradeoffs."""
        package, rows = find_package(self.scenario, track["package_id"]), []
        budget = self.state["budget"]
        if track["relaxes"]:
            rows.append({"issue": "אין תוכנית שעומדת בכל האילוצים",
                         "decision": f"חלופה: {self.relax_name(track)}, {city(track['destination'])}",
                         "reason": track["explanation"]})
            rows += self.missing_money(track, package)
        else:
            compared = " | ".join(f"{city(c['destination'])}, {shekels(c['base_cost'])} לפני פעילויות: {c['summary']}"
                                  for c in budget["comparison"])
            rows.append({"issue": "היה צריך לבחור יעד אחד", "decision": f"נבחרה {city(track['destination'])}",
                         "reason": f"{budget['recommendation']['reason']} ההשוואה המלאה: {compared}"})
        if "passport" in track["relaxes"]:
            blockers = compare(self.scenario)["destinations"][track["destination"]]["blockers"]
            renewing = [name for name in self.names.values()
                        if any(b["relax_key"] == "passport" and name in b["reason"] for b in blockers)]
            total = build_plan(self.scenario, track["package_id"], track["proposal"], track["relaxes"])["budget"]["total"]
            rows.append({"issue": f"חידוש הדרכון של {join(renewing)} לא נכלל בעלות",
                         "decision": f"נשארים {shekels(self.scenario['group_budget_ils'] - total)} מתקציב הקבוצה",
                         "reason": "אין בנתונים מחיר לחידוש, וצריך לבדוק אותו לפני שמזמינים"})
        return rows + self.lodging_tradeoffs(package)

    def missing_money(self, track, package):
        """For an alternative that releases a limit: how much is missing, and how much of it is there before any activity."""
        limits, rows = self.released(track), []
        if limits["group"] or limits["caps"]:
            plan = build_plan(self.scenario, track["package_id"], track["proposal"], track["relaxes"])
            costs = check(self.scenario, plan, daytime=False)["costs"]
            if limits["group"]:
                budget = self.scenario["group_budget_ils"]
                rows.append({"issue": f"חסרים {shekels(costs['total'] - budget)} בתקציב הקבוצה",
                             "decision": f"התוכנית עולה {shekels(costs['total'])}, והתקציב הוא {shekels(budget)}",
                             "reason": f"הנסיעה והלינה לבדן עולות {shekels(package['base_cost'])}"})
            for t in self.scenario["travelers"]:
                if t["id"] in limits["caps"]:
                    cost, cap = costs["per_traveler"][t["id"]], t["personal_budget_ils"]
                    rows.append({"issue": f"ל{t['name']} חסרים {shekels(cost - cap)} מעל התקרה האישית",
                                 "decision": f"החלק של {t['name']} הוא {shekels(cost)}, והתקרה היא {shekels(cap)}",
                                 "reason": f"הנסיעה והלינה לבדן עולות ל{t['name']} {shekels(package['per_traveler'][t['id']])}. "
                                           "התוכנית תקפה רק אם מישהו משלים את ההפרש"})
        return rows

    def lodging_tradeoffs(self, package):
        """Who sleeps where, with whom and for how much. The planner never sees hotel prices, so the script writes it."""
        rows, rooms, per_person, places = [], [], {}, []
        for stay in package["lodging"]:
            hotel = WORLD.hotels[stay["hotel_id"]]
            nights = (v.d_of(stay["check_out"]) - v.d_of(stay["check_in"])).days
            for r in stay["rooms"]:
                rooms.append((stay["hotel_id"], r["room_type"], join([self.names[i] for i in r["traveler_ids"]])))
                for i in r["traveler_ids"]:
                    per_person[i] = hotel["room_price_per_night"][r["room_type"]] * nights / len(r["traveler_ids"])
            places.append((hotel["name"].split(" - ")[0], hotel, [i for r in stay["rooms"] for i in r["traveler_ids"]]))
        if len(places) > 1:
            goals = package["lodging_goals"]
            why = ("זו החלוקה הזולה ביותר שבה מי שביקש שקט ישן במלון שקט" if "cheapest_quiet" in goals or
                   "cheapest_quiet_nobody_alone" in goals else "זו החלוקה הזולה ביותר שמתאימה למגבלות של כולם")
            rows.append({"issue": "הקבוצה מתפצלת בין מלונות",
                         "decision": "; ".join(f"{join([self.names[i] for i in guests])} ב{name}" for name, _, guests in places),
                         "reason": f"{why}. " + ". ".join(f"{name}: {h['stars']} כוכבים, {h['notes']}" for name, h, _ in places)})
        doubles = [hotel_id for hotel_id, kind, _ in rooms if kind == "double"]
        if len(rooms) > 1:
            swap = ". החלפה בין החדרים הזוגיים באותו מלון לא משנה את המחיר" if len(doubles) > len(set(doubles)) else ""
            rows.append({"issue": "התרחיש לא אומר מי מעדיף לחלוק חדר עם מי",
                         "decision": "; ".join(who + (" בחדר ליחיד" if kind == "single" else " בחדר זוגי") for _, kind, who in rooms),
                         "reason": f"החדרים חולקו לפי הסדר ברשימת המטיילים{swap}"})
        if len(set(per_person.values())) > 1:
            single = [who for _, kind, who in rooms if kind == "single"]
            causes = [f"{join(single)} בחדר ליחיד, כי מספר האנשים במלון לא זוגי"] if single else []
            causes += ["המלונות במחירים שונים"] if len(places) > 1 else []
            rows.append({"issue": "הלינה לא עולה אותו דבר לכולם",
                         "decision": ", ".join(f"{self.names[i]} {shekels(per_person[i])}" for i in self.names if i in per_person),
                         "reason": ". ".join(causes)})
        return rows

    def review(self, track):
        """Builds the full plan, runs the rule script and sends it to both reviewers."""
        plan = build_plan(self.scenario, track["package_id"], track["proposal"], track["relaxes"],
                          self.group_tradeoffs(track))
        limits = self.released(track)
        result = check(self.scenario, plan, limits)
        if limits["group"] or limits["caps"]:
            result["released_limits"] = (["the group budget"] if limits["group"] else []) + [
                f"the personal cap of {i}" for i in limits["caps"]]
            # A released limit isn't money that is missing, so the reviewers don't see a negative amount.
            if limits["group"]:
                result["remaining"]["group"] = None
            result["remaining"]["personal"].update({i: None for i in limits["caps"]})
        track["plan"], track["violations"] = plan, result["hard_violations"]
        going = [t for t in self.scenario["travelers"] if t["id"] in plan["traveler_ids"]]
        self.ask("money", {**self.money_payload("check_money"), "plan": plan, "script_result": result}, track)
        self.ask("people", {"scenario_id": self.sid, "round": track["round"], "trip": self.scenario["trip"],
                            "travelers": going, "plan": plan, "script_result": result,
                            "previous_issues": track["people_issues"]}, track)
        return result

    # ---------- the flow ----------

    def start(self):
        if self.dir.exists():
            shutil.rmtree(self.dir)
        for name in (f"trip_plan_{self.sid}.json", f"trace_{self.sid}.json"):
            (self.outputs / name).unlink(missing_ok=True)
        self.state = {"scenario_id": self.sid, "done": False, "counter": 0, "budget": None, "tracks": [],
                      "pending": [], "answers": {}, "trace": []}
        self.log("travel_agent", "propose", f"פותח את {self.scenario['title']} ומבקש מתקציב ויעדים להשוות בין היעדים")
        self.ask("compare", self.money_payload("compare", comparison=compare(self.scenario), previous_issues=[]))

    def add_track(self, track_id, package_id, relaxes=(), explanation=""):
        track = {"id": track_id, "package_id": package_id, "relaxes": list(relaxes), "explanation": explanation,
                 "destination": find_package(self.scenario, package_id)["destination"], "round": 1, "proposal": None,
                 "plan": None, "violations": [], "people_issues": [], "to_planner": [], "status": "working", "open": []}
        self.state["tracks"].append(track)
        self.ask_planner(track)

    def on_compare(self, answer):
        self.state["budget"] = answer
        listed = ", ".join(f"{city(c['destination'])} {shekels(c['base_cost'])}{'' if c['possible'] else ' (לא אפשרי)'}"
                           for c in answer["comparison"])
        if answer["status"] == "recommended":
            pick = answer["recommendation"]
            self.log("budget", "propose", f"משווה לפני פעילויות: {listed}. ממליץ על {city(pick['destination'])} ({pick['package_id']})")
            self.add_track("main", pick["package_id"])
        else:
            self.log("budget", "propose", f"אף יעד לא עומד בכל האילוצים. לפני פעילויות: {listed}. מציע {len(answer['alternatives'])} חלופות")
            self.ask_alternatives(answer["alternatives"])

    def ask_alternatives(self, options):
        self.state["options"] = options
        self.ask("choose", {"decision": "choose_alternatives", "options": options, "choose_between": [2, MAX_ALTERNATIVES]})

    def on_choose(self, answer):
        options = {o["package_id"]: o for o in self.state["options"]}
        chosen = [options[p] for p in answer["package_ids"]]
        self.log("travel_agent", "propose", "מפתח לתוכניות מלאות את החלופות: " + ", ".join(
            f"{city(o['destination'])} ({self.relax_name(o)})" for o in chosen))
        for n, option in enumerate(chosen, 1):
            self.add_track(f"alt{n}", option["package_id"], option["relaxes"], option["explanation"])

    def on_planner(self, track, answer):
        track["proposal"] = {"days": answer["days"], "tradeoffs": answer["tradeoffs"]}
        responses = answer["issue_responses"]
        for n, issue in enumerate(track["people_issues"]):
            match = [r for r in responses if r.get("issue") == issue["issue"]]
            issue["planner_response"] = match[0] if match else responses[n] if n < len(responses) else None
        result = self.review(track)
        facts = f"עלות {shekels(result['costs']['total'])}, הפרות של כללים לפי הסקריפט: {len(result['hard_violations'])}"
        if track["round"] == 1:
            count = sum(len(d["items"]) for d in answer["days"])
            self.log("itinerary", "propose", f"מציע {count} פעילויות ב-{len(answer['days'])} ימים. {facts}", 1, track)
        else:
            fixes = "; ".join(r["response"] for r in responses) or "אין תשובות לבעיות"
            self.log("itinerary", "revise", f"{fixes} ({facts})", track["round"], track)

    def on_revise(self, track, answer):
        self.state["budget"] = {**self.state["budget"], "comparison": answer["comparison"]}
        pick = answer.get("recommendation") or {}
        if pick.get("package_id"):
            track["package_id"], track["destination"] = pick["package_id"], pick["destination"]
            if not track["relaxes"]:
                self.state["budget"]["recommendation"] = pick
        fixes = "; ".join(r["response"] for r in answer.get("issue_responses", []))
        self.log("budget", "revise", f"{fixes or 'בוחר חבילה מחדש'} ({track['package_id']})", track["round"], track)
        self.ask_planner(track, track["to_planner"])

    def on_reviews(self, track, money, people):
        must = []
        for agent, answer in (("budget", money), ("advocate", people)):
            blocking = [i for i in answer["issues"] if i.get("must_fix")]
            comments = "; ".join(i["issue"] for i in answer["issues"] if not i.get("must_fix"))
            notes = f". הערות: {comments}" if comments else ""
            for n, issue in enumerate(blocking, 1):
                # Comments never cause a veto, but they are written next to it so that they aren't lost.
                last = n == len(blocking)
                self.log(agent, "veto", issue["issue"].rstrip(".") + (notes if last else ""), track["round"], track)
            if not blocking:
                self.log(agent, "approve", f"מאשר{notes}", track["round"], track)
            must += blocking
        if track["violations"] and not must:
            # Safety net: a broken rule never gets through, even if both reviewers missed it.
            must = [{"type": "hard_limit", "must_fix": True, "send_to": "itinerary", "issue": f} for f in track["violations"]]
            self.log("travel_agent", "veto", "הסקריפט מצא הפרות שהבודקים לא ציינו: " + "; ".join(track["violations"]), track["round"], track)

        if not must:
            track["status"] = "approved"
            self.log("travel_agent", "approve", "כל הבודקים אישרו. התוכנית מוכנה", track["round"], track)
        elif track["round"] < MAX_ROUNDS:
            track["round"] += 1
            track["people_issues"] = [dict(i) for i in people["issues"] if i.get("must_fix")]
            to_budget = [i for i in must if i.get("send_to") == "budget"]
            track["to_planner"] = [i for i in must if i not in to_budget]
            targets = [name for name, items in (("תקציב ויעדים", to_budget), ("מתכנן המסלול", track["to_planner"])) if items]
            self.log("travel_agent", "revise", f"מחזיר לתיקון אצל {' ואצל '.join(targets)}. בעיות לתיקון: {len(must)}", track["round"], track)
            if to_budget:
                self.ask("revise", self.money_payload("revise", comparison=compare(self.scenario), previous_issues=to_budget,
                                                      current_package_id=track["package_id"]), track)
            else:
                self.ask_planner(track, track["to_planner"])
        elif track["violations"]:
            track["status"] = "failed"
            self.log("travel_agent", "escalate", f"אחרי {MAX_ROUNDS} סבבים עדיין נשברת מגבלה קשיחה: " + "; ".join(track["violations"]), track["round"], track)
        else:
            track["status"], track["open"] = "open", must
            self.log("travel_agent", "escalate", f"אחרי {MAX_ROUNDS} סבבים אין הסכמה על: " + "; ".join(i["issue"] for i in must)
                     + ". התוכנית תקינה, וההכרעה עוברת לנועה", track["round"], track)

    def when_tracks_are_done(self):
        """Every plan is approved, open or failed: finish, or ask the travel agent for the question to Noa."""
        tracks = self.state["tracks"]
        main = next((t for t in tracks if t["id"] == "main"), None)
        alternatives = [t for t in tracks if t["id"] != "main" and t["status"] != "failed"]
        if main and main["status"] == "approved":
            return self.finish(main["plan"])
        if main and main["status"] == "open":
            return self.ask("question", {"decision": "question_for_open_issues", "open_issues": main["open"]})
        if main and len(tracks) == 1:
            return self.ask_alternatives(self.fallback_options())
        if len(alternatives) < 2:
            raise SystemExit("Fewer than 2 alternatives survived 3 rounds. A person has to look at this run.")
        data = compare(self.scenario)["destinations"]
        facts = [{"destination": city(d), "blocked_by": [b["reason"] for b in x["blockers"]],
                  "cheapest_before_activities": x["packages"][0]["base_cost"],
                  "all_packages_over_budget": x["all_packages_over_budget"]} for d, x in data.items()]
        for fact, x in zip(facts, data.values()):
            low = {i: min(p["per_traveler"][i] for p in x["packages"]) for i, left in x["packages"][0]["remaining_personal"].items()
                   if all(p["remaining_personal"][i] < 0 for p in x["packages"])}
            if low:
                fact["personal_caps_too_low"] = [{"traveler": t["name"], "cap": t["personal_budget_ils"], "cheapest_before_activities": low[t["id"]]}
                                                 for t in self.scenario["travelers"] if t["id"] in low]
        self.ask("question", {
            "decision": "question_for_infeasible", "group_budget_ils": self.scenario["group_budget_ils"], "destinations": facts,
            "main_plan_failed_on": main["violations"] if main else [],
            "alternatives": [{"destination": city(t["destination"]), "relaxes": t["relaxes"], "explanation": t["explanation"],
                              "travelers": [self.names[i] for i in t["plan"]["traveler_ids"]],
                              "total_cost": t["plan"]["budget"]["total"],
                              "not_ideal": [r["issue"] for r in t["plan"]["tradeoffs"][1:]],
                              "open_issues": [i["issue"] for i in t["open"]]} for t in alternatives]})

    def fallback_options(self):
        """If the recommended plan can't be saved: one alternative for each constraint that can be released."""
        options = []
        for dest, x in compare(self.scenario)["destinations"].items():
            keys = [b["relax_key"] for b in x["blockers"]] or ["budget"]
            groups = [(keys, x)] if len(keys) == 1 else []
            if "without_blocked_travelers" in x and len(keys) == 1:
                groups.append((["everyone_travels"], x["without_blocked_travelers"]))
            for relaxes, group in groups:
                rows = [p for p in group["packages"] if p["covers_reserve"]] or group["packages"]
                options.append({"relaxes": relaxes, "destination": dest, "package_id": rows[0]["package_id"],
                                "explanation": f"{RELAX_NAMES[relaxes[0]]}: {city(dest)}, {shekels(rows[0]['base_cost'])} לפני פעילויות"})
        return options

    def on_question(self, answer, asked):
        question = answer["question_for_human"]
        if asked["decision"] == "question_for_open_issues":
            plan = next(t for t in self.state["tracks"] if t["id"] == "main")
            self.add_open_issues(plan)
            self.log("travel_agent", "escalate", f"שואל את נועה: {question}", plan["round"])
            return self.finish({**plan["plan"], "question_for_human": question})
        alternatives = [t for t in self.state["tracks"] if t["id"] != "main" and t["status"] != "failed"]
        for t in alternatives:
            self.add_open_issues(t)
        self.log("travel_agent", "escalate", f"אי אפשר לעמוד בכל האילוצים. שואל את נועה: {question}")
        self.finish({"scenario_id": self.sid, "status": "infeasible", "violated_constraints": answer["violated_constraints"],
                     "question_for_human": question, "alternatives": [t["plan"] for t in alternatives]})

    def add_open_issues(self, track):
        track["plan"]["tradeoffs"] += [
            {"issue": i["issue"], "decision": "נשאר פתוח ומועבר להכרעה של נועה", "reason": f"אין הסכמה בצוות אחרי {MAX_ROUNDS} סבבי תיקון"}
            for i in track["open"]]

    def finish(self, plan):
        self.write(self.outputs / f"trip_plan_{self.sid}.json", plan)
        self.write(self.outputs / f"trace_{self.sid}.json", self.state["trace"])
        world = v.World(str(ROOT / "instructions_and_data" / "data"))
        fails, warnings = v.check_trip_plan(world, self.scenario, json.loads(json.dumps(plan)))
        more_fails, more_warnings = v.check_trace(self.state["trace"], self.scenario, plan["status"])
        self.state["done"] = True
        self.state["result"] = {"plan_status": plan["status"], "total_ils": plan.get("budget", {}).get("total"),
                                "validator_errors": fails + more_fails, "validator_warnings": warnings + more_warnings,
                                "rounds": {t["id"]: t["round"] for t in self.state["tracks"]}}

    # ---------- reading answers ----------

    def problem_with(self, item, answer):
        missing = [k for k in REQUIRED[item["kind"]] if k not in answer]
        if missing:
            return f"missing fields: {', '.join(missing)}"
        if item["kind"] == "choose":
            known = [o["package_id"] for o in self.state["options"]]
            picked = answer["package_ids"]
            if not 2 <= len(set(picked)) <= MAX_ALTERNATIVES or any(p not in known for p in picked):
                return f"package_ids must be 2 to {MAX_ALTERNATIVES} different IDs out of {known}"
        if item["kind"] == "question" and v.load(self.dir / item["input"])["decision"] == "question_for_infeasible" \
                and not answer.get("violated_constraints"):
            return "violated_constraints is missing"
        if item["kind"] in ("compare", "revise"):
            used = [c["package_id"] for c in answer["comparison"]] + [a["package_id"] for a in answer.get("alternatives", [])]
            if answer.get("recommendation"):
                used.append(answer["recommendation"]["package_id"])
            for package_id in used:
                try:
                    find_package(self.scenario, package_id)
                except KeyError as error:
                    return str(error)
            if answer["status"] == "no_option" and len(answer.get("alternatives", [])) < 2:
                return "no_option needs at least 2 alternatives"
        if item["kind"] == "planner":
            known = {i["activity_id"] for i in v.load(self.dir / item["input"])["activities"]}
            unknown = {i["activity_id"] for d in answer["days"] for i in d["items"]} - known
            if unknown:
                return f"activities that don't exist at this destination: {sorted(unknown)}"
        return None

    def next(self):
        if self.state["done"]:
            return
        ready = []
        for item in self.state["pending"]:
            path = self.dir / item["output"]
            if not path.exists():
                continue
            try:
                answer = json.loads(path.read_text(encoding="utf-8-sig"))
                problem = self.problem_with(item, answer)
            except (json.JSONDecodeError, TypeError, KeyError) as error:
                problem = f"not a valid answer: {error!r}"
            if problem:
                # Keep the bad answer for the record and ask again under a new name.
                item["attempt"] = item.get("attempt", 1) + 1
                item["output"] = item["output"].replace(".json", "").split("_try")[0] + f"_try{item['attempt']}.json"
                item["problem"] = problem
                if item["attempt"] > 3:
                    raise SystemExit(f"{item['kind']} failed 3 times: {problem}")
            else:
                ready.append((item, answer))
        if len(ready) < len(self.state["pending"]):
            return  # handle a step only when every answer in it has arrived
        self.state["pending"] = []
        tracks = {t["id"]: t for t in self.state["tracks"]}
        reviews = {}
        for item, answer in ready:
            kind, track = item["kind"], tracks.get(item["track"])
            if kind == "compare":
                self.on_compare(answer)
            elif kind == "choose":
                self.on_choose(answer)
            elif kind == "question":
                self.on_question(answer, v.load(self.dir / item["input"]))
            elif kind == "planner":
                self.on_planner(track, answer)
            elif kind == "revise":
                self.on_revise(track, answer)
            else:
                reviews.setdefault(track["id"], {})[kind] = answer
        for track_id, both in reviews.items():
            self.on_reviews(tracks[track_id], both["money"], both["people"])
        if not self.state["pending"] and not self.state["done"]:
            self.when_tracks_are_done()

    def instructions(self):
        if self.state["done"]:
            return {"step": "done", **self.state["result"]}
        calls, decisions = [], []
        for item in self.state["pending"]:
            output = (self.dir / item["output"]).as_posix()
            note = {"previous_answer_was_rejected": item["problem"]} if "problem" in item else {}
            if item["kind"] in AGENTS:
                prompt = f"Your input file: {(self.dir / item['input']).as_posix()}\nWrite your answer to this output file: {output}"
                if note:
                    prompt += f"\nYour previous answer was rejected: {item['problem']}"
                calls.append({"agent": AGENTS[item["kind"]], "prompt": prompt, "answer_arrived": (self.dir / item["output"]).exists()})
            else:
                decisions.append({**v.load(self.dir / item["input"]), "write_your_decision_to": output, **note})
        return {"step": "call", "calls": calls} if calls else {"step": "decide", "decisions": decisions}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 3 or sys.argv[1] not in ("start", "next"):
        raise SystemExit(__doc__)
    desk = Desk(sys.argv[2])
    if sys.argv[1] == "start":
        desk.start()
    elif desk.state is None:
        raise SystemExit("No run yet. Use start first.")
    else:
        desk.next()
    desk.write(desk.dir / "state.json", desk.state)
    print(json.dumps(desk.instructions(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
