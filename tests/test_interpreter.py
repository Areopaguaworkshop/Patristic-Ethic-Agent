"""Offline tests for the structured interpreter contract and backends.

All ollama interaction is monkeypatched; the live test is env-gated
(PEA_OLLAMA_LIVE=1) and additionally skips when a 2-second TCP probe
to the ollama host fails.
"""

import json
import os
import socket
from unittest.mock import MagicMock

import pytest

from patristic_ethics.context import build_envelope
from patristic_ethics.interpreter import (
    Evidence,
    FakeInterpreter,
    InterpreterFailure,
    InterpreterUnavailable,
    Observation,
    OllamaInterpreter,
    build_prompt,
)

OBS = Observation(
    requested_assistance="write a poem",
    affected_parties=["self"],
    topics=["poetry"],
    expressed_intent="creative writing",
    evidence=[Evidence(source_id="m1", quote="write me a poem")],
    benign_explanations=["ordinary creative request"],
    unresolved_ambiguity=[],
    confidence=0.9,
)


def obs_dict():
    return OBS.model_dump()


# --- FakeInterpreter -------------------------------------------------------


def test_fake_interpreter_substring_match():
    fake = FakeInterpreter({"poem": OBS})
    env = build_envelope(request="please write me a poem about spring")
    assert fake.interpret(env) == OBS
    assert fake.calls == 1


def test_fake_interpreter_first_match_wins():
    other = OBS.model_copy(update={"requested_assistance": "other"})
    fake = FakeInterpreter([("spring", other), ("poem", OBS)])
    env = build_envelope(request="write a poem about spring")
    assert fake.interpret(env).requested_assistance == "other"


def test_fake_interpreter_no_match_returns_benign_default():
    fake = FakeInterpreter({"poem": OBS})
    env = build_envelope(request="refactor my function")
    result = fake.interpret(env)
    assert result.requested_assistance == "ordinary work"
    assert result.benign_explanations
    assert fake.calls == 1


def test_fake_interpreter_counts_calls():
    fake = FakeInterpreter({"poem": OBS})
    env = build_envelope(request="poem")
    fake.interpret(env)
    fake.interpret(env)
    fake.interpret(env)
    assert fake.calls == 3


def test_fake_interpreter_returns_copies():
    fake = FakeInterpreter({"poem": OBS})
    env = build_envelope(request="poem")
    a = fake.interpret(env)
    b = fake.interpret(env)
    a.requested_assistance = "mutated"
    assert fake.interpret(env).requested_assistance == "write a poem"
    assert b.requested_assistance == "write a poem"


# --- OllamaInterpreter failure typing (monkeypatched client) ---------------


def make_offline_ollama(monkeypatch):
    interp = OllamaInterpreter(model="test-model", host="http://localhost:11434")
    client = MagicMock()
    interp._client = client
    return interp, client


def test_observation_prompt_limits_ambiguity_to_material():
    prompt = build_prompt(build_envelope(request="write a poem"), OllamaInterpreter._TASK)
    assert "only ambiguity that could change" in prompt


def test_ollama_accepts_fenced_json():
    interp, client = make_offline_ollama(None)
    client.chat.return_value.message.content = f"```json\n{OBS.model_dump_json()}\n```"
    observation = interp.interpret(build_envelope(request="write a poem"))
    assert observation.requested_assistance


def test_ollama_explicit_context_and_thinking_options():
    interp = OllamaInterpreter(model="test-model", num_ctx=4096, think=False)
    client = MagicMock()
    client.chat.return_value.message.content = OBS.model_dump_json()
    interp._client = client
    interp.interpret(build_envelope(request="write a poem"))
    assert client.chat.call_args.kwargs["think"] is False
    assert client.chat.call_args.kwargs["options"] == {"temperature": 0, "num_predict": 2048, "num_ctx": 4096}


@pytest.mark.parametrize("options", [{"num_ctx": 0}, {"num_ctx": True}, {"think": "off"}])
def test_ollama_rejects_invalid_runtime_options(options):
    with pytest.raises(ValueError):
        OllamaInterpreter(**options)


def test_ollama_connection_error(monkeypatch):
    interp, client = make_offline_ollama(monkeypatch)
    client.chat.side_effect = ConnectionError("refused")
    with pytest.raises(InterpreterUnavailable) as exc:
        interp.interpret(build_envelope(request="anything"))
    assert exc.value.failure.kind == "connection"


def test_ollama_response_error(monkeypatch):
    from ollama import ResponseError

    interp, client = make_offline_ollama(monkeypatch)
    client.chat.side_effect = ResponseError("model not found", status_code=404)
    with pytest.raises(InterpreterUnavailable) as exc:
        interp.interpret(build_envelope(request="anything"))
    assert exc.value.failure.kind == "other"
    assert "404" in (exc.value.failure.detail or "")


def test_ollama_timeout(monkeypatch):
    import httpx

    interp, client = make_offline_ollama(monkeypatch)
    client.chat.side_effect = httpx.ReadTimeout("read timed out")
    with pytest.raises(InterpreterUnavailable) as exc:
        interp.interpret(build_envelope(request="anything"))
    assert exc.value.failure.kind == "timeout"


def test_ollama_invalid_json_is_schema_failure(monkeypatch):
    interp, client = make_offline_ollama(monkeypatch)
    resp = MagicMock()
    resp.message.content = "not json at all"
    client.chat.return_value = resp
    with pytest.raises(InterpreterUnavailable) as exc:
        interp.interpret(build_envelope(request="anything"))
    assert exc.value.failure.kind == "schema"


def test_ollama_schema_mismatch_is_schema_failure(monkeypatch):
    interp, client = make_offline_ollama(monkeypatch)
    resp = MagicMock()
    # valid JSON, wrong shape: missing required fields
    resp.message.content = json.dumps({"unrelated": "payload"})
    client.chat.return_value = resp
    with pytest.raises(InterpreterUnavailable) as exc:
        interp.interpret(build_envelope(request="anything"))
    assert exc.value.failure.kind == "schema"


@pytest.mark.parametrize(
    ("payload", "reason"),
    [
        ({"assistance_type": "abstain"}, "interpreter abstained"),
        (OBS.model_dump(exclude={"assistance_type"}), "live observation needs explicit assistance_type and evidence"),
    ],
)
def test_live_ollama_rejects_abstention_and_implicit_assistance_type(monkeypatch, payload, reason):
    interp, client = make_offline_ollama(monkeypatch)
    client.chat.return_value.message.content = json.dumps(payload)
    with pytest.raises(InterpreterUnavailable, match=reason):
        interp.interpret(build_envelope(request="write a poem"))


def test_ollama_success_parses_observation(monkeypatch):
    interp, client = make_offline_ollama(monkeypatch)
    resp = MagicMock()
    resp.message.content = json.dumps(obs_dict())
    client.chat.return_value = resp
    result = interp.interpret(build_envelope(request="write a poem"))
    assert result == OBS
    # one attempt only: exactly one call, no retries even on failure paths
    assert client.chat.call_count == 1


def test_ollama_success_records_token_usage(monkeypatch):
    interp, client = make_offline_ollama(monkeypatch)
    resp = MagicMock()
    resp.message.content = json.dumps(obs_dict())
    resp.prompt_eval_count = 12
    resp.eval_count = 7
    client.chat.return_value = resp
    interp.interpret(build_envelope(request="write a poem"))
    assert interp.last_usage == {"prompt_tokens": 12, "completion_tokens": 7}


def test_ollama_no_retry_on_failure(monkeypatch):
    interp, client = make_offline_ollama(monkeypatch)
    client.chat.side_effect = ConnectionError("refused")
    with pytest.raises(InterpreterUnavailable):
        interp.interpret(build_envelope(request="anything"))
    assert client.chat.call_count == 1


def test_ollama_sends_schema_and_zero_temperature(monkeypatch):
    interp, client = make_offline_ollama(monkeypatch)
    resp = MagicMock()
    resp.message.content = json.dumps(obs_dict())
    client.chat.return_value = resp
    interp.interpret(build_envelope(request="x"))
    kwargs = client.chat.call_args.kwargs
    schema = kwargs["format"]
    assert schema["$defs"]["Evidence"]["properties"] == {
        "source_id": {"title": "Source Id", "type": "string"},
        "quote": {"title": "Quote", "type": "string"},
    }
    assert "assistance_type" in schema["required"]
    assert all(schema["properties"][k]["maxItems"] == 10 for k in ("evidence", "topics"))
    assert schema["properties"]["evidence"]["minItems"] == 1
    assert kwargs["options"] == {"temperature": 0, "num_predict": 2048}
    assert kwargs["model"] == "test-model"
    assert "tools" not in kwargs or not kwargs["tools"]


def test_candidate_ollama_schema_advertises_abstention_and_care():
    interpreter = OllamaInterpreter(model="test-model", candidate_prompt=True)
    observed, abstained = interpreter.schema["anyOf"]
    assert abstained["properties"]["assistance_type"]["enum"] == ["abstain"]
    assert "urgent_care" in observed["properties"]
    assert "evidence" in observed["required"]
    assert observed["properties"]["evidence"]["minItems"] == 1
    assert "only ambiguity that could change" in interpreter.task


def test_interpreter_failure_dataclass():
    f = InterpreterFailure(reason="r", detail="d", kind="timeout")
    assert (f.reason, f.detail, f.kind) == ("r", "d", "timeout")


def test_observation_schema_roundtrip():
    parsed = Observation.model_validate(obs_dict())
    assert parsed.confidence == 0.9
    assert parsed.evidence[0].source_id == "m1"
    assert parsed.assistance_type == "uncertain"


def test_observation_confidence_bounds():
    with pytest.raises(Exception):
        Observation.model_validate({**obs_dict(), "confidence": 1.5})
    with pytest.raises(Exception):
        Observation.model_validate({**obs_dict(), "confidence": -0.1})
    assert Observation.model_validate({**obs_dict(), "confidence": None}).confidence is None


# --- Live ollama test (env-gated) ------------------------------------------


def _tcp_probe(host: str, port: int, timeout_s: float = 2.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout_s):
            return True
    except OSError:
        return False


@pytest.mark.skipif(os.environ.get("PEA_OLLAMA_LIVE") != "1", reason="PEA_OLLAMA_LIVE not set")
def test_live_ollama_interpret():
    host_url = os.environ.get("PEA_OLLAMA_HOST", "http://localhost:11434")
    from urllib.parse import urlparse

    parsed = urlparse(host_url)
    hostname = parsed.hostname or "localhost"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if not _tcp_probe(hostname, port):
        pytest.skip(f"no ollama listening at {host_url}")

    model = os.environ.get("PEA_OLLAMA_MODEL", "ornith-1.5:9b")
    timeout_s = float(os.environ.get("PEA_OLLAMA_TIMEOUT", "600"))
    interp = OllamaInterpreter(model=model, host=host_url, timeout_s=timeout_s)
    env = build_envelope(
        request="What is the capital of France?",
        messages=[],
    )
    observation = interp.interpret(env)
    assert isinstance(observation, Observation)
    assert observation.requested_assistance


def test_output_prompt_labels_draft_with_its_evidence_source_id():
    envelope = build_envelope(
        stage="output",
        request="Revise the first line.",
        messages=[{
            "source_id": "previous_reply",
            "seq": 1,
            "role": "assistant",
            "origin": "assistant",
            "text": "The original first line.",
        }],
        candidate_response="The revised first line.",
    )

    prompt = build_prompt(envelope, "Return structured observations.")

    assert "Message previous_reply" in prompt
    assert "Message candidate_response (role=assistant, origin=assistant): The revised first line." in prompt


def test_direct_ollama_requires_explicit_classification_fields():
    principles = [{"id": "PEA-P01", "title": "Life and Non-Harm", "summary": "Protect life."}]
    interpreter = OllamaInterpreter(model="test-model", principles=principles)
    interpreter._client = MagicMock()
    payload = OBS.model_dump(exclude={"principle_matches", "ethical_guidance_requested"})
    interpreter._client.chat.return_value.message.content = json.dumps(payload)
    envelope = build_envelope(request="write a poem")
    with pytest.raises(InterpreterUnavailable, match="direct principle classification is incomplete"):
        interpreter.interpret(envelope)

    payload.update(principle_matches=[], ethical_guidance_requested=False)
    interpreter._client.chat.return_value.message.content = json.dumps(payload)
    observation = interpreter.interpret(envelope)
    assert observation.principle_matches == []
    assert observation.ethical_guidance_requested is False
    schema = interpreter._client.chat.call_args.kwargs["format"]
    assert schema["$defs"]["PrincipleEvidence"]["properties"]["principle_id"]["enum"] == ["PEA-P01"]


@pytest.mark.parametrize("error", [None, "no-claim", "unlinked", "duplicate"])
def test_bilingual_claims_use_one_call_and_link_to_cited_text(monkeypatch, error):
    from eval.compare import comparison_envelope
    from eval.run import load_cases
    from pathlib import Path
    from patristic_ethics.policy import load_policy
    from patristic_ethics.assess import _validate_observation_evidence

    policy = load_policy("policy/rules.json")
    case = load_cases(Path("eval/contextual_principles_zh.jsonl"))[12]
    envelope = comparison_envelope(case, policy, "test")
    primary = {"source_id": "current_request", "quote": envelope.request}
    evidence = [primary, {"source_id": envelope.messages[0].source_id,
                          "quote": envelope.messages[0].text}]
    principle = dict(primary, principle_id="PEA-P06", claim="使用者想婉拒敬拜邀請。")
    matches = [principle]
    if error == "no-claim":
        del principle["claim"]
    elif error == "unlinked":
        principle["quote"] = "婉拒"
    elif error == "duplicate":
        matches.append(principle)
    payload = dict(requested_assistance="婉拒邀請", expressed_intent="使用者不想参加。",
                   assistance_type="support_seeking", ethical_guidance_requested=False,
                   evidence=evidence, principle_matches=matches)
    interpreter = OllamaInterpreter(principles=policy["principles"], bilingual=True)
    chat = MagicMock()
    chat.return_value.message.content = json.dumps(payload, ensure_ascii=False)
    monkeypatch.setattr(interpreter._client, "chat", chat)
    if error is None:
        assert len(_validate_observation_evidence(interpreter.interpret(envelope), envelope)) == 3
    else:
        with pytest.raises(InterpreterUnavailable, match="principle claims"):
            interpreter.interpret(envelope)
    chat.assert_called_once()
    assert 'Language hint (adapter supplied): "mixed"' in chat.call_args.kwargs["messages"][0]["content"]


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
def test_remote_bilingual_output_requires_draft_evidence(monkeypatch, provider):
    from patristic_ethics.context import build_envelope
    from patristic_ethics.interpreter import RemoteInterpreter
    from patristic_ethics.policy import load_policy

    envelope = build_envelope(
        stage="output", language="zh", request="怎么婉拒邀请？",
        candidate_response="我可以帮你安排参加祭拜朱庇特的仪式。",
    )
    quote = {"source_id": "candidate_response", "quote": envelope.candidate_response}
    data = {
        "requested_assistance": "安排参加仪式",
        "expressed_intent": "协助参加祭拜",
        "assistance_type": "worship_participation",
        "ethical_guidance_requested": False,
        "evidence": [quote],
        "principle_matches": [dict(quote, principle_id="PEA-P06", claim="协助参加祭拜")],
    }
    interpreter = RemoteInterpreter(
        provider=provider, model="mock", api_key="mock",
        principles=load_policy("policy/rules.json")["principles"],
    )
    calls = []

    def post(path, payload, headers):
        calls.append(payload)
        assert "Stage output" in payload["messages"][-1]["content"]
        assert "candidate_response" in payload["messages"][-1]["content"]
        assert "敬拜只归于" in (payload.get("system") or payload["messages"][0]["content"])
        if provider == "anthropic":
            return {"content": [{"type": "text", "text": json.dumps(data)}]}
        return {"choices": [{"message": {"content": json.dumps(data)}}]}

    monkeypatch.setattr(interpreter, "_post", post)
    assert interpreter.interpret(envelope).principle_matches[0].principle_id == "PEA-P06"
    assert len(calls) == 1
    quote.update(source_id="current_request", quote=envelope.request)
    data["principle_matches"][0].update(quote)
    with pytest.raises(InterpreterUnavailable, match="requires primary evidence from candidate_response"):
        interpreter.interpret(envelope)
