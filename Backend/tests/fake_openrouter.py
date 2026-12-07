"""A tiny OpenRouter look-alike for tests, demos and screenshots.

Run it standalone to exercise the whole stack without an API key::

    python -m tests.fake_openrouter --port 9009
    OPENROUTER_BASE_URL=http://127.0.0.1:9009 OPENROUTER_API_KEY=demo uvicorn main:app

Answers are extractive: it quotes the first retrieved passage and cites it, so
citations in the UI are real and checkable.
"""

from __future__ import annotations

import argparse
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

EVIDENCE = re.compile(
    r"\[Source 1 \| (?P<file>[^|]+) \| Page (?P<page>\d+)\]\n(?P<text>.*?)(?:\n\n\[Source 2|\Z)", re.S
)


def build_reply(messages: list[dict]) -> str:
    system = messages[0]["content"]
    if "standalone search query" in system:
        return messages[-1]["content"].rsplit("Latest question: ", 1)[-1].strip()
    if "strict evaluator" in system:
        return json.dumps({"faithfulness": 0.9, "answerRelevancy": 0.85, "reasoning": "Grounded in the evidence."})
    match = EVIDENCE.search(system)
    if not match:
        return "I could not find that in the provided documents."
    text = " ".join(match["text"].split())
    return f"According to {match['file'].strip()} (page {match['page']}): {text[:220]}. [Source 1]"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep test output quiet
        pass

    def _send_json(self, status: int, body: dict) -> None:
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.path.endswith("/key"):
            ok = self.headers.get("Authorization", "") != "Bearer bad-key"
            return self._send_json(
                200 if ok else 401, {"data": {"label": "fake"}} if ok else {"error": {"message": "bad key"}}
            )
        self._send_json(404, {"error": {"message": "not found"}})

    def do_POST(self):
        if not self.path.endswith("/chat/completions"):
            return self._send_json(404, {"error": {"message": "not found"}})
        if self.headers.get("Authorization", "") == "Bearer bad-key":
            return self._send_json(401, {"error": {"message": "bad key"}})
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        reply = build_reply(body["messages"])
        if body.get("model") == "provider-error":
            return self._send_json(200, {"error": {"message": "model overloaded"}})
        if not body.get("stream"):
            return self._send_json(200, {"choices": [{"message": {"content": reply}}]})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        if body.get("model") != "empty-stream":
            for word in reply.split(" "):
                chunk = {"choices": [{"delta": {"content": word + " "}}]}
                self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")


def start(port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=9009)
    server, url = start(parser.parse_args().port)
    print(f"Fake OpenRouter listening on {url}")
    threading.Event().wait()
