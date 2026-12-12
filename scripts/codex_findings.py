#!/usr/bin/env python3
"""Convert a Codex review message into the findings JSON.

`codex exec review` cannot be given an output schema, so its final message stays
Markdown (see publish_review.parse_review for the layout). This runs right after
the review, single or full, and writes what the parser found as the
reviewer-neutral document in schemas/findings.schema.json, which the publish step
reads.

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


def document(text: str, workspace: str) -> dict:
    """The findings document for one Codex review message.

    When no finding can be parsed, the whole message becomes the summary, so a
    review in a layout the parser does not know is still posted, not dropped.
    """
    text = text.strip()
    summary, parsed = publish_review.parse_review(text, workspace)
    return {"summary": summary if parsed else text, "findings": parsed}


def main() -> int:
    env = os.environ
    text = pathlib.Path(env["REVIEW_FILE"]).read_text(encoding="utf-8")
    try:
        findings.write(env["REVIEW_JSON"], document(text, env.get("REVIEW_WORKSPACE", "")))
    except findings.FindingsError as error:
        print(f"::error::The Codex review does not match the findings format: {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
