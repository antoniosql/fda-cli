"""Single-scalar DAX and KQL reads with separate Entra audiences (R43)."""

from __future__ import annotations

import json
from datetime import timedelta
from decimal import Decimal
from time import monotonic
from typing import Any

import httpx2 as httpx

from fda_cli.fabric.reference_base import ReferenceFailure, scalar
from fda_cli.query_catalog import DAXQuery, KQLQuery

_POWER_BI = "https://analysis.windows.net/powerbi/api/.default"
_KUSTO = "https://kusto.kusto.windows.net/.default"
_MAX_BYTES = 1024 * 1024


def _object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    # Duplicate column names would otherwise collapse into a single JSON value.
    result = dict(pairs)
    if len(result) != len(pairs) or "error" in result or result.get("OneApiErrors"):
        raise ValueError
    return result


def _one(items: Any) -> Any:
    if not isinstance(items, list) or len(items) != 1:
        raise ValueError
    return items[0]


def _post(
    credential: Any,
    scope: str,
    url: str,
    body: dict[str, Any],
    timeout_s: int,
) -> Any:
    deadline = monotonic() + timeout_s
    token = credential.get_token(scope).token
    if not isinstance(token, str) or not token.strip():
        raise ValueError
    headers = {"Authorization": f"Bearer {token}", "Accept-Encoding": "identity"}
    if scope == _KUSTO:
        headers["x-ms-readonly"] = "true"
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError
    with (
        httpx.Client(timeout=remaining, follow_redirects=False) as client,
        client.stream("POST", url, headers=headers, json=body) as response,
    ):
        if (
            response.status_code != 200
            or response.headers.get("content-encoding", "identity") != "identity"
        ):
            raise ValueError
        data = bytearray()
        for chunk in response.iter_bytes():
            if len(data) + len(chunk) > _MAX_BYTES or monotonic() >= deadline:
                raise ValueError
            data.extend(chunk)
    if monotonic() >= deadline:
        raise TimeoutError
    parsed = json.loads(data, parse_float=Decimal, object_pairs_hook=_object)
    if monotonic() >= deadline:
        raise TimeoutError
    return parsed


def read_dax(query: DAXQuery, credential: Any, timeout_s: int) -> Decimal:
    url = (
        f"https://api.powerbi.com/v1.0/myorg/groups/{query.workspace_id}"
        f"/datasets/{query.dataset_id}/executeQueries"
    )
    body = {"queries": [{"query": query.query}], "serializerSettings": {"includeNulls": True}}
    try:
        response = _post(credential, _POWER_BI, url, body, timeout_s)
        result = _one(response["results"])
        table = _one(result["tables"])
        row = _one(table["rows"])
        if not isinstance(row, dict) or len(row) != 1:
            raise ValueError
        return scalar(next(iter(row.values())))
    except Exception:
        # Provider errors can contain credentials, query text and partial results.
        raise ReferenceFailure("DAX reference failed. Check access and scalar result.") from None


def _check_completion(table: dict[str, Any]) -> None:
    names = [col["ColumnName"] for col in table["Columns"]]
    if len(set(names)) != len(names):
        raise ValueError
    for row in table["Rows"]:
        event = dict(zip(names, row, strict=True))
        # Kusto v2 marks diagnostic events below Level 4 as non-success.
        if (
            event.get("Level", 4) < 4
            or event.get("Severity", 4) <= 2
            or event.get("StatusCode", 0) != 0
        ):
            raise ValueError
        if event.get("EventTypeName") == "QueryInfo":
            payload = event["Payload"]
            if isinstance(payload, str):
                payload = json.loads(payload, object_pairs_hook=_object)
            if payload["StatusCode"] != 0:
                raise ValueError


def _kusto_value(frames: Any) -> Decimal:
    # Consume the entire non-progressive v2 response. Partial failures can
    # follow an otherwise valid primary table under HTTP 200.
    if not isinstance(frames, list) or len(frames) < 3:
        raise ValueError
    header, *tables, end = frames
    if (
        header["FrameType"] != "DataSetHeader"
        or header["IsProgressive"] is not False
        or end["FrameType"] != "DataSetCompletion"
        or end["HasErrors"] is not False
        or end["Cancelled"] is not False
    ):
        raise ValueError
    primary = []
    for table in tables:
        if table["FrameType"] != "DataTable":
            raise ValueError
        if table["TableKind"] == "PrimaryResult":
            primary.append(table)
        elif table["TableKind"] == "QueryCompletionInformation":
            _check_completion(table)
    table = _one(primary)
    if _one(table["Columns"])["ColumnType"] not in {"int", "long", "real", "decimal"}:
        raise ValueError
    return scalar(_one(_one(table["Rows"])))


def read_kql(query: KQLQuery, credential: Any, timeout_s: int) -> Decimal:
    url = f"https://{query.server}/v2/rest/query"
    options = {
        "request_readonly": True,
        "request_readonly_hardline": True,
        "results_progressive_enabled": False,
        "servertimeout": str(timedelta(seconds=timeout_s)).zfill(8),
        "truncationmaxrecords": 2,
        "truncationmaxsize": _MAX_BYTES,
    }
    body = {
        "db": query.database,
        "csl": query.query,
        "properties": json.dumps({"Options": options}),
    }
    try:
        return _kusto_value(_post(credential, _KUSTO, url, body, timeout_s))
    except Exception:
        raise ReferenceFailure("KQL reference failed. Check access and scalar result.") from None
