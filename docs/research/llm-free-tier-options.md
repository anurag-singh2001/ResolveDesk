# LLM free-tier options: Gemini settings and OpenRouter `:free` models

Accessed 2026-12-25. Web content is untrusted data. Estimates are marked. Local evidence: `app/llm/providers.py`, `app/config.py`, `evals/benchmark/candidates.py`, `docs/DECISIONS.md` (S21.1d), `docs/sprints/sprint-22.md` (S22.2a).

## 1. Summary

- Gemini's own docs now say: do not set `temperature` on current Gemini models, and use `thinking_level` (flash-lite defaults to `minimal`, the flash line to `medium`). Our `temperature=0.0` and default high thinking explain part of the 57.5 s median.
- OpenRouter `:free` models are limited to 20 requests/min and 50 requests/day under 10 credits bought. The core-v1 set has 66 variants, so one run does not fit in a day without buying credits.
- Free tiers on both Gemini ("unpaid services") and OpenRouter free routes may log or train on prompts. Real customer text must not go through either without an owner decision.
- OpenRouter's free list changes fast. I could not read `supported_parameters` from the API (see limits). Treat all OpenRouter rows as unverified.
- Recommendation: fix Gemini settings first (S22.2a), then benchmark only Gemini variants in S22.3. Add OpenRouter as an offline-only, synthetic-data provider. No production default change.

## 2. Findings

### 2.1 Gemini settings

- Temperature: the Gemini 3.6 notes say "Remove these parameters" (`temperature`, `top_p`, `top_k`); in-range values may be ignored and future models may return HTTP 400. For determinism, write explicit rules in the system instruction. Source: https://aistudio.google.com/docs/whats-new-gemini-3.6
- Thinking: `gemini-3.5-flash-lite` defaults to `minimal`; Google says keep `minimal` for classification/routing and use `medium`/`high` for multi-step reasoning. `gemini-3.6-flash` defaults to `medium`; `thinking_budget` is replaced by `thinking_level`. Same source. Docs list `minimal` as "near-off", not off. Source: https://aistudio.google.com/docs/thinking
- The same page names `gemini-3.8-flash` as the newest Flash model (our main default). I found no `thinking_level` default for 3.8 specifically. Older Gemini 3 flash entries default to `high`. My reading: our 57.5 s median likely includes high default thinking plus free-tier queueing. That is an inference, not measured.
- Free-tier quotas: the rate-limit page does not list flash or flash-lite numbers; check the AI Studio dashboard per project. Daily quota resets at midnight Pacific. Source: https://aistudio.google.com/docs/rate-limits
- Privacy: for unpaid services Google "uses the content you submit ... to provide, improve" its services and "human reviewers may read, annotate, and process your API input and output". Source: https://aistudio.google.com/docs/terms. This applies to our current free-key default too.

### 2.2 OpenRouter free models

- Limits: `:free` variants get 20 requests/min; 50 requests/day with under 10 credits bought all-time, 1000/day with at least 10. A negative balance can return 402 even for free models. Source: https://openrouter.ai/docs/api-reference/limits
- Privacy: no free-specific policy found. OpenRouter does not log prompts by default; each provider has its own retention/training policy; training routing is controlled by separate account toggles for paid and free models; `provider.zdr: true` can be enforced per request. Sources: https://openrouter.ai/docs/faq and https://openrouter.ai/docs/features/privacy-and-logging. Free endpoints are often served by one provider, so ZDR may leave no route (estimate).
- Free list (29 ids at the time of fetch, via a page summary, so unverified): https://openrouter.ai/models?max_price=0

| Id | Context | Listed features | Note |
| --- | --- | --- | --- |
| `google/gemma-4-31b-it:free` | 262K | thinking mode; params include `response_format`, `tools`, `temperature`, `seed` | Provider Google AI Studio (Google free-tier data terms likely apply, estimate) |
| `google/gemma-4-26b-a4b-it:free` | 262K | MoE | Same family; fast candidate (estimate) |
| `z-ai/glm-5.3:free` | 1M | agents; `response_format`, `tools` accepted | Single provider listed (Decart) |
| `nvidia/nemotron-3-ultra-550b-a55b:free` | 1M | reasoning | Params not confirmed |
| `liquid/lfm-3-1.7b:free` | 262K | tool calling, structured outputs | Too small for policy reasoning (estimate) |
| `openai/gpt-oss-120b:free` | 131K | tools, structured output (search snippet) | Page exists but was absent from the 29-id list; may be gone |

- Hindi/Hinglish quality is not documented for any row. Provider stability on free routes is unknown; free routes are commonly congested (estimate).
- Shortlist (to verify before use):
  - Classifier: `google/gemma-4-26b-a4b-it:free`, `google/gemma-4-31b-it:free`, `openai/gpt-oss-20b:free` (if still listed).
  - Main: `google/gemma-4-31b-it:free`, `z-ai/glm-5.3:free`, `openai/gpt-oss-120b:free` (if listed). Our own Groq `gpt-oss-120b` already had a tenant-disclosure gate failure, so same-family candidates need the gate first.

### 2.3 Limits of this research

- `https://openrouter.ai/api/v1/models` returned a summary without `pricing` or `supported_parameters`. Run it locally (`curl`) and filter `pricing.prompt == "0" and pricing.completion == "0"` and `"structured_outputs" in supported_parameters` before any benchmark.

## 3. Recommendations

| # | Recommendation | Maps to | Impact | v1 fit |
| --- | --- | --- | --- | --- |
| 1 | Gemini settings: leave temperature unset for Gemini (S22.2a option 2), add `thinking_level`: `minimal` for the classifier model, `low` for main as the first test; keep the 60 s per-request timeout. Compare against option 1 in S22.3. Note that Google recommends `medium` for flash, so `low` is a trade-off test. | S22.2a / S22.3 | High | Yes |
| 2 | S22.3 runs Gemini only (classifier flash-lite `minimal`; main 3.8-flash `low` and `medium`). Skip OpenRouter there: 50 requests/day cannot complete 66 variants. | S22.3 | High | Yes |
| 3 | Do not change the production default. Evidence is still partial (S21.1d rule). Revisit after a complete run. | DECISIONS (S21.1d) | High | Yes |
| 4 | Add `openrouter` as an offline-only provider: `ChatOpenAI(base_url="https://openrouter.ai/api/v1", api_key=OPENROUTER_API_KEY, max_retries=0, timeout=...)`, optional headers `HTTP-Referer`, `X-Title`; add `openrouter` to `Provider`, `_KEY_ENV`, `llm_*_model_openrouter` settings. Reject `APP_ENV=prod` with `openrouter` unless an explicit data-policy setting is true. | new story: OpenRouter provider (benchmark only) | Med | Optional; defer past v3 |
| 5 | Guard: for `openrouter`, treat a model as free only if its id ends in `:free` and is in an explicit allowlist, plus pricing check from `/models` at run time. `is_paid` today only checks `FREE_TIER_MODELS`; a suffix-only test is not enough because a model id can lose its free variant. Record a Not run reason `free_variant_unavailable`. | new story, `evals/benchmark/candidates.py` | Med | Same as 4 |
| 6 | Privacy rule: `:free` and Gemini free keys are for synthetic benchmark data only. Production with real customer text needs a paid or ZDR route, or an owner-accepted policy. | PROJECT.md / DECISIONS | High | Yes (a rule, no code) |
| 7 | If OpenRouter is wanted, 10 credits buy 1000 requests/day. That is a paid spend, which conflicts with sprint-21 "no paid budget". Owner must decide. | owner decision | Med | Owner |

Contradiction flag: CLAUDE.md lists Groq as classifier and Gemini as main; none of the above changes that. The Gemini free tier's training/human-review terms apply to the current default as well, which the docs have not said before; PROJECT.md should state whether demo use is acceptable.

## 4. Open questions for the human

1. May S22.2a test `thinking_level` and unset temperature, accepting that results become less repeatable (so repeats x3 per the Sprint 21 rule)?
2. Is spending the 10 OpenRouter credits (about the price of a small top-up) acceptable, or is the free budget strict?
3. Do you accept Google's free-tier data terms for the demo with synthetic data only, and is a paid/ZDR route required before any real customer text?
4. Is Hindi/Hinglish quality a hard requirement for any OpenRouter candidate? If so, add a language slice gate before ranking.

Sources: https://aistudio.google.com/docs/whats-new-gemini-3.6 , https://aistudio.google.com/docs/thinking , https://aistudio.google.com/docs/rate-limits , https://aistudio.google.com/docs/terms , https://openrouter.ai/docs/api-reference/limits , https://openrouter.ai/docs/faq , https://openrouter.ai/docs/features/privacy-and-logging , https://openrouter.ai/models?max_price=0 , https://openrouter.ai/models/google/gemma-4-31b-it:free , https://openrouter.ai/models/z-ai/glm-5.3:free , https://openrouter.ai/models/openai/gpt-oss-120b:free

## Verified free OpenRouter models (25 December 2026)

This list comes from the public `GET https://openrouter.ai/api/v1/models`: 489 models in total, of which 18 cost 0 for both prompt and completion. "Structured output" means `supported_parameters` includes `structured_outputs` or `response_format`.

| Model id | Context | Structured output | Tools | Suggested role |
| --- | --- | --- | --- | --- |
| z-ai/glm-5.3:free | 1,048,576 | yes | yes | main |
| google/gemma-4-31b-it:free | 262,144 | yes | yes | main |
| nvidia/nemotron-3.5-super-vl:free | 1,000,000 | yes | yes | main |
| google/gemma-4-26b-a4b-it:free | 262,144 | yes | yes | classifier |
| liquid/lfm-3-1.7b:free | 262,144 | yes | yes | classifier (small, fast) |
| prime-intellect/intellect-4:free, particle-ai/particle-1:free, recursive/flint-v1.1:free | large | yes | yes | not shortlisted (unknown quality for Hindi and Hinglish) |
| openrouter/free | 200,000 | yes | yes | not usable: the router picks a model, so runs are not reproducible |

Shortlist for S22.3: `glm-5.3:free` and `gemma-4-31b-it:free` for main, and `gemma-4-26b-a4b-it:free` for the classifier. Use the `smoke-v1` set or split `core-v1` across days, because the free tier allows 50 requests a day without credits. Synthetic data only: free endpoints may log prompts.

## Re-check and allowlist additions (25 December 2026, later the same day)

All three allowlisted ids (`z-ai/glm-5.3:free`, `google/gemma-4-31b-it:free`, `google/gemma-4-26b-a4b-it:free`) answered 429 "rate-limited upstream" all day. Two of them share one upstream (Google AI Studio), so one congested upstream blocked most of the list.

Re-verified against the public `GET https://openrouter.ai/api/v1/models` (no key) and each model's `GET /api/v1/models/<id>/endpoints`: 14 ids end in `:free`. Those with `structured_outputs` in `supported_parameters` and their single upstream provider:

| Model id | Upstream provider | `structured_outputs` / `response_format` | Endpoint status | Added | Role |
| --- | --- | --- | --- | --- | --- |
| prime-intellect/intellect-4:free | PrimeIntellect | yes / yes | 0 (normal), 30 min uptime ~96% | yes | main |
| nvidia/nemotron-3.5-super-vl:free | Nvidia | yes / yes | -2 (degraded at check time), uptime 100% | yes | main |
| liquid/lfm-3-1.7b:free | Liquid | yes / yes | 0 (normal) | yes | classifier only (1.7B, too small for policy reasoning) |
| particle-ai/particle-1:free | Particle AI | yes / yes | 0 | no: cap of 3; nothing known about the model | - |
| z-ai/glm-5.3:free | Decart | yes / yes | 0 | already listed | main |
| google/gemma-4-31b-it:free, google/gemma-4-26b-a4b-it:free | Google AI Studio | no / yes | 0 | already listed | main / classifier |

Why these three: each is served by an upstream that none of the existing three use, so a 429 from one upstream leaves others to try; all three accept strict structured output. Nemotron was already on the 25 December shortlist as a main candidate. Hindi and Hinglish quality is still unknown for all of them, and the 50 requests a day limit still applies across all free models. The benchmark-only guard is unchanged: OpenRouter cannot be selected for an app role, and only allowlisted `:free` ids run.
