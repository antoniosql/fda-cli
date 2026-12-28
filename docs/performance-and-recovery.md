# Measure response times and recover interrupted MCP tasks

## Set a response time limit

Every `run` reports target timings. Add either limit to the existing `gate`
section of `fda-cli.yaml` to use timings in the exit decision. Both default to
`null` and accept finite, nonnegative numbers.

```yaml
gate:
  max_p95_latency_s: 30
  max_latency_regression_pct: 20
```

The first limit applies to the p95 of all measured responses in the current
run. The second applies to the percentage increase in p95 over compatible
baseline cases. A p95 of 12 seconds against a baseline of 10 seconds is
exactly 20% higher and passes both limits. At 12.5 seconds the 25% increase
fails the relative limit. Crossing either limit returns exit 1, even if every
answer passed its checks. Use `max_latency_s` in a case to check each individual
response.

After [configuring the example](local-evaluation.md), use a separate output
directory for each run. These two `run` commands call the published agent.
The last command reads local evidence only.

```sh
fda-cli run --env-file .env --config examples/quickstart/fda-cli.yaml --agent sales --env local --tags kpi --out out/first
fda-cli run --env-file .env --config examples/quickstart/fda-cli.yaml --agent sales --env local --tags kpi --baseline out/first/results.json --out out/second
fda-cli report out/second/results.json --out out/review.md
```

## Read the distribution

Each measured attempt contributes one time in seconds, including responses
that failed an assertion. The runner records target time to the nearest
millisecond. It excludes time waiting for a concurrency slot, reference
queries, local assertions and judge calls. An ordinary call includes the wait
for session readiness and the successful request. An accepted task includes
polling, recovery delays and final retrieval in the same measurement.
For a [conversation](conversations.md), the distribution and `max_latency_s`
measure the final response. Earlier turn timings remain in the private transcript.

| Report field | Interpretation |
| --- | --- |
| Measured and missing | Finite nonnegative timings and started attempts without a usable timing. A target error is missing. Unstarted attempts have a separate count. |
| Mean and median | Arithmetic mean and middle observation, averaging the two middle observations for an even count. |
| p90, p95 and p99 | Sort all measured times. For p95 take position `ceil(0.95 × count)`, starting at one. With fewer than 20 samples the p95 is the maximum. |
| Standard deviation and CV | Population standard deviation in seconds and its ratio to the mean. Text reports display the ratio as a percentage. CV is unavailable at a zero mean. |
| Slowest cases | Up to five IDs ordered by decreasing mean, then ascending ID. Counts and p95 show how much evidence supports each mean. |

Review coverage before drawing conclusions. A run with timeouts can have a
low measured p95. Missing timings never become zero. Absolute limits without
measurements and relative limits without eligible evidence produce warnings.
Other rules still apply, including the infrastructure error when every case
ends in a target error.

## Compare equivalent runs

Keep the agent, environment, mode, target, authentication method, concurrency
and judge settings fixed. Use the same signed-in account for ordinary runs.
Their target fingerprint covers workspace, agent ID, endpoint and authentication
method. To verify distinct principals and compare each against its own baseline,
use [identity profiles](identity-comparison.md).

Pairs require the same case ID, question, evaluation settings and repeat count
with complete timings on both sides. Reference cases also require compatible
observations, snapshot, identity and visibility. New, removed and incomplete
cases stay outside the comparison. The CLI pools the eligible measurements
on each side and computes `100 × (current p95 − baseline p95) / baseline p95`.
A zero baseline p95 leaves the percentage unavailable.

The private `results.json` contains `metrics.latency`, the comparable subset
in `gate.latency`, and per-case `latency_regression_pct`. Each completed case
also writes `metrics.latency` to `results.jsonl` before baseline comparison.
JUnit publishes suite properties under `latency.` and keeps the original case
verdicts. Offline reports use recorded timings in older files and preserve the
saved threshold decision. Create a fresh baseline for relative latency checks
if the original file lacks target or concurrency metadata.

## Recover an interrupted task

The adapter negotiates [MCP 2025-11-25 tasks](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/tasks)
automatically. The server must advertise `tasks.requests.tools.call` and the
tool must declare `execution.taskSupport` as `optional` or `required`.
Ordinary calls retain their [existing retry behaviour](local-evaluation.md#attempt-budgets-and-recovery).
The local protocol tests use a synthetic server. Support on a published Fabric
endpoint still needs [live verification](live-validation.md).

1. The CLI submits the question. An immediate tool response goes directly to
   evaluation. If the server accepts a task, the adapter keeps the ID in memory.
2. The adapter waits for the suggested interval, checks `tasks/get` and
   requests `tasks/result` on completion. It applies the same answer handling
   and assertions as for ordinary calls.
3. If retrieval is interrupted, the adapter continues the pending operation
   with the same ID, target and credential. It honours `Retry-After`, allows
   one credential renewal and uses `run.retries` within a single `run.timeout_s`
   deadline. Polling and recovery consume one question attempt in total.

An explicit HTTP 401 or 429 rejection before acceptance allows a retry.
If the submission reply is lost or ambiguous, the CLI stops that attempt
because it cannot tell whether the question ran. It never submits accepted
work again. A missing, failed, cancelled, mismatched or interactive task
produces an error. The server determines whether a task is still available
after its retention interval. Restarting the process loses outstanding IDs.

For completed tasks, `metrics.tasks` gives `completed`, `recovered` (tasks that
needed at least one recovery) and `recoveries` (total recovery attempts).
Look for the same counts in terminal, Markdown and JUnit `tasks.` properties.
The private attempt field `task_recoveries` is zero for a task completed without
recovery and `null` for an immediate response. The CLI does not save task IDs
or server status messages.
