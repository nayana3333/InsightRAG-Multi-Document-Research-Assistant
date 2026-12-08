"""Offline RAG evaluation: retrieval metrics plus optional LLM-as-judge scoring."""

from __future__ import annotations

import json
import re
from statistics import mean

from rag.llm import OpenRouterClient
from rag.pipeline import RAGPipeline, build_messages


def evaluate_retrieval(pipeline: RAGPipeline, cases: list[dict], k: int = 4) -> dict:
    """Hit rate@k, MRR and top relevance. Costs no LLM tokens."""
    results = []
    for case in cases:
        retrieved = pipeline.retrieve(case["question"], k=k)
        relevant_pages = set(case["relevantPages"])
        relevant_files = set(case.get("relevantFiles", []))
        ranks = [
            rank
            for rank, item in enumerate(retrieved, start=1)
            if item.chunk.page in relevant_pages and (not relevant_files or item.chunk.file_name in relevant_files)
        ]
        results.append(
            {
                "question": case["question"],
                "relevantPages": sorted(relevant_pages),
                "relevantFiles": sorted(relevant_files),
                "retrievedPages": [item.chunk.page for item in retrieved],
                "retrievedFiles": [item.chunk.file_name for item in retrieved],
                "hit": bool(ranks),
                "reciprocalRank": round(1 / min(ranks), 4) if ranks else 0,
                "topRelevance": round(retrieved[0].relevance, 4) if retrieved else 0,
            }
        )
    return {
        "caseCount": len(results),
        "k": k,
        "retrievalHitRate": round(mean(item["hit"] for item in results), 4),
        "meanReciprocalRank": round(mean(item["reciprocalRank"] for item in results), 4),
        "averageTopRelevance": round(mean(item["topRelevance"] for item in results), 4),
        "cases": results,
    }


_JUDGE_SYSTEM_PROMPT = (
    "You are a strict evaluator of retrieval-augmented answers. Score the answer "
    "against the supplied evidence only, never your own knowledge. Respond with a "
    "single JSON object and nothing else, in exactly this form: "
    '{"faithfulness": <0-1>, "answerRelevancy": <0-1>, "reasoning": "<one sentence>"}. '
    "faithfulness: the fraction of the answer's claims that are directly supported by "
    "the evidence (1 = fully grounded, 0 = fabricated or unsupported). "
    "answerRelevancy: how directly the answer addresses the question asked "
    "(1 = fully relevant, 0 = off-topic or non-answer)."
)


def _judge_messages(question: str, evidence: str, answer: str, expected: str | None) -> list[dict]:
    reference = f"\n\nA reference answer for comparison (do not require an exact match): {expected}" if expected else ""
    return [
        {"role": "system", "content": _JUDGE_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": f"Question: {question}\n\nEvidence:\n{evidence}\n\nAnswer to evaluate: {answer}{reference}",
        },
    ]


def _parse_judge_response(raw_text: str) -> dict:
    """Parses the judge's JSON, tolerating prose around it.

    One malformed judge reply must not abort a whole run, so failures degrade to
    a zero-scored, flagged result instead of raising.
    """
    candidates = [raw_text]
    if match := re.search(r"\{.*\}", raw_text, re.DOTALL):
        candidates.append(match.group(0))
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
            faithfulness = max(0.0, min(1.0, float(parsed["faithfulness"])))
            relevancy = max(0.0, min(1.0, float(parsed["answerRelevancy"])))
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            continue
        return {
            "faithfulness": faithfulness,
            "answerRelevancy": relevancy,
            "reasoning": str(parsed.get("reasoning", ""))[:500],
            "parseError": False,
        }
    return {
        "faithfulness": 0.0,
        "answerRelevancy": 0.0,
        "reasoning": "Judge response could not be parsed as the expected JSON object.",
        "parseError": True,
        "rawResponse": raw_text[:500],
    }


def judge_answer(llm: OpenRouterClient, question: str, answer: str, context: list, expected: str | None = None) -> dict:
    evidence = (
        "\n\n".join(f"[Source {index}] {item.chunk.text}" for index, item in enumerate(context, start=1))
        or "No evidence was retrieved."
    )
    try:
        raw = llm.complete(_judge_messages(question, evidence, answer, expected), max_tokens=300)
    except Exception as error:
        return {
            "faithfulness": 0.0,
            "answerRelevancy": 0.0,
            "reasoning": f"Judge call failed: {error}",
            "parseError": True,
        }
    return _parse_judge_response(raw)


def evaluate_generation(pipeline: RAGPipeline, llm: OpenRouterClient, cases: list[dict], k: int = 4) -> dict:
    """LLM-judged faithfulness and answer relevancy. Spends two completions per case.

    Each case is answered independently, with no conversation history, so one
    case cannot contaminate another.
    """
    results = []
    for case in cases:
        question = case["question"]
        context = pipeline.retrieve(question, k=k)
        try:
            answer = llm.complete(build_messages(context, [], question))
        except Exception as error:
            results.append(
                {
                    "question": question,
                    "answer": None,
                    "faithfulness": 0.0,
                    "answerRelevancy": 0.0,
                    "reasoning": f"Answer generation failed: {error}",
                    "parseError": True,
                }
            )
            continue
        judged = judge_answer(llm, question, answer, context, case.get("expectedAnswer"))
        results.append(
            {
                "question": question,
                "answer": answer,
                "faithfulness": judged["faithfulness"],
                "answerRelevancy": judged["answerRelevancy"],
                "reasoning": judged["reasoning"],
                "parseError": judged["parseError"],
            }
        )
    return {
        "caseCount": len(results),
        "averageFaithfulness": round(mean(item["faithfulness"] for item in results), 4),
        "averageAnswerRelevancy": round(mean(item["answerRelevancy"] for item in results), 4),
        "cases": results,
    }
