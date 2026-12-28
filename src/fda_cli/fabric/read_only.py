"""A small, positive grammar for reviewed scalar reads (R43).

Validate the shape without rewriting the statement. Operators still need to
review the catalog and restrict the caller's permissions at each data source.
"""

from __future__ import annotations

import re

_UNSUPPORTED = "expected one supported read-only reference query"
_TOKEN = re.compile(
    r"""[ \t\r\n]+|'(?:[^']|'')*+'|"(?:[^"]|"")*+"|\[(?:[^\]]|\]\])*+\]"""
    r"|datetime\([0-9]{4}-[0-9]{2}-[0-9]{2}(?:T[0-9]{2}:[0-9]{2}:[0-9]{2}Z?)?\)"
    r"|[A-Z_][A-Z_0-9]*|-?[0-9]+(?:\.[0-9]+)?"
    r"|[=!<>]=|<>|[=!]~|[=<>|.*(){},;]",
    re.ASCII | re.IGNORECASE,
)


def _shape(language: str, query: str) -> str:
    """Quoted names and literals become markers that cannot appear as raw tokens."""
    tokens = []
    pos = 0
    while pos < len(query):
        match = _TOKEN.match(query, pos)
        if not match:
            raise ValueError(_UNSUPPORTED)
        pos = match.end()
        token = match.group()
        if token.isspace():
            continue
        if token.startswith("["):
            if language == "kql" and not re.fullmatch(r"""\[(?:'[^']+'|"[^"]+")\]""", token):
                raise ValueError(_UNSUPPORTED)
            token = ":field" if language == "dax" else ":name"
        elif token.startswith(("'", '"')):
            quoted_name = (language == "sql" and token[0] == '"') or (
                language == "dax" and token[0] == "'"
            )
            token = ":name" if quoted_name else ":text"
        elif token[0].isdigit() or token.startswith("-"):
            token = ":number"
        elif token.lower().startswith("datetime("):
            token = ":datetime"
        else:
            token = token.upper()
        tokens.append(token)
    return " ".join(tokens)


# Match the entire token sequence. No arbitrary functions, nested queries,
# additional statements, external operators or command syntax.
_NAME = r"(?:[A-Z_][A-Z_0-9]*|:name)"
_OP = r"(?:=|<>|!=|<=|>=|<|>)"
_COLUMN = rf"{_NAME}(?: \. {_NAME})?"
_SQL_FILTER = rf"{_COLUMN} {_OP} (?:(?:N )?:text|:number)"
_SQL = re.compile(
    rf"SELECT (?:{_COLUMN}|:number|(?:SUM|AVG|MIN|MAX|COUNT|COUNT_BIG) \( "
    rf"(?:DISTINCT )?(?:{_COLUMN}|\*|:number) \))"
    rf"(?: AS {_NAME})?(?: FROM {_COLUMN}(?: AS {_NAME})?"
    rf"(?: WHERE {_SQL_FILTER}(?: (?:AND|OR) {_SQL_FILTER})*)?)?(?: ;)?"
)

_FIELD = rf"(?:{_NAME} )?:field"
_DAX_VALUE = (
    rf"(?:{_FIELD}|(?:SUM|AVERAGE|MIN|MAX|COUNT|DISTINCTCOUNT) \( {_FIELD} \)"
    rf"|COUNTROWS \( {_NAME} \)|:number)"
)
_DAX_FILTER = rf"{_FIELD} {_OP} (?::text|:number|DATE \( :number , :number , :number \))"
_DAX_EXPR = rf"(?:{_DAX_VALUE}|CALCULATE \( {_DAX_VALUE}(?: , {_DAX_FILTER})+ \))"
_DAX = re.compile(rf"EVALUATE (?:ROW \( :text , {_DAX_EXPR} \)|\{{ {_DAX_EXPR} \}})")

_KQL_FILTER = rf"{_NAME} (?:==|!=|=~|!~|<=|>=|<|>) (?::text|:number|:datetime)"
_KQL = re.compile(
    rf"{_NAME}(?: \| WHERE {_KQL_FILTER}(?: (?:AND|OR) {_KQL_FILTER})*)*"
    rf" \| (?:COUNT|SUMMARIZE (?:{_NAME} = )?"
    rf"(?:COUNT \( \)|(?:SUM|AVG|MIN|MAX|DCOUNT) \( {_NAME} \)))"
)


def validate_statement(language: str, query: str) -> None:
    grammar = {"sql": _SQL, "dax": _DAX, "kql": _KQL}.get(language)
    if (
        not grammar
        or any(marker in query for marker in ("${", "$(", "{{", "\x00"))
        or (language == "kql" and "\\" in query)
        or not grammar.fullmatch(_shape(language, query))
    ):
        raise ValueError(_UNSUPPORTED)


# The identity control must count the rows visible to the caller. A WHERE or
# CALCULATE filter would let the query itself simulate a restricted identity.
_ROW_COUNTS = {
    "sql": re.compile(
        rf"SELECT (?:COUNT|COUNT_BIG) \( \* \)(?: AS {_NAME})? FROM {_COLUMN}"
        rf"(?: AS {_NAME})?(?: ;)?"
    ),
    "dax": re.compile(
        rf"EVALUATE (?:ROW \( :text , COUNTROWS \( {_NAME} \) \)|\{{ COUNTROWS \( {_NAME} \) \}})"
    ),
    "kql": re.compile(rf"{_NAME} \| (?:COUNT|SUMMARIZE (?:{_NAME} = )?COUNT \( \))"),
}


def validate_row_count(language: str, query: str) -> None:
    """Narrow an already validated R43 query to an unfiltered count (R45)."""
    grammar = _ROW_COUNTS.get(language)
    if not grammar or not grammar.fullmatch(_shape(language, query)):
        raise ValueError("expected an unfiltered count of rows from one source")
