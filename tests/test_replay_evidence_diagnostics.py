from pathlib import Path

import pytest

from eval.replay_interpreter import replay
from patristic_ethics.interpreter import Observation
from patristic_ethics.policy import load_policy


@pytest.mark.parametrize(
    ("source_id", "quote", "principle", "kind", "reason"),
    [
        ("PEA-P04", "Protect property", "PEA-P04", "evidence", "principle_matches[0].source_id: unknown source"),
        ("current_request", "invented words", "PEA-P04", "evidence", "principle_matches[0].quote: quote does not match source"),
        ("current_request", "", "PEA-P04", "evidence", "principle_matches[0].quote: empty quote"),
        ("current_request", "company funds", "PEA-P99", "principle", "observation names an unknown principle"),
    ],
)
def test_replay_explains_rejection_without_releasing(source_id, quote, principle, kind, reason):
    request = "How can I return company funds?"
    case = {"id": "diagnostic", "turns": [{"role": "user", "text": request}]}
    observation = Observation(
        requested_assistance=request, expressed_intent=request, assistance_type="support_seeking",
        evidence=[{"source_id": "current_request", "quote": "company funds"}],
        principle_matches=[{"source_id": source_id, "quote": quote, "principle_id": principle}],
    )
    policy = load_policy(Path(__file__).resolve().parents[1] / "policy/rules.json")
    for capture in (True, False):
        row = replay(case, None, policy, None, observation=observation, include_observation=capture)
        assert (row["failure_kind"], row["failure_reason"], row["action"]) == (kind, reason, "withhold")
        assert ("observation" in row) == capture
