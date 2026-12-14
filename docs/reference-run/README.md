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
