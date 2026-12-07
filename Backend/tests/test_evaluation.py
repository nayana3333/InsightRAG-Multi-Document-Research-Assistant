import json

import pytest

from rag.evaluation import _parse_judge_response, evaluate_generation, evaluate_retrieval, judge_answer
from rag.pipeline import RAGPipeline
from tests.helpers import FakeLLM, make_pdf


@pytest.fixture
def pipeline(tmp_path):
    path = tmp_path / "handbook.pdf"
    path.write_bytes(make_pdf())
    instance = RAGPipeline.open("chat_eval")
    instance.add_document("doc_1", path, "handbook.pdf")
    return instance


CASES = [
    {"question": "How many paid time off days?", "relevantPages": [2], "relevantFiles": ["handbook.pdf"]},
    {"question": "How often are passwords rotated?", "relevantPages": [3]},
    {"question": "Where is the company headquartered?", "relevantPages": [3]},  # deliberately wrong page
]


def test_retrieval_metrics_reflect_hits_and_misses(pipeline):
    report = evaluate_retrieval(pipeline, CASES, k=1)
    assert [case["hit"] for case in report["cases"]] == [True, True, False]
    assert report["retrievalHitRate"] == pytest.approx(2 / 3, abs=1e-3)
    assert 0 < report["meanReciprocalRank"] <= 1
    assert report["cases"][0]["retrievedPages"][0] == 2


def test_relevant_files_filter_is_enforced(pipeline):
    wrong_file = [{"question": "paid time off", "relevantPages": [2], "relevantFiles": ["other.pdf"]}]
    assert evaluate_retrieval(pipeline, wrong_file)["cases"][0]["hit"] is False


@pytest.mark.parametrize(
    "raw",
    [
        '{"faithfulness": 0.8, "answerRelevancy": 0.6, "reasoning": "fine"}',
        'Sure! Here you go:\n{"faithfulness": 0.8, "answerRelevancy": 0.6, "reasoning": "fine"}\nThanks.',
    ],
)
def test_judge_parsing_tolerates_surrounding_prose(raw):
    parsed = _parse_judge_response(raw)
    assert parsed["faithfulness"] == 0.8 and parsed["answerRelevancy"] == 0.6 and not parsed["parseError"]


def test_judge_scores_are_clamped():
    parsed = _parse_judge_response('{"faithfulness": 7, "answerRelevancy": -2}')
    assert (parsed["faithfulness"], parsed["answerRelevancy"]) == (1.0, 0.0)


def test_malformed_judge_reply_degrades_instead_of_raising():
    parsed = _parse_judge_response("I cannot comply.")
    assert parsed["parseError"] and parsed["faithfulness"] == 0


def test_judge_survives_provider_failure(pipeline):
    class Broken(FakeLLM):
        def complete(self, messages, *, max_tokens=1400):
            raise RuntimeError("down")

    judged = judge_answer(Broken(), "q", "a", [])
    assert judged["parseError"] and "down" in judged["reasoning"]


def test_generation_evaluation_averages_judge_scores(pipeline):
    verdict = json.dumps({"faithfulness": 1.0, "answerRelevancy": 0.5, "reasoning": "ok"})

    class Judge(FakeLLM):
        def complete(self, messages, *, max_tokens=1400):
            return verdict if "strict evaluator" in messages[0]["content"] else "An answer. [Source 1]"

    report = evaluate_generation(pipeline, Judge(), CASES[:2])
    assert report["caseCount"] == 2
    assert report["averageFaithfulness"] == 1.0 and report["averageAnswerRelevancy"] == 0.5


def test_generation_failure_is_recorded_per_case(pipeline):
    class Broken(FakeLLM):
        def complete(self, messages, *, max_tokens=1400):
            raise RuntimeError("quota")

    report = evaluate_generation(pipeline, Broken(), CASES[:1])
    assert report["cases"][0]["answer"] is None and report["cases"][0]["parseError"]
