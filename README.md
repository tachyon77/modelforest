# ModelForest

A local, bring-your-own-API-key deliberation engine for software ideas and general questions.

**Version 0.2: working prototype.** Includes a Python API, CLI, four HTTP adapter types, bounded debate, an offline demo, and tests. Native paid endpoints have not been exercised in this delivery. No claim is made that debate improves answer quality; that requires the evaluation described in `docs/DESIGN.md`.

## Quick start

Requires Python 3.11 or later. No runtime dependencies.

Unzip this package and enter its `modelforest` directory. You can run it directly without installing:

```bash
python -m modelforest run --demo --question "Design a multi-model brainstorming tool" --out demo-run
```

The demo makes **no API calls** and needs no keys. It uses canned responses to demonstrate an objection, response, counter-response, revision, and successful re-review. It does not answer arbitrary questions. A successful demo makes 11 simulated calls across three simulated providers.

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
5. For major or blocking issues, a response model answers the objections. A model from another provider then evaluates that response and can challenge it.
6. The synthesis model revises the draft. Reviewers inspect that new draft against the original question and prior issues.
7. Repeat within the configured limits. Stop on a review pass, unchanged major issue IDs, a limit, or an essential failed stage.

This is a bounded back-and-forth exchange, not only parallel answers followed by ranking. It is also not an all-to-all conversation: most of the useful diversity comes from the independent opening, and later calls focus on significant disagreements.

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

Set `scores` from 0 to 10 for `general`, `propose`, `synthesize`, `review`, and `respond`. A stage-specific score overrides `general`. Highest score wins; configured price breaks ties. Scores are your configuration, not measured model performance. With equal scores and prices, names break ties deterministically. There are no hard-coded claims that one brand is best at a task.

Example: give a strong architecture model `{"general": 6, "synthesize": 9}`, and a good critic `{"general": 6, "review": 9}`. You can use different models from one provider at different stages.

## Reasoning profiles

The controller requests medium effort for proposals, review, and ordinary objection responses. It requests high effort for synthesis, revision, and responses to blockers. This is an explicit rule-based policy, not a learned router or automatic model benchmark.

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

The default is automatic length: `"max_rounds": null` in configuration. There is no required turn count and no default round ceiling. The engine stops when reviews find no major/blocking issues, when the same major issue IDs recur, when an essential stage fails, or when another resource limit applies.

```bash
python -m modelforest run --file question.md --max-rounds auto
python -m modelforest run --file question.md --max-rounds 8
```

`auto` also overrides a numeric ceiling in an existing config. A numeric value is a maximum, never a target. The 24-call default and time limit remain active in automatic mode; increase the call limit deliberately if you need a longer discussion. One review round can contain multiple API calls. The exchange inside each round remains structured, rather than free-form turn taking.

The stall check currently compares issue IDs, not semantic progress. A repeated issue might still be improving, and a paraphrased issue might look new. Automatic length does not solve that limitation or establish answer quality.

## Limits and cost

Defaults: automatic debate length (no review-round ceiling), 24 attempted API calls, a 600-second admission deadline, 120-second request timeout, 4 concurrent calls, and 100,000 prompt characters per request. Set `--max-rounds 3` to impose a ceiling of three reviews and two revisions. The engine can always stop earlier. Without failures, three providers and two reviewers use 6 calls if the first review passes, 11 after one revision, or 16 after two revisions.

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
- `result.json`: structured result, round history, exchanges, events, and limits.
- `events.jsonl`: flushed after each event; preserves completed activity on interruption.

There is no automatic resume yet. Local output can contain confidential question content. Run directories request owner-only POSIX permissions; Windows permissions depend on the local filesystem. API keys are read from environment variables and exact configured key values are redacted from recorded outputs. This is not general PII redaction.

| Status | Meaning |
|---|---|
| `review_passed` | Selected reviewers found no remaining major/blocking issue; not proof of correctness |
| `review_passed_degraded` | Review passed, but some requested providers did not contribute |
| `stalled` | Consecutive reviews retained the same major issue ID set; unresolved issues remain |
| `round_limit` | Review-round limit reached with unresolved issues |
| `call_limit`, `time_limit`, `context_limit`, `estimated_budget_limit` | Resource admission stopped further work |
| `review_incomplete` | A reviewer failed or returned invalid JSON; never counts as agreement |
| `all_providers_failed`, `synthesis_failed`, `response_failed`, `challenge_failed`, `revision_failed` | Essential stage failed; inspect events and any partial result |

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

The package, command, imports, and default config filename now use `modelforest`. Rename your existing config to `modelforest.json`, or pass its path using `--config`. Existing numeric `max_rounds` values remain valid; set the value to `null` or use `--max-rounds auto` to remove that ceiling. Output schemas and provider key environment variables are unchanged.
