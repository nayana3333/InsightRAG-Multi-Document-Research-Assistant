"""Shared test doubles and builders."""

from __future__ import annotations

from scripts.generate_eval_fixture import build_pdf

HANDBOOK_PAGES = [
    [
        "Meridian Robotics Handbook",
        "",
        "Meridian Robotics was founded in 2016 and is headquartered in",
        "Austin, Texas.",
    ],
    [
        "Paid Time Off",
        "",
        "Employees accrue 18 days of paid time off per year.",
        "Sick leave is capped at 10 days.",
    ],
    [
        "Information Security",
        "",
        "Passwords must be rotated every 90 days.",
        "Laptops require full-disk encryption.",
    ],
]
TRAVEL_PAGES = [
    [
        "Travel Policy",
        "",
        "Travel expenses under 75 dollars do not require a receipt.",
        "Book travel with TripLedger.",
    ],
]


def make_pdf(pages: list[list[str]] | None = None) -> bytes:
    return build_pdf(pages or HANDBOOK_PAGES)


class FakeLLM:
    """Scripted stand-in for OpenRouterClient. Records every call it receives."""

    configured = True
    model = "fake/model"

    def __init__(
        self,
        answer: str = "The handbook says so. [Source 1]",
        rewrite: str | None = None,
        fail_rewrite: bool = False,
    ):
        self.answer = answer
        self.rewrite = rewrite
        self.fail_rewrite = fail_rewrite
        self.calls: list[list[dict]] = []

    def _is_rewrite(self, messages: list[dict]) -> bool:
        return "standalone search query" in messages[0]["content"]

    def complete(self, messages: list[dict], *, max_tokens: int = 1400) -> str:
        self.calls.append(messages)
        if self._is_rewrite(messages):
            if self.fail_rewrite:
                raise RuntimeError("rewrite exploded")
            return self.rewrite or messages[-1]["content"].rsplit("Latest question: ", 1)[-1]
        return self.answer

    def stream(self, messages: list[dict], *, max_tokens: int = 1400):
        self.calls.append(messages)
        for word in self.answer.split(" "):
            yield word + " "
