# Reference-run recordings

The recordings of the reference run arrive here after the run, in one folder per stage:

- `1-map-charted/`
- `2-build-issues-ready/`
- `3-baseline-merged/`
- `4-built/`

Each folder holds:

- `summary.md`: start and end times, AI spend, and what merged;
- `transcripts/`: every session, rendered and cleaned by `tools/demo/render_transcripts.py`;
- `screenshots/`;
- for the build stages, cng-orchestrate's decision log, its human checklist, and cng-report's hourly reports.

## Rendering transcripts (for the author)

1. Put every private name that must not be published in `.git/canga-demo-redact`, one per line: private
   repository names, work account names, and anything else. The file lives inside the git folder, so no
   branch can commit it. The script refuses to run while it finds no names, unless you pass `--no-redact`.
2. Render each session's log:

        python3 tools/demo/render_transcripts.py --out docs/reference-run/<stage>/transcripts \
            ~/.copilot/session-state/<session-id>/events.jsonl

3. Read every transcript before you commit it. The script removes your home folder path, tokens, e-mail
   addresses and the listed names, and cuts long tool output short. It can't recognise everything private.
