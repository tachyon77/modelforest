from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .engine import Engine, Limits, load_config, markdown, select, validate
from .providers import Model


def demo_models():
    return [Model(name=f"demo-{i}", provider=f"demo-provider-{i}", adapter="mock", model="fixture",
                  input_per_million=0, output_per_million=0) for i in range(1, 4)]


def template():
    return {
        "models": [
            {"name": "openai-primary", "provider": "openai", "adapter": "openai",
             "model": "REPLACE_WITH_MODEL_ID", "api_key_env": "OPENAI_API_KEY",
             "scores": {"general": 5}, "max_output_tokens": 8192,
             "profiles": {}, "input_per_million": None, "output_per_million": None},
            {"name": "claude-primary", "provider": "anthropic", "adapter": "anthropic",
             "model": "REPLACE_WITH_MODEL_ID", "api_key_env": "ANTHROPIC_API_KEY",
             "scores": {"general": 5}, "max_output_tokens": 8192,
             "profiles": {}, "input_per_million": None, "output_per_million": None},
            {"name": "gemini-primary", "provider": "google", "adapter": "gemini",
             "model": "REPLACE_WITH_MODEL_ID", "api_key_env": "GEMINI_API_KEY",
             "scores": {"general": 5}, "max_output_tokens": 8192,
             "profiles": {}, "input_per_million": None, "output_per_million": None},
        ],
        "limits": {"max_rounds": None, "stall_patience": 2, "max_calls": 24, "max_seconds": 600,
                   "request_timeout": 120, "concurrency": 4, "budget_usd": None},
    }


def round_limit(value):
    if value.lower() == "auto":
        return None
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("Use a positive integer or 'auto'") from None
    if number < 1:
        raise argparse.ArgumentTypeError("Use a positive integer or 'auto'")
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(description="Bounded multi-provider deliberation")
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="Write a configuration template; never overwrites")
    init.add_argument("--config", default="modelforest.json")
    check = commands.add_parser("check", help="Validate local settings and keys, without API calls")
    check.add_argument("--config", default="modelforest.json")
    run = commands.add_parser("run", help="Ask all configured providers and debate material objections")
    question = run.add_mutually_exclusive_group(required=True)
    question.add_argument("--question", "-q")
    question.add_argument("--file", type=Path, help="UTF-8 question file; use - for stdin")
    run.add_argument("--config", default="modelforest.json")
    run.add_argument("--demo", action="store_true", help="Canned offline responses; no network or keys")
    run.add_argument("--out", type=Path, help="New output directory; refuses existing directories")
    run.add_argument("--max-rounds", type=round_limit, default=argparse.SUPPRESS,
                     metavar="N|auto", help="Optional review-round ceiling; auto removes it (other limits still apply)")
    run.add_argument("--max-calls", type=int)
    run.add_argument("--budget", type=float, help="Estimated USD reservation ceiling; requires prices")
    run.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            with open(args.config, "x", encoding="utf-8") as f:
                json.dump(template(), f, indent=2)
                f.write("\n")
            print(f"Created {args.config}. Set model IDs, optional reasoning profiles, and token prices.")
            return 0
        if args.command == "run" and args.demo:
            models, limits = demo_models(), Limits()
        else:
            models, limits = load_config(args.config)
        if args.command == "check":
            problems = []
            for m in models:
                if m.model == "REPLACE_WITH_MODEL_ID":
                    problems.append(f"{m.name}: replace the placeholder model ID")
                if m.api_key_env and not os.environ.get(m.api_key_env):
                    problems.append(f"{m.name}: missing {m.api_key_env}")
            for stage in ("propose", "synthesize", "review", "assess"):
                print(f"Preferred {stage}: {select(models, stage).name}")
            for problem in problems:
                print(problem, file=sys.stderr)
            print("Local check only. Model access and reasoning profiles require a live API call to verify.")
            return 2 if problems else 0
        if hasattr(args, "max_rounds"):
            limits.max_rounds = args.max_rounds
        for arg, field in ((args.max_calls, "max_calls"), (args.budget, "budget_usd")):
            if arg is not None:
                setattr(limits, field, arg)
        validate(models, limits)
        if not args.demo and any(m.model == "REPLACE_WITH_MODEL_ID" for m in models):
            raise ValueError("Replace template model IDs before making API calls")
        text = args.question if args.question is not None else (
            sys.stdin.read() if str(args.file) == "-" else args.file.read_text(encoding="utf-8"))
        if not text.strip():
            raise ValueError("Question must not be empty")
        out = args.out or Path("runs") / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8])
        out.mkdir(parents=True, exist_ok=False, mode=0o700)
        with (out / "events.jsonl").open("x", encoding="utf-8") as trace:
            def event(item):
                trace.write(json.dumps(item, ensure_ascii=False) + "\n")
                trace.flush()
                if not args.quiet:
                    print(f"[{item['type']}] {item.get('stage', '')} {item.get('model', '')}", file=sys.stderr)
            engine = Engine(models, limits, on_event=event)
            result = engine.run(text)
            result["demo"] = args.demo
            (out / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            (out / "answer.md").write_text(markdown(result), encoding="utf-8")
        if args.demo:
            print("OFFLINE DEMO: canned fixture output, not an LLM-generated answer.")
        print(f"Status: {result['status']} | calls: {result['calls']} | output: {out.resolve()}")
        return 0 if result["status"] == "review_passed" else 2
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted. Completed events remain in the output directory. In-flight provider requests may still be billed.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
