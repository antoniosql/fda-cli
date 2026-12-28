# Evaluate follow-up questions over Fabric MCP (R7)

## Why

The existing suite field `turns` describes previous user questions but cannot
run against a published agent. [Microsoft's MCP guidance](https://learn.microsoft.com/en-us/fabric/data-science/data-agent-end-to-end-tutorial#use-the-fabric-data-agent-programmatically)
places conversation state in the client. A transport session or task ID alone
cannot establish what the agent knows about a previous question.

## What Changes

Ask each declared question in order, supply the actual earlier exchanges as
structured context and evaluate the final answer. Isolate conversations per
attempt, reserve complete repetitions and report question usage separately.
Keep existing single-question behaviour and identity-plan restrictions.
See the [conversation scenarios](specs/conversations/spec.md), the
[reliability delta](specs/run-reliability/spec.md) and [tasks](tasks.md).

## Impact

Every earlier question uses one budget unit and a real call to the same target.
Keep transcript evidence private. Do not send intermediate answers to judges.
Check the contract with a scripted MCP peer. Live Fabric answer quality needs
separate verification.
