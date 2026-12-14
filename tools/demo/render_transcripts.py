#!/usr/bin/env python3
"""Turn Copilot CLI session logs into clean markdown transcripts for the reference-run recordings.

For the demo's author. Read every transcript before publishing it.

    python3 tools/demo/render_transcripts.py --out docs/reference-run/<stage>/transcripts \\
        ~/.copilot/session-state/<session-id>/events.jsonl ...

Private names to remove go in `.git/canga-demo-redact` (inside the git folder, so no branch can commit it),
one per line, or in `--redact`. The script refuses to run with no names to remove unless `--no-redact` is given.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

MAX_LINES = 8
MAX_LINE_CHARS = 300
MAX_CHARS = 2000
MAX_ARG_CHARS = 160
REDACT_NAME = "canga-demo-redact"

PATTERNS = [
    (re.compile(r"gh[oprsu]_[A-Za-z0-9]{20,}"), "<token>"),
    (re.compile(r"github_pat_[A-Za-z0-9_]{20,}"), "<token>"),
    (re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), "<jwt>"),
    (re.compile(r"Bearer [A-Za-z0-9._~+/=-]{16,}"), "Bearer <token>"),
    (re.compile(r"npm_[A-Za-z0-9]{20,}"), "<token>"),
]
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


class Scrubber:
    """Removes the home path, tokens, e-mail addresses and private names from text."""

    def __init__(self, home: str, redact: list[str]):
        self.home = home.rstrip("/")
        self.redact = [re.compile(re.escape(v), re.I) for v in sorted({v.strip() for v in redact if v.strip()},
                                                                       key=len, reverse=True)]

    def scrub(self, text: str) -> str:
        for pattern in self.redact:
            text = pattern.sub("<redacted>", text)
        if self.home:
            text = text.replace(self.home, "<home>")
        for pattern, replacement in PATTERNS:
            text = pattern.sub(replacement, text)
        # Git's SSH address looks like an e-mail address but isn't one.
        return EMAIL.sub(lambda m: m.group(0) if m.group(0).lower() == "git@github.com" else "<email>", text)


def load_events(path: Path) -> list[dict]:
    events = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict):
                events.append(event)
    return events


def clip(text: str) -> str:
    lines = text.splitlines()
    kept, total = [], 0
    for line in lines[:MAX_LINES]:
        if len(line) > MAX_LINE_CHARS:
            line = line[:MAX_LINE_CHARS] + " …"
        if total + len(line) > MAX_CHARS:
            break
        kept.append(line)
        total += len(line) + 1
    rest = len(lines) - len(kept)
    if rest:
        kept.append(f"… ({rest} more line{'s' if rest != 1 else ''})")
    return "\n".join(kept)


def fenced(text: str) -> str:
    longest = max((len(m) for m in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}text\n{text}\n{fence}"


def quoted(text: str) -> str:
    return "\n".join(f"> {line}" if line else ">" for line in text.strip().splitlines())


def describe_call(name: str, arguments: dict, scrub: Scrubber) -> str:
    if not isinstance(arguments, dict):
        arguments = {}
    summary = arguments.get("description") or arguments.get("intent") or ""
    if not summary:
        summary = json.dumps(arguments, ensure_ascii=False)
    summary = scrub.scrub(str(summary)).replace("\n", " ")
    if len(summary) > MAX_ARG_CHARS:
        summary = summary[:MAX_ARG_CHARS] + " …"
    return f"- `{name}`: {summary}"


def format_answer(content) -> str:
    if isinstance(content, dict):
        return "\n".join(f"{key}: {json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value}"
                         for key, value in content.items())
    return content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)


def format_options(schema) -> str:
    """The choices an ask_user form offered, so an answer like "A" keeps its meaning."""
    lines = []
    properties = (schema or {}).get("properties") if isinstance(schema, dict) else None
    for key, field in (properties or {}).items():
        if not isinstance(field, dict):
            continue
        items = field.get("items") if isinstance(field.get("items"), dict) else {}
        options = field.get("oneOf") or items.get("anyOf") or []
        pairs = [(o.get("const"), o.get("title")) for o in options if isinstance(o, dict)]
        if not pairs:
            values = field.get("enum") or items.get("enum") or []
            names = field.get("enumNames") or []
            pairs = [(v, names[i] if i < len(names) else None) for i, v in enumerate(values)]
        title = field.get("title") or key
        if pairs:
            lines.append(f"- {key} ({title}):")
            lines += [f"  - `{value}`" + (f": {label}" if label and label != value else "") for value, label in pairs]
        elif field.get("type"):
            lines.append(f"- {key} ({title}): {field['type']}")
    return "\n".join(lines)


def render(events: list[dict], scrub: Scrubber) -> str:
    out: list[str] = []
    hidden_calls: set[str] = set()
    for event in events:
        kind, data = event.get("type"), event.get("data") or {}
        if kind == "session.start":
            out.append("# Session transcript\n")
            out.append(f"- Started: {data.get('startTime', '?')}")
            out.append(f"- Model: {data.get('selectedModel', '?')}")
            out.append(f"- Copilot CLI: {data.get('copilotVersion', '?')}")
            out.append(f"- Folder: `{scrub.scrub(str((data.get('context') or {}).get('cwd', '?')))}`\n")
        elif kind == "user.message" and str(data.get("content", "")).strip():
            out.append("## Person\n")
            out.append(quoted(scrub.scrub(str(data["content"]))) + "\n")
        elif kind == "assistant.message" and str(data.get("content", "")).strip():
            out.append("## Agent\n")
            out.append(scrub.scrub(str(data["content"])).strip() + "\n")
        elif kind == "tool.execution_start":
            if data.get("toolName") == "ask_user":
                hidden_calls.add(data.get("toolCallId"))
                continue
            out.append(describe_call(str(data.get("toolName", "?")), data.get("arguments") or {}, scrub))
        elif kind == "tool.execution_complete":
            if data.get("toolCallId") in hidden_calls:
                continue
            failed = data.get("success") is False
            result = (data.get("result") or {}).get("content")
            if failed and not result:
                error = data.get("error") or {}
                result = error.get("message") or error.get("code") or "no details"
            if result:
                text = clip(scrub.scrub(str(result)))
                prefix = "failed:\n" if failed else ""
                out.append("\n" + "\n".join("  " + line for line in fenced(prefix + text).splitlines()) + "\n")
        elif kind == "human_response.recorded":
            response = data.get("response") or {}
            message = response.get("message")
            if message:
                out.append("## Question to the person\n")
                out.append(quoted(scrub.scrub(str(message))) + "\n")
            options = format_options(response.get("requestedSchema"))
            if options:
                out.append("Options in the form:\n")
                out.append(scrub.scrub(options) + "\n")
            out.append("## Their answer\n")
            out.append(fenced(scrub.scrub(format_answer(response.get("content")))) + "\n")
    return "\n".join(out).rstrip() + "\n"


def default_redact_file() -> Path | None:
    """`<git folder>/canga-demo-redact` for the checkout the script runs in, if there is one."""
    result = subprocess.run(["git", "rev-parse", "--absolute-git-dir"], capture_output=True, text=True,
                            stdin=subprocess.DEVNULL)
    return Path(result.stdout.strip()) / REDACT_NAME if result.returncode == 0 and result.stdout.strip() else None


def read_redactions(values: list[str], redact_file: str | None) -> list[str]:
    path = Path(redact_file) if redact_file else default_redact_file()
    found = list(values)
    if path and path.is_file():
        found += [line.strip() for line in path.read_text(encoding="utf-8").splitlines()
                  if line.strip() and not line.startswith("#")]
    elif redact_file:
        raise SystemExit(f"redact file not found: {path}")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", required=True, help="folder to write the transcripts into")
    parser.add_argument("--redact", action="append", default=[], help="text to remove; repeat as needed")
    parser.add_argument("--redact-file",
                        help=f"file with one text to remove per line (default: <git folder>/{REDACT_NAME})")
    parser.add_argument("--no-redact", action="store_true", help="render even with no private names to remove")
    parser.add_argument("--home", default=str(Path.home()), help="home folder path to replace with <home>")
    parser.add_argument("logs", nargs="+", help="events.jsonl files")
    args = parser.parse_args(argv)
    redactions = read_redactions(args.redact, args.redact_file)
    if not redactions and not args.no_redact:
        print(f"error: no private names to remove. Put them in {default_redact_file() or REDACT_NAME}, one per "
              "line, or pass --redact. Pass --no-redact if there are none.", file=sys.stderr)
        return 2
    scrub = Scrubber(args.home, redactions)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    for log in args.logs:
        path = Path(log)
        events = load_events(path)
        start = next((e for e in events if e.get("type") == "session.start"), {})
        session_id = (start.get("data") or {}).get("sessionId") or path.parent.name
        text = render(events, scrub)
        leftover = [p.pattern for p in scrub.redact if p.search(text)]
        if leftover:
            print(f"error: {path} still contains redacted text; nothing written", file=sys.stderr)
            return 1
        target = out_dir / f"{session_id[:8]}.md"
        target.write_text(text, encoding="utf-8")
        print(f"{target}: {len(text):,} characters from {path.stat().st_size:,} bytes of log")
    return 0


if __name__ == "__main__":
    sys.exit(main())
