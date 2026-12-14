#!/usr/bin/env python3
"""Prepare your fork of canga-skills-demo to run the demo from the lean start.

Run it with `make start` from a clone of your fork. It checks what you need, then:
points gh at your fork, creates the labels the skills use, limits issues and
comments to collaborators, replaces your fork's main with stage/0-lean-start
(after asking), and restores the skills.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

UPSTREAM = "macromania/canga-skills-demo"
UPSTREAM_URL = f"https://github.com/{UPSTREAM}.git"
STAGE0 = "stage/0-lean-start"
CI_WORKFLOW = ".github/workflows/ci.yml"
RESUME_NAME = "canga-demo-start.py"
MIN_NODE = (22, 20)
MULTIPLEXERS = ("tmux", "herdr", "rex", "cmux")
LABELS = [
    ("wayfinder:map", "1d76db", "The wayfinder map: one issue whose sub-issues are its tickets"),
    ("wayfinder:research", "0e8a16", "Ticket resolved by a research agent"),
    ("wayfinder:prototype", "fbca04", "Ticket resolved by reacting to a rough prototype"),
    ("wayfinder:grilling", "d93f0b", "Ticket resolved in a grilling conversation"),
    ("wayfinder:task", "5319e7", "Manual work that unblocks a decision"),
    ("check", "0e8a16", "Runs CI on this pull request"),
]
SKILL_AGENTS = ["github-copilot", "claude-code"]
GIT_CONFIG_VAR = re.compile(r"^GIT_CONFIG_(COUNT|KEY_\d+|VALUE_\d+)$")
REPO_URL = re.compile(r"^(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([^/\s]+)/([^/\s]+?)(?:\.git)?/?$", re.I)


class StartError(Exception):
    pass


class Runner:
    """Runs commands. `run` is for reads; `change` is for anything that changes your fork or checkout."""

    def __init__(self, dry_run: bool = False):
        self.dry_run = dry_run

    def run(self, args: list[str], *, check: bool = True) -> str:
        result = subprocess.run(args, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if check and result.returncode != 0:
            raise StartError(f"`{' '.join(args)}` failed: {(result.stderr or result.stdout).strip()}")
        return result.stdout.strip()

    def ok(self, args: list[str]) -> bool:
        return subprocess.run(args, capture_output=True, stdin=subprocess.DEVNULL).returncode == 0

    def change(self, args: list[str], *, env: dict | None = None, quiet: bool = True) -> str:
        if self.dry_run:
            print(f"  would run: {' '.join(args)}")
            return ""
        result = subprocess.run(args, capture_output=quiet, text=True, env=env, stdin=subprocess.DEVNULL)
        if result.returncode != 0:
            detail = ((result.stderr or result.stdout) or "").strip() if quiet else "see the output above"
            raise StartError(f"`{' '.join(args)}` failed: {detail}")
        return (result.stdout or "").strip() if quiet else ""

    def copy_file(self, src: Path, dst: Path) -> None:
        if not self.dry_run:
            shutil.copyfile(src, dst)

    def which(self, name: str) -> bool:
        return shutil.which(name) is not None

    def ask(self, prompt: str) -> str:
        return input(prompt)


def parse_repo(url: str) -> str | None:
    match = REPO_URL.match(url.strip())
    return f"{match.group(1)}/{match.group(2)}".lower() if match else None


def parse_node_version(text: str) -> tuple[int, int] | None:
    match = re.match(r"v?(\d+)\.(\d+)", text.strip())
    return (int(match.group(1)), int(match.group(2))) if match else None


def clean_env() -> dict:
    return {k: v for k, v in os.environ.items() if not GIT_CONFIG_VAR.match(k)}


DRY_RUN = False


def say(status: str, text: str) -> None:
    if DRY_RUN and status == "done":
        status = "would"
    print(f"[{status}] {text}", flush=True)


def check_prerequisites(r: Runner) -> None:
    missing = []
    if sys.version_info < (3, 10):
        missing.append("Python 3.10 or later")
    if not r.which("node"):
        missing.append("Node.js 22.20 or later")
    else:
        version = parse_node_version(r.run(["node", "--version"], check=False))
        if version is None or version < MIN_NODE:
            missing.append(f"Node.js 22.20 or later (found {r.run(['node', '--version'], check=False) or 'unknown'})")
    for tool, what in (("git", "git"), ("gh", "the GitHub CLI, gh"), ("copilot", "GitHub Copilot CLI, copilot")):
        if not r.which(tool):
            missing.append(what)
    if r.which("gh") and not r.ok(["gh", "api", "user", "--jq", ".login"]):
        missing.append("a signed-in gh (run `gh auth login`)")
    if not any(r.which(m) for m in MULTIPLEXERS):
        missing.append("a terminal multiplexer on your PATH: tmux, herdr, rex or cmux")
    if missing:
        raise StartError("missing prerequisites:\n" + "\n".join(f"  - {m}" for m in missing))
    say("ok", "prerequisites")


def read_fork(r: Runner) -> str:
    url = r.run(["git", "remote", "get-url", "origin"], check=False)
    fork = parse_repo(url) if url else None
    if not fork:
        raise StartError("this checkout's `origin` isn't a GitHub repository. Clone your fork and run this there.")
    if fork == UPSTREAM:
        raise StartError(f"this is the demo repository itself ({UPSTREAM}). Fork it on GitHub, clone your fork, "
                         "and run this there.")
    push_urls = r.run(["git", "remote", "get-url", "--push", "--all", "origin"]).splitlines()
    wrong = [u for u in push_urls if parse_repo(u) != fork]
    if wrong:
        raise StartError(f"`origin` fetches from {fork} but pushes to {', '.join(wrong)}. Make it push to your fork "
                         "only (`git remote set-url --push origin <your fork's URL>`), then run this again.")
    info = json.loads(r.run(["gh", "repo", "view", fork, "--json", "hasIssuesEnabled,defaultBranchRef"]))
    if not info.get("hasIssuesEnabled"):
        raise StartError(f"Issues are off in {fork}. Turn them on with `gh repo edit {fork} --enable-issues`, "
                         "then run this again.")
    default = (info.get("defaultBranchRef") or {}).get("name")
    if default != "main":
        raise StartError(f"{fork}'s default branch is `{default}`, not `main`. Change it in the repository's "
                         "settings, then run this again.")
    check_ci_workflow(r, fork)
    say("ok", f"your fork is {fork}")
    return fork


def check_ci_workflow(r: Runner, fork: str) -> None:
    """CI has to run for pull requests to merge, so Actions and the CI workflow must both be on."""
    actions_tab = f"https://github.com/{fork}/actions"
    if r.run(["gh", "api", f"repos/{fork}/actions/permissions", "--jq", ".enabled"]) != "true":
        raise StartError(f"Actions are off in {fork}. Turn them on in the repository's settings (Actions, then "
                         "General), then run this again.")
    workflows = json.loads(r.run(["gh", "api", f"repos/{fork}/actions/workflows",
                                  "--jq", "[.workflows[] | {path, state}]"]) or "[]")
    state = next((w.get("state") for w in workflows if w.get("path") == CI_WORKFLOW), None)
    if state == "active":
        return
    if state is None or state == "disabled_fork":
        raise StartError(f"Actions aren't running in {fork} yet. Open {actions_tab} and click \"I understand my "
                         "workflows, go ahead and enable them\", then run this again.")
    raise StartError(f"the CI workflow is {state.replace('_', ' ')} in {fork}. Open {actions_tab}, select the "
                     "workflow named CI, and enable it, then run this again.")


def check_upstream_remote(r: Runner) -> bool:
    url = r.run(["git", "remote", "get-url", "upstream"], check=False)
    if not url:
        return False
    if parse_repo(url) != UPSTREAM:
        raise StartError(f"the `upstream` remote points to {url}, not {UPSTREAM}. Fix it with "
                         f"`git remote set-url upstream {UPSTREAM_URL}`, then run this again.")
    return True


def fetch_shas(r: Runner, has_upstream: bool) -> tuple[str, str, str]:
    """The fork's main, the lean start, and the demo repository's main."""
    source = "upstream" if has_upstream else UPSTREAM_URL
    r.run(["git", "fetch", "-q", "origin", "main"])
    origin_sha = r.run(["git", "rev-parse", "refs/remotes/origin/main"])
    r.run(["git", "fetch", "-q", source, f"refs/heads/{STAGE0}"])
    stage0_sha = r.run(["git", "rev-parse", "FETCH_HEAD^{commit}"])
    r.run(["git", "fetch", "-q", source, "refs/heads/main"])
    upstream_main_sha = r.run(["git", "rev-parse", "FETCH_HEAD^{commit}"])
    return origin_sha, stage0_sha, upstream_main_sha


def check_local(r: Runner, upstream_main_sha: str) -> str | None:
    if r.run(["git", "status", "--porcelain"]):
        raise StartError("your working tree has changes. Commit or stash them, then run this again.")
    local_main = r.run(["git", "rev-parse", "--verify", "--quiet", "refs/heads/main"], check=False) or None
    if local_main:
        # Commits that neither your fork (its main, or a backup this script made) nor the demo repository's main
        # has would be lost.
        backups = [line.split()[0] for line in
                   r.run(["git", "ls-remote", "origin", "refs/heads/backup/main-*"], check=False).splitlines()
                   if line.strip()]
        known = [sha for sha in backups if r.ok(["git", "cat-file", "-e", f"{sha}^{{commit}}"])]
        ahead = r.run(["git", "rev-list", "--count", "refs/heads/main", "--not", "refs/remotes/origin/main",
                       upstream_main_sha, *known])
        if ahead != "0":
            raise StartError(f"your local `main` has {ahead} commit(s) that only exist in this checkout. Push them "
                             "or move them to another branch, then run this again.")
    return local_main


def copy_for_resume(r: Runner) -> Path:
    git_dir = Path(r.run(["git", "rev-parse", "--absolute-git-dir"]))
    target = git_dir / RESUME_NAME
    here = Path(__file__).resolve()
    if here != target.resolve():
        r.copy_file(here, target)
    return target


def ensure_gh_and_remote(r: Runner, fork: str, has_upstream: bool) -> None:
    if not has_upstream:
        r.change(["git", "remote", "add", "upstream", UPSTREAM_URL])
        say("done", f"added the `upstream` remote ({UPSTREAM})")
    current = (r.run(["gh", "repo", "set-default", "--view"], check=False) or "").strip().lower()
    if current != fork:
        r.change(["gh", "repo", "set-default", fork])
        say("done", f"gh now targets {fork}")
    else:
        say("ok", f"gh already targets {fork}")


def ensure_labels(r: Runner, fork: str) -> None:
    existing = {l["name"]: l for l in json.loads(r.run(
        ["gh", "label", "list", "-R", fork, "--limit", "500", "--json", "name,color,description"]) or "[]")}
    created = 0
    for name, color, description in LABELS:
        have = existing.get(name)
        if have and have.get("color", "").lower() == color and have.get("description") == description:
            continue
        r.change(["gh", "label", "create", name, "-R", fork, "--color", color, "--description", description, "--force"])
        created += 1
    say("done" if created else "ok", f"labels ({created} created or updated)" if created else "labels already exist")


def ensure_interaction_limit(r: Runner, fork: str) -> None:
    raw = r.run(["gh", "api", f"repos/{fork}/interaction-limits"], check=False)
    limit = (json.loads(raw) if raw else {}).get("limit")
    if limit == "collaborators_only":
        say("ok", "only collaborators can open issues, comment or open pull requests")
        return
    r.change(["gh", "api", "-X", "PUT", f"repos/{fork}/interaction-limits",
              "-f", "limit=collaborators_only", "-f", "expiry=six_months"])
    say("done", "limited issues, comments and pull requests to collaborators for six months")


def replace_remote_main(r: Runner, fork: str, origin_sha: str, stage0_sha: str, own_work: bool) -> None:
    if origin_sha == stage0_sha:
        say("ok", f"{fork}'s main is already the lean start")
        return
    if own_work:
        backup = f"backup/main-{origin_sha[:7]}"
        r.change(["git", "push", "-q", "origin", f"{origin_sha}:refs/heads/{backup}"])
        say("done", f"saved your fork's main as the branch {backup}")
    r.change(["git", "push", "-q", f"--force-with-lease=refs/heads/main:{origin_sha}", "origin",
              f"{stage0_sha}:refs/heads/main"])
    say("done", f"{fork}'s main is now the lean start ({stage0_sha[:7]})")


def switch_local_main(r: Runner, local_main: str | None, stage0_sha: str) -> None:
    branch = r.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], check=False)
    changed = False
    if branch != "main":
        if local_main:
            r.change(["git", "switch", "-q", "main"])
        else:
            r.change(["git", "switch", "-q", "-c", "main", stage0_sha])
            local_main = stage0_sha
        changed = True
    if local_main != stage0_sha:
        r.change(["git", "reset", "-q", "--hard", stage0_sha])
        changed = True
    if r.run(["git", "rev-parse", "--abbrev-ref", "main@{upstream}"], check=False) != "origin/main":
        r.change(["git", "branch", "-q", "--set-upstream-to=origin/main", "main"])
    say("done" if changed else "ok", "this checkout is on main at the lean start")


def restore_skills(r: Runner) -> None:
    env = clean_env()
    r.change(["npx", "--yes", "skills", "install", "--agent", *SKILL_AGENTS], env=env, quiet=False)
    r.change(["npx", "--yes", "skills", "update", "-p", "-y"], env=env, quiet=False)
    say("done", "skills restored at their latest versions")


def main(argv: list[str] | None = None, runner: Runner | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--yes", action="store_true", help="don't ask before replacing your fork's main")
    parser.add_argument("--dry-run", action="store_true",
                        help="check everything and show what would change; it fetches from GitHub, but changes "
                             "neither your fork nor your branches")
    args = parser.parse_args(argv)
    global DRY_RUN
    DRY_RUN = args.dry_run
    r = runner or Runner(dry_run=args.dry_run)
    resume: Path | None = None
    try:
        check_prerequisites(r)
        fork = read_fork(r)
        has_upstream = check_upstream_remote(r)
        origin_sha, stage0_sha, upstream_main_sha = fetch_shas(r, has_upstream)
        local_main = check_local(r, upstream_main_sha)
        own_work = origin_sha != stage0_sha and not r.ok(
            ["git", "merge-base", "--is-ancestor", origin_sha, upstream_main_sha])
        if origin_sha != stage0_sha and not args.yes and not args.dry_run:
            kept = (f"Your fork's main has commits the demo repository doesn't, so it is first saved as the branch "
                    f"backup/main-{origin_sha[:7]}." if own_work else
                    f"Your fork's current main ({origin_sha[:7]}) stays in the demo repository's main.")
            print(f"\nThis replaces the main branch of {fork}, on GitHub and in this checkout, with the lean start "
                  f"({STAGE0}).\n{kept}", flush=True)
            if r.ask("Type yes to continue: ").strip().lower() != "yes":
                say("stop", "nothing changed")
                return 1
        resume = copy_for_resume(r)
        ensure_gh_and_remote(r, fork, has_upstream)
        ensure_labels(r, fork)
        ensure_interaction_limit(r, fork)
        replace_remote_main(r, fork, origin_sha, stage0_sha, own_work)
        switch_local_main(r, local_main, stage0_sha)
        restore_skills(r)
    except StartError as error:
        print(f"\nerror: {error}", file=sys.stderr)
        if resume:
            print(f"After fixing it, run this again with: python3 {resume}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nstopped", file=sys.stderr)
        return 130
    if args.dry_run:
        print("\nDry run: your fork and your branches are unchanged. Run it without --dry-run to make the changes.")
        return 0
    print("\nReady. Start Copilot CLI in this folder, then type:\n"
          "  /wayfinder chart a map for the idea in instructions/context.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
