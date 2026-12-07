"""Runs the offline RAG evaluation harness against the checked-in gold dataset
(eval_data/gold_eval_set.json + eval_data/sample_corpus.pdf).

Retrieval evaluation (Hit-Rate@k, MRR, top relevance) needs no network access
or API key beyond the one-time embedding-model download. Generation evaluation
(LLM-as-judge faithfulness / answer relevancy) calls OpenRouter twice per case
and needs OPENROUTER_API_KEY, so it is opt-in.

Usage (from the Backend directory):
    python scripts/run_eval.py
    python scripts/run_eval.py --with-generation --out evaluation-results.json
    EMBEDDING_BACKEND=hash python scripts/run_eval.py     # fully offline
"""

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

EVAL_DATA_DIR = BACKEND_DIR / "eval_data"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--gold-set", type=Path, default=EVAL_DATA_DIR / "gold_eval_set.json")
    parser.add_argument("--with-generation", action="store_true", help="Also run LLM-as-judge scoring.")
    parser.add_argument("--out", type=Path, default=None, help="Optional path for a JSON report.")
    args = parser.parse_args()

    gold_set = json.loads(args.gold_set.read_text(encoding="utf-8"))
    pdf_path = EVAL_DATA_DIR / gold_set["corpus"]
    k = gold_set.get("k", 4)
    cases = gold_set["cases"]

    # Index into a throwaway directory so the script never touches real workspace data.
    with tempfile.TemporaryDirectory(prefix="insightrag-eval-") as scratch:
        os.environ["DATA_DIR"] = scratch
        from rag.evaluation import evaluate_generation, evaluate_retrieval
        from rag.llm import OpenRouterClient
        from rag.pipeline import RAGPipeline

        print(f"Indexing {pdf_path.name} ({len(cases)} eval cases)...")
        pipeline = RAGPipeline.open("eval_sample_corpus")
        pipeline.add_document("doc_sample", pdf_path, pdf_path.name)

        report: dict = {}
        retrieval = evaluate_retrieval(pipeline, cases, k=k)
        report["retrieval"] = retrieval
        print(
            f"\nRetrieval: hit-rate={retrieval['retrievalHitRate']:.2%} "
            f"MRR={retrieval['meanReciprocalRank']:.3f} "
            f"avg-top-relevance={retrieval['averageTopRelevance']:.3f} ({retrieval['caseCount']} cases)"
        )
        for case in retrieval["cases"]:
            print(f"  {'hit ' if case['hit'] else 'MISS'}  {case['question']}")

        if args.with_generation:
            llm = OpenRouterClient()
            if not llm.configured:
                sys.exit("\n--with-generation needs OPENROUTER_API_KEY to be set.")
            print("\nRunning generation-quality evaluation (calls the configured LLM)...")
            generation = evaluate_generation(pipeline, llm, cases, k=k)
            report["generation"] = generation
            print(
                f"Generation: avg-faithfulness={generation['averageFaithfulness']:.2f} "
                f"avg-answer-relevancy={generation['averageAnswerRelevancy']:.2f}"
            )

    if args.out:
        args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"\nWrote report to {args.out}")


if __name__ == "__main__":
    main()
