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

    def run_desk(self, sid, answer):
        """Runs a scenario to the end. answer(item, input) plays all the agents."""
        desk = d.Desk(sid)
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
        for sid in ("s1", "s2", "s3", "s4"):
            with self.subTest(sid):
                plan, trace = self.run_desk(sid, lambda item, given: saved(sid, item["output"]))
                self.assertEqual(plan, d.v.load(SAVED_OUTPUTS / f"trip_plan_{sid}.json"))
                self.assertEqual(trace, d.v.load(SAVED_OUTPUTS / f"trace_{sid}.json"))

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

    def test_invented_activity_is_rejected(self):
        """An activity that isn't in the data never enters a plan. After 3 tries the run stops with an error."""
        invented = copy.deepcopy(saved("s2", "02_main_planner_r1_output.json"))
        invented["days"][0]["items"][0]["activity_id"] = "A-ETH-99"
        with self.assertRaisesRegex(SystemExit, "A-ETH-99"):
            self.s2(lambda item, given: invented, APPROVE)
        self.assertFalse(list(d.OUTPUTS.glob("*.json")) if d.OUTPUTS.exists() else [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
