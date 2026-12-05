#!/usr/bin/env python3
"""Real-Time Collaboration Editor — multiple users edit shared
documents together.

Architecture
------------
This module is the **service layer**: pure functions that own the data
and the rules (``load_store`` / ``save_store`` plus document
operations). They raise :class:`CollabError` on bad input, a missing
document or a version conflict instead of printing or exiting, so the
command-line app and the Flask web app (``app.py``) can both use them.

Live updates are **polling-based, not websockets**: the editor page
asks the server for the document every 2 seconds (``GET
/api/doc/<id>``) and shows the newest version. Saves use optimistic
concurrency — a save that is based on an outdated version is refused
with a conflict error, so nobody silently overwrites someone else's
edit.

The ``cmd_*`` functions at the bottom are the thin command-line
wrappers: they turn parsed arguments into service calls and print the
results. ``app.py`` does the same for HTTP requests.

Documents are stored in ``collab.json`` next to this file, each with
a short version history (last 10 versions). Standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime

DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "collab.json")

MAX_HISTORY = 10

SEED_STORE = {
    "documents": [
        {
            "id": 1,
            "title": "Welcome — how this editor works",
            "content": (
                "Welcome to the collaboration editor!\n\n"
                "This document is shared. Open it in two browser tabs "
                "and type in one — the other picks up the change within "
                "a couple of seconds.\n\n"
                "How it works: the page polls the server every 2 seconds "
                "for the latest version (plain HTTP fetch, no websockets). "
                "Saves carry the version you based your edit on; if "
                "someone else saved first, your save is refused with a "
                "conflict instead of overwriting their work.\n\n"
                "Try it: edit this text, press Save, and watch the other "
                "tab update."
            ),
            "version": 1,
            "updated_at": "2026-11-27T11:00:00",
            "updated_by": "system",
            "history": [],
        },
        {
            "id": 2,
            "title": "Team meeting notes",
            "content": (
                "Team meeting notes\n"
                "==================\n\n"
                "- Decide the launch date for the Learning Hub.\n"
                "- Ayesha: finish the Flask tutorial draft.\n"
                "- Bilal: review the transport tracker routes.\n"
            ),
            "version": 1,
            "updated_at": "2026-11-27T11:05:00",
            "updated_by": "system",
            "history": [],
        },
    ]
}


class CollabError(ValueError):
    """Raised when a collab operation is invalid (bad input, missing doc, conflict)."""


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

def load_store() -> dict:
    """Load the whole store from :data:`DATA_FILE`.

    Returns a deep copy of the seed demo data when the file does not
    exist yet, and an empty store when it is corrupted (a warning is
    printed to stderr).
    """
    if not os.path.exists(DATA_FILE):
        return json.loads(json.dumps(SEED_STORE))
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError:
            print(f"Warning: {DATA_FILE} is corrupted; starting with an "
                  "empty store.", file=sys.stderr)
            return {"documents": []}
    if not isinstance(data, dict):
        return {"documents": []}
    return {"documents": data.get("documents", [])}


def save_store(store: dict) -> None:
    """Persist ``store`` to :data:`DATA_FILE` as indented JSON."""
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(store, f, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Pure helpers (no I/O)
# ---------------------------------------------------------------------------

def next_id(documents: list[dict]) -> int:
    """Return the next free document id."""
    return max((d["id"] for d in documents), default=0) + 1


def find_doc(store: dict, doc_id: int) -> dict | None:
    """Return the document with ``doc_id``, or ``None``."""
    for doc in store["documents"]:
        if doc["id"] == doc_id:
            return doc
    return None


def public_doc(doc: dict) -> dict:
    """Return the fields the editor API exposes for ``doc``."""
    return {
        "id": doc["id"],
        "title": doc["title"],
        "content": doc["content"],
        "version": doc["version"],
        "updated_at": doc["updated_at"],
        "updated_by": doc["updated_by"],
    }


def format_doc(doc: dict) -> str:
    """Render one document as a short summary for the command line."""
    return (f"[{doc['id']}] {doc['title']} (v{doc['version']}, "
            f"updated {doc['updated_at']} by {doc['updated_by']})")


# ---------------------------------------------------------------------------
# Service operations
# ---------------------------------------------------------------------------

def create_doc(title: str, content: str = "", author: str = "you") -> dict:
    """Create a document, persist it and return it.

    Raises :class:`CollabError` when the title is blank.
    """
    title = title.strip()
    if not title:
        raise CollabError("Title is required.")
    store = load_store()
    doc = {
        "id": next_id(store["documents"]),
        "title": title,
        "content": content,
        "version": 1,
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "updated_by": author.strip() or "you",
        "history": [],
    }
    store["documents"].append(doc)
    save_store(store)
    return doc


def list_docs() -> list[dict]:
    """Return all documents, most recently updated first."""
    docs = load_store()["documents"]
    return sorted(docs, key=lambda d: (d["updated_at"], d["id"]), reverse=True)


def get_doc(doc_id: int) -> dict:
    """Return a document.

    Raises :class:`CollabError` when the document is missing.
    """
    doc = find_doc(load_store(), doc_id)
    if doc is None:
        raise CollabError(f"No document with id {doc_id}.")
    return doc


def save_doc(doc_id: int, content: str, author: str,
             base_version: int | None = None) -> dict:
    """Save new content for a document and return it.

    The version is bumped and the previous content is kept in the
    version history. When ``base_version`` is given and does not
    match the current version, the save is refused with a conflict
    error — someone else saved first. Raises :class:`CollabError`
    when the document is missing.
    """
    store = load_store()
    doc = find_doc(store, doc_id)
    if doc is None:
        raise CollabError(f"No document with id {doc_id}.")
    if base_version is not None and base_version != doc["version"]:
        raise CollabError(
            f"Conflict: document {doc_id} is now at version "
            f"{doc['version']} (you based your edit on version "
            f"{base_version}). Reload and merge your changes.")
    doc["history"].insert(0, {
        "version": doc["version"],
        "content": doc["content"],
        "updated_at": doc["updated_at"],
        "updated_by": doc["updated_by"],
    })
    doc["history"] = doc["history"][:MAX_HISTORY]
    doc["content"] = content
    doc["version"] += 1
    doc["updated_at"] = datetime.now().isoformat(timespec="seconds")
    doc["updated_by"] = author.strip() or "you"
    save_store(store)
    return doc


def doc_history(doc_id: int) -> list[dict]:
    """Return a document's saved version history, newest first.

    Raises :class:`CollabError` when the document is missing.
    """
    return list(get_doc(doc_id).get("history", []))


def rename_doc(doc_id: int, title: str) -> dict:
    """Rename a document and return it.

    Raises :class:`CollabError` when the document is missing or the
    new title is blank.
    """
    title = title.strip()
    if not title:
        raise CollabError("Title is required.")
    store = load_store()
    doc = find_doc(store, doc_id)
    if doc is None:
        raise CollabError(f"No document with id {doc_id}.")
    doc["title"] = title
    save_store(store)
    return doc


def delete_doc(doc_id: int) -> dict:
    """Delete a document and return it.

    Raises :class:`CollabError` when the document is missing.
    """
    store = load_store()
    doc = find_doc(store, doc_id)
    if doc is None:
        raise CollabError(f"No document with id {doc_id}.")
    store["documents"].remove(doc)
    save_store(store)
    return doc


def collab_stats() -> dict[str, int]:
    """Return ``{"documents", "versions", "words"}``."""
    docs = load_store()["documents"]
    return {
        "documents": len(docs),
        "versions": sum(d["version"] for d in docs),
        "words": sum(len(d["content"].split()) for d in docs),
    }


# ---------------------------------------------------------------------------
# Command-line wrappers (thin: arguments -> service -> printed output)
# ---------------------------------------------------------------------------

def cmd_create(args: argparse.Namespace) -> int:
    """Create a document from parsed CLI arguments."""
    try:
        doc = create_doc(args.title, args.content, args.author)
    except CollabError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Created document [{doc['id']}] {doc['title']!r} (v1).")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    """List documents from parsed CLI arguments."""
    docs = list_docs()
    if not docs:
        print("No documents yet.")
        return 0
    for doc in docs:
        print(format_doc(doc))
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    """Show a document from parsed CLI arguments."""
    try:
        doc = get_doc(args.id)
    except CollabError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(format_doc(doc))
    print("-" * 40)
    print(doc["content"])
    return 0


def cmd_edit(args: argparse.Namespace) -> int:
    """Save new content from parsed CLI arguments."""
    try:
        doc = save_doc(args.id, args.content, args.author, args.base_version)
    except CollabError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Saved document [{doc['id']}] {doc['title']!r} "
          f"(now v{doc['version']}).")
    return 0


def cmd_history(args: argparse.Namespace) -> int:
    """Show a document's history from parsed CLI arguments."""
    try:
        history = doc_history(args.id)
    except CollabError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    if not history:
        print("No earlier versions.")
        return 0
    for snap in history:
        print(f"v{snap['version']} — {snap['updated_at']} by "
              f"{snap['updated_by']} ({len(snap['content'].split())} words)")
    return 0


def cmd_delete(args: argparse.Namespace) -> int:
    """Delete a document from parsed CLI arguments."""
    try:
        doc = delete_doc(args.id)
    except CollabError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Deleted document [{doc['id']}] {doc['title']!r}.")
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    """Show collab stats from parsed CLI arguments."""
    stats = collab_stats()
    print(f"Documents: {stats['documents']} | "
          f"Total versions: {stats['versions']} | "
          f"Total words: {stats['words']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="collab.py",
        description="Real-Time Collaboration Editor — edit shared "
                    "documents together (polling-based live updates).")
    sub = parser.add_subparsers(dest="command", required=True)

    p_create = sub.add_parser("create", help="Create a document.")
    p_create.add_argument("title", help="Document title.")
    p_create.add_argument("--content", default="", help="Initial content.")
    p_create.add_argument("--author", default="you", help="Your name.")
    p_create.set_defaults(func=cmd_create)

    p_list = sub.add_parser("list", help="List documents.")
    p_list.set_defaults(func=cmd_list)

    p_show = sub.add_parser("show", help="Show a document's content.")
    p_show.add_argument("id", type=int, help="Document id.")
    p_show.set_defaults(func=cmd_show)

    p_edit = sub.add_parser("edit", help="Save new content for a document.")
    p_edit.add_argument("id", type=int, help="Document id.")
    p_edit.add_argument("content", help="New content.")
    p_edit.add_argument("--author", default="you", help="Your name.")
    p_edit.add_argument("--base-version", type=int, default=None,
                        help="Version you based the edit on (conflict check).")
    p_edit.set_defaults(func=cmd_edit)

    p_history = sub.add_parser("history", help="Show version history.")
    p_history.add_argument("id", type=int, help="Document id.")
    p_history.set_defaults(func=cmd_history)

    p_delete = sub.add_parser("delete", help="Delete a document.")
    p_delete.add_argument("id", type=int, help="Document id.")
    p_delete.set_defaults(func=cmd_delete)

    p_stats = sub.add_parser("stats", help="Show editor statistics.")
    p_stats.set_defaults(func=cmd_stats)

    return parser


def main(argv: list[str] | None = None) -> int:
    """Entry point for the command-line app."""
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
