"""Tests of the travel agent's desk: the 3 rounds, the stop, the question to Noa, the rooms and the evenings.

No AI here. The agents' answers are recorded ones from runs/, or written by hand to force a situation that
didn't happen in the four scenarios. Everything is written to a temporary folder, so outputs/ and runs/ stay as they are.

Usage, from the root of the repo:
  python your_solution/yourProjectCode/tests/test_rounds.py
"""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import desk as d  # noqa: E402
from handoff import merge_tradeoffs  # noqa: E402

SAVED_RUNS, SAVED_OUTPUTS = d.RUNS, d.OUTPUTS
APPROVE = {"verdict": "approve", "issues": []}
OBSERVATORY = "A-ETH-03"  # 40 steps, and Dana can climb 10


def saved(sid, name):
    return d.v.load(SAVED_RUNS / sid / name)


def veto(kind, text):
    return {"verdict": "veto", "issues": [{"type": kind, "must_fix": True, "send_to": "itinerary", "issue": text}]}


class DeskTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        d.RUNS, d.OUTPUTS = Path(self.temp.name) / "runs", Path(self.temp.name) / "outputs"

    def tearDown(self):
        d.RUNS, d.OUTPUTS = SAVED_RUNS, SAVED_OUTPUTS
        self.temp.cleanup()

    def run_desk(self, sid, answer, scenario=None):
        """Runs a scenario to the end. answer(item, input) plays all the agents."""
        desk = d.Desk(sid)
        desk.scenario, desk.outputs = scenario or desk.scenario, d.OUTPUTS
        desk.start()
        for _ in range(40):
            if desk.state["done"]:
                break
            for item in desk.state["pending"]:
                reply = answer(item, d.v.load(desk.dir / item["input"]))
                desk.write(desk.dir / item["output"], reply)
            desk.next()
        self.assertTrue(desk.state["done"], "the run never stopped")
        plan = d.v.load(d.OUTPUTS / f"trip_plan_{sid}.json")
        self.assertEqual(desk.state["result"]["validator_errors"], [])
        return plan, desk.state["trace"]

    def s2(self, planner, people, money=APPROVE):
        """Scenario 2 with the recorded choice of a destination, and with these answers from the other agents."""
        def answer(item, given):
            if item["kind"] == "compare":
                return saved("s2", "01_compare_output.json")
            if item["kind"] == "choose":
                return {"package_ids": [o["package_id"] for o in given["options"]][:2]}
            if item["kind"] == "question":
                return {"question_for_human": "מה עדיף?", "violated_constraints": ["מגבלה שנשברה"]}
            if item["kind"] == "planner":
                return planner(item, given)
            return money if item["kind"] == "money" else people
        return self.run_desk("s2", answer)

    def test_saved_results_come_from_the_saved_answers(self):
        """The recorded answers of each run lead to exactly the plan and the trace that were submitted."""
        for sid in ("s1", "s2", "s3", "s4", "s5", "s6", "s7"):
            with self.subTest(sid):
                folder = SAVED_OUTPUTS if sid < "s5" else d.NEW
                plan, trace = self.run_desk(sid, lambda item, given: saved(sid, item["output"]))
                self.assertEqual(plan, d.v.load(folder / f"trip_plan_{sid}.json"))
                self.assertEqual(trace, d.v.load(folder / f"trace_{sid}.json"))

    def test_disagreement_after_3_rounds_goes_to_noa(self):
        """The plan breaks no rule but the advocate never agrees: the plan goes out with the problem written in it."""
        good = saved("s2", "02_main_planner_r1_output.json")
        plan, trace = self.s2(lambda item, given: good, veto("unreported_wish", "אין הסכמה על השקט של נועה"))
        self.assertEqual(plan["status"], "feasible")
        self.assertEqual(plan["question_for_human"], "מה עדיף?")
        self.assertEqual(plan["tradeoffs"][-1]["issue"], "אין הסכמה על השקט של נועה")
        self.assertEqual([e["round"] for e in trace if e["action"] == "veto"], [1, 2, 3])
        self.assertEqual(sum(e["agent"] == "itinerary" for e in trace), 3)
        self.assertEqual(trace[-1]["action"], "escalate")

    def test_broken_rule_after_3_rounds_stops_the_plan(self):
        """The plan still sends Dana up 40 steps after 3 rounds: it never goes out, and Noa gets alternatives."""
        good = saved("s2", "02_main_planner_r1_output.json")
        broken = copy.deepcopy(good)
        visits = [i for day in broken["days"] for i in day["items"] if i["activity_id"] == OBSERVATORY]
        self.assertTrue(visits, "the recorded plan has no visit to the observatory")
        visits[0]["traveler_ids"] = visits[0]["traveler_ids"] + ["dana"]

        def planner(item, given):
            if item["track"] == "main":
                return broken
            return {"days": [{"date": x["date"], "items": []} for x in given["dates"]], "tradeoffs": [], "issue_responses": []}

        # Both reviewers approve on purpose. The script has to catch it without them.
        plan, trace = self.s2(planner, APPROVE)
        self.assertEqual(plan["status"], "infeasible")
        self.assertGreaterEqual(len(plan["alternatives"]), 2)
        self.assertTrue(plan["question_for_human"])
        self.assertEqual([(e["agent"], e["round"]) for e in trace if e["action"] == "veto"],
                         [("travel_agent", 1), ("travel_agent", 2), ("travel_agent", 3)])

    def test_hotel_problem_goes_back_to_the_budget_agent(self):
        """A veto on the hotel isn't the planner's to fix: the budget agent picks another package and only then the days."""
        good = saved("s2", "02_main_planner_r1_output.json")
        first = saved("s2", "01_compare_output.json")
        old = first["recommendation"]["package_id"]
        packages = d.compare(d.Desk("s2").scenario)["destinations"]["ETH"]["packages"]
        flights = old.rsplit("-", 1)[0]  # keep them, so that the recorded days still fit
        new = next(p["package_id"] for p in packages if p["package_id"] != old and p["package_id"].startswith(flights))
        order = []

        def answer(item, given):
            order.append(item["kind"])
            if item["kind"] == "compare":
                return first
            if item["kind"] == "revise":
                self.assertEqual((given["current_package_id"], len(given["previous_issues"])), (old, 1))
                return {**first, "recommendation": {**first["recommendation"], "package_id": new},
                        "issue_responses": [{"issue": "מלון", "response": "הוחלף המלון"}]}
            if item["kind"] == "planner":
                return good
            if item["kind"] == "people" and given["round"] == 1:
                return {"verdict": "veto", "issues": [{"type": "hard_limit", "must_fix": True, "send_to": "budget", "issue": "המלון לא מתאים"}]}
            return APPROVE

        plan, trace = self.run_desk("s2", answer)
        self.assertEqual(order[:5], ["compare", "planner", "money", "people", "revise"])
        self.assertEqual(plan["lodging"], d.find_package(d.Desk("s2").scenario, new)["lodging"])
        self.assertIn(("budget", "revise", 2), [(e["agent"], e["action"], e["round"]) for e in trace])

    def test_comments_next_to_a_veto_are_kept(self):
        """What a reviewer only comments on reaches the trace also when the same answer has a veto."""
        good, comment = saved("s2", "02_main_planner_r1_output.json"), "הדרכון עוד לא חודש"
        review = veto("unreported_wish", "חסר ויתור")
        review["issues"].append({"type": "comment", "must_fix": False, "issue": comment})
        _, trace = self.s2(lambda item, given: good, review)
        vetoes = [e["summary"] for e in trace if e["action"] == "veto"]
        self.assertEqual(vetoes, [f"חסר ויתור. הערות: {comment}"] * 3)

    def test_rooms(self):
        """In every package: rooms follow the scenario's order, and a personal cap never pays for a single room
        that somebody else in the same hotel could take."""
        for sid in ("s1", "s2", "s3", "s4"):
            scenario = d.Desk(sid).scenario
            order = [t["id"] for t in scenario["travelers"]]
            capped = {t["id"] for t in scenario["travelers"] if t["personal_budget_ils"] is not None}
            for x in d.compare(scenario)["destinations"].values():
                for group in filter(None, (x, x.get("without_blocked_travelers"))):
                    for option in group["lodging_options"].values():
                        for stay in option["lodging"]:
                            rooms = [r["traveler_ids"] for r in stay["rooms"]]
                            for room in rooms:
                                self.assertEqual(room, sorted(room, key=order.index))
                            if len(rooms) > 1:
                                self.assertFalse([r for r in rooms if len(r) == 1 and r[0] in capped])

    def test_single_room_and_personal_cap(self):
        """Yael is last in the list, so she gets the single room. If she had the personal cap, somebody else would."""
        scenario = copy.deepcopy(d.Desk("s1").scenario)
        for t in scenario["travelers"]:
            t["personal_budget_ils"] = 8000 if t["id"] == "yael" else None
        options = d.compare(scenario)["destinations"]["ETH"]["lodging_options"].values()
        together = [o["lodging"][0]["rooms"] for o in options if len(o["lodging"]) == 1]
        self.assertTrue(together)
        for rooms in together:
            self.assertEqual([r["traveler_ids"] for r in rooms], [["noa", "dana"], ["itai", "yael"], ["ran"]])

    def test_evenings_alone(self):
        """Noa stays behind while four go out: it is found, and Itai, who asked for nightlife, isn't told to stay."""
        scenario = d.Desk("s2").scenario
        plan = {**d.v.load(SAVED_OUTPUTS / "trip_plan_s2.json"), "tradeoffs": []}
        bar = {"activity_id": "A-ETH-07", "start": "20:30", "end": "23:30"}
        day = plan["days"][0]["date"]

        def evenings(*going):
            days = [{"date": x["date"], "items": [{**bar, "traveler_ids": list(going)}] if x["date"] == day else []} for x in plan["days"]]
            return d.check(scenario, {**plan, "days": days})["evenings_alone"]

        self.assertEqual(evenings("dana", "itai", "ran", "yael"),
                         [{"date": day, "traveler_id": "noa", "could_stay": ["dana", "ran", "yael"]}])
        self.assertEqual(evenings("itai", "ran", "yael"), [])

    def low_cap(self, cap=1900, budget=18000):
        """Only abroad, every passport is valid, and Ran's personal cap is lower than every package."""
        scenario = copy.deepcopy(d.Desk("s1").scenario)
        scenario.update(group_budget_ils=budget, abroad_only=True, destinations_allowed=["ATH", "LON"])
        for t in scenario["travelers"]:
            t["passport_expires"] = "2031-06-01"
            t["personal_budget_ils"] = cap if t["id"] == "ran" else None
        return scenario

    def test_cap_that_no_package_fits_still_gives_alternatives(self):
        """Ran can't pay for any package: Noa gets alternatives that say how much is missing, and one without Ran."""
        scenario = self.low_cap()
        athens = d.compare(scenario)["destinations"]["ATH"]
        self.assertFalse(athens["possible"])
        self.assertEqual(athens["without_blocked_travelers"]["staying_home"], ["ran"])
        cheapest, without_ran = (x["packages"][0]["package_id"] for x in (athens, athens["without_blocked_travelers"]))
        options = [{"relaxes": ["budget"], "destination": "ATH", "package_id": cheapest, "explanation": "עם רן"},
                   {"relaxes": ["everyone_travels"], "destination": "ATH", "package_id": without_ran, "explanation": "בלי רן"}]
        reviewed = []

        def answer(item, given):
            if item["kind"] == "compare":
                rows = [{"destination": x, "possible": False, "package_id": cheapest, "base_cost": 0} for x in ("ATH", "LON")]
                return {"status": "no_option", "comparison": rows, "recommendation": None, "alternatives": options}
            if item["kind"] == "choose":
                return {"package_ids": [cheapest, without_ran]}
            if item["kind"] == "question":
                return {"question_for_human": "מה עדיף?", "violated_constraints": ["התקרה של רן"]}
            if item["kind"] == "planner":
                self.assertTrue(all(left > 0 for left in given["money_left"]["personal"].values()))
                return {"days": [{"date": x["date"], "items": []} for x in given["dates"]], "tradeoffs": [], "issue_responses": []}
            if item["kind"] == "money":
                reviewed.append(given["script_result"])
            return APPROVE

        plan, trace = self.run_desk("s1", answer, scenario)
        self.assertEqual(plan["status"], "infeasible")
        with_ran, home = plan["alternatives"]
        self.assertEqual((with_ran["relaxes"], home["relaxes"]), (["budget"], ["everyone_travels"]))
        self.assertNotIn("ran", home["traveler_ids"])
        cost = reviewed[0]["costs"]["per_traveler"]["ran"]
        self.assertIn(f"לרן חסרים {d.shekels(cost - 1900)} מעל התקרה האישית", [t["issue"] for t in with_ran["tradeoffs"]])
        self.assertEqual([r["hard_violations"] for r in reviewed], [[], []])
        self.assertIsNone(reviewed[0]["remaining"]["personal"]["ran"])
        self.assertNotIn("veto", [e["action"] for e in trace])

    def test_only_the_released_limit_is_released(self):
        """An alternative gives up exactly the limits its package breaks. Every other money limit still counts."""
        plan = d.v.load(SAVED_OUTPUTS / "trip_plan_s2.json")
        plan["relaxes"] = ["budget"]
        scenario = copy.deepcopy(d.Desk("s2").scenario)
        scenario["group_budget_ils"] = 1000
        for t in scenario["travelers"]:
            t["personal_budget_ils"] = 100 if t["id"] in ("ran", "dana") else None

        def broken(group, caps):
            fails = d.check(scenario, plan, {"group": group, "caps": caps})["hard_violations"]
            return [f for f in fails if f.startswith("budget:")]

        self.assertEqual(broken(True, ["ran", "dana"]), [])
        self.assertEqual([("רן" in f, "דנה" in f) for f in broken(True, ["ran"])], [(False, True)])
        self.assertEqual(len(broken(False, ["ran", "dana"])), 1)
        self.assertEqual(len(broken(False, [])), 3)

    def test_empty_daytime(self):
        """A day with only a bar in the evening is found. What could fill it depends on hours, steps, quiet and money."""
        scenario = copy.deepcopy(d.Desk("s2").scenario)
        plan = {**d.v.load(SAVED_OUTPUTS / "trip_plan_s2.json"), "tradeoffs": []}
        date, everyone = plan["days"][1]["date"], [t["id"] for t in scenario["travelers"]]
        bar = {"activity_id": "A-ETH-07", "start": "20:30", "end": "23:30", "traveler_ids": everyone}
        plan["days"] = [{"date": x["date"], "items": [bar] if x["date"] == date else []} for x in plan["days"]]

        def could_do(budget):
            scenario["group_budget_ils"] = budget
            found = d.check(scenario, plan)["empty_daytime"]
            return {x["traveler_id"]: {a["activity_id"] for a in x["could_do"]} for x in found if x["date"] == date}

        rich = could_do(100000)
        self.assertEqual(set(rich), set(everyone))
        acts = {i: [d.WORLD.acts[a] for a in found] for i, found in rich.items()}
        self.assertTrue(all(acts.values()))
        self.assertTrue(all(a["steps"] <= 10 for a in acts["dana"]))
        self.assertTrue(any(a["steps"] > 10 for a in acts["ran"]))
        self.assertTrue(all(a["quiet"] for a in acts["noa"]))
        self.assertFalse(any(a["category"] == "food" for found in acts.values() for a in found))
        total = d.check(scenario, plan)["costs"]["total"]
        self.assertTrue(all(d.WORLD.acts[a]["price_pp"] == 0 for found in could_do(total).values() for a in found))

    def test_same_tradeoff_of_two_travelers_is_written_once(self):
        def row(who, issue, reason):
            return {"traveler_id": who, "issue": issue, "decision": "החלטה", "reason": reason}

        rows = [row("itai", "אין חיי לילה", "יום אחרון"), row("ran", "אין חיי לילה", "יום אחרון."), row("ran", "אחר", "סיבה")]
        merged = merge_tradeoffs(rows)
        self.assertEqual([(t.get("traveler_ids"), t["traveler_id"], t["reason"]) for t in merged],
                         [(["itai", "ran"], None, "יום אחרון"), (None, "ran", "סיבה")])
        self.assertEqual(rows[0], row("itai", "אין חיי לילה", "יום אחרון"))
        self.assertEqual(merge_tradeoffs(rows[1:]), rows[1:])

    def test_invented_activity_is_rejected(self):
        """An activity that isn't in the data never enters a plan. After 3 tries the run stops with an error."""
        invented = copy.deepcopy(saved("s2", "02_main_planner_r1_output.json"))
        invented["days"][0]["items"][0]["activity_id"] = "A-ETH-99"
        with self.assertRaisesRegex(SystemExit, "A-ETH-99"):
            self.s2(lambda item, given: invented, APPROVE)
        self.assertFalse(list(d.OUTPUTS.glob("*.json")) if d.OUTPUTS.exists() else [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
