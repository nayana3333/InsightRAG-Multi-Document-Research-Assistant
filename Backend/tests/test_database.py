import sqlite3

import pytest

import database


def make_user(email="a@example.com"):
    return database.create_user(email, "Ada", "hash")


def make_workspace(owner_id, chat_id="chat_1"):
    database.create_workspace(owner_id, chat_id, "first.pdf")
    database.create_document(
        owner_id, chat_id, f"doc_{chat_id}", "first.pdf", f"doc_{chat_id}.pdf", f"hash_{chat_id}", 10, 1
    )


def test_emails_are_unique_case_insensitively():
    make_user("Ada@Example.com")
    with pytest.raises(sqlite3.IntegrityError):
        make_user("ada@example.com")
    assert database.get_user_by_email("ADA@example.com")["name"] == "Ada"


def test_tenants_cannot_see_each_others_data():
    alice, bob = make_user("alice@example.com"), make_user("bob@example.com")
    make_workspace(alice["id"])
    database.append_messages(alice["id"], "chat_1", [("human", "q", None), ("ai", "a", [{"id": 1}])])
    assert database.get_conversation(bob["id"], "chat_1") is None
    assert database.list_conversations(bob["id"]) == []
    assert database.get_messages(bob["id"], "chat_1") == []
    assert database.list_documents(bob["id"], "chat_1") == []
    assert database.delete_conversation(bob["id"], "chat_1") is False
    with pytest.raises(LookupError):
        database.append_messages(bob["id"], "chat_1", [("human", "x", None)])
    with pytest.raises(LookupError):
        database.create_document(bob["id"], "chat_1", "doc_x", "x.pdf", "x.pdf", "h", 1, 1)


def test_question_and_answer_are_stored_together_with_sources():
    user = make_user()
    make_workspace(user["id"])
    database.append_messages(
        user["id"], "chat_1", [("human", "Why?", None), ("ai", "Because. [Source 1]", [{"id": 1, "page": 2}])]
    )
    messages = database.get_messages(user["id"], "chat_1")
    assert [m["type"] for m in messages] == ["human", "ai"]
    assert messages[1]["sources"] == [{"id": 1, "page": 2}]
    summary = database.list_conversations(user["id"])[0]
    assert summary["messageCount"] == 2 and summary["lastMessage"] == "Because. [Source 1]"
    assert summary["documentCount"] == 1


def test_duplicate_content_is_rejected_per_workspace():
    user = make_user()
    make_workspace(user["id"])
    assert database.document_hash_exists(user["id"], "chat_1", "hash_chat_1")
    with pytest.raises(sqlite3.IntegrityError):
        database.create_document(user["id"], "chat_1", "doc_2", "copy.pdf", "doc_2.pdf", "hash_chat_1", 10, 1)


def test_deleting_a_workspace_cascades():
    user = make_user()
    make_workspace(user["id"])
    database.append_messages(user["id"], "chat_1", [("human", "q", None)])
    database.save_evaluation(user["id"], "chat_1", {"retrievalHitRate": 1})
    assert database.delete_conversation(user["id"], "chat_1") is True
    with database.connect() as connection:
        for table in ("documents", "messages", "evaluation_runs"):
            assert connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


def test_evaluations_round_trip_newest_first():
    user = make_user()
    make_workspace(user["id"])
    database.save_evaluation(user["id"], "chat_1", {"retrievalHitRate": 0.5})
    database.save_evaluation(user["id"], "chat_1", {"retrievalHitRate": 1.0})
    runs = database.list_evaluations(user["id"])
    assert [run["retrievalHitRate"] for run in runs] == [1.0, 0.5]


def test_database_reports_readiness():
    assert database.database_is_ready() is True
