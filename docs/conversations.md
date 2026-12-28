# Test conversations and follow-up questions

Does the agent keep the year and market when you ask about the online channel?
Write previous user questions in `turns` and put the follow-up you want to test in
`question`. The CLI asks the published agent each question in order. Only the
last answer goes through `expect`.

```yaml
version: 1
agent: sales
cases:
  - id: orders-follow-up
    turns:
      - ¿Cuántos pedidos se hicieron en 2025?
      - ¿Y en el mercado de España (Spain)?
    question: ¿Y solo por el canal Online? Responde únicamente con el número entero.
    repeat: 2
    policy: all
    expect:
      - numeric: {value: 3, pick: first}
      - regex: '^\s*[0-9]+\s*$'
```

## Try the example

The [complete suite](../examples/conversations/suite.yaml) also asks the full
question in one step. A [consistency group](variant-consistency.md) compares
the two cases. Each attempt starts with an empty history.

The [fictional lab orders](../tests/live/fda_orders.csv) give the following
counts under unrestricted visibility.

| Question | Expected count | Checked by the example |
| --- | ---: | --- |
| All orders in 2025 | 10 | Recorded as context |
| The same year in Spain | 5 | Recorded as context |
| The same year and market, online only | 3 | Both repetitions must pass |
| Direct question specifying all three filters | 3 | Must pass and agree with the follow-up |

Validate the suite offline from the project root.

```sh
fda-cli validate --config examples/conversations/fda-cli.yaml
```

For a live test, use a published agent over the fictional snapshot, or adapt
the questions and expectations to your own data. The [example configuration](../examples/conversations/fda-cli.yaml)
uses Azure CLI authentication. Set `FDA_CLI_WORKSPACE_ID` and
`FDA_CLI_SALES_AGENT_ID` in your local `.env` and follow the
[sign-in instructions](local-evaluation.md). The first command below sends
seven questions. The second regenerates a report offline.

```sh
fda-cli run --config examples/conversations/fda-cli.yaml --env-file .env --agent sales --env lab --out out/conversations
fda-cli report out/conversations/results.json --out out/conversations/review.md
```

## Understand the context

[Microsoft's guidance for Fabric MCP](https://learn.microsoft.com/en-us/fabric/data-science/data-agent-end-to-end-tutorial#use-the-fabric-data-agent-programmatically)
assigns conversation state to the client. The CLI sends the first question
unchanged. Each follow-up sends the current question and earlier question/answer
pairs as JSON in the tool's question argument, with instructions to answer only
the current question. The earlier answers come from the agent during this
attempt. The CLI strips [verified CSV notices](local-evaluation.md#fabric-csv-notices)
and leaves out attachment data, expected values and assertion settings.

The same connection can carry several conversations. Each attempt builds its
own history in memory, even when two cases have the same final question. A
transport retry or [task recovery](performance-and-recovery.md#recover-an-interrupted-task)
continues the current question. A new repetition asks all questions again.
This tests follow-ups with supplied context. The result cannot establish
whether a server remembers a conversation on its own.

If a previous response is empty or a call fails, the attempt stops at that
question. The CLI also rejects a verbatim echo of the JSON context. A
nonempty incorrect earlier response can influence subsequent answers. To
assert an intermediate answer, create a separate case ending at that question.
Configured judges receive the ordered user questions and the final reply.
Earlier replies are excluded from the judge input. Give the judge enough
detail in the expected answer to resolve references such as “those products”.

## Read the budget and results

- Each repetition costs `len(turns) + 1` user questions and occupies one
  concurrency slot. The example uses `2 × 3 + 1 = 7`. A limit of five reserves
  just the first three-question attempt. The first case becomes `incomplete`,
  the later case becomes `not_run` and `run` exits 1. Retries and task polls
  consume no additional question units. The timeout applies to each turn.
- `metrics.conversations` shows conversation attempts started and planned,
  plus the number of questions asked and planned across all selected cases.
  `usage.questions_asked` includes the question that failed. R47 task counts
  include earlier turns. Latency checks and percentiles use final responses.
- Private `results.json` and `results.jsonl` contain the earlier user questions
  in each case's `turns`. Each attempt has a corresponding `turns` list of
  completed answers, latencies and recovery counts. The final response stays
  in `answer`. On a target error, `failed_turn` counts from one, including the
  final question. Inspect this evidence locally.
- Terminal, Markdown and JUnit show counts. Only explicitly detailed Markdown
  includes final answer excerpts. Treat those reports as sensitive because
  the final answer can refer to earlier information.
- Baselines compare the declared sequence, including its order, and evaluation
  settings. A changed conversation drops out of relative comparisons. Changes
  in the generated replies remain eligible for regression detection.

The [identity comparison command](identity-comparison.md) still requires
single-question cases. The local tests cover the example and protocol with
scripted answers. Quality on a live published agent requires a separate run.
