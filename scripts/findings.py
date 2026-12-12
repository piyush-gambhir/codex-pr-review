#!/usr/bin/env python3
"""The reviewer-neutral findings format: read, check and write it.

Every reviewer's result is one JSON document described by
schemas/findings.schema.json: a Markdown summary and a list of findings. The
publish step reads that document instead of a reviewer's own output, so adding a
reviewer means producing this format, not teaching every script a new one.

The checks below are the schema's rules written out by hand, because the runner
has no JSON Schema library; tests/test_findings.py keeps the two in step.

Standard library only, so it runs on any runner without installing anything.
"""

from __future__ import annotations

import json
import pathlib

SCHEMA_FILE = pathlib.Path(__file__).resolve().parents[1] / "schemas" / "findings.schema.json"

REVIEW_FIELDS = {"summary": str, "findings": list}
REVIEW_REQUIRED = ("summary", "findings")
FINDING_FIELDS = {"priority": int, "title": str, "path": str, "start": int, "end": int,
                  "body": str, "suggestion": str}
FINDING_REQUIRED = ("priority", "title", "path", "start", "end", "body")
MINIMUM = {"priority": 0, "start": 1, "end": 1}
MAXIMUM = {"priority": 3}
NON_EMPTY = ("title", "path")
TYPE_NAMES = {str: "a string", int: "an integer", list: "an array", dict: "an object"}


class FindingsError(ValueError):
    """A document that does not match the schema; the message names the field."""


def _check_object(value, fields: dict, required: tuple, where: str) -> None:
    if not isinstance(value, dict):
        raise FindingsError(f"{where or 'the document'} must be an object, got {type(value).__name__}.")
    for name in required:
        if name not in value:
            raise FindingsError(f"{where + '.' if where else ''}{name} is required.")
    for name, item in value.items():
        field = f"{where + '.' if where else ''}{name}"
        if name not in fields:
            raise FindingsError(f"{field} is not allowed (allowed: {', '.join(fields)}).")
        wanted = fields[name]
        # bool is a subclass of int in Python, but true is not an integer in JSON.
        if not isinstance(item, wanted) or (wanted is int and isinstance(item, bool)):
            raise FindingsError(f"{field} must be {TYPE_NAMES[wanted]}, got {json.dumps(item)[:80]}.")
        if (name in MINIMUM and item < MINIMUM[name]) or (name in MAXIMUM and item > MAXIMUM[name]):
            low, high = MINIMUM.get(name), MAXIMUM.get(name)
            limit = f"from {low} to {high}" if high is not None else f"of at least {low}"
            raise FindingsError(f"{field} must be an integer {limit}, got {item}.")
        if name in NON_EMPTY and not item:
            raise FindingsError(f"{field} must not be empty.")


def validate(document) -> None:
    """Raise FindingsError naming the first field that breaks the schema."""
    _check_object(document, REVIEW_FIELDS, REVIEW_REQUIRED, "")
    for index, finding in enumerate(document["findings"]):
        _check_object(finding, FINDING_FIELDS, FINDING_REQUIRED, f"findings[{index}]")


def load(path: str) -> dict:
    """Read and check a findings document.

    A finding without a suggestion gets an empty one, so later steps see the
    same keys whichever reviewer wrote the file.
    """
    try:
        document = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except ValueError as error:
        raise FindingsError(f"{path} is not valid JSON: {error}") from None
    validate(document)
    for finding in document["findings"]:
        finding.setdefault("suggestion", "")
    return document


def write(path: str, document: dict) -> None:
    """Check a findings document, then write it."""
    validate(document)
    pathlib.Path(path).write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
