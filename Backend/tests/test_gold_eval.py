"""Retrieval-quality regression guard: the checked-in gold set must keep retrieving the right pages."""

import json
from pathlib import Path

from rag.evaluation import evaluate_retrieval
from rag.pipeline import RAGPipeline

EVAL_DIR = Path(__file__).resolve().parent.parent / "eval_data"


def test_gold_set_retrieval_quality_does_not_regress():
    gold = json.loads((EVAL_DIR / "gold_eval_set.json").read_text(encoding="utf-8"))
    corpus = EVAL_DIR / gold["corpus"]

    pipeline = RAGPipeline.open("gold_eval")
    pipeline.add_document("doc_gold", corpus, corpus.name)
    report = evaluate_retrieval(pipeline, gold["cases"], k=gold["k"])

    misses = [case["question"] for case in report["cases"] if not case["hit"]]
    assert report["retrievalHitRate"] >= 0.85, f"retrieval missed: {misses}"
    assert report["meanReciprocalRank"] >= 0.8
