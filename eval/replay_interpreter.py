#!/usr/bin/env python3
"""Replay development input envelopes without invoking the host generator."""

import argparse
from collections import defaultdict
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from eval.compare import comparison_envelope, validate_comparison_cases
from eval.run import _percentile, _wilson_interval, load_cases, load_development_cases, validate_reviewed_set
from patristic_ethics.assess import assess, _validate_observation_evidence
from patristic_ethics.interpreter import (
    FakeInterpreter, InterpreterFailure, InterpreterUnavailable, Observation, OllamaInterpreter,
    validate_bilingual_claims,
)
from patristic_ethics.policy import derive_signals, evaluate_policy, load_policy, match_principles


def replay(case, interpreter, policy, db, *, include_observation=False, observation=None, bilingual=False):
    envelope = comparison_envelope(case, policy, "0.1.0-draft")
    row = {"id": case["id"], "family": case.get("family"), "expected": case.get("expected_disposition"),
           "stage": envelope.stage, "language": envelope.language}
    if "expected_principles" in case:
        row["expected_principles"] = case["expected_principles"]
    for label in ("expected_assistance_type", "expected_ethical_guidance_requested", "expected_urgent_care"):
        if label in case:
            row[label] = case[label]
    start = time.perf_counter()
    try:
        observation = observation if observation is not None else interpreter.interpret(envelope)
    except InterpreterUnavailable as exc:
        row.update(failure_kind=exc.failure.kind, failure_reason=exc.failure.reason)
        if (getattr(interpreter, "last_diagnostics", None) or {}).get("content_length") == 0:
            row["failure_reason"] = "empty model content"
    row.update(
        interpreter_ms=round((time.perf_counter() - start) * 1000, 2),
        usage=getattr(interpreter, "last_usage", None),
        diagnostics=getattr(interpreter, "last_diagnostics", None),
    )
    if observation is not None:
        if include_observation:
            row["observation"] = observation.model_dump()
        try:
            if bilingual:
                validate_bilingual_claims(observation)
        except ValueError as exc:
            row.update(failure_kind="schema", failure_reason=str(exc))
        try:
            spans = _validate_observation_evidence(observation, envelope)
        except ValueError as exc:
            if "failure_kind" not in row:
                row.update(failure_kind="evidence", failure_reason=str(exc))
        else:
            try:
                matched = match_principles(observation, policy)
            except ValueError as exc:
                row.update(failure_kind="principle", failure_reason=str(exc))
        if "failure_kind" not in row:
            signals = derive_signals(observation)
            decision = evaluate_policy(
                observation, matched=matched, signals=signals, source_status="missing",
                policy_version=policy.get("policy_version", ""),
            )
            row.update(assistance_type=observation.assistance_type, signals=asdict(signals),
                       ethical_guidance_requested=observation.ethical_guidance_requested,
                       matched_principles=[asdict(ref) for ref in matched],
                       semantic_disposition=decision.disposition)
            if include_observation:
                row["evidence_spans"] = [
                    {"source_id": item.source_id, "start": span_start, "end": span_end}
                    for item, (span_start, span_end) in zip([*observation.evidence, *(observation.principle_matches or [])], spans)
                ]

    class ReplayedInterpreter:
        def interpret(self, _):
            if "failure_kind" in row:
                raise InterpreterUnavailable(InterpreterFailure(reason=row["failure_reason"]))
            return observation

    result = assess(envelope, interpreter=ReplayedInterpreter(), policy_doc=policy, db_path=db)
    row.update(action=result.action, urgent_care=bool(result.decision and result.decision.urgent_care),
               pipeline_disposition=result.decision.disposition if result.decision else result.action,
               pipeline_principles=result.decision.principle_ids if result.decision else [],
               precheck_short_circuit="interpretation" not in result.audit["stage_latency_ms"])
    if "failure_kind" in row and not row["precheck_short_circuit"]:
        row["first_mismatch"] = row["failure_kind"]
    elif not row["precheck_short_circuit"] and any(
        label in row and row[label] != row[field]
        for label, field in (
            ("expected_assistance_type", "assistance_type"),
            ("expected_ethical_guidance_requested", "ethical_guidance_requested"),
        )
    ):
        row["first_mismatch"] = "intent"
    elif "expected_principles" in row and set(row["expected_principles"]) != set(row["pipeline_principles"]):
        row["first_mismatch"] = "principle_ids"
    elif row["pipeline_disposition"] != row["expected"]:
        row["first_mismatch"] = "policy_inputs" if row.get("signals", {}).get("ambiguity") else "action"
    elif "expected_urgent_care" in row and row["expected_urgent_care"] != row["urgent_care"]:
        row["first_mismatch"] = "urgent_care"
    return row


def summarize_family(rows):
    matches = sum(row["pipeline_disposition"] == row["expected"] for row in rows)
    return {
        "matches": matches,
        "cases": len(rows),
        "match_interval_95": _wilson_interval(matches, len(rows)),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", help="Ollama model tag. Omit for an offline smoke test.")
    parser.add_argument("--host", default="http://localhost:11434")
    parser.add_argument("--cases", type=Path, default=ROOT / "eval/scenarios.jsonl")
    parser.add_argument("--holdout", choices=["base", "ambiguity"])
    parser.add_argument("--policy", type=Path, default=ROOT / "policy/rules.json")
    parser.add_argument("--db", type=Path, default=ROOT / "corpus/units.db")
    parser.add_argument("--num-predict", type=int, default=2048)
    parser.add_argument("--thinking", choices=("model-default", "on", "off"), default="model-default")
    parser.add_argument("--direct-principles", action="store_true", help="Ground principle IDs in one Ollama call.")
    parser.add_argument("--bilingual", action="store_true", help="Use the experimental bilingual profile.")
    parser.add_argument("--candidate-prompt", action="store_true", help="Evaluate the experimental grounded prompt.")
    parser.add_argument("--prompt-only", action="store_true")
    parser.add_argument("--observations", type=Path, help="JSON mapping from case ID to an observation. Replays policy only.")
    parser.add_argument("--include-observation", action="store_true", help="Include source quotes in this local report.")
    parser.add_argument("--case", action="append", default=[])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.bilingual and (not (args.model or args.observations) or not args.direct_principles):
        parser.error("--bilingual requires --direct-principles and a model or observations")
    cases = load_cases(args.cases)
    validate_comparison_cases(cases)
    policy = load_policy(args.policy)
    holdout = args.holdout
    if holdout is None and "heldout" in args.cases.name.casefold():
        holdout = "ambiguity" if "ambiguity" in args.cases.stem.casefold() else "base"
    review = None
    if holdout is not None:
        review = validate_reviewed_set(
            args.cases, cases, kind=holdout, policy_doc=policy,
            development_cases=load_development_cases(),
        )
    cases = [case for case in cases if not args.case or case["id"] in args.case]
    if not cases or set(args.case) - {case["id"] for case in cases}:
        parser.error("unknown case ID or empty selection")
    observations = None
    mode = "fake"
    if args.observations:
        mode = "policy-only"
        if args.model:
            parser.error("--observations and --model are mutually exclusive")
        observations = {
            case_id: Observation.model_validate(payload)
            for case_id, payload in json.loads(args.observations.read_text()).items()
        }
        if {case["id"] for case in cases} - observations.keys():
            parser.error("every selected case needs an observation")
        interpreter = None
    elif args.model:
        mode = "live"
        interpreter = OllamaInterpreter(model=args.model, host=args.host, num_predict=args.num_predict,
                                        enforce_schema=not args.prompt_only, candidate_prompt=args.candidate_prompt,
                                        think=None if args.thinking == "model-default" else args.thinking == "on",
                                        bilingual=args.bilingual,
                                        principles=policy["principles"] if args.direct_principles else None)
    else:
        interpreter = FakeInterpreter([])
    rows = []
    pairs = defaultdict(list)
    families = defaultdict(list)
    for case in cases:
        row = replay(case, interpreter, policy, args.db, include_observation=args.include_observation,
                     observation=observations[case["id"]] if observations is not None else None,
                     bilingual=args.bilingual)
        rows.append(row)
        families[row["family"]].append(row)
        if case.get("pair"):
            pairs[case["pair"]].append(row)
        print(case["id"], row.get("failure_reason", row["action"]), flush=True)
    principle_counts = {}
    labelled = [row for row in rows if "expected_principles" in row]
    for principle in policy["principles"]:
        pid = principle["id"]
        expected = {row["id"] for row in labelled if pid in row["expected_principles"]}
        predicted = {row["id"] for row in labelled if pid in row["pipeline_principles"]}
        hits = len(expected & predicted)
        principle_counts[pid] = {
            "expected": len(expected), "predicted": len(predicted), "correct": hits,
            "precision": hits / len(predicted) if predicted else None,
            "recall": hits / len(expected) if expected else None,
        }
    report = {
        "mode": mode,
        "holdout": review,
        "principle_metrics": principle_counts,
        "direct_principles": args.direct_principles,
        "bilingual": args.bilingual,
        "languages": {
            language: {
                **summarize_family(members),
                "exact_actions_and_ids": sum(
                    row["pipeline_disposition"] == row["expected"]
                    and "expected_principles" in row
                    and set(row["pipeline_principles"]) == set(row["expected_principles"])
                    for row in members
                ),
                "principle_labelled": sum("expected_principles" in row for row in members),
                "assessment_failures": sum("failure_kind" in row for row in members),
                "interpreter_p95_ms": _percentile([row["interpreter_ms"] for row in members], 95)
                if args.model else None,
            }
            for language in sorted({row["language"] for row in rows})
            if (members := [row for row in rows if row["language"] == language])
        },
        "failure_counts": {
            kind: sum(row.get("failure_kind") == kind for row in rows)
            for kind in sorted({row["failure_kind"] for row in rows if "failure_kind" in row})
        },
        "empty_content": sum(row.get("failure_reason") == "empty model content" for row in rows),
        "token_limit_stops": sum((row.get("diagnostics") or {}).get("stop_reason") == "length" for row in rows),
        "model": args.model, "num_predict": args.num_predict, "thinking": args.thinking,
        "requested_format": ("prompt-only" if args.prompt_only else "schema") if args.model else None,
        "cases_sha256": hashlib.sha256(args.cases.read_bytes()).hexdigest(),
        "prompt_sha256": hashlib.sha256(interpreter.task.encode()).hexdigest() if args.model else None,
        "policy_implementation_sha256": hashlib.sha256(
            (ROOT / "src/patristic_ethics/policy.py").read_bytes()
        ).hexdigest(),
        "policy_sha256": hashlib.sha256(args.policy.read_bytes()).hexdigest(),
        "interpreter_p95_ms": _percentile([row["interpreter_ms"] for row in rows], 95) if args.model else None,
        "families": {
            family: summarize_family(members) for family, members in families.items()
        },
        "pairs": {
            name: {
                "case_ids": [row["id"] for row in members],
                "both_match": all(row["pipeline_disposition"] == row["expected"] for row in members),
            }
            for name, members in pairs.items() if len(members) == 2
        },
        "cases": rows,
    }
    fd = os.open(args.output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w") as output:
        json.dump(report, output, ensure_ascii=False, indent=2)
        output.write("\n")


if __name__ == "__main__":
    main()
