"""Force starts to commit between participant discovery and row locking."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import select

import db
import match_identity as identity


@pytest_asyncio.fixture
async def clock(tmp_path, monkeypatch):
    engine = db.init_engine(f"sqlite+aiosqlite:///{tmp_path / 'races.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(db.Base.metadata.create_all)
    async with db.session() as s, s.begin():
        s.add_all(db.User(id=uid, rank="hard") for uid in ("host", "guest"))
    now = [datetime(2026, 12, 17, tzinfo=timezone.utc)]
    monkeypatch.setattr(db, "utcnow", lambda: now[0])
    yield now
    await db.dispose()


def result():
    return dict(winner="guest", host_profile="hp", guest_profile="gp", duration_sec=15,
                host_char=0, guest_char=5, host_wins=1, guest_wins=2)


def start(cid, **fields):
    return identity.announce(user_id="host", side="host", client_id=cid, host_user_id="host",
                             host_profile="hp", guest_profile="gp", start_age_sec=15, **fields)


def report(cid, *, side="host", mid="", **updates):
    return identity.submit(user_id="host", side=side, client_id=cid, match_id=mid,
                           payload={**result(), **updates})


@pytest.mark.asyncio
@pytest.mark.parametrize("peer_joins", [False, True])
async def test_rechecks_start_and_locks_all_players_before_deciding(clock, monkeypatch, peer_joins):
    cid = uuid4().hex
    if peer_joins:
        await start(cid, post_id="post", match_rank="hard")

    original = identity.lock_users
    calls = []

    async def interleave(s, user_ids):
        calls.append(user_ids)
        if len(calls) == 1:
            # A different worker commits the start before our lock is granted.
            if peer_joins:
                guest_cid = uuid4().hex
                mid = await identity.announce(user_id="guest", side="guest", client_id=guest_cid,
                    post_id="post", host_user_id="host", guest_user_id="guest", match_rank="hard",
                    host_profile="hp", guest_profile="gp", start_age_sec=15)
                await identity.submit(user_id="guest", side="guest", client_id=guest_cid,
                                      match_id=mid, payload=result())
            else:
                await start(cid)
        return await original(s, user_ids)

    monkeypatch.setattr(identity, "lock_users", interleave)
    reply = await report(cid)
    assert reply["newly_recorded"] and reply["ranked"] == peer_joins
    assert calls[-1] == (["guest", "host"] if peer_joins else ["host"])
    assert (await report(cid))["duplicate"]
    async with db.session() as s:
        match, = (await s.scalars(select(db.Match))).all()
        assert match.ranked == peer_joins


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["same", "changed", "wrong_side", "foreign_id", "old", "closed"])
async def test_retry_cannot_bypass_original_missing_start_evidence(clock, case):
    cid = uuid4().hex
    received = clock[0]
    first = await report(cid, side="guest" if case == "wrong_side" else "host",
                         mid=uuid4().hex if case == "foreign_id" else "")
    assert first["reason"] == "missing_battle_start"
    clock[0] += timedelta(hours=10) if case == "old" else timedelta(seconds=1)
    if case == "changed":
        changed = await report(cid, winner="host")
        assert changed["status"] == "conflict"
    mid = await start(cid)
    if case == "closed":
        await start(cid, ended=True)
    early = await identity.early_result("host", cid, "host", mid)
    assert (early is not None) == (case == "same")
    for _ in range(2):
        retry = await report(cid)  # Retry without a server match ID.
        assert retry["recorded"] == (case == "same")
    async with db.session() as s:
        saved = await s.get(db.MatchReport, ("host", cid))
        assert identity.utc(saved.received_at) == received
        assert saved.payload["winner"] == "guest"
        assert saved.match_id == (mid if case == "same" else None)
        assert (await s.get(db.Match, mid) is not None) == (case == "same")
        if case == "changed":
            assert saved.conflict_payload["winner"] == "host"
