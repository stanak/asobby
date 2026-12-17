"""Regression: 6m22s skew, wrong-game promotion, retries and shared identities."""
import asyncio
from datetime import datetime, timedelta, timezone
from uuid import uuid4
import time
import os

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

import db
os.environ.setdefault("ASOBBY_HOSTCHECK", "off")
import main
import match_identity as identity


@pytest_asyncio.fixture(autouse=True)
async def database(tmp_path, monkeypatch):
    engine = db.init_engine(f"sqlite+aiosqlite:///{tmp_path / 'identity.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(db.Base.metadata.create_all)
    async with db.session() as s:
        s.add_all([db.User(id=uid, name=uid, rank="hard") for uid in ("host", "guest", "other")])
        await s.commit()
    main.RECORDS.clear()
    main.RANKED_SESSIONS.clear()
    monkeypatch.setattr(main, "SESSION_SECRET", "test-match-identity")
    now = [datetime(2026, 9, 19, 4, 30, tzinfo=timezone.utc)]
    monkeypatch.setattr(db, "utcnow", lambda: now[0])
    yield now
    main.RECORDS.clear()
    await db.dispose()


async def pair(now, *, rank="hard", guest_first=False):
    ids = {"host": uuid4().hex, "guest": uuid4().hex}
    matches = []
    for side in (("guest", "host") if guest_first else ("host", "guest")):
        matches.append(await identity.announce(
            user_id=side, client_id=ids[side], side=side, post_id="post",
            host_user_id="host", guest_user_id="guest", host_profile="hp", guest_profile="gp", match_rank=rank))
    assert matches[0] == matches[1]
    return ids, matches[0]


def result(now, *, skew=0, winner="host", duration=120):
    return dict(winner=winner, host_char=0, guest_char=5, host_profile="hp", guest_profile="gp",
                played_at=now[0].timestamp() + skew, duration_sec=duration,
                host_wins=2 if winner == "host" else 1, guest_wins=1 if winner == "host" else 2)


async def submit(ids, mid, side, payload):
    return await identity.submit(user_id=side, client_id=ids[side], match_id=mid, side=side, payload=payload)


async def matches():
    async with db.session() as s:
        return list((await s.scalars(select(db.Match).order_by(db.Match.played_at))).all())


@pytest.mark.asyncio
@pytest.mark.parametrize("new_side", ["host", "guest"])
@pytest.mark.parametrize("guest_first", [False, True])
async def test_random_mixed_clients_rate_random_once_keep_actual_and_search(database, new_side, guest_first):
    async with db.session() as s, s.begin():
        for uid in ("host", "guest"):
            (await s.get(db.User, uid)).rank = "ph"
    ids, mid = await pair(database, rank="ph", guest_first=guest_first)
    database[0] += timedelta(seconds=120)
    payloads = {side: result(database) for side in ("host", "guest")}
    payloads[new_side].update(host_random=True, guest_random=False)
    for side in (("guest", "host") if guest_first else ("host", "guest")):
        reply = await submit(ids, mid, side, payloads[side])
    assert reply["ranked"] and reply["newly_recorded"]
    match = (await matches())[0]
    assert (match.host_char, match.guest_char, match.host_actual_char, match.guest_actual_char) == (20, 5, 0, 5)
    assert match.host_random is True and match.guest_random is False
    async with db.session() as s:
        rows = (await s.scalars(select(db.UserCharRating).where(db.UserCharRating.user_id == "host"))).all()
        before = {r.char_id: (r.ts_mu, r.ts_sigma) for r in rows}
    assert len(before) == 21 and before[20][0] > db.DEFAULT_TS_MU
    assert before[0][0] == db.DEFAULT_TS_MU
    for side in ("host", "guest"):
        # Even a modified optional flag on retry must not reclassify/re-rate.
        reply = await submit(ids, mid, side, {**payloads[side], "host_random": False})
        assert reply["duplicate"]
    async with db.session() as s:
        rows = (await s.scalars(select(db.UserCharRating).where(db.UserCharRating.user_id == "host"))).all()
    assert {r.char_id: (r.ts_mu, r.ts_sigma) for r in rows} == before
    assert (await matches())[0].host_char == 20
    filename = main.build_replay_filename(match)
    assert "Reimu" in filename and "Random" not in filename
    await db.insert_replay(mid, filename, b"random replay")
    for a, b in ((0, None), (20, None), (0, 5), (5, 0), (20, 5), (5, 20)):
        found = await db.search_replay_matches(char1=a, char2=b)
        assert [r[0].id for r in found] == [mid]
    assert await db.search_replay_matches(char1=1) == []
    async with AsyncClient(transport=ASGITransport(app=main.app), base_url="https://test") as c:
        for character in (0, 20):
            reply = await c.get("/replays/search", params={"char1": character})
            assert reply.status_code == 200 and reply.json()["total"] == 1
            replay = reply.json()["replays"][0]
            assert replay["host_char"] == 20 and replay["host_actual_char"] == 0
    item = main._match_to_stats_item(match, "host", True)
    assert item["host_char"] == 20 and item["host_actual_char"] == 0 and item["host_random"] is True


@pytest.mark.asyncio
async def test_random_does_not_hide_real_character_disagreement(database):
    ids, mid = await pair(database)
    database[0] += timedelta(seconds=120)
    await submit(ids, mid, "host", {**result(database), "host_random": True})
    reply = await submit(ids, mid, "guest", {**result(database), "host_char": 1, "host_random": True})
    assert reply["status"] == "conflict" and not await matches()


@pytest.mark.asyncio
async def test_own_selection_takes_precedence_over_peer_observation(database):
    ids, mid = await pair(database)
    database[0] += timedelta(seconds=120)
    await submit(ids, mid, "host", {**result(database), "host_random": False, "guest_random": False})
    await submit(ids, mid, "guest", {**result(database), "host_random": True, "guest_random": True})
    match = (await matches())[0]
    assert (match.host_char, match.guest_char) == (0, 20)
    assert (match.host_random, match.guest_random) == (False, True)


@pytest.mark.asyncio
async def test_random_flags_survive_guest_report_and_host_batch_sync(database):
    ids, mid = await pair(database)
    database[0] += timedelta(seconds=120)
    async with AsyncClient(transport=ASGITransport(app=main.app), base_url="https://test") as c:
        def auth(side):
            return {"Authorization": "Bearer " + main.make_session_token({"id": side, "name": side}, 1)}
        data = {**result(database), "report_version": 2, "client_id": ids["guest"], "match_id": mid,
                "host_random": None, "guest_random": True}
        reply = await c.post("/matches/report", json=data, headers=auth("guest"))
        assert reply.status_code == 200 and reply.json()["status"] == "pending", reply.text
        batch = {**result(database), "report_version": 2, "client_id": ids["host"], "match_id": mid,
                 "my_side": "host", "my_char": 0, "opp_char": 5, "my_profile": "hp", "opp_profile": "gp",
                 "host_random": True, "guest_random": None}
        reply = await c.post("/matches/sync", json={"matches": [batch]}, headers=auth("host"))
        assert reply.status_code == 200 and reply.json()["results"][0]["status"] == "imported", reply.text
        reports = await c.get("/matches/reports", headers=auth("guest"))
        item = reports.json()["reports"][0]["match"]
        assert (item["host_char"], item["guest_char"]) == (20, 20)
        assert (item["host_actual_char"], item["guest_actual_char"]) == (0, 5)
        bad = await c.post("/matches/report", json={**data, "host_random": "true"}, headers=auth("guest"))
        assert bad.status_code == 422
        bad = await c.post("/matches/report", json={**data, "report_version": 1}, headers=auth("guest"))
        assert bad.status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize("guest_first", [False, True])
async def test_clock_skew_never_creates_duplicate_or_rewrites_previous(database, guest_first):
    now = database
    for game in range(5):
        ids, mid = await pair(now, guest_first=guest_first)
        now[0] += timedelta(seconds=120)
        winner = "host" if game in (0, 3) else "guest"
        order = ("guest", "host") if guest_first else ("host", "guest")
        first = await submit(ids, mid, order[0], result(now, skew=-382 if order[0] == "host" else 0, winner=winner))
        assert first["status"] == "pending"
        second = await submit(ids, mid, order[1], result(now, skew=-382 if order[1] == "host" else 0, winner=winner))
        assert second["newly_recorded"] and second["ranked"]
        now[0] += timedelta(seconds=8)
    stored = await matches()
    assert len(stored) == 5
    assert all((b.played_at - a.played_at).total_seconds() == 128 for a, b in zip(stored, stored[1:]))


@pytest.mark.asyncio
async def test_short_real_games_same_winner_are_not_deduplicated(database):
    now = database
    for _ in range(2):
        ids, mid = await pair(now)
        now[0] += timedelta(seconds=8)
        for side in ("host", "guest"):
            await submit(ids, mid, side, result(now, duration=8))
    assert len(await matches()) == 2


@pytest.mark.asyncio
async def test_retry_and_changed_retry_do_not_change_confirmed_match(database):
    ids, mid = await pair(database)
    database[0] += timedelta(seconds=120)
    payload = result(database)
    for side in ("host", "guest"):
        await submit(ids, mid, side, payload)
    before = (await matches())[0]
    for _ in range(3):
        reply = await submit(ids, mid, "host", payload)
        assert reply["duplicate"] and not reply["newly_recorded"]
    conflict = await submit(ids, mid, "host", result(database, winner="guest"))
    assert conflict["status"] == "conflict"
    after = await matches()
    assert len(after) == 1 and after[0].winner == "host" and after[0].played_at == before.played_at


@pytest.mark.asyncio
async def test_disagreement_is_not_a_ranked_match(database):
    ids, mid = await pair(database)
    database[0] += timedelta(seconds=120)
    await submit(ids, mid, "host", result(database))
    reply = await submit(ids, mid, "guest", result(database, winner="guest"))
    assert reply["status"] == "conflict"
    assert await matches() == []
    async with db.session() as s:
        assert not (await s.get(db.User, "host")).rank_locked
        assert len((await s.scalars(select(db.MatchReport))).all()) == 2


@pytest.mark.asyncio
async def test_delayed_sync_preserves_battle_time_and_reuses_report_id(database):
    ids, mid = await pair(database)
    database[0] += timedelta(seconds=120)
    end = database[0]
    payload = result(database, skew=3600)
    database[0] += timedelta(days=1)
    for side in ("host", "guest"):
        await submit(ids, mid, side, payload)
    assert identity.utc((await matches())[0].played_at) == end


@pytest.mark.asyncio
async def test_result_cannot_claim_someone_elses_id(database):
    ids, mid = await pair(database)
    with pytest.raises(ValueError):
        await submit(ids, uuid4().hex, "host", result(database))
    reply = await identity.submit(user_id="other", client_id=ids["host"], match_id=mid, side="host", payload=result(database))
    assert reply["status"] == "pending" and reply["match_id"] is None
    assert not await matches()


@pytest.mark.asyncio
async def test_closed_or_old_start_is_not_joined(database):
    hc, gc = uuid4().hex, uuid4().hex
    args = dict(post_id="post", host_user_id="host", guest_user_id="guest", host_profile="hp", guest_profile="gp")
    hm = await identity.announce(user_id="host", client_id=hc, side="host", **args)
    await identity.announce(user_id="host", client_id=hc, side="host", ended=True, **args)
    gm = await identity.announce(user_id="guest", client_id=gc, side="guest", **args)
    assert hm != gm
    assert await identity.announce(user_id="host", client_id=hc, side="host", **args) == hm
    database[0] += timedelta(seconds=11)
    hm2 = await identity.announce(user_id="host", client_id=uuid4().hex, side="host", **args)
    assert hm2 != gm


@pytest.mark.asyncio
async def test_ph_rating_applied_once_in_same_transaction(database):
    async with db.session() as s:
        for uid in ("host", "guest"):
            (await s.get(db.User, uid)).rank = "ph"
        await s.commit()
    ids, mid = await pair(database, rank="ph")
    database[0] += timedelta(seconds=120)
    payload = result(database)
    await submit(ids, mid, "host", payload)
    assert await db.get_char_rating("host", 0) is None
    await submit(ids, mid, "guest", payload)
    rating = await db.get_char_rating("host", 0)
    assert rating[0] > db.DEFAULT_TS_MU
    for side in ("host", "guest"):
        await submit(ids, mid, side, payload)
    assert await db.get_char_rating("host", 0) == rating


@pytest.mark.asyncio
async def test_legacy_wrong_promotion_and_timestamp_overwrite_are_disabled(database):
    now = database[0]
    old_id = await db.insert_match_result(None, "guest", "", "", "guest", host_profile="hp", guest_profile="gp", source="guest", played_at=now-timedelta(seconds=150))
    found = await db.find_recent_guest_reported_match("guest", winner="guest", host_profile="hp", guest_profile="gp", played_at=now-timedelta(seconds=382))
    assert found is None
    await db.promote_guest_match(old_id, host_user_id="host", host_ip="", winner="guest", host_char=0, guest_char=5,
                                host_profile="hp", guest_profile="gp", ranked=False, played_at=now-timedelta(seconds=382))
    assert identity.utc((await db.get_match_by_id(old_id)).played_at) == now-timedelta(seconds=150)


@pytest.mark.asyncio
async def test_live_clock_guard_cannot_be_bypassed_by_legacy_sync(database):
    payload = result(database, skew=-382)
    held = await main._legacy_clock_guard("host", "host", payload)
    assert held["status"] == "pending"
    token = main.make_session_token({"id": "host", "name": "host"}, 1)
    async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as client:
        response = await client.post("/matches/sync", headers={"Authorization": f"Bearer {token}"}, json={"matches": [{
            "client_id": uuid4().hex, "played_at": payload["played_at"], "my_side": "host", "winner": "host",
            "my_profile": "hp", "opp_profile": "gp", "my_char": 0, "opp_char": 5,
        }]})
    assert response.status_code == 200, response.text
    assert response.json()["results"][0]["status"] == "pending"
    assert await matches() == []


@pytest.mark.asyncio
@pytest.mark.parametrize("guest_first", [False, True])
async def test_api_start_report_sync_status_and_replay_use_same_id(database, guest_first):
    post = main.Post(id="f"*32, addr="1.2.3.4:10800", post_type="ranked", rank="hard",
                     net_status=main.NET_BATTLE, guest_connected=True, updated_at=time.time(), created_at=time.time())
    main.RECORDS[post.id] = main.PostRecord(post, "owner", "1.2.3.4", owner_user_id="host", guest_user_id="guest",
                                          guest_ip="127.0.0.1", guest_rank="hard", guest_identity_confirmed=True,
                                          host_profile="hp", guest_profile="gp")
    headers = {uid: {"Authorization": "Bearer " + main.make_session_token({"id": uid, "name": uid}, 1)} for uid in ("host", "guest", "other")}
    ids = {uid: uuid4().hex for uid in ("host", "guest")}
    order = ("guest", "host") if guest_first else ("host", "guest")
    async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as client:
        mids = []
        for side in order:
            r = await client.post("/matches/presence", headers=headers[side], json={
                "client_id": ids[side], "post_id": post.id if side == "host" else "",
                "my_side": "host" if side == "host" else "client", "host_profile": "hp", "guest_profile": "gp",
            })
            assert r.status_code == 200, r.text
            mids.append(r.json()["match_id"])
        assert mids[0] == mids[1] and mids[0]
        mid = mids[0]
        database[0] += timedelta(seconds=120)
        for side in order:
            payload = {**result(database, skew=-382 if side == "host" else 0), "report_version": 2, "client_id": ids[side], "match_id": mid}
            if side == "host":
                payload.update(id=post.id, owner_token="owner")
            r = await client.post("/posts/result" if side == "host" else "/matches/report", headers=headers[side], json=payload)
            assert r.status_code == 200, r.text
        assert r.json()["recorded"] and r.json()["ranked"]
        assert r.json()["ranked_session"]["games"] == 1
        # Same report in a later batch (including duplicate batch entries).
        item = {"client_id": ids["host"], "match_id": mid, "report_version": 2, "duration_sec": 120,
                "played_at": database[0].timestamp() - 382, "my_side": "host", "winner": "host",
                "my_char": 0, "opp_char": 5, "my_profile": "hp", "opp_profile": "gp", "host_wins": 2, "guest_wins": 1}
        r = await client.post("/matches/sync", headers=headers["host"], json={"matches": [item, item]})
        assert r.status_code == 200, r.text
        assert [v["status"] for v in r.json()["results"]] == ["duplicate", "duplicate"]
        assert len(await matches()) == 1
        status = await client.get("/matches/reports", headers=headers["host"], params={"client_id": ids["host"]})
        report = status.json()["reports"][0]
        assert report["status"] == "confirmed" and report["match"]["id"] == mid
        assert report["match"]["played_at"] != item["played_at"]
        private = await client.get("/matches/reports", headers=headers["other"], params={"client_id": ids["host"]})
        assert private.json()["reports"] == []
        denied = await client.post("/replays/upload", headers=headers["other"], params={"match_id": mid}, content=b"not-a-participant")
        assert denied.status_code == 403
        replay = await client.post("/replays/upload", headers=headers["host"], params={"client_id": ids["host"], "battle_ts": item["played_at"]}, content=b"test-replay")
        assert replay.json()["stored"] is True
        assert await db.replay_count_for_match(mid) == 1


@pytest.mark.asyncio
async def test_delayed_start_uses_elapsed_duration_not_wall_clock(database):
    args = dict(post_id="p", host_user_id="host", guest_user_id="guest", host_profile="hp", guest_profile="gp")
    host = await identity.announce(user_id="host", client_id="a"*32, side="host", **args)
    database[0] += timedelta(seconds=20)
    guest = await identity.announce(user_id="guest", client_id="b"*32, side="guest", start_age_sec=20, **args)
    assert guest == host


def auth_headers(uid):
    token = main.make_session_token({"id": uid, "name": uid}, 1)
    return {"Authorization": "Bearer " + token}


@pytest.mark.asyncio
@pytest.mark.parametrize("previous", ["disconnected", "new_ip", "ip_guess", "guest_first_ip"])
async def test_current_guest_can_pair_despite_previous_or_inferred_identity(database, previous):
    post = main.Post(addr="1.2.3.4:10800", net_status=main.NET_BATTLE,
                     guest_connected=True, guest_user_id="other")
    rec = main.PostRecord(post, "owner", "1.2.3.4", owner_user_id="host",
                          guest_user_id="other", guest_ip="5.6.7.8", guest_identity_confirmed=True)
    main.RECORDS[post.id] = rec
    if previous in ("disconnected", "new_ip"):
        main._clear_guest_connection_display(rec)
        if previous == "new_ip":
            await main.apply_guest_probe(rec, bytes([8]) + bytes(6) + bytes([42, 48, 6, 7, 8, 9]))
    else:
        rec.guest_identity_confirmed = False
    order = ["host", "guest"]
    if previous == "guest_first_ip":
        # Before the host heartbeat only the guest's IP is known.
        rec.guest_ip = "127.0.0.1"
        order.reverse()
    ids = {side: uuid4().hex for side in order}
    async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as client:
        mids = []
        for side in order:
            r = await client.post("/matches/presence", headers=auth_headers(side), json={
                "client_id": ids[side], "post_id": post.id if side == "host" else "",
                "my_side": "host" if side == "host" else "client", "host_profile": "hp", "guest_profile": "gp",
            })
            assert r.status_code == 200, r.text
            mids.append(r.json()["match_id"])
        assert mids[0] and mids[0] == mids[1]
        database[0] += timedelta(seconds=120)
        for side in order:
            await submit(ids, mids[0], side, result(database))
        match, = await matches()
        assert (match.host_user_id, match.guest_user_id) == ("host", "guest")


@pytest.mark.asyncio
@pytest.mark.parametrize("confirmed", [True, False])
async def test_host_only_waits_for_authenticated_peer_not_ip_guess(database, confirmed):
    post = main.Post(net_status=main.NET_BATTLE, guest_connected=True, guest_user_id="guest")
    main.RECORDS[post.id] = main.PostRecord(
        post, "owner", "1.2.3.4", owner_user_id="host", guest_user_id="guest",
        guest_ip="5.6.7.8", guest_identity_confirmed=confirmed, host_profile="hp", guest_profile="gp")
    cid = uuid4().hex
    async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as client:
        r = await client.post("/matches/presence", headers=auth_headers("host"), json={
            "client_id": cid, "post_id": post.id, "my_side": "host", "host_profile": "hp", "guest_profile": "gp",
        })
        database[0] += timedelta(seconds=120)
        reply = await submit({"host": cid}, r.json()["match_id"], "host", result(database))
        if confirmed:
            assert reply["reason"] == "missing_peer_start" and not await matches()
        else:
            match, = await matches()
            assert match.guest_user_id is None and not match.ranked


@pytest.mark.asyncio
@pytest.mark.parametrize("via_sync", [False, True])
@pytest.mark.parametrize("situation", ["late", "ended", "wrong_id", "old_report", "changed_players", "too_late", "wrong_side"])
async def test_start_after_result_requires_matching_evidence(database, via_sync, situation):
    cid = uuid4().hex
    mid = uuid4().hex if situation == "wrong_id" else ""
    headers = auth_headers("guest")
    data = dict(result(database, duration=15), client_id=cid, report_version=2, match_id=mid)
    async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as client:
        if via_sync:
            data.update(my_side="client", my_char=5, opp_char=0, my_profile="gp", opp_profile="hp")
            r = await client.post("/matches/sync", headers=headers, json={"matches": [data]})
            report = r.json()["results"][0]
        else:
            r = await client.post("/matches/report", headers=headers, json=data)
            report = r.json()
        assert report["reason"] == "missing_battle_start" and not await matches()
        if situation == "old_report":
            database[0] += timedelta(days=1)
        for _ in range(2):
            r = await client.post("/matches/presence", headers=headers, json={
                "client_id": cid, "my_side": "host" if situation == "wrong_side" else "client",
                "host_profile": "hp", "guest_profile": "other" if situation == "changed_players" else "gp",
                "start_age_sec": 31 if situation == "too_late" else 14.9, "ended": situation == "ended",
            })
            assert r.status_code == 200, r.text
        status = await client.get("/matches/reports", headers=headers)
        report, = status.json()["reports"]
        if situation == "late":
            match, = await matches()
            assert report["status"] == "confirmed" and report["match"]["id"] == match.id
            assert match.host_user_id is None and match.guest_user_id == "guest" and not match.ranked
        else:
            assert report["status"] == "pending" and not await matches()


@pytest.mark.asyncio
async def test_single_asobby_player_can_record_casual(database):
    cid = uuid4().hex
    mid = await identity.announce(user_id="guest", client_id=cid, side="guest", guest_user_id="guest", host_profile="hp", guest_profile="gp")
    database[0] += timedelta(seconds=120)
    reply = await identity.submit(user_id="guest", client_id=cid, match_id=mid, side="guest", payload=result(database))
    assert reply["recorded"] and not reply["ranked"]


@pytest.mark.asyncio
async def test_next_start_does_not_accept_previous_games_late_report(database):
    first_ids, first_mid = await pair(database)
    database[0] += timedelta(seconds=120)
    old_payload = result(database)
    second_ids, second_mid = await pair(database)
    assert first_mid != second_mid
    for side in ("host", "guest"):
        await submit(first_ids, first_mid, side, old_payload)
    database[0] += timedelta(seconds=120)
    for side in ("host", "guest"):
        await submit(second_ids, second_mid, side, result(database, winner="guest"))
    assert [m.winner for m in await matches()] == ["host", "guest"]


@pytest.mark.asyncio
async def test_ranked_limit_with_reversed_delayed_results(database):
    games = []
    for _ in range(6):
        ids, mid = await pair(database)
        database[0] += timedelta(seconds=120)
        games.append((ids, mid, result(database)))
    for ids, mid, payload in reversed(games):
        for side in ("host", "guest"):
            await submit(ids, mid, side, payload)
    assert len(await matches()) == 6
    assert sum(m.ranked for m in await matches()) == 5


@pytest.mark.asyncio
async def test_bulk_sync_yields_to_live_start_and_uses_receipt_time(database, monkeypatch):
    """A start already waiting for row 1 must run before row 2, with no clock drift."""
    waiting = asyncio.Event()
    first = asyncio.Event()
    events = []

    class MeasuredLock(asyncio.Lock):
        async def acquire(self):
            if self.locked():
                waiting.set()
            return await super().acquire()

    monkeypatch.setattr(main, "MATCH_WRITE_LOCK", MeasuredLock())
    original_submit = main._submit_identified_result
    original_announce = identity.announce

    async def submit_row(*args, **kwargs):
        events.append("sync")
        if not first.is_set():
            first.set()
            await asyncio.wait_for(waiting.wait(), timeout=5)
            database[0] += timedelta(seconds=12)
        return await original_submit(*args, **kwargs)

    async def announce(*args, **kwargs):
        events.append("start")
        return await original_announce(*args, **kwargs)

    monkeypatch.setattr(main, "_submit_identified_result", submit_row)
    monkeypatch.setattr(identity, "announce", announce)
    received = database[0]
    cid = uuid4().hex
    headers = {uid: {"Authorization": "Bearer " + main.make_session_token({"id": uid, "name": uid}, 1)}
               for uid in ("guest", "other")}
    rows = [dict(report_version=2, client_id=uuid4().hex, my_side="guest", winner="guest",
                 played_at=received.timestamp()-36000-i*120, duration_sec=90) for i in range(2)]
    async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as client:
        batch = asyncio.create_task(client.post("/matches/sync", headers=headers["other"], json={"matches": rows}))
        await asyncio.wait_for(first.wait(), timeout=5)
        start = await client.post("/matches/presence", headers=headers["guest"], json={
            "client_id": cid, "my_side": "client", "start_age_sec": 12,
        })
        replies = (await batch).json()["results"]
        assert [r["reason"] for r in replies] == ["missing_battle_start"] * 2
        assert events == ["sync", "start", "sync"]
        assert start.json()["match_id"]
        async with db.session() as s:
            ticket = await s.get(db.BattleTicket, ("guest", cid))
            assert identity.utc(ticket.started_at) == received - timedelta(seconds=12)
        result = await client.post("/matches/report", headers=headers["guest"], json={
            "client_id": cid, "report_version": 2, "winner": "guest", "duration_sec": 24,
        })
        assert result.json()["recorded"]
        assert len(await matches()) == 1


@pytest.mark.asyncio
async def test_old_unconfirmed_reports_count_only_in_personal_statistics(database):
    endpoint = "/stats/me/unconfirmed"
    cid = uuid4().hex
    data = dict(result(database, winner="guest", skew=-38519), host_random=True,
                client_id=cid, report_version=2, my_side="client", my_char=5, opp_char=0,
                my_profile="gp", opp_profile="hp")
    async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as c:
        assert (await c.get(endpoint)).status_code == 401
        h = auth_headers("guest")
        for _ in range(2):
            reply = await c.post("/matches/sync", headers=h, json={"matches": [data]})
            assert reply.json()["results"][0]["reason"] == "missing_battle_start"
        assert (await c.get(endpoint, headers=auth_headers("other"))).json()["reports"] == []
        page = await c.get(endpoint, headers=h)
        assert page.headers["Cache-Control"] == "private, no-store"
        row, = page.json()["reports"]
        assert (row["status"], row["reason"], row["client_id"]) == ("pending", "missing_battle_start", cid)
        assert (row["host_char"], row["guest_char"], row["my_side"], row["winner"]) == (20, 5, "client", "guest")
        assert (row["host_profile"], row["guest_profile"]) == ("hp", "gp")
        assert (row["host_wins"], row["guest_wins"]) == (1, 2)
        assert row["received_at"] - row["client_played_at"] == 38519
        history = (await c.get("/stats/me/matches", headers=h)).json()
        assert not history["matches"]
        assert history["user_id"] == page.json()["user_id"] == "guest"
        assert row["match_id"] is None
        response = await c.get("/stats/me", headers=h)
        assert response.headers["Cache-Control"] == "private, no-store"
        stats = response.json()
        assert stats["total"]["wins"] == stats["total"]["games"] == 1
        assert stats["recent"]["30"]["win_rate"] == 1
        assert stats["by_my_char"][0]["char"] == 5
        assert stats["by_opp_char"][0]["char"] == 20
        assert stats["by_opp_profile"][0]["profile"] == "hp"
        assert stats["ranked"]["total"]["games"] == 0
        assert (await c.get("/stats/me", headers=auth_headers("other"))).json()["total"]["games"] == 0
        assert not await matches()


@pytest.mark.asyncio
async def test_private_report_paging_and_payload_allowlist(database):
    endpoint = "/stats/me/unconfirmed"
    async with db.session() as s, s.begin():
        for i in range(5):
            s.add(db.MatchReport(user_id="guest", client_id=f"{i:032x}", received_at=database[0],
                                 status="conflict" if i == 0 else "pending", side="guest",
                                 payload={"my_profile": "gp", "opp_profile": "hp", "my_char": 3, "opp_char": 5,
                                          "owner_token": "private-secret", "debug": "private-secret"},
                                 conflict_payload={"host_profile": "private-secret"}))
    async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as c:
        h = auth_headers("guest")
        assert (await c.get(endpoint, headers=h, params={"before": "invalid"})).status_code == 422
        ids = []
        params = {"limit": 2}
        for _ in range(3):
            page = await c.get(endpoint, headers=h, params=params)
            assert "private-secret" not in page.text
            for row in page.json()["reports"]:
                assert (row["host_profile"], row["guest_profile"], row["host_char"], row["guest_char"]) == ("hp", "gp", 5, 3)
                assert row["winner"] is None and row["client_played_at"] is None
                ids.append(int(row["client_id"], 16))
            params["before"] = page.json()["next_cursor"]
        assert not params["before"]
        assert ids == [4, 3, 2, 1, 0]
        assert row["status"] == "conflict"


@pytest.mark.asyncio
async def test_only_pending_side_shown_until_both_reports_agree(database):
    ids, mid = await pair(database)
    database[0] += timedelta(seconds=120)
    await submit(ids, mid, "guest", result(database))
    async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as c:
        async def pending(uid):
            return (await c.get("/stats/me/unconfirmed", headers=auth_headers(uid))).json()["reports"]
        assert not await pending("host")
        assert (await pending("guest"))[0]["match_id"] == mid
        async def counts(uid):
            data = (await c.get("/stats/me", headers=auth_headers(uid))).json()
            return data["total"]["games"], data["ranked"]["total"]["games"]
        assert await counts("guest") == (1, 0)
        assert await counts("host") == (0, 0)
        await submit(ids, mid, "host", result(database))
        assert await counts("guest") == (1, 1)
        assert await counts("host") == (1, 1)
        assert not await pending("guest")
        assert not await pending("host")
        assert len(await matches()) == 1


@pytest.mark.asyncio
async def test_independent_v2_writes_and_exclusive_legacy_fallback(database, monkeypatch):
    monkeypatch.setattr(db, "supports_match_row_locks", lambda: True)
    monkeypatch.setattr(main, "MATCH_WRITE_LOCK", asyncio.Lock())
    finished = []

    async def enter(name, *users):
        async with main._match_write(name, *users):
            finished.append(name)

    async with main._match_write("sync", "host"):
        same = asyncio.create_task(enter("same", "guest", "host"))
        await asyncio.wait_for(enter("independent", "other"), timeout=1)
        legacy = asyncio.create_task(enter("legacy"))
        await asyncio.sleep(0)
        assert finished == ["independent"]
    await asyncio.wait_for(asyncio.gather(same, legacy), timeout=1)
    assert finished == ["independent", "same", "legacy"]

    async with main._match_write("legacy"):
        queued = asyncio.create_task(enter("queued", "other"))
        await asyncio.sleep(0)
        assert not queued.done()
    await asyncio.wait_for(queued, timeout=1)


@pytest.mark.asyncio
async def test_cancelled_pair_wait_does_not_leak_first_lock(database, monkeypatch):
    monkeypatch.setattr(db, "supports_match_row_locks", lambda: True)
    monkeypatch.setattr(main, "MATCH_WRITE_LOCK", asyncio.Lock())

    async def write(*participants):
        async with main._match_write("presence", *participants):
            pass

    async with main._match_write("report", "z"):
        pair = asyncio.create_task(write("z", "a"))
        await asyncio.sleep(0)
        assert not pair.done()
        pair.cancel()
        with pytest.raises(asyncio.CancelledError):
            await pair
        await asyncio.wait_for(write("a"), timeout=1)
    await asyncio.wait_for(write(), timeout=1)


@pytest.mark.asyncio
async def test_private_conflict_counts_each_players_own_result_once_without_rating(database):
    ids, mid = await pair(database)
    database[0] += timedelta(seconds=120)
    await submit(ids, mid, "host", result(database, winner="host"))
    await submit(ids, mid, "guest", result(database, winner="guest"))
    async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as c:
        for uid in ("host", "guest"):
            stats = (await c.get("/stats/me", headers=auth_headers(uid))).json()
            assert stats["total"]["games"] == stats["total"]["wins"] == 1
            assert stats["ranked"]["total"]["games"] == 0
            assert stats["by_opp_profile"][0]["profile"] == ("gp" if uid == "host" else "hp")
        assert not await matches()


@pytest.mark.asyncio
async def test_private_history_includes_older_games_and_deduplicates_by_match_id(database):
    now = database[0]
    async with db.session() as s, s.begin():
        for i in range(1001):
            s.add(db.Match(id=f"{i:032x}", host_user_id="host", winner="host",
                           host_char=5, guest_char=1, guest_profile="gp",
                           played_at=now - timedelta(seconds=i+1)))
        for i, mid in enumerate((f"{0:032x}", None)):
            s.add(db.MatchReport(
                user_id="host", client_id=uuid4().hex, match_id=mid, received_at=now,
                status="pending", side="host", client_played_at=now,
                payload=dict(result(database, winner="guest"), host_char=5, guest_char=1)))
    async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as c:
        stats = (await c.get("/stats/me", headers=auth_headers("host"))).json()
        assert stats["total"]["games"] == 1002
        assert stats["total"]["wins"] == 1001
        assert stats["recent"]["30"]["wins"] == 29
        assert stats["by_my_char"][0]["games"] == 1002
        assert stats["by_opp_profile"][0]["games"] == 1002
        assert stats["ranked"]["total"]["games"] == 0
