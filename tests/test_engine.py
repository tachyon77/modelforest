import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from modelforest.cli import demo_models, main, template, round_limit
from modelforest.engine import Engine, Limits, parse_issues, select, validate
from modelforest.providers import Model, Reply, ProviderError, build_request, decode_response, mock_reply


ISSUE = {"title": "Missing test", "severity": "major", "evidence": "No measurable criterion", "fix": "Add a test"}


class EngineTests(unittest.TestCase):
    @staticmethod
    def evolving_transport(clear_after=3):
        def transport(m, system, prompt, effort, timeout):
            context = json.loads(prompt)
            if "STAGE: synthesize" in system:
                return Reply("draft-0")
            if "STAGE: review" in system:
                revision = int(context["draft"].split("-")[1])
                issues = [] if revision >= clear_after else [ISSUE | {"title": f"Issue {revision}"}]
                return Reply(json.dumps({"issues": issues}))
            if "STAGE: revise" in system:
                return Reply(f"draft-{int(context['draft'].split('-')[1]) + 1}")
            return mock_reply(system, prompt)
        return transport

    def test_auto_length_can_pass_after_four_reviews(self):
        result = Engine(demo_models(), Limits(max_calls=64), transport=self.evolving_transport()).run("Question")
        self.assertEqual(result["status"], "review_passed")
        self.assertEqual(len(result["rounds"]), 4)
        self.assertGreater(result["calls"], 21)
        self.assertIsNone(result["limits"]["max_rounds"])

    def test_explicit_round_cap_still_applies(self):
        result = Engine(demo_models(), Limits(max_rounds=3, max_calls=64), transport=self.evolving_transport()).run("Question")
        self.assertEqual(result["status"], "round_limit")
        self.assertEqual(len(result["rounds"]), 3)

    def test_auto_length_still_obeys_call_limit(self):
        result = Engine(demo_models(), Limits(max_calls=14), transport=self.evolving_transport(100)).run("Question")
        self.assertEqual(result["status"], "call_limit")
        self.assertEqual(result["calls"], 14)

    def test_auto_default_in_template_and_cli_parser(self):
        self.assertIsNone(template()["limits"]["max_rounds"])
        self.assertIsNone(round_limit("auto"))
        self.assertEqual(round_limit("7"), 7)

    def test_cli_auto_overrides_numeric_config(self):
        from dataclasses import asdict
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "modelforest.json"
            config.write_text(json.dumps({"models": [asdict(m) for m in demo_models()],
                                          "limits": {"max_rounds": 1}}))
            out = Path(directory) / "run"
            self.assertEqual(main(["run", "--config", str(config), "--max-rounds", "auto",
                                   "--question", "Question", "--out", str(out), "--quiet"]), 0)
            result = json.loads((out / "result.json").read_text())
            self.assertIsNone(result["limits"]["max_rounds"])
            self.assertEqual(len(result["rounds"]), 2)

    def test_real_back_and_forth_demo(self):
        result = Engine(demo_models()).run("Design a utility")
        self.assertEqual(result["status"], "review_passed")
        self.assertEqual(result["calls"], 17)
        self.assertEqual(len(result["rounds"]), 2)
        self.assertEqual(len(result["issue_threads"][0]["turns"]), 6)
        self.assertTrue(result["issue_threads"][0]["turns"][3]["reply_to"])
        self.assertIn("REVISION COMPLETE", result["answer"])

    def test_independent_proposals(self):
        def transport(m, system, prompt, effort, timeout):
            if "STAGE: propose" in system:
                self.assertEqual(set(json.loads(prompt)), {"question"})
            return mock_reply(system, prompt)
        Engine(demo_models(), transport=transport).run("Question")

    def test_minor_issues_do_not_trigger_debate(self):
        def transport(m, s, p, e, t):
            if "STAGE: review" in s:
                return Reply(json.dumps({"issues": [ISSUE | {"severity": "minor"}]}))
            return mock_reply(s, p)
        result = Engine(demo_models(), transport=transport).run("Question")
        self.assertEqual(result["status"], "review_passed")
        self.assertEqual(result["calls"], 6)
        self.assertEqual(result["issues"][0]["severity"], "minor")

    def test_no_progress_stops_and_keeps_issues_visible(self):
        def transport(m, s, p, e, t):
            if "STAGE: review" in s:
                return Reply(json.dumps({"issues": [ISSUE]}))
            if "STAGE: assess" in s:
                return Reply(json.dumps({"status": "no_progress", "progress_turn_ids": [],
                    "rationale": "No useful development", "resolution": "", "question": ""}))
            return mock_reply(s, p)
        result = Engine(demo_models(), transport=transport).run("Question")
        self.assertEqual(result["status"], "stalled")
        self.assertTrue(result["issues"])

    def test_round_cap_keeps_last_reviewed_draft(self):
        result = Engine(demo_models(), Limits(max_rounds=1)).run("Question")
        self.assertEqual(result["status"], "round_limit")
        self.assertEqual(result["calls"], 6)
        self.assertNotIn("REVISION COMPLETE", result["answer"])

    def test_call_cap_is_atomic(self):
        result = Engine(demo_models(), Limits(max_calls=1)).run("Question")
        self.assertEqual(result["calls"], 1)
        self.assertEqual(result["status"], "call_limit")

    def test_budget_admission_is_atomic(self):
        models = demo_models()
        for m in models:
            m.input_per_million, m.output_per_million, m.max_output_tokens = 0, 1, 1000
        result = Engine(models, Limits(budget_usd=.001)).run("Question")
        self.assertEqual(result["calls"], 1)
        self.assertEqual(result["status"], "estimated_budget_limit")

    def test_invalid_review_never_passes(self):
        def transport(m, s, p, e, t):
            return Reply("Looks fine!") if "STAGE: review" in s else mock_reply(s, p)
        result = Engine(demo_models(), transport=transport).run("Question")
        self.assertEqual(result["status"], "review_incomplete")

    def test_partial_provider_failure_is_visible(self):
        def transport(m, s, p, e, t):
            if m.name == "demo-1":
                raise ProviderError("Unavailable")
            return mock_reply(s, p)
        result = Engine(demo_models(), transport=transport).run("Question")
        self.assertEqual(result["status"], "review_passed_degraded")
        self.assertTrue(result["warnings"])
        self.assertFalse(result["cost"]["complete"])

    def test_all_provider_failure_is_not_answer(self):
        def transport(*args):
            raise ProviderError("Unavailable")
        result = Engine(demo_models(), transport=transport).run("Question")
        self.assertEqual(result["status"], "all_providers_failed")
        self.assertEqual(result["answer"], "")

    def test_no_new_call_after_deadline(self):
        def transport(m, s, p, e, t):
            time.sleep(.02)
            return mock_reply(s, p)
        result = Engine(demo_models(), Limits(max_seconds=.005, concurrency=1), transport=transport).run("Question")
        self.assertEqual(result["calls"], 1)
        self.assertEqual(result["status"], "time_limit")

    def test_large_context_stops(self):
        result = Engine(demo_models(), Limits(max_prompt_chars=10)).run("Long enough question")
        self.assertEqual(result["status"], "context_limit")
        self.assertEqual(result["calls"], 0)

    def test_blockers_escalate_response_effort(self):
        def transport(m, s, p, e, t):
            if "STAGE: review" in s:
                return Reply(json.dumps({"issues": [ISSUE | {"severity": "blocker"}]}))
            if "STAGE: debate" in s:
                self.assertEqual(e, "high")
            return mock_reply(s, p)
        result = Engine(demo_models(), transport=transport).run("Question")
        self.assertTrue(any(x.get("stage") == "debate" for x in result["events"]))

    def test_routing_uses_capability_scores(self):
        models = demo_models()
        models[0].scores = {"review": 10}
        self.assertEqual(select(models, "review").name, models[0].name)

    def test_secrets_not_in_results(self):
        with patch.dict(os.environ, {"RR_TEST_KEY": "secret-123456"}):
            models = demo_models()
            models[0].api_key_env = "RR_TEST_KEY"
            result = Engine(models).run("secret-123456 question")
            self.assertNotIn("secret-123456", json.dumps(result))

    def test_cost_requires_prices(self):
        with self.assertRaises(ValueError):
            validate([Model("a", "b", "mock", "c")], Limits(budget_usd=1))

    def test_invalid_limits(self):
        for limits in (Limits(max_calls=0), Limits(max_rounds=-1), Limits(max_seconds=float("nan")), Limits(budget_usd=-1)):
            with self.assertRaises(ValueError):
                validate(demo_models(), limits)

    def test_issue_schema(self):
        for value in ('{}', '{"issues": "none"}', '{"issues": [{}]}'):
            with self.assertRaises(ValueError):
                parse_issues(value)
        self.assertEqual(len(parse_issues('```json\n' + json.dumps({"issues": [ISSUE]}) + '\n```')), 1)

    def test_cli_demo_and_overwrite_protection(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "run"
            args = ["run", "--demo", "-q", "Question", "--out", str(out), "--quiet"]
            self.assertEqual(main(args), 0)
            self.assertTrue((out / "answer.md").exists())
            self.assertEqual(main(args), 1)
            self.assertTrue(json.loads((out / "result.json").read_text())["demo"])


class AdapterTests(unittest.TestCase):
    def test_openai_request_and_reasoning(self):
        m = Model("a", "a", "openai", "selected-model", profiles={"high": {"reasoning": {"effort": "high"}}})
        url, headers, body = build_request(m, "system", "prompt", "high")
        self.assertTrue(url.endswith("/responses"))
        self.assertFalse(body["store"])
        self.assertEqual(body["reasoning"]["effort"], "high")

    def test_anthropic_request(self):
        m = Model("a", "a", "anthropic", "selected-model", max_output_tokens=8192,
                  profiles={"high": {"thinking": {"type": "enabled", "budget_tokens": 2048}}})
        _, headers, body = build_request(m, "system", "prompt", "high")
        self.assertEqual(body["thinking"]["budget_tokens"], 2048)
        self.assertEqual(body["max_tokens"], 8192)
        self.assertIn("anthropic-version", headers)

    def test_gemini_request_and_key_header(self):
        with patch.dict(os.environ, {"RR_KEY": "test-key"}):
            m = Model("a", "a", "gemini", "selected-model", api_key_env="RR_KEY",
                      profiles={"high": {"thinkingConfig": {"thinkingLevel": "high"}}})
            url, headers, body = build_request(m, "system", "prompt", "high")
            self.assertNotIn("test-key", url)
            self.assertEqual(headers["x-goog-api-key"], "test-key")
            self.assertIn("thinkingConfig", body["generationConfig"])

    def test_local_compatible_endpoint(self):
        m = Model("a", "a", "openai_compatible", "local", base_url="http://localhost:1234/v1")
        url, _, body = build_request(m, "system", "prompt", "medium")
        self.assertTrue(url.endswith("/chat/completions"))
        self.assertEqual(len(body["messages"]), 2)

    def test_unsafe_endpoint_and_profile_override_rejected(self):
        for base in ("http://example.com/v1", "https://user:password@example.com/v1", "https://example.com/v1?key=x"):
            with self.assertRaises(ProviderError):
                build_request(Model("a", "a", "openai", "m", base_url=base), "s", "p", "high")
        with self.assertRaises(ProviderError):
            build_request(Model("a", "a", "openai", "m", profiles={"high": {"max_output_tokens": 999999}}), "s", "p", "high")

    def test_decode_openai_excludes_reasoning(self):
        reply = decode_response("openai", {"status": "completed", "output": [
            {"type": "reasoning", "summary": "not retained"},
            {"type": "message", "content": [{"type": "output_text", "text": "answer"}]}],
            "usage": {"input_tokens": 10, "output_tokens": 20}})
        self.assertEqual(reply.text, "answer")
        self.assertEqual(reply.output_tokens, 20)

    def test_decode_claude_excludes_thinking(self):
        reply = decode_response("anthropic", {"stop_reason": "end_turn", "content": [
            {"type": "thinking", "thinking": "not retained"}, {"type": "text", "text": "answer"}]})
        self.assertEqual(reply.text, "answer")

    def test_decode_gemini_counts_thinking_but_excludes_content(self):
        reply = decode_response("gemini", {"candidates": [{"finishReason": "STOP", "content": {"parts": [
            {"thought": True, "text": "not retained"}, {"text": "answer"}]}}],
            "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 20, "thoughtsTokenCount": 30}})
        self.assertEqual(reply.text, "answer")
        self.assertEqual(reply.output_tokens, 50)

    def test_truncation_not_treated_as_success(self):
        with self.assertRaises(ProviderError):
            decode_response("openai", {"status": "incomplete", "output": []})
        with self.assertRaises(ProviderError):
            decode_response("openai_compatible", {"choices": [{"finish_reason": "length"}]})


if __name__ == "__main__":
    unittest.main()
