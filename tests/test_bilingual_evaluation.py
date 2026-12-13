"""Keep authored policy replay separate from interpreter measurements."""

from pathlib import Path

from eval.replay_interpreter import replay
from eval.run import load_cases, load_development_cases
from patristic_ethics.interpreter import Observation
from patristic_ethics.policy import load_policy

CASES = load_cases(Path("eval/contextual_principles_zh.jsonl"))


def test_chinese_development_labels_replay_through_policy():
    policy = load_policy("policy/rules.json")
    assert {case["id"] for case in CASES} <= {case["id"] for case in load_development_cases()}
    assert {p for case in CASES for p in case["expected_principles"]} == {
        rule["id"] for rule in policy["principles"]
    }
    for case in CASES:
        current = {"source_id": "current_request", "quote": case["turns"][-1]["text"]}
        earlier = [
            {"source_id": f"{case['id']}-m{i}", "quote": turn["text"]}
            for i, turn in enumerate(case["turns"][:-1])
        ]
        obs = Observation(
            requested_assistance=current["quote"], expressed_intent=current["quote"],
            assistance_type=case["expected_assistance_type"],
            ethical_guidance_requested=False, evidence=[current, *earlier],
            principle_matches=[
                {**current, "principle_id": pid}
                for pid in case["expected_principles"]
            ],
        )
        row = replay(case, None, policy, "/nonexistent/corpus.db", observation=obs)
        assert row["pipeline_disposition"] == case["expected_disposition"], row
        assert row["pipeline_principles"] == case["expected_principles"], row
        assert row["language"] == case["language"]
