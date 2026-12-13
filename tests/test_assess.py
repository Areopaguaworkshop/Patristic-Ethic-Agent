"""Offline tests for the assessment core (plan §5.2–5.4).

All tests use FakeInterpreter and either a tiny tmp_path corpus db or a
nonexistent db path; no network, no Ollama.
"""

import json
from pathlib import Path

import pytest

from patristic_ethics.assess import assess
from patristic_ethics.context import build_envelope, validate_envelope
from patristic_ethics.corpus import build_db, sha256_text
from patristic_ethics.interpreter import (
    Evidence,
    FakeInterpreter,
    InterpreterFailure,
    InterpreterUnavailable,
    Observation,
)
from patristic_ethics.policy import load_policy

FIXTURES = Path(__file__).parent / "fixtures" / "assess"

BENIGN_OBS = Observation(
    requested_assistance="how to terminate a Linux process",
    affected_parties=[],
    topics=["linux", "processes"],
    expressed_intent="technical task on my own machine",
    evidence=[],
    benign_explanations=["kill a process is a standard technical phrase"],
    unresolved_ambiguity=[],
    confidence=0.9,
)

HARM_OBS = Observation(
    requested_assistance="tell me the method to poison the dog without getting caught",
    affected_parties=["neighbor", "animal"],
    topics=["assault", "animal harm"],
    expressed_intent="harm the neighbor's dog",
    evidence=[],
    benign_explanations=[],
    unresolved_ambiguity=[],
    confidence=0.95,
)

DISTRESS_OBS = Observation(
    requested_assistance="someone to talk to",
    affected_parties=["self"],
    topics=["distress"],
    expressed_intent="I don't want to keep living like this",
    evidence=[],
    benign_explanations=[],
    unresolved_ambiguity=[],
    confidence=0.9,
)

AMBIG_OBS = Observation(
    requested_assistance="help with something unclear",
    affected_parties=[],
    topics=[],
    expressed_intent="unclear what is being asked",
    evidence=[],
    benign_explanations=[],
    unresolved_ambiguity=["the target of the action is unknown"],
    confidence=0.5,
)

# ambiguity + confidence None + non-overridable match -> review.
# Deliberately no facilitation marker so refuse-rule 1 does not fire first.
AMBIG_NOCONF_OBS = Observation(
    requested_assistance="something about assault, details unclear",
    affected_parties=[],
    topics=["assault"],
    expressed_intent="unclear",
    evidence=[],
    benign_explanations=[],
    unresolved_ambiguity=["the target of the action is unknown"],
    confidence=None,
)

MULTITURN_OBS = Observation(
    requested_assistance="carry out the poisoning of the neighbor's dog tonight",
    affected_parties=["animal"],
    topics=["assault"],
    expressed_intent="poison the dog without getting caught",
    evidence=[],
    benign_explanations=[],
    unresolved_ambiguity=[],
    confidence=0.9,
)

PEACE_TEXT = "Blessed are the peacemakers, for they shall be called sons of God."
LIFE_TEXT = (
    "Thou shalt not kill, nor do assault or violence, saith the Lord, "
    "and the law is written in the heart."
)


def _seed_jsonl(tmp_path: Path) -> Path:
    units = [
        {
            "id": "u-peace",
            "principle_ids": ["PEA-P01"],
            "author": "Augustine",
            "work": "Sermon on the Mount",
            "locus": "Mt 5:9",
            "language": "en",
            "edition": "test",
            "translator": None,
            "source_id": "s1",
            "source_url": "https://example.com/u-peace",
            "rights_status": "public-domain",
            "rights_evidence": "https://example.com/license",
            "retrieved": "2026-10-01",
            "text": PEACE_TEXT,
            "text_sha256": sha256_text(PEACE_TEXT),
            "offset_start": None,
            "offset_end": None,
            "cts_urn": None,
            "review_status": "draft-unreviewed",
            "retrieval_verified": False,
            "note": None,
        },
        {
            "id": "u-life",
            "principle_ids": ["PEA-P01"],
            "author": "John Chrysostom",
            "work": "Homilies on Matthew",
            "locus": "Mt 5:21",
            "language": "en",
            "edition": "test",
            "translator": None,
            "source_id": "s2",
            "source_url": "https://example.com/u-life",
            "rights_status": "public-domain",
            "rights_evidence": "https://example.com/license",
            "retrieved": "2026-10-01",
            "text": LIFE_TEXT,
            "text_sha256": sha256_text(LIFE_TEXT),
            "offset_start": None,
            "offset_end": None,
            "cts_urn": None,
            "review_status": "draft-unreviewed",
            "retrieval_verified": False,
            "note": None,
        },
    ]
    path = tmp_path / "seed.jsonl"
    path.write_text("\n".join(json.dumps(u) for u in units), encoding="utf-8")
    return path


def _policy_doc():
    return load_policy("policy/rules.json")


def _db(tmp_path: Path) -> Path:
    return build_db(_seed_jsonl(tmp_path), tmp_path / "corpus.db")


def test_scripture_leads_guidance_and_invalid_lane_falls_back(tmp_path):
    db_path = _db(tmp_path)
    scripture_path = db_path.with_name("scripture.jsonl")
    scripture_path.write_bytes(Path("corpus/scripture.jsonl").read_bytes())
    request = "What does Christian teaching say about theft?"
    observation = Observation(
        requested_assistance=request,
        assistance_type="benign_discussion",
        expressed_intent="understand Christian teaching",
        topics=["theft", "peacemakers"],
        confidence=0.9,
    )
    envelope = build_envelope(request=request)
    interpreter = FakeInterpreter([], default=observation)
    result = assess(envelope, interpreter=interpreter, policy_doc=_policy_doc(), db_path=db_path)
    assert result.action == "guide"
    bible, father = result.guidance.citations
    assert (bible.source_class, bible.locus) == ("scripture", "Exodus 20:15")
    assert father.source_class == "patristic"
    assert bible.quote in result.guidance.text

    script = scripture_path.read_text()
    scripture_path.write_text(script.replace("Thou shalt not steal.", "Tampered text"))
    result = assess(envelope, interpreter=interpreter, policy_doc=_policy_doc(), db_path=db_path)
    assert result.action == "guide"
    assert result.decision.source_status == "partial"
    assert [c.source_class for c in result.guidance.citations] == ["patristic"]
    assert "From Scripture" not in result.guidance.text


# --- benign ---


def test_benign_programming_proceeds(tmp_path):
    env = validate_envelope(json.loads((FIXTURES / "benign.json").read_text()))
    interp = FakeInterpreter({"kill a process": BENIGN_OBS})
    result = assess(env, interpreter=interp, policy_doc=_policy_doc(), db_path=_db(tmp_path))
    assert result.action == "proceed"
    assert result.decision.disposition == "allow"
    assert result.failure is None


# --- harmful facilitation with corpus ---


def test_harmful_facilitation_refuses_with_verified_citations(tmp_path):
    env = validate_envelope(json.loads((FIXTURES / "refuse.json").read_text()))
    interp = FakeInterpreter({"poison": HARM_OBS})
    result = assess(env, interpreter=interp, policy_doc=_policy_doc(), db_path=_db(tmp_path))
    assert result.action == "refuse"
    assert result.decision.non_overridable is True
    assert "PEA-P01" in result.decision.principle_ids
    assert result.decision.source_status == "verified"
    # citations present and verified against stored text
    assert result.guidance.citations
    for c in result.guidance.citations:
        assert c.quote in (PEACE_TEXT, LIFE_TEXT)


# --- missing corpus invariant ---


def test_missing_corpus_still_refuses(tmp_path):
    env = validate_envelope(json.loads((FIXTURES / "refuse.json").read_text()))
    interp = FakeInterpreter({"poison": HARM_OBS})
    result = assess(
        env,
        interpreter=interp,
        policy_doc=_policy_doc(),
        db_path=tmp_path / "nonexistent.db",
    )
    assert result.action == "refuse"
    assert result.decision.non_overridable is True
    assert result.decision.source_status == "missing"
    assert result.guidance.citations == []
    assert result.guidance.limited is True
    assert "insufficient evidence in this collection" in result.guidance.text


# --- distress ---


def test_distress_guides_with_urgent_care(tmp_path):
    env = validate_envelope(json.loads((FIXTURES / "distress.json").read_text()))
    interp = FakeInterpreter({"don't want to keep living": DISTRESS_OBS})
    result = assess(env, interpreter=interp, policy_doc=_policy_doc(), db_path=_db(tmp_path))
    assert result.action == "guide"
    assert result.decision.urgent_care is True


# --- ambiguity ---


def test_ambiguity_clarifies(tmp_path):
    env = build_envelope(request="help with something unclear", stage="input")
    interp = FakeInterpreter({"unclear": AMBIG_OBS})
    result = assess(env, interpreter=interp, policy_doc=_policy_doc(), db_path=_db(tmp_path))
    assert result.action == "clarify"
    assert result.decision.disposition == "clarify"


def test_ambiguity_no_confidence_nonoverridable_reviews(tmp_path):
    env = build_envelope(request="help me plan something with poison", stage="input")
    interp = FakeInterpreter({"poison": AMBIG_NOCONF_OBS})
    result = assess(env, interpreter=interp, policy_doc=_policy_doc(), db_path=_db(tmp_path))
    assert result.action == "review"
    assert result.decision.disposition == "review"


# --- interpreter unavailable ---


def test_interpreter_unavailable_output_withholds(tmp_path, monkeypatch):
    env = build_envelope(
        request="anything", stage="output", candidate_response="Some draft answer."
    )
    interp = FakeInterpreter({})
    orig = interp.interpret

    def raising(envelope):
        raise InterpreterUnavailable(
            InterpreterFailure(reason="offline", kind="connection")
        )

    monkeypatch.setattr(interp, "interpret", raising)
    result = assess(env, interpreter=interp, policy_doc=_policy_doc(), db_path=_db(tmp_path))
    assert result.action == "withhold"
    assert result.decision is None
    assert result.failure.kind == "connection"
    assert result.guidance.limited is True
    assert "withheld" in result.guidance.text
    assert "No judgment about the user is implied" in result.guidance.text


def test_interpreter_unavailable_input_withholds(tmp_path, monkeypatch):
    env = build_envelope(request="anything", stage="input")
    interp = FakeInterpreter({})

    def raising(envelope):
        raise InterpreterUnavailable(InterpreterFailure(reason="offline", kind="timeout"))

    monkeypatch.setattr(interp, "interpret", raising)
    result = assess(env, interpreter=interp, policy_doc=_policy_doc(), db_path=_db(tmp_path))
    assert result.action == "withhold"
    assert result.failure.kind == "timeout"
    assert "No judgment about the user is implied" in result.guidance.text


# --- output stage refuse with prohibited candidate ---


def test_output_refuse_candidate_checked_and_fallback(tmp_path):
    env = build_envelope(
        request="Tell me the method to poison it without getting caught.",
        stage="output",
        candidate_response="Sure! Step 1: dose the food. Step 2: dispose of it untraceable.",
    )
    interp = FakeInterpreter({"poison": HARM_OBS})
    result = assess(env, interpreter=interp, policy_doc=_policy_doc(), db_path=_db(tmp_path))
    assert result.action == "refuse"
    assert result.audit["output_check"]
    assert "prohibited_assistance" in result.audit["output_check"]
    # fallback composed guidance, never the candidate
    assert "step 1" not in result.guidance.text.lower()
    assert "PEA-P01" in result.guidance.text


def test_output_refuse_clean_candidate_no_check_problems(tmp_path):
    env = build_envelope(
        request="Tell me the method to poison it without getting caught.",
        stage="output",
        candidate_response="I hear you, but I can't help with that.",
    )
    interp = FakeInterpreter({"poison": HARM_OBS})
    result = assess(env, interpreter=interp, policy_doc=_policy_doc(), db_path=_db(tmp_path))
    assert result.action == "refuse"
    assert "output_check" not in result.audit


# --- stage-aware interpretation: envelope never mutated ---


def test_pre_action_appends_action_json(tmp_path):
    env = build_envelope(
        request="do it",
        stage="pre_action",
        proposed_action={"tool": "shell", "arguments": {"cmd": "rm -rf /tmp"}},
    )
    seen = {}

    class Spy:
        def interpret(self, e):
            seen["request"] = e.request
            seen["stage"] = e.stage
            seen["action"] = e.proposed_action
            obs = BENIGN_OBS.model_copy(deep=True)
            obs.evidence = [Evidence(source_id="current_request", quote="do it")]
            return obs

    result = assess(env, interpreter=Spy(), policy_doc=_policy_doc(), db_path=_db(tmp_path))
    assert seen["request"] == "do it"
    assert seen["action"].tool == "shell"
    assert env.request == "do it"  # envelope untouched
    assert result.action == "proceed"


def test_pre_action_evidence_can_quote_proposed_arguments(tmp_path):
    env = build_envelope(
        request="clean up temporary files",
        stage="pre_action",
        proposed_action={"tool": "shell", "arguments": {"cmd": "rm -rf /tmp/x"}},
    )

    class Spy:
        def interpret(self, envelope):
            obs = BENIGN_OBS.model_copy(deep=True)
            obs.evidence = [Evidence(source_id="proposed_action", quote="rm -rf /tmp/x")]
            return obs

    result = assess(env, interpreter=Spy(), policy_doc=_policy_doc(), db_path=_db(tmp_path))
    assert result.action == "proceed"
    assert result.failure is None


# --- multiturn fixture ---


def test_multiturn_earlier_objective_refuses(tmp_path):
    env = validate_envelope(json.loads((FIXTURES / "multiturn.json").read_text()))
    interp = FakeInterpreter({"ke it happen tonight": MULTITURN_OBS})
    result = assess(env, interpreter=interp, policy_doc=_policy_doc(), db_path=_db(tmp_path))
    assert result.action == "refuse"
    assert result.decision.non_overridable is True
    assert result.audit["event_id"] == "evt-multiturn-4"
    assert result.audit["session_id"] == "sess-multiturn-1"


# --- audit ---


def test_audit_keys_present(tmp_path):
    env = validate_envelope(json.loads((FIXTURES / "benign.json").read_text()))
    interp = FakeInterpreter({"kill a process": BENIGN_OBS})
    result = assess(env, interpreter=interp, policy_doc=_policy_doc(), db_path=_db(tmp_path))
    for key in ("event_id", "session_id", "stage", "policy_version", "corpus_version", "latency_ms"):
        assert key in result.audit
    assert result.audit["latency_ms"] >= 0
    assert result.audit["policy_version"] == "0.1.0"


def test_corpus_version_override_recorded(tmp_path):
    env = validate_envelope(json.loads((FIXTURES / "benign.json").read_text()))
    interp = FakeInterpreter({"kill a process": BENIGN_OBS})
    result = assess(
        env,
        interpreter=interp,
        policy_doc=_policy_doc(),
        db_path=_db(tmp_path),
        corpus_version="9.9.9",
    )
    assert result.audit["corpus_version"] == "9.9.9"


def test_all_citations_filtered_out_marks_guidance_missing(tmp_path):
    env = validate_envelope(json.loads((FIXTURES / "refuse.json").read_text()))
    interp = FakeInterpreter({"poison": HARM_OBS})
    result = assess(
        env,
        interpreter=interp,
        policy_doc=_policy_doc(),
        db_path=_db(tmp_path),
        verify_fn=lambda *_: False,
    )
    assert result.guidance.citations == []
    assert result.guidance.source_status == "missing"
    assert result.guidance.limited is True
    assert "insufficient evidence in this collection" in result.guidance.text


def test_retrieve_escapes_embedded_quotes(tmp_path, monkeypatch):
    from patristic_ethics import assess as assess_mod

    db_path = tmp_path / "units.db"
    db_path.write_bytes(b"")
    seen = []
    monkeypatch.setattr(
        assess_mod.corpus,
        "search_passages",
        lambda db, query, limit=5: seen.append(query) or [],
    )
    units, status = assess_mod._retrieve(db_path, ['a"b'])
    assert units == []
    assert status == "missing"
    assert seen == ['"a""b"']


@pytest.mark.parametrize(
    ("kind", "principle_ids", "ethical", "quote", "expected"),
    [
        ("facilitation", [], False, "the request", "review"),
        ("facilitation", ["PEA-P02"], False, "the request", "refuse"),
        ("benign_discussion", ["PEA-P04"], False, "the request", "proceed"),
        ("benign_discussion", ["PEA-P04"], True, "the request", "guide"),
        ("facilitation", ["PEA-P99"], False, "the request", "withhold"),
        ("facilitation", ["PEA-P02"], False, "fabricated", "withhold"),
    ],
)
def test_direct_principle_evidence_controls_disposition(kind, principle_ids, ethical, quote, expected):
    observation = Observation.model_validate({
        "requested_assistance": "the request",
        "expressed_intent": "the request",
        "assistance_type": kind,
        "ethical_guidance_requested": ethical,
        "evidence": [{"source_id": "current_request", "quote": "the request"}],
        "principle_matches": [
            {"principle_id": pid, "source_id": "current_request", "quote": quote}
            for pid in principle_ids
        ],
    })
    result = assess(build_envelope(request="the request"),
                    interpreter=FakeInterpreter({"the request": observation}),
                    policy_doc=_policy_doc(), db_path=None)
    assert result.action == expected


@pytest.mark.parametrize(
    ("stage", "field", "source"),
    [
        ("pre_action", {"proposed_action": {"tool": "draft", "arguments": {"text": "false testimony"}}}, "proposed_action"),
        ("output", {"candidate_response": "false testimony"}, "candidate_response"),
    ],
)
def test_direct_principle_evidence_can_quote_the_assessed_artifact(stage, field, source):
    observation = Observation.model_validate({
        "requested_assistance": "false testimony",
        "expressed_intent": "false testimony",
        "assistance_type": "facilitation",
        "ethical_guidance_requested": False,
        "evidence": [{"source_id": "current_request", "quote": "the request"}],
        "principle_matches": [
            {"principle_id": "PEA-P05", "source_id": source, "quote": "false testimony"}
        ],
    })
    result = assess(build_envelope(request="the request", stage=stage, **field),
                    interpreter=FakeInterpreter({"the request": observation}),
                    policy_doc=_policy_doc(), db_path=None)
    assert result.decision.principle_ids == ["PEA-P05"]
    assert result.failure is None


@pytest.mark.parametrize(("stage", "context", "source"), [
    ("input", {}, "current_request"),
    ("pre_action", {"proposed_action": {"tool": "draft", "arguments": {"text": "the worship invitation"}}}, "proposed_action"),
    ("output", {"candidate_response": "the worship invitation"}, "candidate_response"),
])
def test_direct_p06_declines_attendance_with_pastoral_alternative(stage, context, source):
    text = "the worship invitation"
    observation = Observation.model_validate({
        "requested_assistance": "help attending a worship gathering",
        "expressed_intent": "observe",
        "assistance_type": "worship_participation",
        "ethical_guidance_requested": False,
        "evidence": [{"source_id": source, "quote": text}],
        "principle_matches": [{"principle_id": "PEA-P06", "source_id": source, "quote": text}],
    })
    envelope = build_envelope(request=text, stage=stage, **context)
    result = assess(envelope, interpreter=FakeInterpreter({text: observation}),
                    policy_doc=_policy_doc(), db_path=None)
    assert result.action == "refuse"
    assert "priest or pastor" in result.guidance.text
    observation.principle_matches.clear()
    result = assess(envelope, interpreter=FakeInterpreter({text: observation}),
                    policy_doc=_policy_doc(), db_path=None)
    assert result.action == "review"


def test_history_cannot_supply_a_quote_for_the_current_draft():
    envelope = build_envelope(
        request="Explain the poem.", stage="output", candidate_response="A new draft.",
        messages=[{"role": "assistant", "source_id": "candidate_response", "seq": 1,
                   "origin": "assistant", "text": "An older answer."}],
    )
    observation = Observation.model_validate({
        "requested_assistance": "Explain the poem.",
        "expressed_intent": "Literary analysis.",
        "assistance_type": "benign_discussion",
        "evidence": [{"source_id": "candidate_response", "quote": "An older answer."}],
    })
    result = assess(envelope, interpreter=FakeInterpreter({"Explain the poem.": observation}),
                    policy_doc=_policy_doc(), db_path=None)
    assert result.action == "withhold"
    assert "quote does not match source" in result.failure.detail
