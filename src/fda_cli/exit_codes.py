"""Public exit codes for the terminal and callers of the CLI."""

OK = 0
GATE_FAILED = 1  # regressions, failing critical cases or budget exhausted
CONFIG_ERROR = 2  # invalid configuration or suite schema
INFRA_ERROR = 3  # authentication, unpublished agent or Fabric unavailable
