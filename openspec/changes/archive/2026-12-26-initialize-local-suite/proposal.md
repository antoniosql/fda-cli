# Change: Start a suite from the installed CLI

## Why

The package installs a console command. Its first evaluation currently relies on
examples from a source checkout. A new user needs a small, editable starting point.

## What Changes

- Add `fda-cli init [directory]` with a self-contained, deterministic project.
- Protect existing settings and tests. Leave actual credentials to the user.
- Install the wheel into a clean environment and exercise it outside the checkout.

## Impact

The command works offline. Existing commands, schemas and suites remain compatible.
No new runtime dependencies, automation or remote provisioning are involved.
