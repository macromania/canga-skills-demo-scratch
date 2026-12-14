import json
import tempfile
import unittest
from pathlib import Path

from tools.demo import render_transcripts as rt

HOME = "/home/tester"
PRIVATE = "example-private-repo"
GHO = "gho_" + "A1b2C3d4E5" * 4
GHR = "ghr_" + "Z9y8X7w6V5" * 4
JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.c2lnbmF0dXJlLXBhcnQ"


def scrubber():
    return rt.Scrubber(HOME, [PRIVATE])


def event(kind, **data):
    return {"type": kind, "data": data}


class ScrubberTest(unittest.TestCase):
    def test_scrubs_secrets(self):
        text = (f"cd {HOME}/work && gh auth token -> {GHO}; refresh {GHR}; url ?jwt={JWT}; "
                f"Authorization: Bearer abcdefghijklmnop1234; npm_{'k' * 30}; mail me@example.com; "
                f"repo Example-Private-Repo and {PRIVATE}; ssh git@github.com:o/n.git")
        clean = scrubber().scrub(text)
        for secret in (HOME, GHO, GHR, JWT, "abcdefghijklmnop1234", "npm_kkk", "me@example.com", PRIVATE,
                       "Example-Private-Repo"):
            self.assertNotIn(secret, clean)
        for marker in ("<home>/work", "<token>", "<jwt>", "Bearer <token>", "<email>", "<redacted>"):
            self.assertIn(marker, clean)
        self.assertIn("git@github.com:o/n.git", clean)

    def test_scrubs_before_clipping(self):
        line = "x" * (rt.MAX_LINE_CHARS - 10) + GHO
        events = [event("tool.execution_start", toolCallId="t1", toolName="bash", arguments={"description": "d"}),
                  event("tool.execution_complete", toolCallId="t1", success=True, result={"content": line})]
        out = rt.render(events, scrubber())
        self.assertNotIn("gho_", out)
        self.assertIn("<token>", out)


class RenderTest(unittest.TestCase):
    def test_renders_ask_user_answer(self):
        events = [
            event("tool.execution_start", toolCallId="q1", toolName="ask_user", arguments={"message": "Pick one"}),
            event("human_response.recorded", toolCallId="q1",
                  response={"responseKind": "ask_user", "message": "Pick one\n\nA) apples\nB) pears",
                            "content": {"choice": "A", "confirm": True}}),
            event("tool.execution_complete", toolCallId="q1", success=True, result={"content": "User responded: A"}),
        ]
        out = rt.render(events, scrubber())
        self.assertIn("A) apples", out)
        self.assertIn("choice: A", out)
        self.assertIn("confirm: true", out)
        self.assertNotIn("User responded", out)
        self.assertNotIn("`ask_user`", out)

    def test_renders_options_that_exist_only_in_the_form(self):
        schema = {"properties": {
            "fruit": {"type": "string", "title": "Fruit", "oneOf": [{"const": "a", "title": "Apples"},
                                                                    {"const": "p", "title": "Pears"}]},
            "extras": {"type": "array", "items": {"anyOf": [{"const": "x", "title": "Extra cream"}]}},
            "size": {"type": "string", "enum": ["s", "l"], "enumNames": ["Small", "Large"]},
            "note": {"type": "string", "title": "Note"},
        }}
        events = [event("human_response.recorded", response={"message": "Order?", "requestedSchema": schema,
                                                              "content": {"fruit": "p", "extras": ["x"]}})]
        out = rt.render(events, scrubber())
        for words in ("`p`: Pears", "`a`: Apples", "`x`: Extra cream", "`l`: Large", "note (Note): string",
                      "fruit: p"):
            self.assertIn(words, out)

    def test_shows_failures_that_carry_only_an_error(self):
        events = [event("tool.execution_start", toolCallId="t1", toolName="bash", arguments={"description": "run"}),
                  event("tool.execution_complete", toolCallId="t1", success=False,
                        error={"code": "denied", "message": f"Command blocked in {HOME}/x"})]
        out = rt.render(events, scrubber())
        self.assertIn("failed:", out)
        self.assertIn("Command blocked in <home>/x", out)

    def test_clips_long_output(self):
        output = "\n".join(f"line {i}" for i in range(20))
        events = [event("tool.execution_start", toolCallId="t1", toolName="bash", arguments={"description": "list"}),
                  event("tool.execution_complete", toolCallId="t1", success=True, result={"content": output})]
        out = rt.render(events, scrubber())
        self.assertIn("line 7", out)
        self.assertNotIn("line 8\n", out)
        self.assertIn("(12 more lines)", out)

    def test_caps_total_and_line_length(self):
        output = "\n".join("y" * 1000 for _ in range(8))
        clipped = rt.clip(output)
        self.assertLessEqual(len(clipped), rt.MAX_CHARS + 100)
        self.assertTrue(all(len(line) <= rt.MAX_LINE_CHARS + 2 for line in clipped.splitlines()))

    def test_messages_and_header(self):
        events = [
            event("session.start", sessionId="12345678-aaaa", startTime="2026-12-14T10:00:00Z",
                  selectedModel="model-x", copilotVersion="1.0.0", context={"cwd": f"{HOME}/demo"}),
            event("user.message", content="Plan the app"),
            event("assistant.message", content="Here is the plan.", toolRequests=[]),
            event("hook.start", hookType="x"),
        ]
        out = rt.render(events, scrubber())
        self.assertIn("- Model: model-x", out)
        self.assertIn("`<home>/demo`", out)
        self.assertIn("> Plan the app", out)
        self.assertIn("Here is the plan.", out)
        self.assertNotIn("hook", out)

    def test_fence_survives_backticks_in_output(self):
        events = [event("tool.execution_start", toolCallId="t1", toolName="view", arguments={"path": "a.md"}),
                  event("tool.execution_complete", toolCallId="t1", success=True, result={"content": "```md\nx\n```"})]
        out = rt.render(events, scrubber())
        self.assertIn("````text", out)


class MainTest(unittest.TestCase):
    def test_writes_transcript_and_skips_malformed_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "events.jsonl"
            lines = [json.dumps(event("session.start", sessionId="abcdef12-3456", context={"cwd": HOME})),
                     "not json", json.dumps(event("user.message", content=f"secret {PRIVATE}"))]
            log.write_text("\n".join(lines) + "\n")
            out_dir = Path(tmp) / "out"
            code = rt.main(["--out", str(out_dir), "--home", HOME, "--redact", PRIVATE, str(log)])
            self.assertEqual(code, 0)
            text = (out_dir / "abcdef12.md").read_text()
            self.assertIn("<redacted>", text)
            self.assertNotIn(PRIVATE, text)

    def test_reads_redact_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            redact = Path(tmp) / "redact.txt"
            redact.write_text(f"# private names\n{PRIVATE}\n")
            self.assertEqual(rt.read_redactions([], str(redact)), [PRIVATE])

    def test_refuses_to_render_without_private_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "events.jsonl"
            log.write_text(json.dumps(event("user.message", content="hello")) + "\n")
            empty = Path(tmp) / "empty.txt"
            empty.write_text("# nothing yet\n")
            out_dir = Path(tmp) / "out"
            code = rt.main(["--out", str(out_dir), "--home", HOME, "--redact-file", str(empty), str(log)])
            self.assertEqual(code, 2)
            self.assertFalse(out_dir.exists() and any(out_dir.iterdir()))
            code = rt.main(["--out", str(out_dir), "--home", HOME, "--redact-file", str(empty), "--no-redact",
                            str(log)])
            self.assertEqual(code, 0)

    def test_default_redact_file_is_inside_the_git_folder(self):
        import subprocess
        git_dir = subprocess.run(["git", "rev-parse", "--absolute-git-dir"], capture_output=True, text=True)
        if git_dir.returncode != 0:
            self.skipTest("not run inside a git checkout")
        self.assertEqual(rt.default_redact_file(), Path(git_dir.stdout.strip()) / rt.REDACT_NAME)


if __name__ == "__main__":
    unittest.main()
