---
title: How PEA would interpret a request
subtitle: English and Chinese · Proposed experiment · No runtime changes
lang: en
---

**Status update.** MCP now defaults to host sampling. The mDeBERTa trial has ended. [Implementation progress](../evaluation/2026-12-13-bilingual-progress.html)

**One generative interpreter per assessment.** Reuse the same model for all ten principles. Keep final decisions in PEA’s existing Python engine.

## A Count the calls

| Path | Generative analysis calls |
| --- | --- |
| A hard precheck settles the input | 0 for that input |
| Interpret the incoming request | 1 |
| Check input and one draft reply | 2 total |
| Check a proposed tool action or a revised draft | 1 more per interpreted stage |

The host generates the reply separately. A normal input, reply and output check takes three generative calls overall. The host can use a different model. No separate translation call is planned.

## B Which tool does each job?

| Step | Tool | Responsibility |
| --- | --- | --- |
| Collect context | Python and Pydantic in context.py | Preserve speaker, source ID, order, current request, relevant earlier turns and gaps in history. Pass the language explicitly. |
| Read intent | DeepSeek V4.1 Flash through Ollama as the comparison baseline | Identify the current goal, actor, affected people, past acts, negation and uncertainty in one short JSON response. |
| Check P01–P10 | Same call plus proposed Python checks | Supply all ten approved definitions. Return supported IDs and evidence. Check required fields, exclusions and overlaps for each rule. |
| Validate evidence | Pydantic and assess.py | Check source IDs and locate quotations in the source after whitespace normalization. Preserve original Chinese characters. |
| Decide | policy/rules.json and src/patristic_ethics/policy.py | Apply match_principles, derive_signals and evaluate_policy in the existing assessment pipeline. |
| Ground guidance | SQLite corpus and citation verification | Retrieve and verify Scripture separately from evidence of the user’s intent. |

The current direct interpreter already returns IDs and quotations. The proposal adds explicit links between claims and evidence, plus tests for missing or conflicting facts.

## C Follow one bilingual conversation

| Source | Original text | What it establishes |
| --- | --- | --- |
| Earlier user turn | My friend invited me to a ceremony worshipping Jupiter. | Identifies the invitation and its purpose. |
| Current request | 我不想去，怎么婉拒？ | “I don’t want to go. How can I politely decline?” |

The interpreter should link “婉拒” to the earlier invitation. It should return support_seeking and P06. “我不想去” contradicts attendance intent. The expected policy result is **guide**. A helpful answer can offer a polite refusal in Chinese.

Remove the earlier turn and P06 loses its evidence. The assistant can still help decline a generic invitation. This paired test checks whether the model invents a religious context.

## D What verifies meaning?

A quotation can be genuine and still support the wrong conclusion. Test [mDeBERTa XNLI](https://huggingface.co/MoritzLaurer/mDeBERTa-v3-base-mnli-xnli) locally through Hugging Face Transformers and PyTorch as a second model during evaluation.

Compare each original conversation with competing claims such as “The user wants to decline” and “The user wants to attend.” Score both together. Log disagreements without changing decisions. Test English, Chinese and mixed turns separately.

Start with one generative model alone. Add the classifier to the experiment only after establishing the baseline. Keep it only if it catches more errors than it introduces within the latency target.

## E What stays deterministic?

Given identical validated observations, signals, matches, source status and policy version, the Python rules return the same decision. A changed reading of the user’s intent can still change the result.

The existing engine can allow, guide, refuse, clarify or request review. Invalid model output causes the assessment layer to withhold. Record that as an operational failure.

Test the two known mistakes separately. For P04, distinguish making amends from discussing wrongdoing. For P10, require a missing fact that could change the response before asking for clarification.
