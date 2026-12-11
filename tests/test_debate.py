import json
import unittest

from modelforest.cli import demo_models
from modelforest.debate import parse_turn, parse_assessment
from modelforest.engine import Engine, Limits, parse_issues, markdown
from modelforest.providers import Reply, mock_reply


def assessment(status="continue", ids=(), resolution="", question=""):
    return Reply(json.dumps({"status": status, "progress_turn_ids": list(ids),
        "rationale": "Assessment of the current arguments", "resolution": resolution, "question": question}))


class DiscussionTests(unittest.TestCase):
    def test_positions_and_full_counterarguments_reach_returning_speaker(self):
        calls = []
        def transport(m, s, p, e, t):
            calls.append((m.name, s, json.loads(p)))
            return mock_reply(s, p)
        result = Engine(demo_models(), transport=transport).run("Design a system")
        turns = [(m, c) for m, s, c in calls if "STAGE: debate" in s]
        self.assertEqual(len(turns), 6)
        first_name, second_cycle = turns[3]
        self.assertEqual(first_name, turns[0][0])
        self.assertEqual(len(second_cycle["thread"]), 3)
        self.assertEqual(second_cycle["own_position"], second_cycle["thread"][0]["position"])
        self.assertEqual(second_cycle["original_proposal"], result["original_proposals"][first_name])
        self.assertEqual(len(result["issue_threads"][0]["positions"]), 3)

    def test_review_and_revision_receive_full_threads(self):
        contexts = []
        def transport(m, s, p, e, t):
            contexts.append((s, json.loads(p)))
            return mock_reply(s, p)
        result = Engine(demo_models(), transport=transport).run("Question")
        revision = next(c for s, c in contexts if "STAGE: revise" in s)
        self.assertEqual(len(revision["issue_threads"][0]["turns"]), 6)
        reviewed = [c for s, c in contexts if "STAGE: review" in s and c["issue_threads"]]
        self.assertEqual(len(reviewed), 2)
        self.assertEqual(len(reviewed[0]["issue_threads"][0]["turns"]), 6)
        self.assertEqual(result["issue_threads"][0]["status"], "review_resolved")

    def test_same_issue_reopens_without_losing_history_or_stopping(self):
        revisions = 0
        def transport(m, s, p, e, t):
            nonlocal revisions
            c = json.loads(p)
            if "STAGE: revise" in s:
                revisions += 1
            if "STAGE: review" in s and revisions == 1:
                issue = c["prior_issues"][0]
                return Reply(json.dumps({"issues": [issue | {"title": "A reworded version of the same issue"}]}))
            return mock_reply(s, p)
        result = Engine(demo_models(), Limits(max_calls=64), transport=transport).run("Question")
        self.assertEqual(result["status"], "review_passed")
        self.assertEqual(revisions, 2)
        self.assertEqual(len(result["issue_threads"]), 1)
        thread = result["issue_threads"][0]
        self.assertEqual(len(thread["episodes"]), 2)
        self.assertEqual(thread["episodes"][1]["start_turn"], 6)
        self.assertEqual(len(thread["turns"]), 9)

    def test_discussion_can_continue_more_than_two_cycles(self):
        def transport(m, s, p, e, t):
            c = json.loads(p)
            if "STAGE: debate" in s:
                i = len(c["thread"])
                return Reply(json.dumps({"position": f"Position {i}", "argument": f"New counterargument {i}",
                    "reply_to": [c["thread"][-1]["id"]] if c["thread"] else [],
                    "evidence": [], "changes": [], "question": ""}))
            if "STAGE: assess" in s:
                return assessment("ready" if len(c["thread"]) >= 9 else "continue", c["current_cycle_ids"], "Adopt the tested alternative")
            return mock_reply(s, p)
        result = Engine(demo_models(), transport=transport).run("Question")
        self.assertEqual(result["status"], "review_passed")
        self.assertEqual(len(result["issue_threads"][0]["turns"]), 9)

    def test_exact_repetition_cannot_claim_progress_forever(self):
        def transport(m, s, p, e, t):
            c = json.loads(p)
            if "STAGE: debate" in s:
                return Reply(json.dumps({"position": "Same", "argument": "Already stated argument",
                    "reply_to": [], "evidence": [], "changes": [], "question": ""}))
            if "STAGE: assess" in s:
                return assessment("continue", c["current_cycle_ids"])
            return mock_reply(s, p)
        result = Engine(demo_models(), transport=transport).run("Question")
        self.assertEqual(result["status"], "stalled")
        checks = result["issue_threads"][0]["assessments"]
        self.assertEqual([c["progress_accepted"] for c in checks], [True, False, False])
        self.assertTrue(result["issues"])

    def test_no_progress_patience_is_configurable(self):
        def transport(m, s, p, e, t):
            return assessment("no_progress") if "STAGE: assess" in s else mock_reply(s, p)
        result = Engine(demo_models(), Limits(stall_patience=3), transport=transport).run("Question")
        self.assertEqual(result["status"], "stalled")
        self.assertEqual(len(result["issue_threads"][0]["turns"]), 9)

    def test_missing_user_input_is_returned_not_debated_forever(self):
        def transport(m, s, p, e, t):
            return assessment("needs_input", question="What is the expected peak workload?") if "STAGE: assess" in s else mock_reply(s, p)
        result = Engine(demo_models(), transport=transport).run("Question")
        self.assertEqual(result["status"], "needs_input")
        self.assertEqual(result["questions"], ["What is the expected peak workload?"])
        self.assertIn(result["questions"][0], markdown(result))
        self.assertTrue(result["issues"])

    def test_malformed_turn_or_assessment_cannot_pass(self):
        for stage in ("debate", "assess"):
            with self.subTest(stage=stage):
                def transport(m, s, p, e, t):
                    return Reply("Looks fine") if f"STAGE: {stage}" in s else mock_reply(s, p)
                result = Engine(demo_models(), transport=transport).run("Question")
                self.assertEqual(result["status"], "debate_incomplete")
                self.assertTrue(result["issues"])

    def test_mid_discussion_limit_preserves_completed_turns(self):
        result = Engine(demo_models(), Limits(max_calls=8)).run("Question")
        self.assertEqual(result["status"], "call_limit")
        self.assertEqual(result["calls"], 8)
        self.assertEqual(len(result["issue_threads"][0]["turns"]), 2)

    def test_later_review_can_reference_prior_minor_issue(self):
        def transport(m, s, p, e, t):
            c = json.loads(p)
            if "STAGE: review" in s:
                minor = next((i for i in c["prior_issues"] if i["severity"] == "minor"), None)
                if minor:
                    return Reply(json.dumps({"issues": [{k: minor[k] for k in ("id", "title", "severity", "evidence", "fix")}]}))
                if not c["prior_issues"]:
                    return Reply(json.dumps({"issues": [
                        {"title": "Missing acceptance test", "severity": "major", "evidence": "None given", "fix": "Add one"},
                        {"title": "Wording", "severity": "minor", "evidence": "Awkward phrase", "fix": "Reword"}]}))
            return mock_reply(s, p)
        result = Engine(demo_models(), transport=transport).run("Question")
        self.assertEqual(result["status"], "review_passed")
        self.assertEqual(result["rounds"][1]["valid_reviews"], 2)

    def test_duplicate_review_issues_create_one_thread(self):
        result = Engine(demo_models()).run("Question")
        self.assertEqual(len(result["rounds"][0]["issues"]), 2)
        self.assertEqual(len(result["issue_threads"]), 1)

    def test_unknown_turn_references_dropped_and_progress_ids_rejected(self):
        turn = parse_turn(json.dumps({"position": "p", "argument": "a", "reply_to": ["fake", "real"],
                                      "evidence": [], "changes": [], "question": ""}), ["real"])
        self.assertEqual(turn["reply_to"], ["real"])
        with self.assertRaises(ValueError):
            parse_assessment(assessment(ids=["fake"]).text, ["real"])

    def test_unknown_issue_reference_rejected(self):
        with self.assertRaises(ValueError):
            parse_issues(json.dumps({"issues": [{"id": "fake", "title": "Issue", "severity": "major",
                                               "evidence": "Defect", "fix": "Test"}]}), ["known"])

    def test_ready_requires_a_resolution(self):
        with self.assertRaises(ValueError):
            parse_assessment(assessment("ready").text, [])


if __name__ == "__main__":
    unittest.main()
