# ModelForest: product and framework design

Version 0.3 — persistent issue discussions and progress-aware stopping.

## Product

ModelForest accepts a software idea or a general question. It asks a user-configured set of LLM providers for independent proposals, surfaces meaningful disagreement, and runs a bounded exchange to improve the answer. Users download the utility, configure their own API keys and model IDs, and pay providers directly.

The product promise should be “a better-examined answer with explicit tradeoffs,” not “the best possible answer.” There is no universal test for the best design, and model agreement does not establish truth. Quality must be measured against simpler, equally funded alternatives.

The first audience is engineers and technical founders who already compare multiple models manually. Software design is the first evaluation domain. The engine accepts general questions from the beginning; specialized research, financial, or medical workflows require evidence and review capabilities beyond this prototype.

## The essential distinction

The original LLM Council uses independent answers, anonymous peer review/ranking, and chairman synthesis. It is a useful baseline. This framework adds repeated objection-response exchanges and an explicit controller for deciding whether continued discussion is worthwhile.

An example exchange:

1. An opening proposal recommends synchronous processing.
2. A reviewer points out that the user's workload can exceed request timeouts.
3. The responding model argues that expected jobs are short, then identifies an unsupported workload assumption.
4. Another provider tests that argument against the user's stated workload and requests a queue for long jobs.
5. The synthesizer updates the design with synchronous short jobs and queued long jobs.
6. Reviewers inspect the revised design. If workload size is still unknown, the output preserves it as an assumption requiring validation.

The objective is resolution of consequential issues. Cosmetic alternatives are recorded without forcing another round.

## Architecture

The core consists of a provider/model registry, routing policy, budget ledger, stage prompts, orchestrator, issue records, and output/event writers. The CLI is a thin wrapper. A future UI and service API can reuse the engine.

The controller is deterministic code. Models suggest answers and critiques; they do not control whether another paid call is permitted. Separate the output artifact from the conversation history so a long debate does not become the only representation of the answer.

The local-first distribution avoids a hosted key vault and central billing in version one. It does not mean data stays local: using remote APIs sends prompts and selected peer outputs to those providers. No telemetry is enabled. Native thinking content is not stored or circulated.

## Deliberation protocol

The prototype selects one model per provider for independent proposals and keeps their authorship. After synthesis and review, each material issue gets a persistent thread. The same participants take turns, with their opening proposal, latest position and full issue history supplied on every call. A facilitator assesses the exchange after every participant has spoken. It continues while useful arguments develop, marks a concrete decision ready for revision, returns missing-user-information questions, or detects no progress. Revision and fresh review both receive all issue threads.

Review uses at most two providers, but every successfully participating opening model gets a turn in each issue discussion cycle. This preserves position ownership and gives each participant an opportunity to answer counterarguments. It costs more than selecting two debaters; selective participation and relevance-based speaker scheduling remain future work. Limits are enforced before every call.

Reviews use structured JSON with a stable title, severity, concrete evidence/consequence, and proposed remedy. Titles are normalized and hashed into issue IDs. Reviewers can reuse explicit known IDs even when rewording a title. Unknown explicit IDs are rejected. Existing threads and positions survive reopening. Issue IDs are no longer used to detect stalled discussion. Automatic semantic merging of differently named issues remains future work.

A final artifact includes the answer/design, assumptions, meaningful alternatives, outstanding issues, run status, provider participation, call count, cost information, and an inspectable exchange log. A stopped run still returns the latest available work; it does not relabel an unresolved answer as consensus.

## Stopping policy

| Trigger | Action |
|---|---|
| Selected reviews contain only minor issues or no issues | Return review pass; retain minor issues |
| Consecutive cycles without accepted substantive progress | Stop as stalled after configurable patience (default 2); preserve all positions |
| Missing user fact or preference prevents a decision | Return needs_input with specific questions |
| Maximum review rounds | Stop with unresolved issues |
| Call, time-admission, estimated cost, or context ceiling | Stop initiating calls and return partial work |
| Review cannot be parsed or a required model call fails | Report incomplete stage rather than treating silence as approval |

The default is automatic length: no round ceiling, with a 24-call budget. A numeric review-round ceiling remains optional; it never forces the run to use all rounds. A three-provider successful demo needs 17 calls. Limits are configurable. Issue severity is model-assigned and can be wrong; evaluating this classifier is part of the quality work.

The current facilitator judges semantic progress and cites current-cycle turns; deterministic code rejects exact repeated contributions. Production stopping should further incorporate measured artifact improvements and expected value of another call. Facilitator judgments remain fallible and may come from a participating model. A judge's self-reported numeric confidence should not be the sole stop signal. When a disagreement depends on a missing user preference, ask the user once or present conditional options rather than spending more rounds guessing.

## Model and effort selection

The prototype uses explicit stage-specific capability scores and provider-native reasoning profiles. It does not assume that a brand is universally best. Proposals/reviews use medium effort, synthesis/revisions use high effort, and blocker discussion turns escalate to high effort. Empty profiles use provider defaults.

The next router should classify task type, ambiguity, risk, and decomposition needs. It should select models using measured performance by task and stage, cost, latency, context limits, availability, and provider diversity. Start with a transparent rule table before introducing learned routing. Keep configuration overrides so users can reproduce experiments.

Cheap models are suitable candidates for extracting requirements, deduplicating claims, formatting artifacts, and summarizing already-resolved issues. Strong reasoning models should be reserved for consequential architecture choices, conflicting assumptions, hard rebuttals, and final consistency checks. Low-effort clerical stages are design intent; the prototype does not yet implement them.

## What is implemented

- Python 3.11+ engine and CLI with zero runtime dependencies.
- Native HTTP request/response adapters for OpenAI Responses, Claude Messages, Gemini generateContent, and standard OpenAI-compatible text Chat Completions.
- User-owned environment-variable API keys and configurable model registry.
- Independent proposals across all configured provider groups; bounded concurrency.
- Persistent per-issue discussions with original proposals, participant positions, turn references, progress assessments, revision, and transcript-aware re-review.
- Rule-based role routing and configurable provider-native effort settings.
- Call/round/context limits; deadline admission and request socket timeouts.
- Atomic estimated cost reservations and separately reported known usage cost.
- Explicit partial-result statuses, preserved issues, event log, JSON and Markdown outputs.
- Deterministic offline demo and 46 offline tests.

## What is not implemented or proven

- Live API calls have not been tested in this delivery. Exact model IDs and reasoning settings must be verified against users' accounts.
- No empirical claim of improved answer quality, optimal routing, or correct convergence.
- No external evidence retrieval, executable verification, browser, or code execution tools.
- No semantic issue merging, calibrated confidence, robust preference elicitation, or domain-specific evaluation rubrics.
- No streaming UI, automatic retry/fallback policy, crash resume, API server, desktop installer, or hosted account system.
- The time limit is not a hard wall-clock kill and estimated dollar reservations are not a billing guarantee.
- Reasoning profile fields differ by model family and version. Empty profiles intentionally use provider defaults.
- Output privacy is local-file based; there is no comprehensive redaction, encrypted archive, or organization policy enforcement.

## Validation before expanding the product

Build an initial set of 30–50 tasks: software architecture choices, ambiguous product ideas, requirements conflicts, and factual questions with checkable answers. Include cases where the correct result is to ask for information or preserve uncertainty.

Compare four treatments: a strong single-model answer, that model with self-review/revision, a simple council with review and synthesis, and this targeted debate protocol. Compare under equal spending limits, and separately under equal latency limits. Repeat enough tasks/runs to expose nondeterminism; record model versions and prompts.

Use blind human comparisons for design usefulness, correctness, completeness, unnecessary complexity, and actionable next steps. Use executable tests or authoritative references when a task has objective correctness. Track critical defects introduced during revision, valid minority objections lost in synthesis, total spend, time, and unnecessary debate rounds. An LLM judge can assist but should not be the only evaluator.

An initial release gate could be a meaningful blind preference gain over the strongest affordable baseline without more critical errors. Treat the magnitude of the required gain as a product decision, not a claim about current results. If most gains come from independent proposals plus synthesis, keep debate selective.

## Development sequence and rough effort

These are planning estimates for one experienced engineer, not commitments. They exclude waiting for users or API access.

| Step | Deliverable | Rough effort |
|---|---|---|
| Prototype | This core engine, CLI, adapters, and offline tests | Delivered; updated in v0.3 |
| Live integration | Smoke tests against selected real models; tune token limits and profiles; validate usage accounting | 1–3 days |
| Evaluation | Initial task set, baselines, blinded comparison harness, first results | 4–7 days plus reviewer time |
| Reliability | Better issue state, bounded retries, provider fallback, checkpoints/resume, improved config validation | 4–7 days |
| Local UI | Provider setup, progress, issue view, cost display, answer export | 4–7 days |
| Packaging | CI, release artifacts, installation documentation, external user trial fixes | 2–4 days |

The next concrete step is a small live run with three chosen models followed by comparison against a strong single-model answer on five real software design questions. Avoid a large UI effort until the debate adds visible value.

## Naming

The selected name is **ModelForest**, with domain **modelforest.ai**, reported available by the user. The package, CLI command, Python imports, configuration example, and documentation now use this name. No domain registration was performed as part of this update.

## Sources reviewed

- Original LLM Council implementation and three-stage workflow: https://github.com/karpathy/llm-council
- Pitre et al., CONSENSAGENT (ACL Findings 2025), evidence that sycophancy is a material multi-agent debate failure mode: https://aclanthology.org/2025.findings-acl.1141/
- OpenAI Responses API: https://platform.openai.com/docs/api-reference/responses/create
- Claude Messages API: https://platform.claude.com/docs/en/api/messages/create
- Gemini generateContent API: https://ai.google.dev/api/generate-content
- Gemini thinking configuration: https://ai.google.dev/gemini-api/docs/thinking

These sources establish prior art, known risks, and API contracts. They do not validate the performance of this prototype.
