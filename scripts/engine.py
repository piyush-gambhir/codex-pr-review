"""The reviewer name every shared identifier is built from.

Several reviewers may review the same pull request at once, so their comment
markers, state, labels and temp files must not collide. Each is named after the
reviewer (`codex` today); set REVIEW_ENGINE to change it. With the default every
identifier is exactly what it was before the name existed.

Standard library only.
"""

from __future__ import annotations

import os
import re

NAME_RE = re.compile(r"[a-z0-9-]+")


def engine_name(env=None) -> str:
    """The reviewer name from REVIEW_ENGINE: lowercase letters, digits and hyphens."""
    value = (env if env is not None else os.environ).get("REVIEW_ENGINE") or "codex"
    if not NAME_RE.fullmatch(value):
        raise SystemExit(
            f"REVIEW_ENGINE '{value}' is invalid: use lowercase letters, digits and hyphens only."
        )
    return value


ENGINE = engine_name()
