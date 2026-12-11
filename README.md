# ModelForest

**Ask several AI models the same question, have them critique and argue with each other, and get back one answer they've worked through together.**

If you ask ChatGPT or Claude alone, you get one model's first attempt, including its blind spots. ModelForest works more like a small panel of experts:

1. **Everyone answers independently.** Each AI (for example GPT and Claude) answers your question without seeing the others.
2. **One combined draft.** One model merges the best parts into a single draft.
3. **Peer review.** The other models review the draft and point out concrete problems, like a missing step, a weak argument, or a wrong assumption.
4. **Debate.** For each serious problem, the models argue it out over several turns, responding to each other's points. A moderator model decides whether the debate is making progress, has reached a decision, or needs more information from you.
5. **Revise and re-check.** The draft is rewritten and reviewed again. This repeats until no serious problems remain or a limit you set is reached.

You get the final answer, any disagreements that remain, and the full record of who argued what.

It's useful for questions where a second opinion matters: designing software, weighing a decision, or checking an argument. It runs on your own computer with your own API keys from OpenAI, Anthropic (Claude), Google (Gemini) or any compatible provider, so you pay those providers directly for what you use. In testing, a question took 5 to 15 AI calls and one to three minutes; you can cap calls and estimated spending.

**Version 0.3: working prototype.** Includes a command-line tool, a Python API, an offline demo that needs no keys, and tests. Live runs have been tested with OpenAI and Anthropic models; the Gemini and OpenAI-compatible adapters are covered only by tests with recorded responses. No claim is made that debate improves answer quality; that requires the evaluation described in `docs/DESIGN.md`.

## Quick start

Requires Python 3.11 or later. No other dependencies.

Clone the repository and enter its folder. You can run it directly without installing:

```bash
git clone https://github.com/tachyon77/modelforest.git
cd modelforest
```

Try the offline demo:

```bash
python -m modelforest run --demo --question "Design a multi-model brainstorming tool" --out demo-run
```

The demo makes **no API calls** and needs no keys. It uses canned responses to demonstrate an issue discussed over six turns, a provisional resolution, revision, and successful re-review. It does not answer arbitrary questions. A successful demo makes 17 simulated calls across three simulated providers.

Optional installation, inside a virtual environment:

```bash
python -m pip install .
modelforest --help
```

## Use real models

```bash
python -m modelforest init
```

Edit the generated `modelforest.json`:

1. Set each `model` to an exact model ID your API account can access.
2. Remove providers you do not want to use. Add entries for additional models/providers.
3. Keep API keys out of this file. `api_key_env` names an environment variable.
4. Optionally add model-specific reasoning profiles, capability scores, and current token prices.

In Bash, set keys without echoing them or including their values in shell history:

```bash
read -rs -p "OpenAI API key: " OPENAI_API_KEY; export OPENAI_API_KEY; echo
read -rs -p "Anthropic API key: " ANTHROPIC_API_KEY; export ANTHROPIC_API_KEY; echo
read -rs -p "Gemini API key: " GEMINI_API_KEY; export GEMINI_API_KEY; echo
```

On Windows, set the same environment variables in your local terminal or environment settings. Never paste keys into a question or commit them to source control. The CLI does not automatically load `.env` files.

```bash
python -m modelforest check
python -m modelforest run --question "Design an offline-first task app for a team of five" --out first-run
python -m modelforest run --file question.md --max-rounds 3 --max-calls 24
```

`check` validates local settings and presence of keys. It does not verify account access, prices, model availability, or supported reasoning parameters. A paid run sends the question and relevant deliberation content to the providers configured for that run. Consumer chatbot subscriptions generally are separate from these API accounts; use the provider's own API billing setup.

## What happens in a run

1. Choose one proposal model per configured provider. All providers receive the original question independently, with no peer answers.
2. A synthesis model creates a common draft.
3. Up to two reviewers from distinct provider groups identify concrete issues. Prefer reviewers other than the synthesis provider when possible.
4. If only minor issues remain, stop. Keep those issues in the output.
5. Open a persistent thread for each major/blocking issue. The original proposing models take turns. Every turn sees that model's opening proposal, latest position, all previous turns in that issue, and prior facilitator assessments. Models explicitly reference prior turn IDs and record changes in position.
6. After each cycle (every participant has spoken once), a facilitator assesses progress. It can continue the exchange, propose a concrete resolution for revision, identify missing user input, or report no progress. Several cycles can occur before any draft revision.
7. Continue while substantive arguments develop. Stop as stalled only after `stall_patience` consecutive cycles without accepted progress (default 2). Exact repeated argument/evidence/change text cannot count as progress merely because the facilitator labels it new. Unchanged issue IDs no longer stop discussion.
8. Once active issues are ready for revision, the synthesizer receives the full threads and competing positions. Fresh reviewers receive the same discussions along with the revised draft. A facilitator's resolution alone never counts as a review pass.

Participants retain their own positions within each issue. A returning speaker can answer the counterarguments made since its last turn. Reopened issues retain their earlier history. Issues are processed sequentially, blockers first, and speakers take turns in deterministic provider order. This is an ongoing moderated discussion with structured turns, not unrestricted agent-selected turn taking.

No execution tools or web retrieval are enabled. Model-written claims and citations are unverified. The tool records public answers and concise justifications; provider thinking blocks are excluded.

## Models, provider groups, and routing

The registry is the `models` array. `name` uniquely identifies an entry; `provider` defines the diversity group. Multiple models can share a provider. For an aggregator, use distinct provider groups for genuinely different underlying model families if you want each to contribute.

Adapters:

| Adapter | API | Endpoint default |
|---|---|---|
| `openai` | Responses | `https://api.openai.com/v1` |
| `anthropic` | Messages | `https://api.anthropic.com/v1` |
| `gemini` | generateContent | `https://generativelanguage.googleapis.com/v1beta` |
| `openai_compatible` | Chat Completions | Explicit `base_url` required |
| `mock` | Offline canned fixture | No network |

Compatible endpoints vary. The adapter supports text-only Chat Completions with `max_tokens`, optional `reasoning_effort` or `reasoning`, and standard response/usage fields. Providers requiring different fields need an adapter extension. HTTP is allowed only for local loopback endpoints; remote endpoints require HTTPS. Redirects are rejected to avoid forwarding credentials.

Set `scores` from 0 to 10 for `general`, `propose`, `synthesize`, `review`, and `assess`. A stage-specific score overrides `general`. Highest score wins; configured price breaks ties. Scores are your configuration, not measured model performance. With equal scores and prices, names break ties deterministically. There are no hard-coded claims that one brand is best at a task.

Example: give a strong architecture model `{"general": 6, "synthesize": 9}`, and a good critic `{"general": 6, "review": 9}`. You can use different models from one provider for review, synthesis and assessment. Debate participants remain the original proposal models so positions stay attached to the same model. Old `respond` scores are accepted but no longer used.

## Reasoning profiles

The controller requests medium effort for proposals, review, assessment, and ordinary debate turns. It requests high effort for synthesis, revision, and debate turns on blockers. This is an explicit rule-based policy, not a learned router or automatic model benchmark.

Each model's `profiles` maps a requested effort to native API fields. The template leaves profiles empty because support varies by model. An omitted profile sends no thinking setting and uses the provider's default. Events record whether a profile was applied. Low profiles are supported by the adapter interface but are not selected by the initial engine workflow.

Examples, **only for model IDs that support the corresponding settings**:

OpenAI Responses:

```json
"profiles": {
  "medium": {"reasoning": {"effort": "medium"}},
  "high": {"reasoning": {"effort": "high"}}
}
```

Claude with manual extended thinking:

```json
"max_output_tokens": 8192,
"profiles": {
  "medium": {"thinking": {"type": "enabled", "budget_tokens": 2048}},
  "high": {"thinking": {"type": "enabled", "budget_tokens": 4096}}
}
```

For models using adaptive thinking, configure `thinking` and `output_config` according to that model's documentation instead. Do not assume manual thinking works on every model.

Gemini models supporting thinking levels:

```json
"profiles": {
  "medium": {"thinkingConfig": {"thinkingLevel": "low"}},
  "high": {"thinkingConfig": {"thinkingLevel": "high"}}
}
```

The mapping intentionally need not be identical across providers. Older Gemini models may require `thinkingBudget` instead. Do not send both forms. Give reasoning models sufficient output capacity: thinking can consume the output token limit. Truncated responses are treated as failures rather than silently accepted.

## Variable debate length

The default is automatic length: `"max_rounds": null` in configuration. There is no required turn count and no default round ceiling. The engine stops when reviews find no major/blocking issues, after consecutive cycles without accepted progress or when user input is required, when an essential stage fails, or when another resource limit applies.

```bash
python -m modelforest run --file question.md --max-rounds auto
python -m modelforest run --file question.md --max-rounds 8
```

`auto` also overrides a numeric ceiling in an existing config. A numeric value is a maximum, never a target. The 24-call default and time limit remain active in automatic mode; increase the call limit deliberately if you need a longer discussion. One review round can contain multiple API calls. The exchange inside each round remains structured, rather than free-form turn taking.

Progress is judged by a model and must reference current-cycle turns. Code rejects exact repetition as new progress, but semantic novelty is still a heuristic: paraphrases or a mistaken facilitator can mislead it. The facilitator may also be a participant's model; it is a separate call, not an independently validated judge. There are no external evidence checks.

Set `"stall_patience": 3` in `limits` to allow three consecutive cycles without accepted progress. The default is 2. A cycle gives every participating provider a turn before assessment. A `needs_input` result returns the specific questions in both JSON and Markdown; answer them in a new run (interactive resume is not implemented).

## Limits and cost

Defaults: automatic debate length (no review-round ceiling), 24 attempted API calls, a 600-second admission deadline, 120-second request timeout, 4 concurrent calls, and 100,000 prompt characters per request. Set `--max-rounds 3` to impose a ceiling of three reviews and two revisions. The engine can always stop earlier. With three providers and two reviewers, an initial review pass uses 6 calls. Each issue discussion cycle adds 4 calls (3 participants plus 1 assessment); revision and re-review add 3. The demo has two cycles on one issue and uses 17 calls. Several issues can exhaust 24 calls quickly; use `--max-calls 64` if appropriate for your budget.

Every attempted call counts, including failed calls. There are no automatic retries. The deadline prevents starting new calls and bounds each socket timeout by the remaining time. It is **not a hard wall-clock process kill**: network reads and in-flight requests may outlast the deadline, and interruption does not guarantee cancellation of provider billing.

For an estimated cost ceiling, set current `input_per_million` and `output_per_million` prices on every model, then:

```bash
python -m modelforest run --file question.md --budget 2
```

Admission uses a conservative approximation: UTF-8 input bytes plus 256 overhead as an input-token estimate, and the full configured output cap. Reservations are atomic across concurrent calls. They are retained even after successful calls, making this deliberately conservative; failed requests may still have incurred charges. Actual usage above a reservation increases the committed estimate. Known usage costs are reported separately. Missing prices/usage or any failed request make the cost report incomplete.

This is an **estimated reservation ceiling, not a guaranteed dollar cap**. Tokenizers, provider overhead, pricing changes, and provider-specific charges may differ. Use provider-side spending controls for account-level enforcement. No built-in tools or caching charges are modeled.

## Outputs and statuses

Every run creates a new output directory and refuses to overwrite an existing one:

- `answer.md`: current answer, unresolved review issues, status, warnings, and costs.
- `result.json`: structured result, original proposals, persistent issue threads, participant positions, assessments, questions, events, and limits (`schema_version: 2`).
- `events.jsonl`: flushed after each event; preserves completed activity on interruption.

There is no automatic resume yet. Local output can contain confidential question content. Run directories request owner-only POSIX permissions; Windows permissions depend on the local filesystem. API keys are read from environment variables and exact configured key values are redacted from recorded outputs. This is not general PII redaction.

| Status | Meaning |
|---|---|
| `review_passed` | Selected reviewers found no remaining major/blocking issue; not proof of correctness |
| `review_passed_degraded` | Review passed, but some requested providers did not contribute |
| `stalled` | Consecutive discussion cycles added no accepted progress; unresolved issues remain |
| `needs_input` | A decision needs missing user information; questions are returned |
| `debate_incomplete` | A turn or assessment failed schema/reference validation |
| `round_limit` | Review-round limit reached with unresolved issues |
| `call_limit`, `time_limit`, `context_limit`, `estimated_budget_limit` | Resource admission stopped further work |
| `review_incomplete` | A reviewer failed or returned invalid JSON; never counts as agreement |
| `all_providers_failed`, `synthesis_failed`, `debate_failed`, `assessment_failed`, `revision_failed` | Essential stage failed; inspect events and any partial result |

Exit codes: 0 for a full review pass; 2 for partial/unresolved/degraded runs or a failed local check; 1 for configuration/I/O errors; 130 for interruption. A single-provider pass carries a diversity warning.

## Python API and extension

```python
from modelforest.engine import Engine, load_config

models, limits = load_config("modelforest.json")
result = Engine(models, limits).run("What architecture fits this product?")
print(result["answer"])
```

Create a new Engine for every run. To add a provider, extend the adapter allowlist, request builder, and response decoder; add contract tests. Alternatively inject a `transport(model, system, prompt, effort, timeout) -> Reply` into Engine. All calls still pass through the controller's admission checks and event accounting.

Run tests:

```bash
python -m unittest discover -s tests -v
```

The tests cover orchestration and request/response fixtures. They do not establish real-model answer quality or live endpoint compatibility. See `docs/DESIGN.md` for the intended framework and remaining work.

## Name

The selected product name is **ModelForest**, with domain **modelforest.ai**, reported available by the user. Domain registration is outside this code update.

## Migrating from the initial prototype

The package, command, imports, and default config filename now use `modelforest`. Rename your existing config to `modelforest.json`, or pass its path using `--config`. Existing numeric `max_rounds` values remain valid; set the value to `null` or use `--max-rounds auto` to remove that ceiling. Provider key environment variables are unchanged. Version 0.3 adds `schema_version: 2`, `issue_threads`, `original_proposals`, and `questions`. The old `rounds[].exchange` field is replaced by issue threads and turn IDs. See [UPGRADING.md](docs/UPGRADING.md) for applying this update to a local checkout.
