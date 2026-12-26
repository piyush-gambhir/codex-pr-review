#!/usr/bin/env python3
"""Convert a Codex review message into the findings JSON.

`codex exec review` cannot be given an output schema, so its final message stays
Markdown (see publish_review.parse_review for the layout). This runs right after
the review, single or full, and writes what the parser found as the
reviewer-neutral document in schemas/findings.schema.json, which the publish step
reads. A finding that breaks the format (a priority above P3, line 0, no path or
title) is dropped with a warning and counted in the `dropped-count` output, which
the publish step adds to the findings it did not show, as it always did for P4 to
P9; one bad finding never loses the rest of the review.

    REVIEW_FILE=codex-review.md REVIEW_JSON=codex-review.json \
    REVIEW_WORKSPACE=/path/to/checkout codex_findings.py

Standard library only, so it runs on any runner without installing anything.
"""

from __future__ import annotations

import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import findings  # noqa: E402
import publish_review  # noqa: E402


def convert(text: str, workspace: str) -> tuple[dict, list]:
    """(document, dropped) for one Codex review message.

    When no finding can be parsed, the whole message becomes the summary, so a
    review in a layout the parser does not know is still posted, not dropped.
    `dropped` lists (finding, reason) for each parsed finding the format rejects.
    """
    text = text.strip()
    summary, parsed = publish_review.parse_review(text, workspace)
    kept, dropped = [], []
    for finding in parsed:
        try:
            findings.validate_finding(finding)
            kept.append(finding)
        except findings.FindingsError as error:
            dropped.append((finding, str(error).rstrip(".")))
    return {"summary": summary if parsed else text, "findings": kept}, dropped


def document(text: str, workspace: str) -> dict:
    """The findings document for one Codex review message, bad findings dropped."""
    return convert(text, workspace)[0]


def main() -> int:
    env = os.environ
    text = pathlib.Path(env["REVIEW_FILE"]).read_text(encoding="utf-8")
    review, dropped = convert(text, env.get("REVIEW_WORKSPACE", ""))
    for finding, reason in dropped:
        print(f"::warning::Dropped a Codex finding outside the findings format: "
              f"[P{finding['priority']}] \"{finding['title']}\" at "
              f"{finding['path']}:{publish_review.span(finding)} ({reason}).")
    try:
        findings.write(env["REVIEW_JSON"], review)
    except findings.FindingsError as error:
        print(f"::error::The Codex review does not match the findings format: {error}")
        return 1
    publish_review.set_output("dropped-count", str(len(dropped)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
