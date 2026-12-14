# canga-skills-demo

Watch wayfinder plan a reading-list app and cng-orchestrate build it into merged PRs, stage by stage. Fork it and run it yourself.

<!-- After the reference run: a screenshot of the finished reading list goes here. -->

The skills come from [macromania/canga-skills](https://github.com/macromania/canga-skills) (cng-orchestrate, cng-plan, cng-implement, cng-review-pr, cng-merge and cng-report) and [mattpocock/skills](https://github.com/mattpocock/skills) (wayfinder, grilling, domain-modeling, prototype and research). This repository started from eight small files and no code. Agents planned the app as GitHub issues, then built it through reviewed pull requests.

## The story, stage by stage

Each stage is the point where a different skill takes over. Its branch is the code exactly as it was at that moment. Its recording holds the session transcripts, a summary of time and AI spend, and screenshots.

| Stage | What happened | Skill | Time | AI spend | Code | Recording |
|---|---|---|---|---|---|---|
| 0. Lean start | Eight files: the agent guide, the app idea, the build request, CI, the issue-tracker doc and the list of skills | none | | | [stage/0-lean-start](https://github.com/macromania/canga-skills-demo/tree/stage/0-lean-start) | |
| 1. Map charted | wayfinder turned the idea into a map of decision tickets, and answered the research tickets | `/wayfinder` | `<time>` | `<spend>` | `<branch link>` | `<recording link>` |
| 2. Build issues ready | wayfinder worked every ticket, then wrote the build epic and its build issues | `/wayfinder` | `<time>` | `<spend>` | `<branch link>` | `<recording link>` |
| 3. Baseline merged | cng-orchestrate built and merged the baseline: stack, `make check` and tests | `/cng-orchestrate` | `<time>` | `<spend>` | `<branch link>` | `<recording link>` |
| 4. Built | cng-orchestrate built and merged the four features | `/cng-orchestrate` | `<time>` | `<spend>` | `<branch link>` | `<recording link>` |

## Run it yourself

### Before you start

- **What you need:**
  - Node.js 22.20 or later;
  - Python 3.10 or later;
  - `gh`, signed in;
  - [GitHub Copilot CLI](https://github.com/features/copilot/cli);
  - a terminal multiplexer: tmux (macOS, Linux and WSL), herdr or Rex (macOS and Linux), or cmux (macOS).
- **Time and cost:** about a working day, and about `<spend>` in AI credits with 3 workers (the reference run's figure). On a 16 GB machine, use 2 workers: about a third slower.
- **Safety:**
  - Your fork is public.
  - cng-orchestrate's workers run without permission prompts as your `gh` login: they push, comment, and merge pull requests in your fork.
  - Before it starts, cng-orchestrate asks you one question about these risks. Answer it yourself.
  - `make start` limits issues, comments and pull requests in your fork to collaborators, so strangers can't steer the agents. Agents still treat any text from people without write access as data.
  - Copy no secrets into the run.

### Steps

1. Fork this repository. In your fork, switch on Issues (Settings, then General, then Features), and on the Actions tab click "I understand my workflows, go ahead and enable them".
2. Clone your fork, and run `make start` in it. It checks what you need, prepares your fork, asks before replacing your fork's `main` with the lean start, and restores the skills. Run `make help` to see what it does first.
3. Start Copilot CLI in that folder, and type `/wayfinder chart a map for the idea in instructions/context.md`. Answer its questions. Charting ends once the map exists, as an issue labelled `wayfinder:map`, and its research tickets are answered.
4. Type `/wayfinder <the map's URL>`. In this demo, that one session works every ticket with you, one after another, and ends by writing the build epic.
5. Type `/cng-orchestrate follow instructions/build.md`. Answer its one start-up question, and check the order of the build issues in its first report.
6. Watch the dashboard it offers. If you want hourly updates, run `/cng-report` in another session.

If `make start` stops partway through, fix what it reports, and run the command it prints. Its own copy waits in your checkout's git folder, because the lean start has no `make start`.

### If you also have these skills installed globally

In Copilot CLI, nothing to do: the repository's copies win. `copilot skill list --json` shows `"source": "project"` for them.

## Other setups (untested)

<details>
<summary>Claude Code</summary>

- Install the `rubber-duck` and `security-review` agents under `~/.claude/agents/`.
- Remove or rename personal skills with the same names as this repository's; Claude Code prefers personal copies.
- The first unattended start shows a warning that someone must accept by hand.
- In `instructions/build.md`, ask for the `claude` harness.

</details>

<details>
<summary>Linux and WSL</summary>

- Use tmux or herdr.
- On WSL, keep the repository on the Linux filesystem (under `~`, not `/mnt/c`), and run everything on the Linux side.

</details>

## Credits and licence

The skills are from [macromania/canga-skills](https://github.com/macromania/canga-skills) and [mattpocock/skills](https://github.com/mattpocock/skills), both MIT-licensed. They are restored from their sources, not copied here. This repository is [MIT](LICENSE).
