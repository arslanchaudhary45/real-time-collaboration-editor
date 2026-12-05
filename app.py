#!/usr/bin/env python3
"""Real-Time Collaboration Editor — web UI (Flask).

Thin routes only: each handler parses and validates its HTTP input,
calls one service function from :mod:`collab`, then renders a page or
redirects. All rules (validation, versioning, conflicts) live in
``collab.py``; nothing about documents is decided here.

Live updates are **polling-based, not websockets**: the editor page
fetches ``/api/doc/<id>`` every 2 seconds and refreshes the text when
another user has saved a newer version.

Run it with:

    pip install -r requirements.txt
    python app.py

Then open http://127.0.0.1:5000 in your browser.
Set the PORT environment variable to use a different port.
The command-line app still works exactly as before:
python3 collab.py --help
"""

from __future__ import annotations

import os
import sys

from flask import (
    Flask,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import collab

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-key")

APP_NAME = "Real-Time Collaboration Editor"
APP_TAGLINE = "Edit shared documents together — live updates via polling"


@app.context_processor
def inject_globals() -> dict:
    """Make the app name and tagline available to every template."""
    return {"app_name": APP_NAME, "app_tagline": APP_TAGLINE}


@app.route("/")
def index() -> str:
    """Dashboard: stats, create form and the document list."""
    docs = collab.list_docs()
    stats = collab.collab_stats()
    return render_template("index.html", docs=docs, stats=stats)


@app.route("/create", methods=["POST"])
def create() -> str:
    """Create a document, then open it in the editor."""
    try:
        doc = collab.create_doc(request.form.get("title", ""),
                                request.form.get("content", ""),
                                request.form.get("author", "you"))
    except collab.CollabError as exc:
        flash(str(exc), "error")
        return redirect(url_for("index"))
    flash(f"Created document [{doc['id']}] {doc['title']!r}.", "success")
    return redirect(url_for("editor", doc_id=doc["id"]))


@app.route("/doc/<int:doc_id>")
def editor(doc_id: int) -> str:
    """Show the editor for one document."""
    try:
        doc = collab.get_doc(doc_id)
        history = collab.doc_history(doc_id)
    except collab.CollabError as exc:
        flash(str(exc), "error")
        return redirect(url_for("index"))
    return render_template("doc.html", doc=doc, history=history)


@app.route("/save/<int:doc_id>", methods=["POST"])
def save(doc_id: int) -> str:
    """Save an edit from the editor form, then stay on the document."""
    try:
        base = request.form.get("base_version", "")
        doc = collab.save_doc(doc_id, request.form.get("content", ""),
                              request.form.get("author", "you"),
                              int(base) if base else None)
    except (collab.CollabError, ValueError) as exc:
        flash(str(exc), "error")
        return redirect(url_for("editor", doc_id=doc_id))
    flash(f"Saved — now version {doc['version']}.", "success")
    return redirect(url_for("editor", doc_id=doc_id))


@app.route("/rename/<int:doc_id>", methods=["POST"])
def rename(doc_id: int) -> str:
    """Rename a document, then stay on it."""
    try:
        doc = collab.rename_doc(doc_id, request.form.get("title", ""))
    except collab.CollabError as exc:
        flash(str(exc), "error")
        return redirect(url_for("editor", doc_id=doc_id))
    flash(f"Renamed to {doc['title']!r}.", "success")
    return redirect(url_for("editor", doc_id=doc_id))


@app.route("/delete/<int:doc_id>", methods=["POST"])
def delete(doc_id: int) -> str:
    """Delete a document, then go back to the list."""
    try:
        doc = collab.delete_doc(doc_id)
    except collab.CollabError as exc:
        flash(str(exc), "error")
        return redirect(url_for("index"))
    flash(f"Deleted document [{doc['id']}] {doc['title']!r}.", "success")
    return redirect(url_for("index"))


@app.route("/api/doc/<int:doc_id>")
def api_doc(doc_id: int):
    """Return the latest version of a document as JSON (polling)."""
    try:
        doc = collab.get_doc(doc_id)
    except collab.CollabError as exc:
        return jsonify({"error": str(exc)}), 404
    return jsonify(collab.public_doc(doc))


@app.route("/api/save/<int:doc_id>", methods=["POST"])
def api_save(doc_id: int):
    """Save an edit sent as JSON (used by the editor's Save button)."""
    data = request.get_json(silent=True) or {}
    try:
        doc = collab.save_doc(doc_id, data.get("content", ""),
                              data.get("author", "you"),
                              data.get("base_version"))
    except collab.CollabError as exc:
        return jsonify({"error": str(exc)}), 409
    return jsonify(collab.public_doc(doc))


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="127.0.0.1", port=port)
