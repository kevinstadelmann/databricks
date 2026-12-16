"""Turn the Jobs API run output of a failed task into a short, readable error message.

The system tables only carry result/termination codes. The actual message lives in the run
output of each failed task: ``error`` (often generic, e.g. "Command 'dbt build' returned
non-zero exit status 2"), ``error_trace`` (Python/notebook stack trace) and ``logs`` (dbt and
other CLI tasks). We pick the most specific one.

Port of ``apps/pipeline-monitor/server/run-errors.ts`` (same rules, same tests).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MAX_SUMMARY = 400
MAX_DETAIL = 4000

# ANSI color codes, with or without the ESC character (dbt logs often lose it).
_ANSI = re.compile(r"\x1b?\[[0-9;]*m")
_DBT_TIMESTAMP = re.compile(r"^\d{2}:\d{2}:\d{2}\s+", re.MULTILINE)
_GENERIC_ERROR = re.compile(r"returned non-zero exit status|Workload failed, see run output", re.IGNORECASE)
_ERROR_WORD = re.compile(r"\b(error|exception|traceback|fatal|failed)\b", re.IGNORECASE)


@dataclass(frozen=True)
class TaskError:
    task_key: str
    summary: str  # one or a few lines: what went wrong
    detail: str  # longer excerpt for the details view (bounded)


def clean_log(text: str) -> str:
    return _DBT_TIMESTAMP.sub("", _ANSI.sub("", text)).replace("\r", "")


def _non_empty(lines: list[str]) -> list[str]:
    return [line.rstrip() for line in lines if line.strip()]


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def extract_from_logs(raw_logs: str) -> str | None:
    """Error lines from CLI logs (dbt and generic). None if nothing recognizable."""
    lines = clean_log(raw_logs).split("\n")

    # dbt: the run summary after "Completed with N error(s)" lists each failure with its message.
    completed = next((i for i, l in enumerate(lines) if re.search(r"Completed with \d+ errors?", l, re.IGNORECASE)), -1)
    if completed >= 0:
        end = next((i for i, l in enumerate(lines) if i > completed and re.match(r"^\s*Done\. PASS=", l)), -1)
        block = _non_empty(lines[completed + 1 : end if end > 0 else completed + 40])
        if block:
            return "\n".join(block)

    # dbt: fatal errors before anything ran ("Encountered an error:" + type + message).
    encountered = next((i for i, l in enumerate(lines) if re.search(r"Encountered an error:?", l, re.IGNORECASE)), -1)
    if encountered >= 0:
        block = [l for l in _non_empty(lines[encountered + 1 : encountered + 12]) if not l.startswith("+ ")]
        if block:
            return "\n".join(block)

    # Generic: first line that looks like an error, plus a few lines of context.
    first = next((i for i, l in enumerate(lines) if not l.startswith("+ ") and _ERROR_WORD.search(l)), -1)
    if first >= 0:
        return "\n".join(_non_empty(lines[first : first + 8]))
    return None


def extract_from_trace(trace: str) -> str | None:
    """Last meaningful lines of a stack trace: the exception type and message."""
    lines = _non_empty(clean_log(trace).split("\n"))
    if not lines:
        return None
    tail: list[str] = []
    for line in reversed(lines):
        # stack frames and the source lines under them are indented; the exception is not
        if len(tail) >= 6 or re.match(r"^\s|^-{5,}|^Traceback", line):
            break
        tail.insert(0, line.strip())
    return "\n".join(tail) if tail else lines[-1].strip()


def summarize_task_error(
    task_key: str,
    error: str | None = None,
    error_trace: str | None = None,
    logs: str | None = None,
    state_message: str | None = None,
) -> TaskError:
    from_logs = extract_from_logs(logs) if logs else None
    from_trace = extract_from_trace(error_trace) if error_trace else None
    # The API's error text sometimes contains escaped newlines ("\\n").
    err = (error or "").replace("\\n", "\n").strip()

    candidates = [
        err if err and not _GENERIC_ERROR.search(err) else None,
        from_trace,
        from_logs,
        err or None,
        (state_message or "").strip() or None,
    ]
    summary = next((c for c in candidates if c), "No error message available for this task.")
    detail_parts = [p for p in (from_logs or from_trace, err if err and err != summary else None) if p and p != summary]

    return TaskError(
        task_key=task_key,
        summary=_clip(summary, MAX_SUMMARY),
        detail=_clip("\n\n".join([summary, *detail_parts]), MAX_DETAIL),
    )
