"""Runner: concurrency, repetitions, policies and budget (R5, R6, R34)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator, Sequence
from dataclasses import asdict, replace
from datetime import UTC, datetime

from fda_cli.assertions import EvalContext, combine, evaluate
from fda_cli.assertions.numeric import within
from fda_cli.metrics import QUERY_KINDS, case_hash
from fda_cli.references import History, Selections, freeze_references, scope_key
from fda_cli.results import Attempt, CaseResult, CaseStatus, TurnRecord, VerdictRecord
from fda_cli.suite.models import AnalyticalSpec, Policy, ResolvedCase, ScoreSpec
from fda_cli.targets.base import AgentResponse, Target, TargetError


class FatalTargetError(Exception):
    """Stops the run: authentication failure, agent not published, ... (exit code 3)."""

    def __init__(self, message: str, attempt: Attempt) -> None:
        super().__init__(message)
        self.attempt = attempt


def question_plan(cases: Sequence[ResolvedCase], budget: int) -> Iterator[tuple[ResolvedCase, int]]:
    """Reserve repetitions in order, independently of response timing."""
    for case in cases:
        cost = len(case.questions)
        allocated = min(case.repeat, budget // cost)
        # Preserve suite order even when a shorter later question would fit.
        budget = budget - allocated * cost if allocated == case.repeat else 0
        yield case, allocated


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
        self._stopped = False
        self._on_case_done = on_case_done
        self.questions_asked = 0
        self.target_hints: set[str] = set()

    async def _attempt(self, case: ResolvedCase) -> Attempt | None:
        turns: list[TurnRecord] = []

        def continue_conversation(response: AgentResponse) -> None:
            if self._stopped:
                raise asyncio.CancelledError
            turns.append(
                TurnRecord(response.text, round(response.latency_s, 3), response.task_recoveries)
            )
            # The target has completed a prior turn and is starting the next one.
            self.questions_asked += 1

        async with self._sem:
            if self._stopped:
                return None
            self.questions_asked += 1
            try:
                if case.turns:
                    resp = await self._target.ask(
                        case.question, case.turns, on_prior_answer=continue_conversation
                    )
                else:
                    resp = await self._target.ask(case.question, case.turns)
            except TargetError as exc:
                if exc.hint:
                    self.target_hints.add(exc.hint)
                failed = Attempt(
                    status="error",
                    error=str(exc),
                    turns=turns,
                    failed_turn=len(turns) + 1 if case.turns else None,
                    task_recoveries=exc.task_recoveries,
                )
                if exc.fatal:
                    raise FatalTargetError(exc.hint or str(exc), failed) from exc
                return failed
        verdicts = await evaluate(case, resp, self._ctx)
        return Attempt(
            status=combine(verdicts),
            latency_s=round(resp.latency_s, 3),
            answer=resp.text,
            raw_answer=resp.raw_text,
            task_recoveries=resp.task_recoveries,
            turns=turns,
            verdicts=[VerdictRecord(**asdict(v)) for v in verdicts],
        )

    async def _run_case(self, case: ResolvedCase, allocated: int) -> CaseResult:
        attempts: list[Attempt] = []
        try:
            for _ in range(allocated):
                attempt = await self._attempt(case)
                if attempt is None:
                    break
                attempts.append(attempt)
        except BaseException as exc:
            # Stop queued calls immediately, before the parent cancels sibling tasks.
            self._stopped = True
            if isinstance(exc, FatalTargetError):
                attempts.append(exc.attempt)
            if attempts:
                self._record(case, attempts)
            raise
        return self._record(case, attempts)

    def _record(self, case: ResolvedCase, attempts: list[Attempt]) -> CaseResult:
        statuses = [a.status for a in attempts]
        result = CaseResult(
            id=case.id,
            agent=case.agent,
            suite_file=case.suite_file,
            question=case.question,
            turns=list(case.turns),
            consistency=case.consistency.model_dump() if case.consistency else None,
            severity=case.severity,
            tags=list(case.tags),
            policy=case.policy,
            repeat=case.repeat,
            evaluation_hash=case_hash(case),
            query_checks=sum(a.kind in QUERY_KINDS for a in case.expect),
            advanced=any(
                isinstance(a.params, AnalyticalSpec | ScoreSpec) or (a.numeric and a.numeric.scope)
                for a in case.expect
            ),
            status=(
                "incomplete"
                if 0 < len(attempts) < case.repeat
                else aggregate(statuses, case.policy)
            ),
            unstable=len({s for s in statuses if s in ("pass", "fail")}) > 1,
            attempts=attempts,
        )
        for index, check in enumerate(case.expect):
            spec = check.numeric
            if not attempts or not spec or not spec.reference or not spec.scope:
                continue
            evidence = self._ctx.references[spec.reference, scope_key(spec.scope)]
            result.references[str(index)] = evidence
            if evidence.reason:
                result.diagnostics.append(evidence.reason)
            elif (
                evidence.amount is not None
                and spec.value is not None
                and not within(spec.value, evidence.number, spec.abs_tol, spec.rel_tol)
            ):
                result.diagnostics.append("outdated_expectation")
        result.diagnostics = list(dict.fromkeys(result.diagnostics))
        if self._on_case_done:
            self._on_case_done(result)
        return result

    async def run(
        self,
        cases: Sequence[ResolvedCase],
        *,
        history: History | None = None,
        started_at: datetime | None = None,
        observations: Selections | None = None,
    ) -> list[CaseResult]:
        tasks: list[asyncio.Task[CaseResult]] = []
        try:
            plan = list(question_plan(cases, self._budget))
            references = freeze_references(
                [case for case, allocated in plan if allocated],
                history,
                started_at or datetime.now(UTC),
                observations=observations,
            )
            self._ctx = replace(self._ctx, references=references)
            for case, allocated in plan:
                tasks.append(asyncio.create_task(self._run_case(case, allocated)))
            return list(await asyncio.gather(*tasks))
        except BaseException:
            # gather propagates a single failure while siblings may still be using the target.
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise
        finally:
            await self._target.aclose()
