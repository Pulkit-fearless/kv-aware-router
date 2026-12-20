"""Synthetic agentic workload: the traffic shape where cache-aware routing matters.

- A few agent types, each with a long system prompt (tool definitions) shared by all its sessions.
- Each session is multi-turn: every turn re-sends the whole conversation so far plus a new
  tool result, so the context grows and ~all of each prompt is a prefix of the next one.

Session content is derived from (seed, session id) only, so every policy is benchmarked on
exactly the same sessions regardless of timing.
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass

_WORDS = (
    "agent tool call result query table schema user order invoice search file path read write "
    "status error retry latency token cache index vector embed rank score filter join select "
    "update delete insert commit branch merge review test deploy region shard replica queue "
    "batch stream event metric alert trace span log request response header payload json field "
    "value number string list map key timeout budget plan step goal context memory summary "
    "the a of to and in for on with by from as is are was be this that it at or not"
).split()

CHARS_PER_TOKEN = 5.6  # llama-server /tokenize on this vocabulary: 5.63 (results/calibration.json)


def tenant_salt(tenant: str) -> str:
    """Per-tenant prompt prefix: tenants then never share a KV-cache prefix (closes the timing side channel).

    llama.cpp has no cache_salt (vLLM does), so we salt the prompt text itself. It costs a few tokens and
    changes the model's input slightly; vLLM's version mixes the salt into the block hash and touches neither.
    """
    return f"[tenant {hashlib.sha256(tenant.encode()).hexdigest()[:8]}]\n"


def _words(rng: random.Random, n_tokens: int) -> str:
    return " ".join(rng.choice(_WORDS) for _ in range(n_tokens))


@dataclass
class Session:
    sid: int
    agent: int
    n_turns: int
    history: str
    rng: random.Random
    tool_tokens: int
    turn: int = 0
    done: bool = False

    def prompt(self) -> str:
        return self.history + "<|im_start|>assistant\n"

    def add_response(self, text: str) -> None:
        self.turn += 1
        if self.turn >= self.n_turns:
            self.done = True
            return
        tool_result = _words(self.rng, self.tool_tokens)
        self.history = (
            f"{self.prompt()}{text}<|im_end|>\n<|im_start|>user\n[tool result]\n{tool_result}<|im_end|>\n"
        )


@dataclass
class Workload:
    seed: int = 0
    n_agents: int = 4
    system_tokens: int = 1500
    task_tokens: int = 80
    tool_tokens: int = 250
    min_turns: int = 4
    max_turns: int = 8
    think_s: float = 0.5

    def __post_init__(self):
        self.system_prompts = [
            f"<|im_start|>system\nYou are agent {a}. Tools:\n{_words(random.Random(f'{self.seed}-sys-{a}'), self.system_tokens)}<|im_end|>\n"
            for a in range(self.n_agents)
        ]

    def session(self, sid: int) -> Session:
        rng = random.Random(f"{self.seed}-session-{sid}")
        agent = rng.randrange(self.n_agents)
        task = _words(rng, self.task_tokens)
        return Session(
            sid=sid,
            agent=agent,
            n_turns=rng.randint(self.min_turns, self.max_turns),
            history=f"{self.system_prompts[agent]}<|im_start|>user\nTask {sid}: {task}<|im_end|>\n",
            rng=rng,
            tool_tokens=self.tool_tokens,
        )

    def arrivals(self, rate_per_s: float, duration_s: float) -> list[float]:
        """Poisson session start times in [0, duration)."""
        rng = random.Random(f"{self.seed}-arrivals-{rate_per_s}")
        t, out = 0.0, []
        while True:
            t += rng.expovariate(rate_per_s)
            if t >= duration_s:
                return out
            out.append(t)

    def think_time(self, session: Session) -> float:
        return session.rng.expovariate(1 / self.think_s)
