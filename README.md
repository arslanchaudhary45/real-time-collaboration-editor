# Real-Time Collaboration Editor

Allow multiple users to edit shared documents together — open a
document in two browser tabs and edits saved in one appear in the
other within a couple of seconds.

**Polling, not websockets:** live updates are implemented with plain
HTTP fetch polling — the editor page asks the server for the document
every 2 seconds (`GET /api/doc/<id>`) and refreshes the text when a
newer version exists. Saves use optimistic concurrency: each save
carries the version it was based on, and a save based on an outdated
version is refused with a conflict instead of silently overwriting
someone else's work. Every save also keeps the previous version in a
short version history (last 10).

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Web app

```bash
python app.py
# open http://127.0.0.1:5000 (or set PORT=5001 python app.py)
```

The dashboard lists the shared documents; the editor page shows the
version, the polling status, a save button (plain form or
save-without-reload via the JSON API), rename, and the version
history. It ships with two demo documents so the page is not empty on
first run.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

## Architecture

- `collab.py` — service layer: documents in `collab.json` with
  versions and history, optimistic-concurrency saves, stats; thin
  `cmd_*` CLI wrappers on top.
- `app.py` — Flask app: thin routes that call the service functions,
  plus the `/api/doc/<id>` polling endpoint and `/api/save/<id>`.
- `templates/` — Jinja templates (`base.html`, `index.html`, `doc.html`).
- `static/` — shared `style.css` and `app.js`.
- `tests/test_collab.py` — pytest unit tests for the service layer.

## CLI

```bash
python3 collab.py --help
python3 collab.py create "Team meeting notes" --content "Agenda:" --author Ayesha
python3 collab.py list
python3 collab.py show 1
python3 collab.py edit 1 "New content" --author Bilal --base-version 1
python3 collab.py history 1
python3 collab.py delete 1
python3 collab.py stats
```
