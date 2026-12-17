"""Exercise the real detector state machine without a game, network or user files."""
import asyncio
import sys
from collections import defaultdict
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import httpx
import pytest

from detect_api import CharacterSelection, DetectionState

if sys.platform == "win32":
    import controller
else:
    # Exercise the real controller without loading the Win32 process bindings.
    with patch.dict(sys.modules, {
        "hisoutensoku_memory": SimpleNamespace(read_detection_state=None),
        "tool_manager": SimpleNamespace(ToolManager=None, ToolState=None),
    }):
        import controller


@pytest.fixture
def detector(monkeypatch):
    clocks = [1000.0, 50.0]
    monkeypatch.setattr(controller, "time", SimpleNamespace(time=lambda: clocks[0], monotonic=lambda: clocks[1]))
    ctrl = controller.Controller.__new__(controller.Controller)
    ctrl._stable_counts = defaultdict(int)
    for name in ("_detect_pause_until", "_battle_start_ts", "_last_ko_played_at", "_last_keepalive_ts"):
        setattr(ctrl, name, 0.0)
    for name in ("_round_battle_engaged", "_close_pending", "_result_reported", "_replay_pending"):
        setattr(ctrl, name, False)
    ctrl._round_char_ids = (None, None)
    ctrl._random_selection = controller.RandomSelectionTracker()
    ctrl._battle_random_choices = (None, None)
    ctrl._last_ko_fingerprint = ""
    ctrl._pending_local_match = None
    ctrl._battle_identity = None
    ctrl._last_recorded_battle = ""
    ctrl._battle_identity_profiles = ("", "", "")
    ctrl.has_active_post = lambda: False
    ctrl.is_logged_in = lambda: False
    ctrl._reset_session_score = lambda: None
    ctrl._build_match_status = lambda *a, **kw: ""
    ctrl._update_tray_ui_state = lambda **kw: None
    ctrl._handle_session_score = lambda payload: None
    ctrl._schedule_replay_upload = AsyncMock()
    ctrl._handle_ranked_session_info = Mock()
    ctrl.local_store = SimpleNamespace(bind_battle=Mock())
    ctrl.api = SimpleNamespace(announce_net_battle=AsyncMock(return_value={}))
    ctrl.log_sink = Mock()
    events = []

    def tick(*, mode="battle", left=1, right=1, chars=(0, 5), stages=(3, 3), side="host"):
        st = DetectionState(alive=True, mode=mode, port=None, giuroll=True, autopunch=False,
                            lprof="hp", rprof="gp", lchar_id=0, rchar_id=5,
                            lchar_name="Reimu", rchar_name="Youmu", net_side=side,
                            btl_mode=5 if max(left, right) >= 2 else 2, lwin=left, rwin=right,
                            character_selection=CharacterSelection(100, *stages, *chars) if mode == "charsel" else None)
        action = ctrl.on_detect(st, my_ip="")
        if ctrl._pending_local_match:
            events.append(ctrl._pending_local_match)
            ctrl._pending_local_match = None
        clocks[0] += .05
        clocks[1] += .05
        return action

    return ctrl, clocks, tick, events


@pytest.mark.asyncio
async def test_detector_keeps_id_through_rollback_and_rotates_only_for_next_game(detector):
    ctrl, clocks, tick, events = detector
    # Attaching to an already ended game cannot allocate a second identity.
    for _ in range(15):
        tick(left=2)
    assert ctrl._battle_identity is None and not events
    tick(mode="charsel", chars=(20, 5), stages=(1, 1))
    tick(mode="charsel", chars=(20, 5))
    for _ in range(20):
        tick()
    original = ctrl._battle_identity.client_id
    tick(left=2)
    tick(mode="charsel")  # one sample of scene flicker
    for _ in range(160):
        tick()
    clocks[0] -= 382  # Wall-clock correction must not change the identity/duration.
    tick(left=1, right=2)
    assert len(events) == 1 and events[0]["client_id"] == original
    assert events[0]["host_char"] == 0 and events[0]["host_random"] is True
    assert ctrl._battle_identity.client_id == original
    tick(mode="charsel", stages=(1, 1))
    for _ in range(12):
        tick(mode="charsel")
    assert ctrl._battle_identity is None
    for _ in range(20):
        tick()
    tick(left=2)
    assert len(events) == 2 and events[1]["client_id"] != original
    assert events[1]["host_random"] is False
    assert events[1]["duration_sec"] < 2


@pytest.mark.asyncio
async def test_unlinked_rematch_retries_with_its_own_id_before_ko(detector):
    ctrl, clocks, tick, events = detector
    ctrl.is_logged_in = lambda: True
    announce = ctrl.api.announce_net_battle

    async def respond(**fields):
        if fields["start_age_sec"] >= 10 and not fields["ended"]:
            return {"match_id": fields["client_id"]}
        return {}

    announce.side_effect = respond
    for _ in range(2):
        for frame in range(300):
            tick(side="client")
            if frame == 40:
                clocks[0] -= 382  # wall-clock changes must not postpone retries
            await asyncio.sleep(0)
        tick(side="client", left=2)
        tick(side="client", left=2)
        for _ in range(12):
            tick(side="client", mode="charsel")
        await asyncio.sleep(0)
        result = events[-1]
        assert result["match_id"] == result["client_id"]
        requests = [call.kwargs for call in announce.await_args_list]
        assert all(request["client_id"] == result["client_id"] for request in requests)
        assert [request["ended"] for request in requests] == [False] * 6 + [True]
        announce.reset_mock()
    assert events[0]["client_id"] != events[1]["client_id"]


@pytest.mark.asyncio
async def test_login_during_battle_preserves_start_age_and_avoids_overlapping_requests(detector):
    ctrl, clocks, tick, events = detector
    for _ in range(40):
        tick()
    original = ctrl._battle_identity
    ctrl.is_logged_in = lambda: True
    announce = ctrl.api.announce_net_battle
    release = asyncio.Event()

    async def delayed_response(**fields):
        await release.wait()
        return {}

    announce.side_effect = delayed_response
    for _ in range(80):
        tick()
        await asyncio.sleep(0)
    assert announce.await_count == 1
    assert announce.await_args.kwargs["client_id"] == original.client_id
    assert 1.8 < announce.await_args.kwargs["start_age_sec"] < 2.1
    release.set()
    await asyncio.sleep(0)
    tick()
    await asyncio.sleep(0)
    assert announce.await_count == 2
    assert announce.await_args.kwargs["start_age_sec"] > 5
    tick(left=2)
    clocks[1] += 5
    tick()
    await asyncio.sleep(0)
    assert announce.await_count == 2  # rollback cannot reopen the finished game
    assert events[0]["client_id"] == original.client_id


@pytest.mark.parametrize("my_side, my_char, opp_char", [("host", 0, 5), ("client", 5, 0), ("guest", 5, 0)])
def test_batch_sync_sends_actual_ids_not_random_category(my_side, my_char, opp_char):
    ctrl = controller.Controller.__new__(controller.Controller)
    row = dict(id="a"*32, battle_id="b"*32, played_at=1, report_version=2, duration_sec=120,
               my_side=my_side, winner="host", host_char=20, guest_char=5,
               host_actual_char=0, guest_actual_char=5, host_random=1, guest_random=0)
    payload = ctrl._sync_payload_from_row(row)
    assert (payload["my_char"], payload["opp_char"]) == (my_char, opp_char)
    assert payload["host_random"] is True and payload["guest_random"] is False
    assert row["host_char"] == 20  # No mutation of local history.


@pytest.mark.asyncio
async def test_sync_timeout_preserves_unacknowledged_rows_and_logs_only_path(detector, tmp_path):
    ctrl, _, _, _ = detector
    ctrl.local_store = controller.LocalStore(tmp_path / "matches.db")
    ctrl._stats_sync_running = False
    ctrl._pull_server_matches = AsyncMock(return_value=0)
    ctrl.api.fetch_match_reports = AsyncMock(return_value={"reports": []})
    ctrl.api.session_token = "test"
    batch_size = controller.STATS_PUSH_BATCH
    ids = []
    for i in range(batch_size + 1):
        ids.append(ctrl.local_store.record_local(
            my_side="client", winner="guest", host_char=15, guest_char=3,
            host_profile="hp", guest_profile="gp", played_at=100+i*180,
            duration_sec=90, report_version=2, client_id=f"{i:032x}",
        ))
    sent = []

    async def respond(rows):
        sent.append([r["client_id"] for r in rows])
        if len(sent) == 2:
            raise httpx.ReadTimeout("", request=httpx.Request(
                "POST", "https://test.invalid/matches/sync?private=hidden",
                headers={"Authorization": "Bearer hidden"}))
        return {"results": [dict(client_id=r["client_id"], status="pending", reason="missing_battle_start")
                            for r in rows]}

    ctrl.api.sync_matches = AsyncMock(side_effect=respond)
    await ctrl._sync_stats_once()
    assert sent == [ids[:-1], ids[-1:]]
    assert [r["id"] for r in ctrl.local_store.fetch_unpushed()] == ids[-1:]
    assert set(ctrl.local_store.pending_report_ids()) == set(ids[:-1])
    assert "missing_battle_start" in str(ctrl.log_sink.call_args_list)
    assert "ReadTimeout POST /matches/sync" in str(ctrl.log_sink.call_args)
    assert "hidden" not in str(ctrl.log_sink.call_args_list)
    assert await ctrl._sync_stats_impl() == (0, 0)
    assert sent[-1] == ids[-1:]
    assert not ctrl.local_store.fetch_unpushed()
    assert set(ctrl.local_store.pending_report_ids()) == set(ids)


@pytest.mark.asyncio
async def test_failed_start_recovers_in_window_and_backs_off_afterwards(detector):
    ctrl, clocks, tick, _ = detector
    ctrl.is_logged_in = lambda: True
    announce = ctrl.api.announce_net_battle
    announce.side_effect = httpx.ReadTimeout("", request=httpx.Request("POST", "https://test.invalid/matches/presence"))
    for _ in range(20):
        tick(side="client")
        await asyncio.sleep(0)
    assert "ReadTimeout POST /matches/presence" in str(ctrl.log_sink.call_args)
    first = ctrl._battle_identity
    clocks[1] += 10
    tick(side="client")
    await asyncio.sleep(0)
    assert announce.await_count == 2
    assert announce.await_args.kwargs["client_id"] == first.client_id
    clocks[1] += 18
    tick(side="client")
    await asyncio.sleep(0)
    assert announce.await_count == 3
    clocks[1] += 3
    tick(side="client")
    await asyncio.sleep(0)
    assert announce.await_count == 3  # the 30s window is over
    announce.side_effect = None
    announce.return_value = {"match_id": "d"*32}
    clocks[1] += 18
    tick(side="client")
    await ctrl._battle_presence_task
    assert announce.await_count == 4
    assert first.match_id == "d"*32
    assert announce.await_args.kwargs["start_age_sec"] > 30  # never fake a new start


@pytest.mark.asyncio
async def test_delivery_survives_history_and_status_outage(detector, tmp_path):
    ctrl, _, _, _ = detector
    ctrl.local_store = controller.LocalStore(tmp_path / "outbox.db")
    ctrl._stats_sync_running = False
    ctrl.api.session_token = "test"
    ctrl.api.fetch_my_matches = AsyncMock(side_effect=httpx.ReadTimeout("history"))
    ctrl.api.fetch_match_reports = AsyncMock(side_effect=httpx.ReadTimeout("poll"))
    for cid in ("a"*32, "b"*32):
        ctrl.local_store.record_local(
            my_side="client", winner="guest", host_char=15, guest_char=3,
            host_profile="hp", guest_profile="gp", played_at=100,
            duration_sec=90, report_version=2, client_id=cid,
        )
    ctrl.local_store.accept_report("a"*32, None, "pending")
    ctrl.api.sync_matches = AsyncMock(return_value={"results": [
        {"client_id": "b"*32, "status": "pending", "reason": "missing_battle_start"}]})
    await ctrl._sync_stats_once()
    ctrl.api.sync_matches.assert_awaited_once()
    ctrl.api.fetch_my_matches.assert_awaited_once()
    ctrl.api.fetch_match_reports.assert_awaited_once()
    assert not ctrl._stats_sync_running
    assert not ctrl.local_store.fetch_unpushed()
    assert any(r["id"] == "b"*32 and r["report_reason"] == "missing_battle_start"
               for r in ctrl.local_store.fetch_all())


@pytest.mark.asyncio
async def test_poll_is_bounded_and_manual_checks_all(detector):
    ctrl, _, _, _ = detector
    ids = [f"{n:032x}" for n in range(123)]
    ctrl.local_store.pending_report_ids = Mock(return_value=ids)
    ctrl.api.session_token = "test"
    ctrl.api.fetch_match_reports = AsyncMock(return_value={"reports": []})
    for _ in range(3):
        await ctrl._poll_reports("test", manual=False)
    calls = ctrl.api.fetch_match_reports.await_args_list
    assert len(calls) == 3 and all(len(c.args[0]) <= 50 for c in calls)
    assert {cid for c in calls for cid in c.args[0]} == set(ids)
    ctrl.api.fetch_match_reports.reset_mock()
    await ctrl._poll_reports("test", manual=True)
    assert [cid for c in ctrl.api.fetch_match_reports.await_args_list for cid in c.args[0]] == ids


@pytest.mark.asyncio
async def test_guest_result_and_sqlite_share_one_observation(detector):
    ctrl, _, tick, events = detector
    ctrl.is_logged_in = lambda: True
    for _ in range(16):
        tick(side="client")
    action = tick(side="client", right=2)
    assert action.type == "guest_result"
    assert action.payload == events[0]
    assert tick(side="client", left=2) is None
    assert len(events) == 1
    await ctrl._battle_presence_task


@pytest.mark.asyncio
async def test_detector_keeps_sampling_during_network_stall(detector, monkeypatch):
    ctrl, _, _, _ = detector
    ctrl._stop = asyncio.Event()
    ctrl._track_detect_error = ctrl._log_detect_snapshot = ctrl._sync_tools_from_detection = Mock()
    ctrl.api.myip = AsyncMock(side_effect=asyncio.Event().wait)
    st = SimpleNamespace(alive=True, exe_path="", detect_error=None)
    monkeypatch.setattr(controller, "read_detection_state", lambda: st)
    monkeypatch.setattr(controller, "DETECT_INTERVAL_SEC", 0.001)
    observed = []

    def observe(state, *, my_ip):
        observed.append(my_ip)
        if len(observed) == 4:
            ctrl._stop.set()

    ctrl.on_detect = observe
    await asyncio.wait_for(ctrl.detector_loop(), timeout=1)
    assert observed == [""] * 4
    ctrl.api.myip.assert_awaited_once()
