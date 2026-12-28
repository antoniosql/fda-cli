"""Separate generated query evidence from the MCP answer (R11).

Fabric example with numbered text resources: microsoft/vscode#326376.
Only inspect inline data. A URI is a label, never a request to read a file.
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote, urlsplit

from fda_cli.targets.base import Step

if TYPE_CHECKING:
    from mcp import types


_MEDIA = {
    "sql": {"application/sql", "text/sql", "text/x-sql", "text/x-tsql"},
    "dax": {"text/x-dax", "text/dax"},
    "kql": {"text/x-kql", "text/kql", "text/x-kusto"},
}
_NAME = re.compile(r"query-([1-9][0-9]*)\.(sql|dax|kql)", re.ASCII | re.IGNORECASE)
EXPORT_NOTICE = re.compile(
    r"(?:\r?\n){2}File\(s\) ([^\r\n]+) were generated as a result of the query\.\s*\Z"
)


class _IncompleteTrace(Exception):
    """Some generated queries could be missing. Do not grade a partial trace."""


def _step(text: object, language: object) -> Step:
    if not isinstance(text, str) or not text.strip() or "\0" in text:
        raise _IncompleteTrace
    if language is not None:
        if not isinstance(language, str) or language.lower() not in _MEDIA:
            raise _IncompleteTrace
        language = language.lower()
    return Step("query", text, language)


def _query_resource(uri: str, media: str | None) -> bool:
    """Identify possible query records even when their other fields are unusable."""
    mime = (media or "").partition(";")[0].strip().lower()
    if any(mime in allowed for allowed in _MEDIA.values()):
        return True
    try:
        name = unquote(urlsplit(uri).path).rsplit("/", 1)[-1]
    except ValueError:
        return False
    return bool(_NAME.fullmatch(name))


def _attachments(result: types.CallToolResult) -> list[Step]:
    from mcp import types

    queries: dict[str, Step] = {}
    for block in result.content:
        resource: types.TextResourceContents | types.BlobResourceContents | types.ResourceLink
        if isinstance(block, types.EmbeddedResource):
            resource = block.resource
        elif isinstance(block, types.ResourceLink):
            resource = block
        else:
            continue
        if not _query_resource(str(resource.uri), resource.mime_type):
            continue
        media = (resource.mime_type or "").partition(";")[0].strip().lower()
        try:
            uri = urlsplit(str(resource.uri))
            path = unquote(uri.path, errors="strict")
        except ValueError:
            raise _IncompleteTrace from None
        name = path.rsplit("/", 1)[-1]
        match = _NAME.fullmatch(name)
        if (
            not match
            or uri.scheme != "file"
            or uri.netloc
            or uri.query
            or uri.fragment
            or path != "/" + name
            or not isinstance(resource, types.TextResourceContents)
            or hasattr(resource, "blob")
        ):
            raise _IncompleteTrace
        number, language = match[1], match[2].lower()
        if media not in _MEDIA[language]:
            raise _IncompleteTrace
        step = _step(resource.text, language)
        if queries.setdefault(number, step) != step:
            raise _IncompleteTrace
    return list(queries.values())


def _structured(data: dict[str, Any]) -> list[Step]:
    """Optional adapter convention for servers with explicitly typed steps."""
    records = data.get("steps", [])
    if not isinstance(records, list):
        raise _IncompleteTrace
    steps = []
    for record in records:
        if not isinstance(record, dict):
            raise _IncompleteTrace
        labels = [record[k] for k in ("kind", "type") if k in record]
        if not labels or not all(isinstance(t, str) and t.strip() for t in labels):
            raise _IncompleteTrace
        tags = [label.strip().lower() for label in labels]
        if "query" not in tags:
            continue
        values = [record[k] for k in ("content", "query", "text") if k in record]
        if any(tag != "query" for tag in tags) or len(values) != 1:
            raise _IncompleteTrace
        steps.append(_step(values[0], record.get("language")))
    return steps


def _queries(result: types.CallToolResult, data: dict[str, Any]) -> tuple[Step, ...] | None:
    queries: dict[str, Step] = {}
    for step in _attachments(result) + _structured(data):
        if queries.setdefault(step.content.strip(), step).language != step.language:
            raise _IncompleteTrace
    return tuple(queries.values()) or None


def _without_mirrors(text: str, data: dict[str, Any], private: set[str]) -> str:
    """Strip copies of known payloads, including JSON next to an R33 notice."""
    records = data.get("steps")
    decoder = json.JSONDecoder()
    start = end = 0
    kept = []
    for match in re.finditer(r"[\[{]", text):
        if match.start() < end:
            continue
        try:
            value, end = decoder.raw_decode(text, match.start())
            mirrored = (
                (bool(data) and value == data)
                or (bool(records) and value == records)
                or (isinstance(records, list) and value in records)
                or (
                    "steps" in data
                    and isinstance(value, dict)
                    and value.get("steps", ()) == records
                )
            )
        except (ValueError, RecursionError):
            continue
        if mirrored:
            kept.append(text[start : match.start()])
            start = end
    kept.append(text[start:])
    cleaned = "".join(kept)
    for query in sorted(private, key=len, reverse=True):
        if query in cleaned:
            # A single identifier can also occur in a sentence. Only suppress
            # a standalone copy in that case, never edit part of a word.
            if len(query.split(maxsplit=1)) == 1:
                cleaned = re.sub(r"(?m)^[ \t]*" + re.escape(query) + r"[ \t]*\r?$", "", cleaned)
            else:
                cleaned = cleaned.replace(query, "")
    if cleaned != text:
        cleaned = re.sub(r"```[^\r\n]*\r?\n\s*```", "", cleaned).strip()
    return cleaned


def answer_and_steps(result: types.CallToolResult) -> tuple[str, tuple[Step, ...] | None]:
    from mcp.types import EmbeddedResource, TextContent, TextResourceContents

    data = result.structured_content if isinstance(result.structured_content, dict) else {}
    try:
        steps = _queries(result, data)
    except _IncompleteTrace:
        steps = None
    else:
        if steps is None and "steps" not in data:
            return "\n".join(b.text for b in result.content if isinstance(b, TextContent)), None

    # Redaction is independent of grading. Even a discarded partial trace can
    # have a copy in TextContent. Never promote text to query evidence.
    private = {
        b.resource.text.strip()
        for b in result.content
        if isinstance(b, EmbeddedResource)
        and isinstance(b.resource, TextResourceContents)
        and _query_resource(str(b.resource.uri), b.resource.mime_type)
    }
    records = data.get("steps")
    if isinstance(records, list):
        for record in records:
            if isinstance(record, dict) and any(
                str(record.get(k)).strip().lower() == "query" for k in ("kind", "type")
            ):
                for key in ("content", "query", "text"):
                    value = record.get(key)
                    if isinstance(value, str):
                        private.add(value.strip())
    private.discard("")
    blocks = []
    for block in result.content:
        if isinstance(block, TextContent):
            cleaned = _without_mirrors(block.text, data, private)
            if cleaned.strip():
                blocks.append(cleaned)
    text = "\n".join(blocks)
    if "steps" in data and (not text or EXPORT_NOTICE.fullmatch("\n\n" + text)):
        answer = data.get("answer")
        if isinstance(answer, str):
            clean_answer = _without_mirrors(answer, data, private)
            if clean_answer.strip():
                text = clean_answer + ("\n\n" + text if text else "")
    return text, steps
