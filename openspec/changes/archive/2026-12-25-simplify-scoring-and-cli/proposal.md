# Change: Built-in scoring and direct CLI use

## Why

The evaluation libraries duplicate work already performed by the shared HTTP judge.
The CLI needs two fixed rubrics, factual support in two directions and transparent
arithmetic. The application should be installable using normal Python packaging and
usable from the terminal without a project runner.

## Decision

- Both former libraries were optional. The previous rubric adapter already used
  fixed steps and disabled token probabilities. A single structured model response,
  strict validation and normalisation cover this use case. The built-in scorer has
  its own prompts and makes no claim to reproduce a third-party benchmark.
- Factual checks need two independent counts. A supported answer claim can cover
  multiple reference claims, so derive recall from reference claims directly.
  Validate claim IDs before counting. Keep exact fractions through the F1 calculation.
  Sharing those rates within one answer reduces the six-check pilot from thirteen
  to seven model requests before retries. This is a request count, not measured savings.
- In the Windows Python 3.12 development environments, including test tools, the
  previous full scoring environment had 158 distributions and 507.4 MiB under
  site-packages. The new environment had 53 and 86.6 MiB, excluding bytecode.
  A previously minimal installation already avoided the two optional libraries.
- The package already defined a console entry point. Keep the existing development
  lock file for reproducible contributor checks. Standard pip can build and install
  the package directly. Use one small dotenv parser for explicit environment files
  so the CLI can handle quoting and comments without a project runner.

## What Changes

- Implement R25 and R26 in the package with strict structured replies and shared
  evidence per answer. Preserve suite syntax, score ranges, privacy and exit codes.
- Identify the new evaluators separately for baseline comparison. Keep old reports readable.
- Accept an explicitly selected environment file and document the installed command.
  Keep developer dependencies separate from runtime requirements.

## Impact

Scored results need a new reviewed baseline. The new implementation has its own prompts
and arithmetic. Numerical parity with the previous libraries is not assumed. No live
agent or model access is required to verify these changes.
