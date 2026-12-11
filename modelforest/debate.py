"""Persistent issue threads and bounded, multi-turn discussion."""
from __future__ import annotations

import copy
import json
import re


PROMPTS = {
    "debate": """Continue this issue's discussion as the named participant. Your original
proposal and latest position are supplied. Respond to specific prior turn IDs, including
counterarguments to your last turn. Maintain or revise your position explicitly. Do not
defend a view just to perform a role, or agree to end the discussion. Give concise public
arguments and checkable evidence, not private reasoning. Distinguish assumptions from facts.
Return ONLY JSON with these fields:
{"position":"your current position", "reply_to":["ID of an existing turn in thread"],
"argument":"response to the specific claims", "evidence":["support or proposed test"],
"changes":["what changed in your position and why"],
"question":"missing user information, or empty string"}.
Lists may be empty; position and argument must be nonempty. At most 8 items per list.
reply_to may cite only turn IDs from thread; leave it empty when thread is empty.
The whole thread is available; do not merely repeat your opening proposal.""",
    "assess": """Assess this issue discussion against the original question and the full
thread. You are a facilitator, not a majority-vote judge. Compare the latest cycle to
earlier arguments: is there new relevant evidence, a corrected assumption, a substantive
rebuttal, or a useful position change? Restatement, verbosity and agreement are not progress.
Return ONLY JSON:
{"status":"continue|ready|no_progress|needs_input",
"progress_turn_ids":["current cycle turn IDs with substantive new information"],
"rationale":"brief assessment referencing the arguments",
"resolution":"specific proposed decision and remaining dissent, or empty string",
"question":"specific missing user information, or empty string"}.
Use continue only with at least one progress_turn_id. Use ready only when there is a
concrete justified decision suitable for revision; unanimity is unnecessary, but address
the strongest objection and preserve dissent. Ready is provisional until fresh review.
Use needs_input only if a missing user fact/preference prevents a defensible decision.
Use no_progress for repetition without useful development. Do not manufacture closure.
An unresolved issue with new substantive arguments should continue, even if its title
or severity has not changed. External facts have not been verified by this tool.""",
}


def parse_object(text):
    text = text.strip()
    if text.startswith("```") and text.endswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)[:-3].strip()
    result = json.loads(text)
    if not isinstance(result, dict):
        raise ValueError("Expected a JSON object")
    return result


def string(data, key, required=False):
    value = data.get(key)
    if not isinstance(value, str) or len(value) > 12000 or (required and not value.strip()):
        raise ValueError(f"Invalid {key}")
    return value


def strings(data, key):
    values = data.get(key)
    if not isinstance(values, list) or len(values) > 8 or any(
        not isinstance(v, str) or not v.strip() or len(v) > 6000 for v in values
    ):
        raise ValueError(f"Invalid {key}")
    return values


def parse_turn(text, known_turns):
    data = parse_object(text)
    result = {k: string(data, k, required=k != "question") for k in ("position", "argument", "question")}
    result.update({k: strings(data, k) for k in ("reply_to", "evidence", "changes")})
    # Models sometimes cite the issue ID or invent an ID; keep the argument, not the bad reference.
    result["reply_to"] = [r for r in result["reply_to"] if r in known_turns]
    return result


def parse_assessment(text, cycle_ids):
    data = parse_object(text)
    status = data.get("status")
    if status not in {"continue", "ready", "no_progress", "needs_input"}:
        raise ValueError("Invalid assessment status")
    result = {"status": status, "progress_turn_ids": strings(data, "progress_turn_ids")}
    result.update({k: string(data, k, required=k == "rationale") for k in ("rationale", "resolution", "question")})
    if set(result["progress_turn_ids"]) - set(cycle_ids):
        raise ValueError("Progress must reference the current cycle")
    if status == "continue" and not result["progress_turn_ids"]:
        raise ValueError("Continue requires a substantive contribution")
    if status == "ready" and not result["resolution"].strip():
        raise ValueError("Ready requires a concrete proposed resolution")
    if status == "needs_input" and not result["question"].strip():
        raise ValueError("Needs input requires a question")
    if status == "no_progress" and result["progress_turn_ids"]:
        raise ValueError("Contradictory no-progress assessment")
    return result


def normalize(text):
    return re.sub(r"\W+", " ", text.lower()).strip()


def contributions(turn):
    return {normalize(s) for s in [turn["argument"], *turn["evidence"], *turn["changes"]] if s.strip()}


class DebateMixin:
    def discuss(self, question, draft, issue, participants, facilitator, round_no):
        thread = self.threads.setdefault(issue["id"], {
            "issue": issue, "turns": [], "assessments": [], "positions": {},
            "status": "open", "resolution": "", "question": "", "episodes": [],
        })
        # Reopening the same issue retains all positions and arguments. Draft changes
        # alone do not mark an issue resolved; a fresh review has to clear it.
        thread.update(issue=issue, status="open", question="")
        episode = {"review_round": round_no, "start_turn": len(thread["turns"]), "status": "open"}
        thread["episodes"].append(episode)
        quiet_cycles = 0
        effort = "high" if issue["severity"] == "blocker" else "medium"
        while True:
            cycle_start = len(thread["turns"])
            for model in participants:
                context = {"question": question, "draft": draft, "issue": issue,
                           "participant": model.name,
                           "original_proposal": self.original_proposals[model.name],
                           "own_position": thread["positions"].get(model.name, self.original_proposals[model.name]),
                           "positions": thread["positions"], "thread": thread["turns"],
                           "assessments": thread["assessments"]}
                raw = self.call(model, "debate", context, effort)
                if raw is None:
                    thread["status"] = episode["status"] = self.stop or "debate_failed"
                    return thread["status"]
                try:
                    turn = parse_turn(raw, [t["id"] for t in thread["turns"]])
                except (ValueError, TypeError):
                    self.event(type="invalid_debate_turn", model=model.name, issue_id=issue["id"])
                    thread["status"] = episode["status"] = "debate_incomplete"
                    return thread["status"]
                turn.update(id=f"{issue['id']}:t{len(thread['turns']) + 1}",
                            model=model.name, provider=model.provider, review_round=round_no)
                thread["turns"].append(turn)
                thread["positions"][model.name] = turn["position"]
                self.event(type="debate_turn", issue_id=issue["id"], turn=turn)
            cycle = thread["turns"][cycle_start:]
            raw = self.call(facilitator, "assess", {
                "question": question, "draft": draft, "issue": issue,
                "thread": thread["turns"], "positions": thread["positions"],
                "prior_assessments": thread["assessments"],
                "current_cycle_ids": [t["id"] for t in cycle],
            }, "medium")
            if raw is None:
                thread["status"] = episode["status"] = self.stop or "assessment_failed"
                return thread["status"]
            try:
                assessment = parse_assessment(raw, [t["id"] for t in cycle])
            except (ValueError, TypeError):
                self.event(type="invalid_assessment", issue_id=issue["id"])
                thread["status"] = episode["status"] = "debate_incomplete"
                return thread["status"]
            prior = set().union(*(contributions(t) for t in thread["turns"][:cycle_start]))
            novel_ids = {t["id"] for t in cycle if contributions(t) - prior}
            progress = bool(set(assessment["progress_turn_ids"]) & novel_ids)
            quiet_cycles = 0 if progress else quiet_cycles + 1
            # A semantic judgment with exact-repeat protection. It is not a proof
            # of novelty: paraphrases and mistaken facilitator judgments remain possible.
            assessment.update(review_round=round_no, progress_accepted=progress,
                              no_progress_cycles=quiet_cycles)
            thread["assessments"].append(assessment)
            self.event(type="debate_assessment", issue_id=issue["id"], assessment=assessment)
            if assessment["status"] == "ready":
                thread["resolution"] = assessment["resolution"]
                thread["status"] = episode["status"] = "ready_for_revision"
                return "ready_for_revision"
            if assessment["status"] == "needs_input":
                thread["question"] = assessment["question"]
                thread["status"] = episode["status"] = "needs_input"
                return "needs_input"
            if quiet_cycles >= self.limits.stall_patience:
                thread["status"] = episode["status"] = "stalled"
                return "stalled"

    def thread_snapshot(self):
        # History snapshots must not mutate when later turns are appended.
        return copy.deepcopy(list(self.threads.values()))
