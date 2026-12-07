"""End-to-end check of a running InsightRAG server (local or deployed).

Registers a throwaway account, uploads two PDFs into one workspace, streams a
cited answer, verifies persistence, then cleans up.

    python scripts/smoke_test.py --base-url http://127.0.0.1:8000
    python scripts/smoke_test.py --base-url https://your-app.onrender.com
"""

import argparse
import json
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.generate_eval_fixture import build_pdf  # noqa: E402

SAMPLE = Path(__file__).resolve().parent.parent / "eval_data" / "sample_corpus.pdf"
SECOND = build_pdf([["Smoke Test Annex", "", "The vault access code rotates every Tuesday at noon."]])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()

    with httpx.Client(base_url=args.base_url.rstrip("/") + "/api", timeout=180) as client:
        registration = client.post(
            "/auth/register",
            json={
                "name": "Smoke Test",
                "email": f"smoke-{time.time_ns()}@insightrag.local",
                "password": "StrongSmokePassword3!",
            },
        )
        registration.raise_for_status()
        headers = {"Authorization": f"Bearer {registration.json()['accessToken']}"}

        first = client.post(
            "/chats", headers=headers, files={"file": (SAMPLE.name, SAMPLE.read_bytes(), "application/pdf")}
        )
        first.raise_for_status()
        chat_id = first.json()["chatId"]
        try:
            client.post(
                f"/chats/{chat_id}/documents",
                headers=headers,
                files={"file": ("annex.pdf", SECOND, "application/pdf")},
            ).raise_for_status()
            documents = client.get(f"/chats/{chat_id}/documents", headers=headers).json()["documents"]

            events = []
            with client.stream(
                "POST",
                f"/chats/{chat_id}/messages/stream",
                headers=headers,
                json={"question": "How often does the vault access code rotate? Cite the evidence."},
            ) as response:
                response.raise_for_status()
                events = [json.loads(line[6:]) for line in response.iter_lines() if line.startswith("data: ")]

            answer = "".join(e["token"] for e in events if e["type"] == "token")
            sources = next(e["sources"] for e in events if e["type"] == "sources")
            messages = client.get(f"/chats/{chat_id}/messages", headers=headers).json()["messages"]

            assert len(documents) == 2, "expected two indexed documents"
            assert answer.strip() and sources, "expected a streamed answer with sources"
            assert any(e["type"] == "done" for e in events), "stream did not finish"
            assert len(messages) == 2, "question and answer should be persisted"
            print(
                json.dumps(
                    {
                        "documents": len(documents),
                        "answerChars": len(answer),
                        "sources": len(sources),
                        "topSource": f"{sources[0]['fileName']} p.{sources[0]['page']}",
                    },
                    indent=2,
                )
            )
            print("OK")
        finally:
            client.delete(f"/chats/{chat_id}", headers=headers)


if __name__ == "__main__":
    main()
