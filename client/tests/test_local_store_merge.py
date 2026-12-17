"""ローカル戦績マージの重複排除テスト。"""
from __future__ import annotations

import sqlite3
import tempfile
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path
from unittest.mock import patch

import pytest

from local_store import LocalStore
from stats_window import _result_symbol, _sync_label, aggregate_by_my_char, compute_summary


@contextmanager
def temporary_store():
    # SQLite's transaction context does not close the connection. Track the
    # real test connections and close them before Windows deletes the DB file;
    # do not rely on GC timing or change the store's transaction behavior.
    connect = LocalStore._connect
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as cleanup:
        def tracked_connect(store):
            conn = connect(store)
            cleanup.callback(conn.close)
            return conn
        with patch.object(LocalStore, "_connect", tracked_connect):
            yield LocalStore(Path(tmp) / "matches.db")


def v2_game() -> dict:
    return dict(my_side="client", winner="guest", host_char=15, guest_char=3,
                host_profile="host", guest_profile="guest", played_at=100,
                client_id="a" * 32, report_version=2, duration_sec=90)


def test_unsent_and_pending_keep_observed_result_in_personal_stats():
    with temporary_store() as store:
        cid = store.record_local(**v2_game())
        row, = store.fetch_all()
        unsent = _sync_label(row)
        assert _result_symbol(row) == "○"
        assert compute_summary([row]).wins == aggregate_by_my_char([row])[0].wins == 1
        store.accept_report(cid, None, "pending", "missing_battle_start")
        store.accept_report(cid, None, "pending")  # An older client omitted the reason.
        row, = store.fetch_all()
        assert _result_symbol(row) == "○" and _sync_label(row) != unsent
        assert row["report_reason"] == "missing_battle_start"
        assert store.pending_report_ids() == [cid] and not store.fetch_unpushed()
        assert compute_summary([row]).wins == aggregate_by_my_char([row])[0].wins == 1


def test_ack_and_delivery_roll_back_together():
    with temporary_store() as store:
        cid = store.record_local(**v2_game())
        with store._connect() as conn:
            conn.execute("""
                CREATE TRIGGER fail_status BEFORE UPDATE OF report_status ON matches
                BEGIN SELECT RAISE(ABORT, 'failed status write'); END
            """)
        with pytest.raises(sqlite3.IntegrityError, match="failed status write"):
            store.accept_report(cid, "b" * 32, "pending", "waiting_for_peer")
        row, = store.fetch_unpushed()
        assert row["id"] == cid and row["server_id"] is None
        assert row["report_status"] == row["report_reason"] == ""


def test_interrupted_v2_ack_is_polled_after_restart_without_reposting():
    with temporary_store() as store:
        cid = store.record_local(**v2_game())
        store.mark_pushed(cid, None)  # Simulate a crash between the old client's two commits.
        legacy = store.record_local(my_side="host", winner="host", host_char=0, guest_char=1,
                                    played_at=500, host_profile="Alice", guest_profile="Bob")
        store.mark_pushed(legacy, None)
        store = LocalStore(store.db_path)
        assert store.pending_report_ids() == [cid] and not store.fetch_unpushed()
        assert compute_summary(store.fetch_all()).wins == 2  # Both v1 and pending v2.


def test_stale_ack_cannot_overwrite_confirmed_state_or_advance_local_clock():
    with temporary_store() as store:
        game = v2_game()
        cid, mid = store.record_local(**game), "b" * 32
        store.accept_report(cid, mid, "pending", "waiting_for_peer")
        store.accept_report(cid, None, "pending", "missing_battle_start")
        assert store.fetch_all()[0]["report_reason"] == "waiting_for_peer"
        store.accept_report(cid, mid, "confirmed")
        store.accept_report(cid, mid, "pending", "waiting_for_peer")
        assert store.fetch_all()[0]["report_reason"] == "awaiting_match"
        assert store.max_server_played_at() == 0
        store.merge_server_rows([{**game, "id": mid, "played_at": 482, "ranked": 1}])
        for status in ("pending", "conflict", "duplicate"):
            store.accept_report(cid, mid, status, "stale")
        store.bind_battle(cid, "c" * 32)
        row, = store.fetch_all()
        assert row["report_status"] == "confirmed" and row["report_reason"] == ""
        assert row["ranked"] == 1 and row["server_id"] == row["battle_id"] == mid
        assert not store.pending_report_ids() and store.max_server_played_at() == 482
        assert compute_summary([row]).wins == aggregate_by_my_char([row])[0].wins == 1


def test_unrecognized_ack_cannot_remove_v2_row_from_queue_or_hide_conflict():
    with temporary_store() as store:
        cid, mid = store.record_local(**v2_game()), "b" * 32
        store.accept_report(cid, None, "unknown")
        assert store.fetch_unpushed_by_id(cid)
        store.accept_report(cid, mid, "conflict", "result_disagreement")
        store.accept_report(cid, mid, "pending", "waiting_for_peer")
        store.accept_report(cid, "c" * 32, "confirmed")
        row, = store.fetch_all()
        assert row["report_status"] == "conflict" and row["report_reason"] == "result_disagreement"
        assert row["server_id"] == mid and _result_symbol(row) == "○"
        assert compute_summary([row]).wins == 1 and not row["ranked"]


def test_early_server_pull_and_late_ack_count_same_game_once_but_keep_rematch():
    with temporary_store() as store:
        game, mid = v2_game(), "b" * 32
        canonical = dict(game, id=mid, ranked=True, played_at=482)
        assert store.merge_server_rows([canonical]) == 1
        cid = store.record_local(**game)
        store.accept_report(cid, mid, "duplicate")
        assert store.merge_server_rows([canonical]) == 0
        # Same profiles, time and result, but no proof it is the same game.
        other = store.record_local(**dict(game, client_id="c" * 32))
        store.accept_report(other, None, "pending", "missing_battle_start")
        rows = store.fetch_all()
        assert len(rows) == compute_summary(rows).wins == 2
        assert {row["id"] for row in rows} == {mid, other}
        assert len(store.query(ranked_only=True)) == 1
        with store._connect() as conn:
            assert conn.execute("SELECT COUNT(*) FROM matches").fetchone()[0] == 3


def test_merge_server_rows_skips_duplicate_after_sync_link():
    with temporary_store() as store:
        played_at = time.time()
        local_id = store.record_local(
            my_side="host",
            winner="host",
            host_char=0,
            guest_char=1,
            host_profile="Alice",
            guest_profile="Bob",
        )
        store.mark_pushed(local_id, "sync-server-id")

        # 同一対戦が host 報告など別 server_id で返っても二重 insert しない
        inserted = store.merge_server_rows(
            [
                {
                    "id": "host-server-id",
                    "played_at": played_at + 2,
                    "winner": "host",
                    "host_char": 0,
                    "guest_char": 1,
                    "host_profile": "Alice",
                    "guest_profile": "Bob",
                    "my_side": "host",
                    "ranked": 0,
                    "source": "host",
                }
            ]
        )
        assert inserted == 0
        rows = store.fetch_all()
        assert len(rows) == 1
        assert rows[0]["host_profile"] == "Alice"
        assert rows[0]["guest_profile"] == "Bob"


def test_record_local_deduplicates_recent_same_match():
    with temporary_store() as store:
        kwargs = dict(
            my_side="host",
            winner="host",
            host_char=0,
            guest_char=1,
            host_profile="Alice",
            guest_profile="Bob",
        )
        first = store.record_local(**kwargs)
        second = store.record_local(**kwargs)
        assert first == second
        assert len(store.fetch_all()) == 1


def test_random_local_record_sync_and_old_server_pull_keep_actual():
    with temporary_store() as store:
        cid, mid = "a" * 32, "b" * 32
        kwargs = dict(my_side="host", winner="host", host_char=0, guest_char=5,
                      host_profile="hp", guest_profile="gp", host_random=True, guest_random=False,
                      client_id=cid, match_id=mid, report_version=2)
        store.record_local(**kwargs)
        store.record_local(**kwargs)
        local = store.fetch_all()[0]
        assert (local["host_char"], local["host_actual_char"], local["host_random"]) == (20, 0, 1)
        remote = dict(id=mid, client_id=cid, report_version=2, played_at=local["played_at"], my_side="host",
                      winner="host", host_char=20, guest_char=5, host_actual_char=0, guest_actual_char=5,
                      host_random=True, guest_random=False)
        assert store.merge_server_rows([remote]) == 0
        assert len(store.fetch_all()) == 1
        assert store.fetch_all()[0]["host_actual_char"] == 0
        # An old server omits the metadata and returns the resolved character.
        old = {k: v for k, v in remote.items() if not k.endswith(("_random", "_actual_char"))}
        old["host_char"] = 0
        store.merge_server_rows([old])
        assert store.fetch_all()[0]["host_char"] == 20
        assert store.fetch_all()[0]["host_actual_char"] == 0
        # An explicit server decision overrides provisional local evidence.
        store.merge_server_rows([{**remote, "host_char": 0, "host_random": False}])
        assert store.fetch_all()[0]["host_char"] == 0
        assert store.fetch_all()[0]["host_random"] == 0


def test_random_download_into_empty_store_and_legacy_unknown_metadata():
    with temporary_store() as store:
        rows = [dict(id="b"*32, report_version=2, played_at=1, my_side="guest", winner="host",
                     host_char=20, guest_char=5, host_actual_char=0, guest_actual_char=5,
                     host_random=True, guest_random=None),
                dict(id="c"*32, report_version=2, played_at=2, my_side="host", winner="guest",
                     host_char=0, guest_char=5)]
        assert store.merge_server_rows(rows) == 2
        store = LocalStore(store.db_path)  # Schema migration is repeatable.
        by_id = {r["server_id"]: r for r in store.fetch_all()}
        assert by_id["b"*32]["host_char"] == 20
        assert by_id["b"*32]["host_actual_char"] == 0
        assert by_id["c"*32]["host_random"] is None
        assert by_id["c"*32]["host_actual_char"] is None


def test_merge_server_rows_links_local_by_profile_not_winner_only():
    """winner だけ一致する別対戦に誤リンクしない。"""
    with temporary_store() as store:
        t0 = time.time()
        bob_id = store.record_local(
            my_side="host",
            winner="host",
            host_char=0,
            guest_char=1,
            host_profile="Alice",
            guest_profile="Bob",
        )
        store.record_local(
            my_side="host",
            winner="host",
            host_char=0,
            guest_char=2,
            host_profile="Alice",
            guest_profile="Carol",
        )
        inserted = store.merge_server_rows(
            [
                {
                    "id": "server-bob",
                    "played_at": t0 + 5,
                    "winner": "host",
                    "host_char": 0,
                    "guest_char": 1,
                    "host_profile": "Alice",
                    "guest_profile": "Bob",
                    "my_side": "host",
                    "ranked": 0,
                    "source": "host",
                }
            ]
        )
        assert inserted == 0
        rows = {r["guest_profile"]: r for r in store.fetch_all()}
        assert rows["Bob"]["server_id"] == "server-bob"
        assert rows["Bob"]["id"] == bob_id
        assert rows["Carol"]["server_id"] is None
