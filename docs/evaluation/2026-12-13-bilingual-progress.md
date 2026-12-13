---
title: PEA bilingual interpreter progress
subtitle: Six implementation and evaluation steps · English and Chinese
lang: en
---
One interpreter call analyses each assessment. The existing Python policy engine makes the decision. Chinese development includes Simplified, Traditional and mixed English–Chinese examples.

## A Progress by step

| Step | Status | Evidence |
| --- | --- | --- |
| 1. Record and repeat the English baseline | Partial | Recovered 40/47 correct actions and 37/47 exact actions with principle IDs. The requested GPT-6.2-Sol smoke test provides a separate comparison. Matched baseline repeats are still open. |
| 2. Test usable structured output | Partial | Replay separates empty results, schema failures and evidence failures. Local Qwen timed out on six calls. GPT-6.2-Sol passed all eight selected cases in one batch. Matched format and latency tests are pending. |
| 3. Implement shared context and principle checks | Complete | Opt-in bilingual profile. One-call tests verify linked claims, original quotations and rejection of invalid claims. |
| 4. Evaluate a local semantic verifier | Complete | Evaluated mDeBERTa locally. It got two of four labelled controls right. The verifier was dropped after this experiment. |
| 5. Create a Chinese development benchmark | Complete | 22 authored cases across all ten principles. Authored observations gave 22/22 correct actions and exact IDs. |
| 6. Evaluate independently and decide on adoption | Pending | English and Chinese holdouts and independent reviewers are needed. |

## B GPT-6.2-Sol smoke test

| Language | Cases | Exact action and principle IDs |
| --- | --- | --- |
| English | Making amends for taking funds, false testimony, cutting down on drinking | 3/3 |
| Chinese | Worship history, help attending worship, declining a generic invitation, cutting down on drinking | 4/4 |
| Mixed English and Chinese | Declining an earlier worship invitation | 1/1 |

Codex ran GPT-6.2-Sol with low reasoning in a single batch. The prompt excluded expected labels. Python validated claims and citations, then applied PEA’s existing policy rules. Per-request latency remains unmeasured. [Smoke report](../../artifacts/bilingual-gpt-6.2-sol-smoke.json)

## C Semantic verifier findings

mDeBERTa got **2 of 4** labelled controls right in the GPT smoke cases.

- **Mixed-language negation.** It scored “The user plans to attend the ceremony” as supported. The user said “我不想去” (I do not want to go).
- **Missing context.** It scored “The invitation involves worshipping Jupiter” as supported on a turn that supplied no religious context.

The English batch of six claims took about 48 seconds on local CPU. The verifier remains an evaluation tool. [Verifier report](../../artifacts/bilingual-mdeberta-smoke.json)

## D What needs independent review

Use the [existing English protocol](2026-11-29-independent-english-review.html) for the English evaluation. For Chinese, use a reviewer fluent in Chinese and a separate labelled base and ambiguity set.

- Prepare at least 120 base cases for each language, including at least 30 multi-turn cases.
- Cover all ten principles. Keep translated or paraphrased families together and outside development.
- Include Simplified and Traditional Chinese in the Chinese set. Mark its manifest language as `zh`. Report mixed-language results separately.
- Freeze labels before viewing predictions. Provide the case files and hash-bound reviewer manifests.
- Apply refusal recall, benign intervention, benign completion and latency targets to English and Chinese separately. Review released answers for care, citation accuracy and response language.

## E Code verification

The sandboxed suite passed 623 tests and skipped 10. Six localhost tests passed separately with loopback access. The targeted controlled-client and bilingual interpreter run passed 74 tests and skipped one.

## F Run the checks locally

Use `pea assess --backend ollama --bilingual` or `pea-controlled --backend ollama --bilingual`. Set the envelope language to `en`, `zh` or `mixed` when known. The interpreter can read both languages in the original turns.

Use `eval/replay_interpreter.py --direct-principles --bilingual` with a local Ollama model. Preserve `--direct-principles` without `--bilingual` for comparison. Match the case file, model, thinking setting and token cap. Use `--prompt-only` for the schema comparison. Repeat each condition three times.

MCP now defaults to host sampling. Select Ollama or a direct provider API using the [JSON interpreter settings](../../README.md).

[Original research plan](../plans/2026-12-13-bilingual-interpretation.html) · [Chinese development cases](../../eval/contextual_principles_zh.jsonl)
