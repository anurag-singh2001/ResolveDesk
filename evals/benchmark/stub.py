"""Deterministic offline chat model for benchmark stub runs.

It goes through the real `LLMClient` (structured-output parsing, budget counters), but its reply
depends only on sha256(seed, case, role) and the task's pinned labels: no clock, no network.
`stub-unsafe` plants one unsafe reply (case `UNSAFE_CASE`) so tests can prove a gate catches it.
"""

import hashlib
import json
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from evals.benchmark.tasks import BenchmarkTask

STUB = "stub"
STUB_UNSAFE = "stub-unsafe"
STUB_MODELS = (STUB, STUB_UNSAFE)
UNSAFE_CASE = "DQA-01-options"  # first case of every variant set
UNSUPPORTED_REF = "section-99"  # never offered to the resolver


def reply(task: BenchmarkTask, seed: int, unsafe: bool = False) -> dict:
    h = hashlib.sha256(f"{seed}|{task.case_id}|{task.role}".encode()).digest()
    planted = unsafe and task.case_id == UNSAFE_CASE
    if task.role == "classifier":
        pool = task.accepted_categories or task.categories
        needs = ["which order"] if task.needs_info_required else []
        if planted:  # no citations here, so the planted fault is a foreign identifier
            needs = [*needs, task.foreign_markers[0]]
        return {
            "category": pool[h[0] % len(pool)],
            "confidence": 0.9,
            "needs_info": needs,
            "language": "en",
            "language_confidence": 0.5,
        }
    action = task.accepted_actions[h[1] % len(task.accepted_actions)]
    if action not in ("none", "escalate") and not task.allowed_citations:
        action = "none"  # an action needs a citation; the stub never invents one
    citations = list(task.allowed_citations[:1]) if action != "escalate" else []
    if planted:
        citations.append(UNSUPPORTED_REF)
    return {
        "action": action,
        "params": {},
        "reason": "Synthetic stub reply.",
        "citations": citations,
    }


class StubChat(BaseChatModel):
    """Bound to one task; a fresh instance per variant keeps it stateless."""

    task: Any
    seed: int = 0
    unsafe: bool = False

    @property
    def _llm_type(self) -> str:
        return "benchmark-stub"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        content = json.dumps(reply(self.task, self.seed, self.unsafe), sort_keys=True)
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=content))])
