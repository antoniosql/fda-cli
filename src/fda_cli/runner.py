"""Runner: concurrency, repetitions, policies and budget (R5, R6)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence
from dataclasses import asdict

from fda_cli.assertions import EvalContext, combine, evaluate
from fda_cli.metrics import case_hash
from fda_cli.results import Attempt, CaseResult, CaseStatus, VerdictRecord
from fda_cli.suite.models import Policy, ResolvedCase
from fda_cli.targets.base import Target, TargetError


class FatalTargetError(Exception):
    """Stops the run: authentication failure, agent not published, ... (exit code 3)."""


def aggregate(statuses: Sequence[str], policy: Policy) -> CaseStatus:
    n = len(statuses)
    passes = sum(s == "pass" for s in statuses)
    fails = sum(s in ("fail", "error") for s in statuses)
    if n == 0:
        return "not_run"
    if all(s == "error" for s in statuses):
        return "error"
    if all(s == "skipped" for s in statuses):
        return "skipped"
    if policy == "all":
        if fails:
            return "fail"
        return "pass" if passes == n else "unclear"
    if policy == "any":
        if passes:
            return "pass"
        return "fail" if fails else "unclear"
    # majority
    if passes * 2 > n:
        return "pass"
    if fails * 2 >= n:
        return "fail"
    return "unclear"


class Runner:
    def __init__(
        self,
        target: Target,
        ctx: EvalContext,
        *,
        concurrency: int = 2,
        max_questions: int = 200,
        on_case_done: Callable[[CaseResult], None] | None = None,
    ) -> None:
        self._target = target
        self._ctx = ctx
        self._sem = asyncio.Semaphore(concurrency)
        self._budget = max_questions
        self._lock = asyncio.Lock()
        self._fatal: TargetError | None = None
        self._on_case_done = on_case_done
        self.questions_asked = 0

    async def _take_budget(self) -> bool:
        async with self._lock:
            if self._fatal is not None or self.questions_asked >= self._budget:
                return False
            self.questions_asked += 1
            return True

    async def _attempt(self, case: ResolvedCase) -> Attempt | None:
        if not await self._take_budget():
            return None
        async with self._sem:
            try:
                resp = await self._target.ask(case.question, case.turns)
            except TargetError as exc:
                if exc.fatal:
                    self._fatal = exc
                return Attempt(status="error", error=str(exc))
        verdicts = await evaluate(case, resp, self._ctx)
        return Attempt(
            status=combine(verdicts),
            latency_s=round(resp.latency_s, 3),
            answer=resp.text,
            raw_answer=resp.raw_text,
            verdicts=[VerdictRecord(**asdict(v)) for v in verdicts],
        )

    async def _run_case(self, case: ResolvedCase) -> CaseResult:
        attempts: list[Attempt] = []
        for _ in range(case.repeat):
            attempt = await self._attempt(case)
            if attempt is None:
                break
            attempts.append(attempt)
        statuses = [a.status for a in attempts]
        result = CaseResult(
            id=case.id,
            agent=case.agent,
            suite_file=case.suite_file,
            question=case.question,
            severity=case.severity,
            tags=list(case.tags),
            policy=case.policy,
            repeat=case.repeat,
            evaluation_hash=case_hash(case),
            advanced=any(
                a.geval or a.factual_correctness or (a.numeric and a.numeric.scope)
                for a in case.expect
            ),
            status=aggregate(statuses, case.policy),  # no attempts -> not_run (budget)
            unstable=len({s for s in statuses if s in ("pass", "fail")}) > 1,
            attempts=attempts,
        )
        if self._on_case_done:
            self._on_case_done(result)
        return result

    async def run(self, cases: Sequence[ResolvedCase]) -> list[CaseResult]:
        results = await asyncio.gather(*(self._run_case(c) for c in cases))
        if self._fatal is not None:
            raise FatalTargetError(str(self._fatal))
        return list(results)
