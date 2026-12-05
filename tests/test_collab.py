"""Unit tests for the Real-Time Collaboration Editor service layer.

Run from the project folder with:

    pip install -r requirements-dev.txt
    pytest

Tests use a temporary data file (``collab.DATA_FILE`` is pointed at
``tmp_path``), so they never touch the real ``collab.json``.
"""

from __future__ import annotations

import json

import pytest

import collab


@pytest.fixture(autouse=True)
def isolated_data_file(tmp_path, monkeypatch):
    """Point the service at a fresh empty temporary data file per test."""
    data_file = tmp_path / "collab.json"
    data_file.write_text('{"documents": []}', encoding="utf-8")
    monkeypatch.setattr(collab, "DATA_FILE", str(data_file))


def test_seed_store_present_when_no_file(tmp_path, monkeypatch):
    """The editor ships with two demo documents."""
    monkeypatch.setattr(collab, "DATA_FILE", str(tmp_path / "missing.json"))
    store = collab.load_store()
    assert len(store["documents"]) == 2
    assert store["documents"][0]["title"].startswith("Welcome")


def test_create_doc_defaults():
    """A new document starts at version 1 with no history."""
    doc = collab.create_doc("Notes", "Hello world", "Ayesha")
    assert doc["id"] == 1
    assert doc["version"] == 1
    assert doc["updated_by"] == "Ayesha"
    assert doc["history"] == []


def test_create_doc_rejects_blank_title():
    """A blank title is refused."""
    with pytest.raises(collab.CollabError, match="Title is required"):
        collab.create_doc("   ")


def test_list_docs_most_recent_first():
    """The most recently updated document comes first."""
    collab.create_doc("First", "one")
    second = collab.create_doc("Second", "two")
    collab.save_doc(second["id"], "two edited", "you")
    assert [d["title"] for d in collab.list_docs()] == ["Second", "First"]


def test_get_doc_and_missing_raises():
    """Getting a document works; a missing id is an error."""
    doc = collab.create_doc("Notes", "content")
    assert collab.get_doc(doc["id"])["title"] == "Notes"
    with pytest.raises(collab.CollabError, match="No document with id 9"):
        collab.get_doc(9)


def test_save_doc_bumps_version_and_keeps_history():
    """Saving bumps the version and archives the old content."""
    doc = collab.create_doc("Notes", "v1 text", "Ayesha")
    saved = collab.save_doc(doc["id"], "v2 text", "Bilal")
    assert saved["version"] == 2
    assert saved["content"] == "v2 text"
    assert saved["updated_by"] == "Bilal"
    history = collab.doc_history(doc["id"])
    assert len(history) == 1
    assert history[0]["version"] == 1
    assert history[0]["content"] == "v1 text"


def test_save_doc_conflict_on_stale_base_version():
    """A save based on an old version is refused, not overwritten."""
    doc = collab.create_doc("Notes", "v1", "Ayesha")
    collab.save_doc(doc["id"], "v2", "Bilal")
    with pytest.raises(collab.CollabError, match="Conflict"):
        collab.save_doc(doc["id"], "stale edit", "Sara", base_version=1)
    # The current content is untouched.
    assert collab.get_doc(doc["id"])["content"] == "v2"


def test_save_doc_matching_base_version_succeeds():
    """A save based on the current version goes through."""
    doc = collab.create_doc("Notes", "v1", "Ayesha")
    saved = collab.save_doc(doc["id"], "v2", "Bilal", base_version=1)
    assert saved["version"] == 2


def test_save_doc_missing_raises():
    """Saving a missing document is an error."""
    with pytest.raises(collab.CollabError, match="No document with id 9"):
        collab.save_doc(9, "text", "you")


def test_history_capped_at_ten():
    """Only the last 10 versions are kept."""
    doc = collab.create_doc("Notes", "v1", "you")
    for i in range(12):
        collab.save_doc(doc["id"], f"v{i + 2}", "you")
    assert len(collab.doc_history(doc["id"])) == 10


def test_rename_doc():
    """Renaming changes the title; blank titles and missing docs fail."""
    doc = collab.create_doc("Old", "text")
    renamed = collab.rename_doc(doc["id"], "New")
    assert renamed["title"] == "New"
    with pytest.raises(collab.CollabError, match="Title is required"):
        collab.rename_doc(doc["id"], "  ")
    with pytest.raises(collab.CollabError, match="No document with id 9"):
        collab.rename_doc(9, "New")


def test_delete_doc():
    """Deleting removes the document; a missing id is an error."""
    doc = collab.create_doc("Gone", "text")
    deleted = collab.delete_doc(doc["id"])
    assert deleted["title"] == "Gone"
    assert collab.load_store()["documents"] == []
    with pytest.raises(collab.CollabError, match="No document with id 1"):
        collab.delete_doc(1)


def test_public_doc_exposes_only_public_fields():
    """The API view hides the version history."""
    doc = collab.create_doc("Notes", "text")
    collab.save_doc(doc["id"], "more text", "you")
    public = collab.public_doc(collab.get_doc(doc["id"]))
    assert public["version"] == 2
    assert "history" not in public


def test_collab_stats_counts():
    """Stats count documents, versions and words."""
    stats = collab.collab_stats()
    assert stats == {"documents": 0, "versions": 0, "words": 0}
    doc = collab.create_doc("Notes", "one two three")
    collab.save_doc(doc["id"], "one two", "you")
    stats = collab.collab_stats()
    assert stats["documents"] == 1
    assert stats["versions"] == 2
    assert stats["words"] == 2


def test_load_store_survives_corrupted_file(tmp_path, monkeypatch):
    """A corrupted collab.json starts empty instead of crashing."""
    bad_file = tmp_path / "collab.json"
    bad_file.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(collab, "DATA_FILE", str(bad_file))
    assert collab.load_store() == {"documents": []}


def test_save_and_load_round_trip():
    """Saved data loads back exactly."""
    collab.create_doc("Round trip", "content")
    stored = json.loads(open(collab.DATA_FILE, encoding="utf-8").read())
    assert stored["documents"][0]["title"] == "Round trip"
    assert collab.load_store()["documents"][0]["title"] == "Round trip"
