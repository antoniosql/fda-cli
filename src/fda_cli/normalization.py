"""Shared text and label comparisons for suites and their answers."""

import unicodedata


def normalize(text: str, case_sensitive: bool = False) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return stripped if case_sensitive else stripped.casefold()


def label_key(text: str) -> str:
    """Keep whole labels distinct, allowing surrounding Markdown formatting."""
    text = " ".join(normalize(text).split())
    for marker in ("**", "__", "*", "_", "`"):
        if text.startswith(marker) and text.endswith(marker):
            text = text[len(marker) : -len(marker)].strip()
    return text
