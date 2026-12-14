import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from tools.demo import start
from tools.demo.start import StartError

FORK = "follower/canga-skills-demo"
OLD = "a" * 40
S0 = "b" * 40
UM = "c" * 40
URL = start.UPSTREAM_URL


class FakeRunner:
    """Answers reads from a table, records every call, and changes nothing."""

    def __init__(self, reads, oks=None, changes=None, which=None, answer="yes"):
        self.reads = {k: (list(v) if isinstance(v, list) else v) for k, v in reads.items()}
        self.oks = oks or {}
        self.changes = changes or {}
        self.which_map = which or {}
        self.answer = answer
        self.calls = []

    def run(self, args, *, check=True):
        key = tuple(args)
        self.calls.append(("run", key))
        value = self.reads.get(key)
        if isinstance(value, list):
            value = value.pop(0)
        if value is None:
            if check:
                raise AssertionError(f"unexpected read: {args}")
            return ""
        if isinstance(value, Exception):
            if check:
                raise value
            return ""
        return value

    def ok(self, args):
        self.calls.append(("ok", tuple(args)))
        return self.oks.get(tuple(args), True)

    def change(self, args, *, env=None, quiet=True):
        key = tuple(args)
        self.calls.append(("change", key))
        value = self.changes.get(key)
        if isinstance(value, Exception):
            raise value
        return ""

    def copy_file(self, src, dst):
        self.calls.append(("copy", (str(src), str(dst))))

    def which(self, name):
        return self.which_map.get(name, True)

    def ask(self, prompt):
        self.calls.append(("ask", prompt))
        return self.answer

    def changed(self):
        return [args for kind, args in self.calls if kind == "change"]


def labels_json(matching=True):
    if not matching:
        return "[]"
    return json.dumps([{"name": n, "color": c, "description": d} for n, c, d in start.LABELS])


def workflow_state(state, path=start.CI_WORKFLOW):
    return json.dumps([{"path": path, "state": state}])


def reads(origin=f"https://github.com/{FORK}.git", origin_sha=OLD, stage0=S0, upstream_main=UM, local_main=OLD,
          branch="main", status="", ahead="0", workflows=None, actions="true", upstream_remote=None,
          set_default="", labels=None, limit="{}", tracking="origin/main", issues=True, default="main",
          push_urls=None, backups="", known_backups=()):
    source = "upstream" if upstream_remote else URL
    if workflows is None:
        workflows = workflow_state("active")
    table = {
        ("node", "--version"): "v24.1.0",
        ("git", "remote", "get-url", "origin"): origin,
        ("gh", "repo", "view", FORK, "--json", "hasIssuesEnabled,defaultBranchRef"):
            json.dumps({"hasIssuesEnabled": issues, "defaultBranchRef": {"name": default}}),
        ("gh", "api", f"repos/{FORK}/actions/permissions", "--jq", ".enabled"): actions,
        ("gh", "api", f"repos/{FORK}/actions/workflows", "--jq", "[.workflows[] | {path, state}]"): workflows,
        ("git", "remote", "get-url", "--push", "--all", "origin"): push_urls if push_urls is not None else origin,
        ("git", "ls-remote", "origin", "refs/heads/backup/main-*"): backups,
        ("git", "fetch", "-q", "origin", "main"): "",
        ("git", "rev-parse", "refs/remotes/origin/main"): origin_sha,
        ("git", "fetch", "-q", source, "refs/heads/stage/0-lean-start"): "",
        ("git", "fetch", "-q", source, "refs/heads/main"): "",
        ("git", "rev-parse", "FETCH_HEAD^{commit}"): [stage0, upstream_main],
        ("git", "status", "--porcelain"): status,
        ("git", "rev-list", "--count", "refs/heads/main", "--not", "refs/remotes/origin/main", upstream_main,
         *known_backups): ahead,
        ("git", "rev-parse", "--absolute-git-dir"): "/tmp/checkout/.git",
        ("gh", "repo", "set-default", "--view"): set_default,
        ("gh", "label", "list", "-R", FORK, "--limit", "500", "--json", "name,color,description"):
            labels if labels is not None else labels_json(False),
        ("gh", "api", f"repos/{FORK}/interaction-limits"): limit,
        ("git", "rev-parse", "--abbrev-ref", "HEAD"): branch,
        ("git", "rev-parse", "--abbrev-ref", "main@{upstream}"): tracking,
    }
    if local_main:
        table[("git", "rev-parse", "--verify", "--quiet", "refs/heads/main")] = local_main
    if upstream_remote:
        table[("git", "remote", "get-url", "upstream")] = upstream_remote
    return table


def run_main(runner, *argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = start.main(list(argv), runner=runner)
    return code, out.getvalue(), err.getvalue()


PUSH = ("git", "push", "-q", f"--force-with-lease=refs/heads/main:{OLD}", "origin", f"{S0}:refs/heads/main")
RESET = ("git", "reset", "-q", "--hard", S0)
INSTALL = ("npx", "--yes", "skills", "install", "--agent", "github-copilot", "claude-code")
UPDATE = ("npx", "--yes", "skills", "update", "-p", "-y")


class ParsingTest(unittest.TestCase):
    def test_parse_repo_forms(self):
        for url in ("https://github.com/Follower/Canga-Skills-Demo.git", "https://github.com/follower/canga-skills-demo",
                    "git@github.com:follower/canga-skills-demo.git", "ssh://git@github.com/follower/canga-skills-demo.git"):
            self.assertEqual(start.parse_repo(url), FORK, url)
        self.assertIsNone(start.parse_repo("https://gitlab.com/follower/canga-skills-demo.git"))

    def test_node_version(self):
        self.assertEqual(start.parse_node_version("v22.20.1"), (22, 20))
        self.assertIsNone(start.parse_node_version("node"))


class StartTest(unittest.TestCase):
    def test_full_run_pushes_before_local_reset(self):
        runner = FakeRunner(reads())
        code, out, _ = run_main(runner, "--yes")
        self.assertEqual(code, 0, out)
        changed = runner.changed()
        self.assertIn(("git", "remote", "add", "upstream", URL), changed)
        self.assertIn(("gh", "repo", "set-default", FORK), changed)
        self.assertEqual(sum(1 for c in changed if c[:3] == ("gh", "label", "create")), len(start.LABELS))
        self.assertIn(("gh", "api", "-X", "PUT", f"repos/{FORK}/interaction-limits", "-f", "limit=collaborators_only",
                       "-f", "expiry=six_months"), changed)
        self.assertLess(changed.index(PUSH), changed.index(RESET))
        self.assertEqual(changed[-2:], [INSTALL, UPDATE])
        self.assertIn("/wayfinder chart a map for the idea in instructions/context.md", out)

    def test_refuses_upstream(self):
        for origin in ("https://github.com/MacroMania/Canga-Skills-Demo.git", "git@github.com:macromania/canga-skills-demo"):
            runner = FakeRunner(reads(origin=origin))
            code, _, err = run_main(runner, "--yes")
            self.assertEqual(code, 1)
            self.assertIn("demo repository itself", err)
            self.assertEqual(runner.changed(), [])

    def test_rejected_push_leaves_local_checkout_untouched(self):
        runner = FakeRunner(reads(), changes={PUSH: StartError("stale info")})
        code, _, err = run_main(runner, "--yes")
        self.assertEqual(code, 1)
        self.assertNotIn(RESET, runner.changed())
        self.assertFalse(any(c[:2] == ("git", "switch") for c in runner.changed()))
        self.assertIn("python3 /tmp/checkout/.git/canga-demo-start.py", err)

    def test_fails_when_actions_disabled_on_fork(self):
        runner = FakeRunner(reads(workflows=workflow_state("disabled_fork")))
        code, _, err = run_main(runner, "--yes")
        self.assertEqual(code, 1)
        self.assertIn("I understand my workflows", err)
        self.assertEqual(runner.changed(), [])

    def test_fails_when_ci_workflow_is_off_missing_or_unreadable(self):
        cases = ((workflow_state("disabled_manually"), "true", "disabled manually"),
                 (workflow_state("active", path=".github/workflows/other.yml"), "true", "I understand my workflows"),
                 (workflow_state("active"), "false", "Actions are off"))
        for workflows, enabled, words in cases:
            runner = FakeRunner(reads(workflows=workflows, actions=enabled))
            code, _, err = run_main(runner, "--yes")
            self.assertEqual(code, 1, words)
            self.assertIn(words, err)
            self.assertEqual(runner.changed(), [])
        table = reads()
        table[("gh", "api", f"repos/{FORK}/actions/permissions", "--jq", ".enabled")] = StartError("HTTP 403")
        code, _, err = run_main(FakeRunner(table), "--yes")
        self.assertEqual(code, 1)
        self.assertIn("HTTP 403", err)

    def test_refuses_when_origin_pushes_somewhere_else(self):
        runner = FakeRunner(reads(push_urls=f"https://github.com/{FORK}.git\n{URL}"))
        code, _, err = run_main(runner, "--yes")
        self.assertEqual(code, 1)
        self.assertIn("pushes to", err)
        self.assertEqual(runner.changed(), [])

    def test_resumes_after_backup_and_push_succeeded(self):
        backup_line = f"{OLD}\trefs/heads/backup/main-{OLD[:7]}"
        runner = FakeRunner(reads(origin_sha=S0, local_main=OLD, backups=backup_line, known_backups=(OLD,)),
                            oks={("git", "merge-base", "--is-ancestor", S0, UM): True})
        code, out, _ = run_main(runner, "--yes")
        self.assertEqual(code, 0, out)
        self.assertFalse(any(c[:2] == ("git", "push") for c in runner.changed()))
        self.assertIn(RESET, runner.changed())

    def test_dry_run_says_nothing_changed(self):
        runner = FakeRunner(reads())
        code, out, _ = run_main(runner, "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("Dry run: your fork and your branches are unchanged", out)
        self.assertIn("[would] gh now targets", out)
        self.assertNotIn("[done]", out)
        self.assertNotIn(("ask", "Type yes to continue: "), runner.calls)

    def test_refuses_issues_off_and_other_default_branch(self):
        for kwargs, words in (({"issues": False}, "--enable-issues"), ({"default": "master"}, "default branch")):
            runner = FakeRunner(reads(**kwargs))
            code, _, err = run_main(runner, "--yes")
            self.assertEqual(code, 1)
            self.assertIn(words, err)
            self.assertEqual(runner.changed(), [])

    def test_refuses_dirty_tree_and_local_only_commits(self):
        for kwargs, words in (({"status": " M AGENTS.md"}, "working tree"), ({"ahead": "2"}, "only exist in this checkout")):
            runner = FakeRunner(reads(**kwargs))
            code, _, err = run_main(runner, "--yes")
            self.assertEqual(code, 1)
            self.assertIn(words, err)
            self.assertEqual(runner.changed(), [])

    def test_refuses_foreign_upstream_remote(self):
        runner = FakeRunner(reads(upstream_remote="https://github.com/someone-else/canga-skills-demo.git"))
        code, _, err = run_main(runner, "--yes")
        self.assertEqual(code, 1)
        self.assertIn("git remote set-url upstream", err)
        self.assertEqual(runner.changed(), [])

    def test_resumes_after_push_succeeded_but_local_reset_did_not(self):
        runner = FakeRunner(reads(origin_sha=S0, local_main=OLD))
        code, out, _ = run_main(runner, "--yes")
        self.assertEqual(code, 0, out)
        self.assertNotIn(PUSH, runner.changed())
        self.assertFalse(any(c[:2] == ("git", "push") for c in runner.changed()))
        self.assertIn(RESET, runner.changed())

    def test_second_run_changes_only_the_skills(self):
        runner = FakeRunner(reads(origin_sha=S0, local_main=S0, upstream_remote=URL, set_default=FORK,
                                  labels=labels_json(), limit='{"limit": "collaborators_only"}'))
        code, out, _ = run_main(runner, "--yes")
        self.assertEqual(code, 0, out)
        self.assertEqual(runner.changed(), [INSTALL, UPDATE])

    def test_backs_up_a_fork_main_with_its_own_work(self):
        ancestor = ("git", "merge-base", "--is-ancestor", OLD, UM)
        runner = FakeRunner(reads(), oks={ancestor: False})
        code, out, _ = run_main(runner, "--yes")
        self.assertEqual(code, 0, out)
        backup = ("git", "push", "-q", "origin", f"{OLD}:refs/heads/backup/main-{OLD[:7]}")
        self.assertLess(runner.changed().index(backup), runner.changed().index(PUSH))

    def test_declining_changes_nothing(self):
        runner = FakeRunner(reads(), answer="no")
        code, _, _ = run_main(runner)
        self.assertEqual(code, 1)
        self.assertEqual(runner.changed(), [])
        self.assertFalse(any(kind == "copy" for kind, _ in runner.calls))

    def test_reports_all_missing_prerequisites_together(self):
        runner = FakeRunner(reads(), which={"node": False, "copilot": False, "tmux": False, "herdr": False,
                                            "rex": False, "cmux": False})
        code, _, err = run_main(runner, "--yes")
        self.assertEqual(code, 1)
        for words in ("Node.js", "Copilot CLI", "multiplexer"):
            self.assertIn(words, err)
        self.assertEqual(runner.changed(), [])

    def test_old_node_is_reported(self):
        table = reads()
        table[("node", "--version")] = "v20.11.0"
        code, _, err = run_main(FakeRunner(table), "--yes")
        self.assertEqual(code, 1)
        self.assertIn("found v20.11.0", err)

    def test_gh_sign_in_is_checked_with_a_real_call(self):
        runner = FakeRunner(reads(), oks={("gh", "api", "user", "--jq", ".login"): False})
        code, _, err = run_main(runner, "--yes")
        self.assertEqual(code, 1)
        self.assertIn("signed-in gh", err)
        self.assertEqual(runner.changed(), [])

    def test_clean_env_drops_git_config_variables(self):
        import os
        old = dict(os.environ)
        try:
            os.environ.update({"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.fsmonitor", "GIT_CONFIG_VALUE_0": "x",
                               "KEEP_ME": "1"})
            env = start.clean_env()
            self.assertNotIn("GIT_CONFIG_COUNT", env)
            self.assertNotIn("GIT_CONFIG_KEY_0", env)
            self.assertEqual(env["KEEP_ME"], "1")
        finally:
            os.environ.clear()
            os.environ.update(old)


class CopyForResumeTest(unittest.TestCase):
    def test_copies_itself_into_the_git_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            table = {("git", "rev-parse", "--absolute-git-dir"): tmp}
            runner = start.Runner()
            runner.run = lambda args, check=True: table[tuple(args)]
            target = start.copy_for_resume(runner)
            self.assertEqual(target, Path(tmp) / start.RESUME_NAME)
            self.assertEqual(target.read_text(), Path(start.__file__).read_text())


if __name__ == "__main__":
    unittest.main()
