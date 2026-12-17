from __future__ import annotations

import asyncio
import base64
import bisect
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import sqlite3
import struct
import tempfile
import threading
import time
import socket
from collections import deque
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, Literal, Optional
from uuid import uuid4
from weakref import WeakValueDictionary
from urllib.parse import quote, urlencode, urlparse

import httpx
import trueskill
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import load_only

import db
import match_identity
import player_profiles
import geoip
import post_redis
import client_release
import integrations
from lobby_order import post_sort_key
import chat_sync
import udp_lobby
import udp_probe
from probe_transport import close_transports

ALLOWED_STREAM_DOMAINS = {
    "youtube.com",
    "www.youtube.com",
    "youtu.be",
    "twitch.tv",
    "www.twitch.tv",
    "nicovideo.jp",
    "www.nicovideo.jp",
    "nico.ms",
}

# クライアントは 5 秒間隔でハートビートを送る。TTL はその 4 倍で
# 一時的なネットワーク断や GC 停止では投稿が消えないようにする。
POST_TTL_SEC = 20
# 対戦中 (ゲスト接続済み) はデプロイ中のハートビート途切れでも復元できるよう長めに保持
POST_BATTLE_TTL_SEC = 600
CLEANUP_INTERVAL_SEC = 5
# 全募集を 1 周プローブする目標時間 (件数に応じて tick 間隔を自動調整)
GUEST_PROBE_ROUND_SEC = float(os.environ.get("ASOBBY_GUEST_PROBE_ROUND_SEC", "10"))
GUEST_PROBE_MIN_TICK_SEC = float(os.environ.get("ASOBBY_GUEST_PROBE_MIN_TICK_SEC", "0.4"))
GUEST_PROBE_TIMEOUT_SEC = float(os.environ.get("ASOBBY_GUEST_PROBE_TIMEOUT_SEC", "0.35"))
SSE_PING_INTERVAL_SEC = 15

VISITOR_COOKIE = "asobby_visitor"
PRESENCE_TTL_SEC = 90.0
_VISITOR_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{8,64}$")
PRESENCE_LOCAL: dict[str, float] = {}
_PRESENCE_LOCK = threading.Lock()

# ランクマッチ: 昇降格判定に必要な最低試合数
RANKED_EVAL_MIN_GAMES = 50
# 昇降格判定に使う直近ランクマ対戦数
RANKED_EVAL_WINDOW = 50
# 1 セッション (同一ペア) でランクマ扱いになるのは最初の 5 戦まで
RANKED_SESSION_MAX_GAMES = 5
# この分数以上空くと別セッション (sync 遅延時の streak 判定)
RANKED_SESSION_GAP_MINUTES = 30

# 管理者 (お知らせ管理などを許可する Discord ユーザー ID、カンマ区切り)
ADMIN_USER_IDS: set[str] = {
    s.strip()
    for s in os.environ.get("ASOBBY_ADMIN_USER_IDS", "").split(",")
    if s.strip()
}

# クライアント最低バージョンゲート。
# ASOBBY_MIN_CLIENT_VERSION 未設定ならゲート無効。
# ASOBBY_MIN_CLIENT_ENFORCE_AT (ISO 8601, 例 "2026-09-01T00:00:00+09:00") を過ぎると
# 旧クライアントの募集作成を 426 で拒否する。未設定なら警告のみで拒否しない。
MIN_CLIENT_VERSION = os.environ.get("ASOBBY_MIN_CLIENT_VERSION", "").strip()
MIN_CLIENT_ENFORCE_AT = os.environ.get("ASOBBY_MIN_CLIENT_ENFORCE_AT", "").strip()
FEEDBACK_WEBHOOK_URL = os.environ.get("ASOBBY_FEEDBACK_WEBHOOK_URL", "").strip()
FEEDBACK_COOLDOWN_SEC = 300
FEEDBACK_MAX_TEXT = 2000
FEEDBACK_CATEGORY_LABELS = {
    "bug": "不具合",
    "feature": "要望",
    "other": "その他",
}


def is_admin_user(user_id: str) -> bool:
    return bool(user_id) and user_id in ADMIN_USER_IDS

# 昇降格ルール (rank -> promote_at, demote_at, promote_to, demote_to)
# promote_at / demote_at は None なら該当方向の判定なし
RANK_LADDER: dict[str, dict[str, Any]] = {
    "easy": {"promote_at": 0.5, "demote_at": None, "promote_to": "normal", "demote_to": None},
    "normal": {"promote_at": 0.5, "demote_at": None, "promote_to": "ex", "demote_to": None},
    "ex": {"promote_at": 0.6, "demote_at": 0.2, "promote_to": "hard", "demote_to": "normal"},
    "hard": {"promote_at": 0.6, "demote_at": 0.2, "promote_to": "luna", "demote_to": "ex"},
    "luna": {"promote_at": 0.7, "demote_at": 0.2, "promote_to": "ph", "demote_to": "hard"},
    "ph": {"promote_at": None, "demote_at": None, "promote_to": None, "demote_to": None},
}
RANK_ORDER: dict[str, int] = {k: i for i, k in enumerate(RANK_LADDER.keys())}


def ranked_session_active(post: Post, guest_user_id: str, guest_rank: str) -> bool:
    """現在接続中ゲストとの対戦がランクマ扱いか。"""
    if post.post_type != "ranked" or not guest_user_id or not guest_rank:
        return False
    return guest_rank == post.rank


def refresh_ranked_active(rec: PostRecord) -> None:
    rec.post.ranked_active = ranked_session_active(
        rec.post, rec.guest_user_id, rec.guest_rank
    )


# ----------------------------
# Ranked session (一級オブジェクト)
# ----------------------------
# 「同定 + 帯一致」が成立した時点でペア単位のセッションを作り、結果報告は
# セッションのゲーム数で 3 戦上限を判定する。games は作成時に DB の連戦数
# から seed するため、サーバー再起動・募集の作り直しでも数え直しに強い。
@dataclass
class RankedSession:
    id: str
    host_user_id: str
    guest_user_id: str
    match_rank: str
    started_at: float
    last_game_at: float = 0.0
    games: int = 0

    def anchor_at(self) -> float:
        return max(self.started_at, self.last_game_at)

    def limit_reached(self) -> bool:
        return self.games >= RANKED_SESSION_MAX_GAMES

    def info(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "games": self.games,
            "max_games": RANKED_SESSION_MAX_GAMES,
            "match_rank": self.match_rank,
            "limit_reached": self.limit_reached(),
        }


RANKED_SESSIONS: dict[str, RankedSession] = {}


def _ranked_session_key(user_a: str, user_b: str, match_rank: str) -> str:
    return ":".join(sorted((user_a, user_b))) + f":{match_rank}"


async def get_or_create_ranked_session(
    host_user_id: str,
    guest_user_id: str,
    match_rank: str,
) -> RankedSession:
    """進行中セッションを返す。gap 超過なら新セッション (games は DB から seed)。"""
    key = _ranked_session_key(host_user_id, guest_user_id, match_rank)
    now = time.time()
    ses = RANKED_SESSIONS.get(key)
    if ses is not None and now - ses.anchor_at() <= RANKED_SESSION_GAP_MINUTES * 60:
        return ses

    # 期限切れセッションの掃除 (メモリ肥大防止)
    if len(RANKED_SESSIONS) > 100:
        gap_sec = RANKED_SESSION_GAP_MINUTES * 60
        for k in [
            k for k, s in RANKED_SESSIONS.items() if now - s.anchor_at() > gap_sec
        ]:
            RANKED_SESSIONS.pop(k, None)

    games = 0
    last_game_at = 0.0
    if db.is_configured():
        games = await db.count_ranked_pair_streak_before(
            host_user_id,
            guest_user_id,
            before=datetime.now(timezone.utc),
            match_rank=match_rank,
            gap_minutes=RANKED_SESSION_GAP_MINUTES,
        )
        if games:
            # seed 直後の gap 判定は「今」を起点にする
            last_game_at = now
    ses = RankedSession(
        id=uuid4().hex,
        host_user_id=host_user_id,
        guest_user_id=guest_user_id,
        match_rank=match_rank,
        started_at=now,
        last_game_at=last_game_at,
        games=games,
    )
    RANKED_SESSIONS[key] = ses
    return ses


def _bump_ranked_session(ses: RankedSession) -> None:
    ses.games += 1
    ses.last_game_at = time.time()


async def _record_ranked_game(
    host_user_id: str, guest_user_id: str, match_rank: str
) -> RankedSession:
    """ランクマ 1 戦の DB insert 後にセッションのゲーム数へ反映する。

    既存の生きたセッションがあれば +1。なければ新規作成する。新規作成の
    seed (DB 連戦数) は insert 済みの今回の行を既に含むため bump しない。
    """
    key = _ranked_session_key(host_user_id, guest_user_id, match_rank)
    now = time.time()
    ses = RANKED_SESSIONS.get(key)
    if ses is not None and now - ses.anchor_at() <= RANKED_SESSION_GAP_MINUTES * 60:
        _bump_ranked_session(ses)
        return ses
    return await get_or_create_ranked_session(host_user_id, guest_user_id, match_rank)


async def ranked_session_for_record(rec: PostRecord) -> Optional[RankedSession]:
    """rec のランクマペアが成立していればセッションを返す (なければ作る)。"""
    refresh_ranked_active(rec)
    if not rec.post.ranked_active or not rec.owner_user_id or not rec.guest_user_id:
        return None
    return await get_or_create_ranked_session(
        rec.owner_user_id, rec.guest_user_id, rec.post.rank
    )


_MATCH_STATUS_VS_RE = re.compile(
    r"^(?P<lp>.*?)\((?P<lc>[^()]*)\)\s+vs\s+(?P<rp>.*?)\((?P<rc>[^()]*)\)$"
)


def _profiles_from_match_status(match_status: str) -> tuple[str, str]:
    """"A(霊夢) vs B(魔理沙)" 形式からプロファイルペアを取り出す (旧クライアント互換)。"""
    m = _MATCH_STATUS_VS_RE.match((match_status or "").strip())
    if m is None:
        return "", ""
    return m.group("lp").strip(), m.group("rp").strip()


def _record_profiles(rec: PostRecord) -> tuple[str, str]:
    """rec の対戦プロファイルペア (host, guest)。明示フィールド優先、なければ match_status。"""
    if rec.host_profile and rec.guest_profile:
        return rec.host_profile, rec.guest_profile
    return _profiles_from_match_status(rec.post.match_status)


def _find_host_ranked_post(host_user_id: str) -> Optional[PostRecord]:
    """ホストの進行中ランクマ募集を返す (複数あれば更新が最も新しいもの)。"""
    best: Optional[PostRecord] = None
    for rec in RECORDS.values():
        if rec.owner_user_id != host_user_id:
            continue
        if rec.post.post_type != "ranked":
            continue
        if best is None or rec.post.updated_at >= best.post.updated_at:
            best = rec
    return best


def _find_active_ranked_record(
    host_user_id: str,
    guest_user_id: Optional[str],
) -> Optional[PostRecord]:
    """ホストの進行中ランクマ募集 (同一ゲスト) を返す。"""
    if guest_user_id:
        for rec in RECORDS.values():
            if rec.owner_user_id != host_user_id:
                continue
            if rec.post.post_type != "ranked":
                continue
            if rec.guest_user_id == guest_user_id:
                return rec
    return _find_host_ranked_post(host_user_id)


async def ranked_session_limit_reached(
    host_user_id: str,
    *,
    guest_user_id: Optional[str],
    host_profile: str,
    guest_profile: str,
    match_rank: Optional[str],
    played_at: datetime,
    session_games: int = 0,
    diag: Optional[dict] = None,
) -> bool:
    """同一対戦相手との連続ランクマが 3 戦上限に達したか (入れ替え後も同一ペア)。"""
    if guest_user_id and host_user_id:
        streak = await db.count_ranked_pair_streak_before(
            host_user_id,
            guest_user_id,
            before=played_at,
            match_rank=match_rank,
            gap_minutes=RANKED_SESSION_GAP_MINUTES,
        )
        if diag is not None:
            diag["streak"] = streak
        return streak >= RANKED_SESSION_MAX_GAMES

    if session_games >= RANKED_SESSION_MAX_GAMES:
        return True

    streak = await db.count_ranked_streak_before(
        host_user_id,
        host_profile=host_profile,
        guest_profile=guest_profile,
        guest_user_id=guest_user_id,
        match_rank=match_rank,
        before=played_at,
        gap_minutes=RANKED_SESSION_GAP_MINUTES,
    )
    if diag is not None:
        diag["streak"] = streak
    return streak >= RANKED_SESSION_MAX_GAMES


async def resolve_ranked_for_host_session(
    host_user_id: str,
    *,
    guest_user_id: Optional[str],
    host_profile: str,
    guest_profile: str,
    client_wants_ranked: bool,
    match_rank: Optional[str],
    played_at: datetime,
    reporting_rec: PostRecord | None = None,
    diag: Optional[dict] = None,
) -> tuple[bool, Optional[str]]:
    """ホスト側報告/sync の ranked 可否 (セッション 3 戦上限)。

    ライブの ranked_active ではなく DB 上の帯と募集帯の一致で判定する
    (対戦終了後や last_ip 遅延で ranked_active が落ちていても復元できる)。
    """
    if not client_wants_ranked:
        if diag is not None:
            diag["reason"] = "not_wants_ranked"
        return False, None
    if not guest_user_id:
        if diag is not None:
            diag["reason"] = "no_guest_user_id"
        return False, None

    guest_info = await db.get_user_rank(guest_user_id)
    host_info = await db.get_user_rank(host_user_id)
    if guest_info is None or host_info is None:
        if diag is not None:
            diag["reason"] = "user_rank_missing"
        return False, None
    guest_rank, _, _ = guest_info
    host_rank, _, _ = host_info

    if reporting_rec is not None:
        band_rank = reporting_rec.post.rank
        session_games = reporting_rec.session_games
    else:
        rec = _find_active_ranked_record(host_user_id, guest_user_id)
        if rec is not None:
            band_rank = rec.post.rank
            session_games = rec.session_games
        else:
            band_rank = match_rank or host_rank
            session_games = 0

    if guest_rank != band_rank:
        if diag is not None:
            diag["reason"] = (
                f"band_mismatch(host={host_rank}, guest={guest_rank}, band={band_rank})"
            )
        return False, None

    limit_diag: dict = {}
    limit_reached = await ranked_session_limit_reached(
        host_user_id,
        guest_user_id=guest_user_id,
        host_profile=host_profile,
        guest_profile=guest_profile,
        match_rank=band_rank,
        played_at=played_at,
        session_games=session_games,
        diag=limit_diag,
    )
    if limit_reached:
        if diag is not None:
            streak = limit_diag.get("streak")
            if streak is not None:
                diag["reason"] = f"session_limit(streak={streak})"
            else:
                diag["reason"] = f"session_limit(session_games={session_games})"
            if streak is not None:
                diag["streak"] = streak
        return False, None

    if diag is not None:
        diag["reason"] = "ok"
    return True, band_rank


async def _resolve_host_result_ranked(
    rec: PostRecord,
    *,
    host_profile: str,
    guest_profile: str,
    played_at: datetime,
    is_ranked: bool,
    match_rank: Optional[str],
    diag: Optional[dict] = None,
) -> tuple[bool, Optional[str]]:
    """/posts/result 用: ranked_active が落ちていても同定済みならランクマ判定を復元。"""
    if is_ranked or rec.post.post_type != "ranked":
        if not is_ranked and rec.post.post_type != "ranked" and diag is not None:
            diag["reason"] = "not_ranked_post"
        return is_ranked, match_rank
    guest_uid = rec.guest_user_id
    if not guest_uid:
        guest_uid = await db.find_guest_user_id_by_profiles(host_profile, guest_profile)
    if not guest_uid:
        if diag is not None:
            diag["reason"] = "no_guest_uid"
        return False, None
    return await resolve_ranked_for_host_session(
        rec.owner_user_id,
        guest_user_id=guest_uid,
        host_profile=host_profile,
        guest_profile=guest_profile,
        client_wants_ranked=True,
        match_rank=rec.post.rank,
        played_at=played_at,
        reporting_rec=rec,
        diag=diag,
    )


def _guest_ranked_session_rank(
    guest_user_id: str,
    guest_ip: str,
) -> Optional[str]:
    """進行中ランクマ募集に接続中のゲストなら募集帯を返す (ゲスト報告の参考用)。"""
    for rec in RECORDS.values():
        if rec.post.post_type != "ranked":
            continue
        if rec.guest_user_id != guest_user_id and rec.guest_ip != guest_ip:
            continue
        refresh_ranked_active(rec)
        if rec.post.ranked_active:
            return rec.post.rank
    return None


def _apply_guest_identity(rec: PostRecord, user: db.User) -> bool:
    """同定済みゲストを PostRecord に反映する。状態が変わったら True。"""
    post = rec.post
    if (
        rec.guest_user_id == user.id
        and rec.guest_rank == user.rank
        and post.guest_user_id == user.id
        and post.guest_name == db.lobby_display_name(user)
    ):
        return False
    if rec.guest_user_id != user.id:
        rec.guest_identity_confirmed = False
    rec.guest_user_id = user.id
    rec.guest_rank = user.rank
    post.guest_user_id = user.id
    post.guest_name = db.lobby_display_name(user)
    post.guest_avatar = discord_avatar_url(user.id, user.avatar)
    return True


def _clear_guest_identity(rec: PostRecord) -> None:
    rec.guest_user_id = ""
    rec.guest_rank = ""
    rec.guest_identity_confirmed = False
    rec.post.guest_user_id = ""
    rec.post.guest_name = ""
    rec.post.guest_avatar = ""
    rec.post.ranked_active = False


def _clear_guest_connection_display(rec: PostRecord) -> bool:
    """接続表示・プローブ用状態をクリア。rec の guest 同定は結果報告用に保持。"""
    post = rec.post
    # Keep the ID for late legacy results, but its authentication belonged
    # to the old connection. A probe must not restore it for the next guest.
    changed = rec.guest_identity_confirmed
    rec.guest_identity_confirmed = False
    if rec.guest_ip:
        rec.guest_ip = ""
        changed = True
    if post.guest_connected:
        post.guest_connected = False
        changed = True
    if post.guest_name:
        post.guest_name = ""
        changed = True
    if post.guest_avatar:
        post.guest_avatar = ""
        changed = True
    if post.guest_user_id:
        post.guest_user_id = ""
        changed = True
    if changed:
        refresh_ranked_active(rec)
    return changed


async def _retry_guest_identity_from_ip(rec: PostRecord) -> bool:
    """guest_ip から Discord ユーザーを同定/再同定する (heartbeat/presence 用)。

    ランクマ募集では同帯ユーザーのみ受け付ける。共有 NAT で異帯ユーザーが
    find_user_by_ip に引っかかっても ranked_active を誤って立てない。

    IP 照合に失敗しても、presence 等で確定済みの guest_user_id は消さない。
    """
    if rec.guest_identity_confirmed and rec.guest_user_id:
        # 認証付き presence で確定した同定は IP 照合で上書きしない (ランクのみ更新)
        guest = await db.get_user(rec.guest_user_id) if db.is_configured() else None
        if guest is not None and rec.guest_rank != guest.rank:
            rec.guest_rank = guest.rank
            refresh_ranked_active(rec)
            return True
        return False

    ip = rec.guest_ip
    if not ip or not db.is_configured():
        return False

    user = (
        await db.find_user_by_ip_and_rank(ip, rec.post.rank)
        if rec.post.post_type == "ranked"
        else await db.find_user_by_ip(ip)
    )
    if user is None:
        return False
    if user.id == rec.owner_user_id:
        if rec.guest_user_id:
            _clear_guest_identity(rec)
            return True
        return False

    if rec.post.post_type == "ranked" and user.rank != rec.post.rank:
        return False

    changed = _apply_guest_identity(rec, user)
    if changed:
        refresh_ranked_active(rec)
    return changed


async def _refresh_guest_identity_from_ip(rec: PostRecord) -> bool:
    """guest_ip から Discord ユーザーを同定する (プローブ/heartbeat 用)。"""
    return await _retry_guest_identity_from_ip(rec)


async def _link_guest_to_active_posts(
    user: db.User,
    guest_ip: str,
    *,
    host_profile: str = "",
    guest_profile: str = "",
) -> Optional[PostRecord]:
    """ゲスト client の presence/report で last_ip を反映し、募集へ同定を反映する。

    プロファイルペアが送られてきた場合は、接続中募集のプロファイルペアとの
    完全一致で同定する (認証済みユーザーの自己申告なので IP 推論より優先し、
    guest_identity_confirmed を立てる)。プロファイルがない場合は従来の
    IP 照合にフォールバックする。同定できた募集レコードを返す。
    """
    ip = guest_ip.strip()
    try:
        ipaddress.IPv4Address(ip)
    except (ipaddress.AddressValueError, ValueError):
        ip = user.last_ip or ""

    if ip:
        await db.touch_user(user.id, ip)
        refreshed = await db.get_user(user.id)
        if refreshed is not None:
            user = refreshed

    # 1) プロファイルペアによる決定的同定 (認証付き自己申告)
    hp = (host_profile or "").strip()
    gp = (guest_profile or "").strip()
    if hp and gp:
        candidates: list[PostRecord] = []
        for rec in list(RECORDS.values()):
            if getattr(rec, "monitor", None) is not None:
                continue
            if rec.owner_user_id == user.id:
                continue
            if rec.post.net_status not in (NET_CHECKING, NET_BATTLE):
                continue
            rec_hp, rec_gp = _record_profiles(rec)
            if rec_hp == hp and rec_gp == gp:
                candidates.append(rec)
        if len(candidates) > 1 and ip:
            # 同名ペアが同時に複数あるまれなケースは IP で絞る
            ip_matched = [rec for rec in candidates if rec.guest_ip == ip]
            if ip_matched:
                candidates = ip_matched
        if len(candidates) == 1:
            rec = candidates[0]
            changed = _apply_guest_identity(rec, user)
            if not rec.guest_identity_confirmed:
                rec.guest_identity_confirmed = True
                changed = True
            if not rec.guest_ip and ip:
                rec.guest_ip = ip
                changed = True
            if not rec.post.guest_connected:
                rec.post.guest_connected = True
                changed = True
            if changed:
                refresh_ranked_active(rec)
                await _persist_record(rec)
                await HUB.publish("upsert", asdict(rec.post))
            return rec

    # 2) 従来の IP 照合フォールバック
    linked: Optional[PostRecord] = None
    for rec in list(RECORDS.values()):
        if getattr(rec, "monitor", None) is not None:
            continue
        if rec.owner_user_id == user.id:
            continue
        if not rec.guest_ip and ip:
            # ランクマ対戦中のみ: echo プローブ前にゲスト presence で IP を先行登録
            if (
                rec.post.post_type == "ranked"
                and user.rank == rec.post.rank
                and rec.post.net_status in (NET_CHECKING, NET_BATTLE)
            ):
                rec.guest_ip = ip
            else:
                continue
        if not rec.guest_ip or rec.guest_ip != ip:
            continue
        if rec.post.post_type == "ranked" and user.rank != rec.post.rank:
            continue
        if _apply_guest_identity(rec, user):
            refresh_ranked_active(rec)
            rec.post.guest_connected = True
            await _persist_record(rec)
            await HUB.publish("upsert", asdict(rec.post))
        linked = linked or rec
    return linked


async def _assign_guest_from_ip(
    rec: PostRecord,
    *,
    guest_profile: str = "",
) -> None:
    """echo IP から guest_user_id を同定 (プロファイル整合チェック付き)。"""
    if not rec.guest_ip or rec.guest_user_id:
        return
    if rec.post.post_type == "ranked":
        user = await db.find_user_by_ip_and_rank(rec.guest_ip, rec.post.rank)
    else:
        user = await db.find_user_by_ip(rec.guest_ip)
    if user is None or user.id == rec.owner_user_id:
        return
    if rec.post.post_type == "ranked" and user.rank != rec.post.rank:
        return
    if (
        rec.post.post_type != "ranked"
        and guest_profile
        and not await db.ip_guest_identification_ok(user.id, guest_profile)
    ):
        return
    _apply_guest_identity(rec, user)


async def _assign_guest_from_profiles(
    rec: PostRecord,
    *,
    host_profile: str,
    guest_profile: str,
) -> None:
    """直近戦績のプロファイル一致から guest_user_id を推定する (IP 同定の保険)。"""
    if rec.guest_user_id or not host_profile or not guest_profile:
        return
    guest_uid = await db.find_guest_user_id_by_profiles(host_profile, guest_profile)
    if not guest_uid or guest_uid == rec.owner_user_id:
        return
    user = await db.get_user(guest_uid)
    if user is None:
        return
    if not await db.ip_guest_identification_ok(user.id, guest_profile):
        return
    _apply_guest_identity(rec, user)


async def _ensure_guest_identification(rec: PostRecord) -> None:
    """guest_ip / guest_user_id / guest_rank を最新化する (結果報告前)。"""
    if not rec.guest_user_id:
        if rec.post.post_type == "ranked":
            await probe_guest_for_record(rec, force=bool(rec.guest_ip))
        elif not rec.guest_ip:
            await probe_guest_for_record(rec)
        if rec.guest_ip:
            await _retry_guest_identity_from_ip(rec)
    if rec.guest_user_id:
        guest_user = await db.get_user(rec.guest_user_id)
        if guest_user is not None:
            rec.guest_rank = guest_user.rank
    refresh_ranked_active(rec)


async def _bump_session_games(host_user_id: str, guest_user_id: Optional[str]) -> None:
    rec = _find_active_ranked_record(host_user_id, guest_user_id)
    if rec is None:
        return
    rec.session_games += 1
    await _persist_record(rec)


# PostgreSQL serializes the actual decision on participant rows. Within this
# process also keep each reporter's start, retry and post-commit work in order.
# Only active or queued operations retain locks. Legacy writes need exclusivity:
# they still search for duplicates without a shared identity.
MATCH_WRITE_LOCK = asyncio.Lock()
_MATCH_USER_LOCKS: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()


_DIAG_LOG_PATH = os.path.join(
    os.environ.get("ASOBBY_STORE_DIR", tempfile.gettempdir()),
    "ranked_diag.log",
)


def _diag_log(line: str) -> None:
    """診断ログ: stdout (fly logs) に加えて STORE_DIR にも残す (ログ保持期間対策)。"""
    print(line)
    try:
        os.makedirs(os.path.dirname(_DIAG_LOG_PATH), exist_ok=True)
        with open(_DIAG_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%S}Z {line}\n")
    except OSError:
        pass


@asynccontextmanager
async def _match_write(operation: str, *participants: str | None):
    queued = time.monotonic()
    ids = sorted({uid for uid in participants if uid})
    async with AsyncExitStack() as stack:
        if ids and db.supports_match_row_locks():
            # The admission lock never covers I/O or a participant wait in v2.
            async with MATCH_WRITE_LOCK:
                locks = [_MATCH_USER_LOCKS.setdefault(uid, asyncio.Lock()) for uid in ids]
        else:
            # Drain concurrent v2 writers, then keep new writers out until the
            # legacy check-and-insert is complete. SQLite always uses this path.
            await stack.enter_async_context(MATCH_WRITE_LOCK)
            locks = [lock for _, lock in sorted(_MATCH_USER_LOCKS.items())]
        for lock in locks:
            await stack.enter_async_context(lock)
        acquired = time.monotonic()
        try:
            yield
        finally:
            held = time.monotonic() - acquired
            wait = acquired - queued
            if wait >= 2 or held >= 2:
                _diag_log(f"slow_match_write: op={operation} wait={wait:.3f}s held={held:.3f}s")


NET_CHECKING = 2  # hisoutensoku net_status: 接続処理中 (キャラセレ/ロード)
NET_ALIVE = 3  # hisoutensoku net_status: ホスト待ち
NET_BATTLE = 4  # hisoutensoku net_status: 対戦中
CREATE_MIN_INTERVAL_SEC = 2.0
MAX_ACTIVE_POSTS_PER_IP = 2

# Web ロビーからホストへの定型メッセージ
MESSAGE_COOLDOWN_SEC = 60.0
MESSAGE_MAX_PENDING = 20
PING_WARN_MS_DEFAULT = 60
PING_WARN_GIUROLL_MS_DEFAULT = 100
PING_WARN_MS_MIN = 1
PING_WARN_MS_MAX = 5000
PING_REPORT_COOLDOWN_SEC = 300.0
PING_WARN_MAX_PENDING = 20
MESSAGE_SENT_LOG_MAX = 50
MESSAGE_LAST_SENT: dict[tuple[str, str], float] = {}  # (sender_user_id, post_id) -> 時刻
PING_REPORT_LAST: dict[tuple[str, str], float] = {}  # (viewer_user_id, post_id) -> 時刻

# ロビーチャット (インメモリ)
LOBBY_CHAT_MAX_MESSAGES = 100
LOBBY_CHAT_MAX_TEXT = 500
LOBBY_CHAT_MAX_LINES = 8
LOBBY_CHAT_COOLDOWN_SEC = 3.0
LOBBY_CHAT_MAX_AGE_SEC = 3600
LOBBY_CHAT_LAST_SENT: dict[str, float] = {}  # user_id -> unix ts

# リプレイアップロード上限 (非想天則の .rep は通常 100KB 程度)
REPLAY_MAX_BYTES = 300 * 1024

# 天則観 (tsk) 戦績 DB インポート上限
TSK_IMPORT_MAX_BYTES = 32 * 1024 * 1024
TSK_IMPORT_MAX_ROWS = 200_000
TSK_SQLITE_MAGIC = b"SQLite format 3\x00"
# FILETIME 下限: 2004-01-01 00:00:00 JST 相当
TSK_FILETIME_MIN = int(
    (datetime(2004, 1, 1, 0, 0, 0, tzinfo=timezone.utc).timestamp() + 11644473600)
    * 10_000_000
)

# キャラ名 (client/src/hisoutensoku_memory.py の CHAR_NAME と同一)
CHAR_NAME: dict[int, str] = {
    0: "Reimu",
    1: "Marisa",
    2: "Sakuya",
    3: "Alice",
    4: "Patchouli",
    5: "Youmu",
    6: "Remilia",
    7: "Yuyuko",
    8: "Yukari",
    9: "Suica",
    10: "Reisen",
    11: "Aya",
    12: "Komachi",
    13: "Iku",
    14: "Tenshi",
    15: "Sanae",
    16: "Cirno",
    17: "Meiling",
    18: "Utsuho",
    19: "Suwako",
    20: "Random",
}

JST = timezone(timedelta(hours=9))
_FILENAME_UNSAFE_RE = re.compile(r"[\x00-\x1f\\/:\"*?<>|]")

# ホスト到達性検証 (UDP プローブ) の有効/無効。
# 外向き UDP が一切通らない環境では off にする。
HOSTCHECK_ENABLED = os.environ.get("ASOBBY_HOSTCHECK", "on").lower() not in ("off", "0", "false")
HOSTCHECK_UPDATE_INTERVAL_SEC = float(
    os.environ.get("ASOBBY_HOSTCHECK_UPDATE_INTERVAL_SEC", "20")
)
# デプロイ直後は UDP プローブが不安定になりやすい。hydrate 済み募集の
# 到達性フラグをすぐ上書きしないよう、再起動後しばらく再検証を抑止する。
# 募集中の再検証にこの回数連続で失敗したら reachability_lost を立てる
# (再検証は約 HOSTCHECK_UPDATE_INTERVAL_SEC ごと → 既定で約 40 秒後に検知)
HOSTCHECK_LOST_AFTER_FAILS = int(
    os.environ.get("ASOBBY_HOSTCHECK_LOST_AFTER_FAILS", "2")
)
HOSTCHECK_STARTUP_GRACE_SEC = float(
    os.environ.get("ASOBBY_HOSTCHECK_STARTUP_GRACE_SEC", "45")
)
# 初回 create の到達性検証: ホスト立て直後の一瞬の失敗を吸収する短いリトライ
CREATE_HOSTCHECK_ATTEMPTS = int(
    os.environ.get("ASOBBY_CREATE_HOSTCHECK_ATTEMPTS", "3")
)
CREATE_HOSTCHECK_RETRY_SEC = float(
    os.environ.get("ASOBBY_CREATE_HOSTCHECK_RETRY_SEC", "0.35")
)
# デプロイ中ハートビートが途切れても Redis から募集を復元できるよう、
# 起動時 hydrate だけ updated_at 判定を POST_TTL より長く許容する。
HYDRATE_STALE_GRACE_SEC = float(
    os.environ.get("ASOBBY_HYDRATE_STALE_GRACE_SEC", "120")
)

# fly.io では任意ポートへの外向き UDP が遮断されるが、UDP サービスとして
# 公開したポート (fly-global-services にバインド) を送信元にすれば
# 専用 IPv4 経由で返信が戻ってくる。その場合はここで送信元を固定する。
# 例: ASOBBY_PROBE_BIND_HOST=fly-global-services ASOBBY_PROBE_BIND_PORT=10800
PROBE_BIND_HOST = os.environ.get("ASOBBY_PROBE_BIND_HOST", "")
PROBE_BIND_PORT = int(os.environ.get("ASOBBY_PROBE_BIND_PORT", "0"))

# AutoPunch のリレーサーバー (delthas.fr:14763)。テスト時に差し替え可能にする。
AUTOPUNCH_RELAY = os.environ.get("ASOBBY_AUTOPUNCH_RELAY", "delthas.fr:14763")

# ----------------------------
# Discord OAuth (任意ログイン)
# ----------------------------
# クライアント ID/secret が未設定なら認証エンドポイントは 503 を返す。
DISCORD_CLIENT_ID = os.environ.get("ASOBBY_DISCORD_CLIENT_ID", "")
DISCORD_CLIENT_SECRET = os.environ.get("ASOBBY_DISCORD_CLIENT_SECRET", "")
# OAuth リダイレクトに使う公開 URL（Discord 側にも登録が必要）
PUBLIC_BASE_URL = os.environ.get("ASOBBY_BASE_URL", "https://asobby.com").rstrip("/")
# セッショントークンの署名鍵。未設定だと起動ごとにランダム生成され、
# 再起動で全セッションが無効になるので本番では必ず設定する。
SESSION_SECRET = os.environ.get("ASOBBY_SESSION_SECRET", "")
if not SESSION_SECRET:
    SESSION_SECRET = secrets.token_urlsafe(32)
    if DISCORD_CLIENT_ID:
        print("WARNING: ASOBBY_SESSION_SECRET not set; sessions will not survive restarts")

SESSION_TTL_SEC = 30 * 24 * 3600  # 30 日
DEVICE_CODE_TTL_SEC = 600
DEVICE_POLL_INTERVAL_SEC = 2

# ログアウト済みセッショントークン (クッキー削除に加えサーバー側でも失効)
LOGOUT_REVOKED: set[str] = set()

DISCORD_AUTHORIZE_URL = "https://discord.com/oauth2/authorize"
DISCORD_TOKEN_URL = "https://discord.com/api/oauth2/token"
DISCORD_ME_URL = "https://discord.com/api/users/@me"

# 永続化 (PostgreSQL)。未設定なら Discord ログインは無効 (投稿は通常動作)。
DATABASE_URL = os.environ.get("DATABASE_URL", "")

APP_DIR = Path(__file__).parent
STATIC_DIR = APP_DIR / "static"
DATA_DIR = STATIC_DIR / "data"


# ----------------------------
# Models
# ----------------------------
@dataclass
class Post:
    """クライアントに公開してよいフィールドのみを持つ。"""

    id: str = field(default_factory=lambda: uuid4().hex)
    rank: str = "normal"  # ホストの現在システムランク (作成時に設定)
    rank_status: str = "unknown"  # unset / initial / provisional / ranked / unknown
    ranked_games: Optional[int] = None  # lifetime confirmed ranked games; None = unavailable
    post_type: str = "casual"  # "casual" | "ranked"
    rating: Optional[float] = None  # ph のみ表示レート
    addr: str = ""
    comment: str = ""
    updated_at: float = 0
    created_at: float = 0
    stream_url: str = ""
    giuroll: bool = False
    autopunch: bool = False
    direct_reachable: bool = False  # 直接 UDP プローブで到達確認できたか (AP 表示用)
    reachability_uncertain: bool = False  # AP 必須だが接続可否が保証できない (❓ 表示用)
    reachability_lost: bool = False  # 募集中の再検証に連続失敗 (⚠ 現在凸れない可能性)
    match_status: str = ""
    net_status: int = 0
    owner_name: str = ""  # Discord 表示名、または本人が選択したプレイヤーネーム
    owner_profile_url: str = ""  # OAuth 確認済みの asobby ユーザーページのみ
    owner_avatar: str = ""
    guest_name: str = ""  # 対戦中ゲストが Discord ログイン済みなら表示名
    guest_avatar: str = ""
    guest_user_id: str = ""  # 同定済みゲストの Discord ID (高 Ping 警告の本人確認用)
    guest_connected: bool = False  # プローブでゲスト検出中
    ranked_active: bool = False  # 現在のゲストとのセッションがランクマ扱いか
    ping_warn_enabled: bool = True  # 高 Ping 警告をホストへ送るか
    ping_warn_ms: int = PING_WARN_MS_DEFAULT  # この RTT 以上の viewer ping でホストへ警告
    ping_warn_giuroll_ms: int = PING_WARN_GIUROLL_MS_DEFAULT  # Giuroll ホスト向け警告しきい値
    country_code: str = ""  # addr の IP から推定した ISO 3166-1 alpha-2
    country_name: str = ""  # 表示用国名（日本語優先）
    supports_messages: bool = True


@dataclass
class PostRecord:
    """サーバー内部でのみ保持する情報（owner_token 等）を含むレコード。"""

    post: Post
    owner_token: str
    creator_ip: str
    owner_user_id: str = ""  # 作成者がログイン済みなら Discord ID
    guest_ip: str = ""  # 現在対戦中のゲスト IP（空なら対戦中でない）
    guest_user_id: str = ""  # 同定済みゲストの Discord ID
    guest_rank: str = ""  # 同定済みゲストのランク
    guest_identity_confirmed: bool = False  # 認証付き presence 由来の確定同定か
    host_profile: str = ""  # ホストの対戦プロファイル名 (heartbeat 由来)
    guest_profile: str = ""  # ゲストの対戦プロファイル名 (heartbeat 由来)
    session_games: int = 0  # 現在ゲストとの対戦報告回数
    pending_messages: list[dict] = field(default_factory=list)
    pending_ping_warnings: list[dict] = field(default_factory=list)
    # giuroll_request / casual_invite の送信ログ (返信 API 用。配送キューとは別)
    sent_log: dict[str, dict] = field(default_factory=dict)
    last_hostcheck_at: float = 0.0
    last_guest_probe_at: float = 0.0  # monotonic, never persisted
    guest_probe_pending: bool = False
    hostcheck_fail_streak: int = 0  # 募集中再検証の連続失敗回数 (到達性喪失検知用)
    monitor: Optional[udp_lobby.Monitor] = None


POST_REDIS_TTL_SEC = POST_TTL_SEC + 30


def post_is_in_battle(rec: PostRecord) -> bool:
    return bool(rec.guest_ip or rec.post.guest_connected)


def post_record_ttl(rec: PostRecord) -> float:
    if getattr(rec, "monitor", None) is not None:
        return float("inf")  # server UDP checks, not a client heartbeat lease
    if post_is_in_battle(rec):
        return POST_BATTLE_TTL_SEC
    return POST_TTL_SEC


def post_record_redis_ttl(rec: PostRecord) -> Optional[int]:
    if getattr(rec, "monitor", None) is not None:
        return None
    return int(post_record_ttl(rec) + 30)


def record_is_listed(rec: PostRecord) -> bool:
    monitor = getattr(rec, "monitor", None)
    return monitor is None or monitor.published


def post_record_to_dict(rec: PostRecord) -> dict[str, Any]:
    return {
        "post": asdict(rec.post),
        "owner_token": rec.owner_token,
        "creator_ip": rec.creator_ip,
        "owner_user_id": rec.owner_user_id,
        "guest_ip": rec.guest_ip,
        "guest_user_id": rec.guest_user_id,
        "guest_rank": rec.guest_rank,
        "guest_identity_confirmed": rec.guest_identity_confirmed,
        "host_profile": rec.host_profile,
        "guest_profile": rec.guest_profile,
        "session_games": rec.session_games,
        "pending_messages": list(rec.pending_messages),
        "pending_ping_warnings": list(rec.pending_ping_warnings),
        "sent_log": dict(rec.sent_log),
        "last_hostcheck_at": rec.last_hostcheck_at,
        "hostcheck_fail_streak": rec.hostcheck_fail_streak,
        "monitor": asdict(rec.monitor) if rec.monitor is not None else None,
    }


def post_record_from_dict(data: dict[str, Any]) -> PostRecord:
    post_data = dict(data.get("post") or {})
    post_data.pop("challenge_upper", None)
    rec = PostRecord(
        post=Post(**post_data),
        owner_token=str(data.get("owner_token", "")),
        creator_ip=str(data.get("creator_ip", "")),
        owner_user_id=str(data.get("owner_user_id", "")),
        guest_ip=str(data.get("guest_ip", "")),
        guest_user_id=str(data.get("guest_user_id", "")),
        guest_rank=str(data.get("guest_rank", "")),
        guest_identity_confirmed=bool(data.get("guest_identity_confirmed", False)),
        host_profile=str(data.get("host_profile", "")),
        guest_profile=str(data.get("guest_profile", "")),
        session_games=int(data.get("session_games", 0) or 0),
        pending_messages=list(data.get("pending_messages") or []),
        pending_ping_warnings=list(data.get("pending_ping_warnings") or []),
        sent_log=dict(data.get("sent_log") or {}),
        last_hostcheck_at=float(data.get("last_hostcheck_at", 0) or 0),
        hostcheck_fail_streak=int(data.get("hostcheck_fail_streak", 0) or 0),
        monitor=udp_lobby.Monitor(**data["monitor"]) if data.get("monitor") else None,
    )
    if rec.monitor is not None:
        udp_probe.public_address(rec.post.addr)
        rec.owner_user_id = ""
        rec.post.post_type = "casual"
        rec.post.rank = ""
        rec.post.rank_status = "unknown"
        rec.post.ranked_games = None
        rec.post.rating = None
        rec.post.ranked_active = False
        rec.post.supports_messages = False
        rec.post.ping_warn_enabled = False
    if not rec.post.guest_connected:
        rec.guest_identity_confirmed = False
    elif not rec.post.guest_user_id and rec.guest_user_id:
        rec.post.guest_user_id = rec.guest_user_id
    return rec


def now_ts() -> float:
    return time.time()


# ----------------------------
# API schemas
# ----------------------------
class CreatePostIn(BaseModel):
    post_type: Literal["casual", "ranked"] = "casual"
    addr: str = Field(max_length=64)
    comment: str = Field(default="", max_length=200)
    stream_url: str = Field(default="", max_length=300)
    giuroll: bool = False
    autopunch: bool = False
    match_status: str = Field(default="", max_length=200)
    net_status: int = 0
    # 対戦中のプロファイルペア (未送信の旧クライアントは match_status から解析)
    host_profile: str = Field(default="", max_length=64)
    guest_profile: str = Field(default="", max_length=64)
    challenge_upper: bool = False  # 互換用 (無視)
    ping_warn_enabled: bool = True
    ping_warn_ms: int = Field(default=PING_WARN_MS_DEFAULT, ge=PING_WARN_MS_MIN, le=PING_WARN_MS_MAX)
    ping_warn_giuroll_ms: int = Field(
        default=PING_WARN_GIUROLL_MS_DEFAULT,
        ge=PING_WARN_MS_MIN,
        le=PING_WARN_MS_MAX,
    )


class UpdatePostIn(CreatePostIn):
    id: str = Field(max_length=64)
    owner_token: str = Field(max_length=128)


class ClosePostIn(BaseModel):
    id: str = Field(max_length=64)
    owner_token: str = Field(max_length=128)
    reason: str = Field(default="manual", max_length=64)


class ResultIdentityIn(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    report_version: Literal[1, 2] = 1
    client_id: str = Field(default="", pattern=r"^(?:[0-9a-f]{32})?$")
    match_id: str = Field(default="", pattern=r"^(?:[0-9a-f]{32})?$")
    duration_sec: Optional[float] = Field(default=None, ge=0, le=7200, allow_inf_nan=False)
    # Input char IDs stay resolved fighters for backwards-compatible matching.
    host_random: Optional[StrictBool] = None
    guest_random: Optional[StrictBool] = None

    @model_validator(mode="after")
    def validate_random_protocol(self):
        if self.report_version != 2 and (self.host_random is not None or self.guest_random is not None):
            raise ValueError("Random selection requires report_version=2")
        return self


class ReportResultIn(ResultIdentityIn):
    id: str = Field(max_length=64)
    owner_token: str = Field(max_length=128)
    winner: Literal["host", "guest", "draw"]
    host_char: Optional[int] = None
    guest_char: Optional[int] = None
    host_profile: str = Field(default="", max_length=64)
    guest_profile: str = Field(default="", max_length=64)
    played_at: float = 0
    host_wins: Optional[int] = Field(default=None, ge=0, le=9)
    guest_wins: Optional[int] = Field(default=None, ge=0, le=9)


class GuestReportIn(ResultIdentityIn):
    winner: Literal["host", "guest", "draw"]
    host_char: Optional[int] = None
    guest_char: Optional[int] = None
    host_profile: str = Field(default="", max_length=64)
    guest_profile: str = Field(default="", max_length=64)
    played_at: float = 0
    host_wins: Optional[int] = Field(default=None, ge=0, le=9)
    guest_wins: Optional[int] = Field(default=None, ge=0, le=9)


class DevicePollIn(BaseModel):
    device_code: str = Field(max_length=128)


class ClientExchangeIn(BaseModel):
    code: str = Field(max_length=128)


class ChooseRankIn(BaseModel):
    rank: Literal["easy", "normal", "ex", "hard", "luna"]


class ChangeRankIn(ChooseRankIn):
    model_config = ConfigDict(extra="forbid")


class FaviconNotifyIn(BaseModel):
    ranked_enabled: Optional[bool] = None
    casual_enabled: Optional[bool] = None
    ranked_same_band_only: Optional[bool] = None
    max_ping_ms: Optional[int] = Field(default=None, ge=1, le=999)
    require_ping: Optional[bool] = None
    exclude_in_battle: Optional[bool] = None


class UserSettingsPatchIn(BaseModel):
    favicon_notify: Optional[FaviconNotifyIn] = None
    replay_refusal_until: Optional[float] = None


class PostMessageIn(BaseModel):
    type: Literal["giuroll_request", "casual_invite"]


class PingReportIn(BaseModel):
    rtt_ms: int = Field(ge=1, le=60000)


class PostReplyIn(BaseModel):
    id: str = Field(max_length=64)
    owner_token: str = Field(max_length=128)
    message_id: str = Field(max_length=64)
    reply: Literal["accept", "decline"]


_CLIENT_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_SYNC_PLAYED_AT_MIN = datetime(2004, 1, 1, 0, 0, 0, tzinfo=timezone.utc)


def _normalize_char(char: Optional[int]) -> Optional[int]:
    if char is None:
        return None
    if 0 <= char <= 19:
        return char
    return None


def _normalize_set_score(
    host_wins: Optional[int], guest_wins: Optional[int]
) -> tuple[Optional[int], Optional[int]]:
    if host_wins is None or guest_wins is None:
        return None, None
    try:
        hw, gw = int(host_wins), int(guest_wins)
    except (TypeError, ValueError):
        return None, None
    if hw < 0 or gw < 0 or hw == gw or max(hw, gw) < 2:
        return None, None
    return hw, gw


def _score_kwargs(host_wins: Optional[int], guest_wins: Optional[int]) -> dict[str, int]:
    hw, gw = _normalize_set_score(host_wins, guest_wins)
    if hw is None:
        return {}
    return {"host_wins": hw, "guest_wins": gw}


class SyncMatchIn(ResultIdentityIn):
    client_id: str
    played_at: float
    my_side: Literal["host", "guest", "client"]
    winner: Literal["host", "guest", "draw"]
    my_char: Optional[int] = None
    opp_char: Optional[int] = None
    my_profile: str = Field(default="", max_length=64)
    opp_profile: str = Field(default="", max_length=64)
    ranked: bool = False
    match_rank: Optional[str] = None
    host_wins: Optional[int] = Field(default=None, ge=0, le=9)
    guest_wins: Optional[int] = Field(default=None, ge=0, le=9)

    @field_validator("client_id")
    @classmethod
    def validate_client_id(cls, v: str) -> str:
        if not _CLIENT_ID_RE.match(v):
            raise ValueError("client_id must be 32 hex chars")
        return v

    @field_validator("my_char", "opp_char", mode="before")
    @classmethod
    def validate_char(cls, v: Any) -> Optional[int]:
        if v is None:
            return None
        try:
            n = int(v)
        except (TypeError, ValueError):
            return None
        return _normalize_char(n)


class SyncMatchesIn(BaseModel):
    matches: list[SyncMatchIn] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_count(self) -> SyncMatchesIn:
        if len(self.matches) > 500:
            raise ValueError("matches must be at most 500")
        return self


class ChatMessageIn(BaseModel):
    text: str = Field(max_length=LOBBY_CHAT_MAX_TEXT + 50)
    lang: str = "ja"


# ----------------------------
# Sessions (署名付きトークン; サーバー側の保存なし)
# ----------------------------
def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64url_decode(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def make_session_token(user: dict[str, Any], token_version: int) -> str:
    payload = {
        "sub": user["id"],
        "name": user["name"],
        "ver": token_version,  # users.token_version と一致しないトークンは無効
        "exp": int(time.time()) + SESSION_TTL_SEC,
    }
    body = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode())
    sig = _b64url_encode(
        hmac.new(SESSION_SECRET.encode(), body.encode(), hashlib.sha256).digest()
    )
    return f"{body}.{sig}"


def verify_session_token(token: str) -> Optional[dict[str, Any]]:
    """署名と期限が有効なら {"sub", "name", "ver"} を返す。無効なら None。"""
    if not token or token in LOGOUT_REVOKED:
        return None
    try:
        body, sig = token.rsplit(".", 1)
        expected = _b64url_encode(
            hmac.new(SESSION_SECRET.encode(), body.encode(), hashlib.sha256).digest()
        )
        if not hmac.compare_digest(sig, expected):
            return None
        payload = json.loads(_b64url_decode(body))
        if payload.get("exp", 0) < time.time():
            return None
        return {
            "sub": str(payload["sub"]),
            "name": str(payload["name"]),
            "ver": int(payload.get("ver", 0)),
        }
    except Exception:
        return None


def session_from_request(request: Request) -> Optional[dict[str, Any]]:
    token = session_token_from_request(request)
    if token:
        return verify_session_token(token)
    return None


def session_token_from_request(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.cookies.get("asobby_session") or ""


def revoke_session_token(token: str) -> None:
    if token:
        LOGOUT_REVOKED.add(token)


def clear_session_cookie(response: Response) -> None:
    response.set_cookie(
        key="asobby_session",
        value="",
        httponly=True,
        secure=True,
        samesite="lax",
        max_age=0,
        path="/",
    )


def discord_avatar_url(user_id: str, avatar_hash: str) -> str:
    if not avatar_hash:
        return ""
    return f"https://cdn.discordapp.com/avatars/{user_id}/{avatar_hash}.png?size=64"


def display_rating(mu: float, sigma: float) -> float:
    """TrueSkill 表示レート = mu - 3 * sigma"""
    return round(mu - 3 * sigma, 1)


def valid_ph_char(char_id: Optional[int]) -> bool:
    return char_id is not None and 0 <= char_id <= 20


async def ph_char_ratings_payload(user_id: str) -> list[dict[str, Any]]:
    """Ph ユーザーの全キャラ (0–20) 表示レート一覧。"""
    rows = await db.list_char_ratings(user_id)
    if not rows:
        rank_info = await db.get_user_rank(user_id)
        mu = db.DEFAULT_TS_MU
        sigma = db.DEFAULT_TS_SIGMA
        if rank_info is not None:
            _rank, mu, sigma = rank_info
        await db.init_ph_char_ratings(user_id, mu, sigma)
        rows = await db.list_char_ratings(user_id)
    rating_map = {
        char_id: display_rating(mu, sigma) for char_id, mu, sigma in rows
    }
    default = display_rating(db.DEFAULT_TS_MU, db.DEFAULT_TS_SIGMA)
    return [
        {"char": char_id, "rating": rating_map.get(char_id, default)}
        for char_id in db.PH_CHAR_IDS
    ]


async def resolve_session(request: Request) -> Optional[dict[str, Any]]:
    """Bearer トークンを検証し、DB の token_version と突合する。
    有効なら {"id", "name", "avatar", "rank", "rating"} を返し、last_seen / last_ip も最新化する。"""
    sess = session_from_request(request)
    if sess is None or not db.is_configured():
        return None
    user = await db.get_user_if_token_valid(sess["sub"], sess["ver"])
    if user is None:
        return None
    await db.touch_user(
        user.id,
        client_ip(request),
        client_version=client_version_from_request(request),
    )
    rating = display_rating(user.ts_mu, user.ts_sigma) if user.rank == "ph" else None
    return {
        "id": user.id,
        "name": user.name,
        "lobby_name": db.lobby_display_name(user),
        "avatar": discord_avatar_url(user.id, user.avatar),
        "rank": user.rank,
        "rating": rating,
        "can_choose_rank": not user.rank_locked and user.rank in db.MANUAL_RANKS,
        "can_change_rank": db.can_change_user_rank(user),
    }


# ----------------------------
# Device-code login flow
# ----------------------------
@dataclass
class DeviceLogin:
    device_code: str  # クライアントがポーリングに使う秘密
    web_code: str     # ブラウザ URL / OAuth state に使う値
    created_at: float
    session_token: str = ""
    user: Optional[dict[str, Any]] = None


DEVICE_LOGINS: Dict[str, DeviceLogin] = {}  # web_code -> DeviceLogin

# Web ブラウザ直接ログイン (state -> (created_at, ログイン後のリダイレクト先))
WEB_LOGINS: Dict[str, tuple[float, str]] = {}


@dataclass
class HandoffCode:
    """ブラウザのクッキーセッションからクライアントへトークンを引き渡す一時コード。"""
    user_id: str
    created_at: float


# クライアント連携用ワンタイムコード (code -> HandoffCode)
CLIENT_HANDOFF_CODES: Dict[str, HandoffCode] = {}
HANDOFF_CODE_TTL_SEC = 120.0


def cleanup_handoff_codes() -> None:
    now = time.time()
    for key in [
        k for k, v in CLIENT_HANDOFF_CODES.items()
        if (now - v.created_at) > HANDOFF_CODE_TTL_SEC
    ]:
        CLIENT_HANDOFF_CODES.pop(key, None)


def cleanup_device_logins() -> None:
    now = time.time()
    for key in [
        k for k, v in DEVICE_LOGINS.items()
        if (now - v.created_at) > DEVICE_CODE_TTL_SEC
    ]:
        DEVICE_LOGINS.pop(key, None)


def cleanup_web_logins() -> None:
    now = time.time()
    for key in [
        k for k, v in WEB_LOGINS.items()
        if (now - v[0]) > DEVICE_CODE_TTL_SEC
    ]:
        WEB_LOGINS.pop(key, None)


def require_discord_configured() -> None:
    if not DISCORD_CLIENT_ID or not DISCORD_CLIENT_SECRET:
        raise HTTPException(status_code=503, detail="discord login is not configured")
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="database is not configured")


# ----------------------------
# SSE hub
# ----------------------------
class SSEHub:
    def __init__(self) -> None:
        self._queues: set[asyncio.Queue[str]] = set()
        self._lock = asyncio.Lock()

    async def subscribe(self) -> asyncio.Queue[str]:
        q: asyncio.Queue[str] = asyncio.Queue(maxsize=200)
        async with self._lock:
            self._queues.add(q)
        return q

    async def unsubscribe(self, q: asyncio.Queue[str]) -> None:
        async with self._lock:
            self._queues.discard(q)

    async def publish(self, event: str, data: Any) -> None:
        payload = format_sse(event, data)
        async with self._lock:
            queues = list(self._queues)
        for q in queues:
            if q.full():
                try:
                    _ = q.get_nowait()
                except Exception:
                    pass
            try:
                q.put_nowait(payload)
            except Exception:
                pass


def format_sse(event: str, data: Any) -> str:
    s = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event}\ndata: {s}\n\n"


# ----------------------------
# App / state
# ----------------------------
HUB = SSEHub()
# ロビーチャットは単一チャンネル (v0.8.0 で JP/EN を一本化)。
# 永続化キーは互換のため "ja" チャンネルを使い続ける。
LOBBY_CHAT_STORE_LANG = "ja"
LOBBY_CHAT: deque[dict[str, Any]] = deque(maxlen=LOBBY_CHAT_MAX_MESSAGES)
LOBBY_CHAT_LOCK = asyncio.Lock()
RECORDS: Dict[str, PostRecord] = {}
LAST_CREATE_AT: Dict[str, float] = {}
SERVER_STARTED_AT: float = 0.0


async def _persist_record(rec: PostRecord) -> None:
    if not post_redis.is_configured():
        return
    try:
        await asyncio.to_thread(
            post_redis.save_record_dict,
            post_record_to_dict(rec),
            ttl_sec=post_record_redis_ttl(rec),
        )
    except Exception as e:
        print(f"post_redis save error: {e}")


async def _delete_persisted_post(post_id: str) -> None:
    if not post_redis.is_configured():
        return
    try:
        await asyncio.to_thread(post_redis.delete_record, post_id)
    except Exception as e:
        print(f"post_redis delete error: {e}")


async def _hydrate_records_from_redis() -> None:
    if not post_redis.is_configured():
        return
    try:
        rows = await asyncio.to_thread(post_redis.load_all_record_dicts)
    except Exception as e:
        print(f"post_redis load error: {e}")
        return

    now = time.time()
    restored = 0
    for data in rows:
        try:
            rec = post_record_from_dict(data)
        except (TypeError, KeyError, ValueError):
            post_id = str((data.get("post") or {}).get("id", ""))
            if post_id:
                await _delete_persisted_post(post_id)
            continue
        hydrate_ttl = post_record_ttl(rec) + HYDRATE_STALE_GRACE_SEC
        if now - rec.post.updated_at >= hydrate_ttl:
            await _delete_persisted_post(rec.post.id)
            continue
        if rec.monitor is None and rec.owner_user_id and db.is_configured():
            apply_post_rank(rec, await host_rank_for_post(rec.owner_user_id))
            owner = await db.get_user(rec.owner_user_id)
            if owner is not None:
                rec.post.owner_name = db.lobby_display_name(owner)
                rec.post.owner_profile_url = f"/players/{quote(owner.id, safe='')}"
        RECORDS[rec.post.id] = rec
        restored += 1
        # 対戦中の再起動では「対戦開始」のエッジ検知 (entering_battle) が
        # 失われるため、ゲスト未同定なら強制プローブを再実行して復元する
        if (
            rec.monitor is None
            and rec.post.net_status in (NET_CHECKING, NET_BATTLE)
            and not rec.guest_ip
        ):
            asyncio.get_running_loop().create_task(
                probe_guest_for_record(rec, force=True)
            )
    if restored:
        print(f"post_redis: restored {restored} post(s)")


async def _hydrate_chat_from_redis() -> None:
    """旧 JP/EN 両チャンネルをマージして単一チャンネルへ移行復元する。"""
    if not post_redis.is_configured():
        return
    try:
        by_lang = await asyncio.to_thread(
            post_redis.load_all_chat_messages,
            max_messages=LOBBY_CHAT_MAX_MESSAGES,
            max_age_sec=LOBBY_CHAT_MAX_AGE_SEC,
        )
    except Exception as e:
        print(f"post_redis chat load error: {e}")
        return
    merged: list[dict[str, Any]] = []
    for msgs in by_lang.values():
        merged.extend(msgs)
    merged.sort(key=lambda m: float(m.get("ts", 0)))
    LOBBY_CHAT.clear()
    for msg in merged[-LOBBY_CHAT_MAX_MESSAGES:]:
        LOBBY_CHAT.append(msg)
    if LOBBY_CHAT:
        print(f"post_redis: restored {len(LOBBY_CHAT)} chat message(s)")
        # 旧 en チャンネルを空にし、以後は単一チャンネルで保存する
        await _sync_chat_to_redis()


async def _sync_chat_to_redis() -> None:
    if not post_redis.is_configured():
        return
    try:
        await asyncio.to_thread(
            post_redis.replace_chat_messages,
            LOBBY_CHAT_STORE_LANG,
            list(LOBBY_CHAT),
            max_messages=LOBBY_CHAT_MAX_MESSAGES,
            max_age_sec=LOBBY_CHAT_MAX_AGE_SEC,
        )
        await asyncio.to_thread(
            post_redis.replace_chat_messages,
            "en",
            [],
            max_messages=LOBBY_CHAT_MAX_MESSAGES,
            max_age_sec=LOBBY_CHAT_MAX_AGE_SEC,
        )
    except Exception as e:
        print(f"post_redis chat save error: {e}")


def _trim_lobby_chat_by_age() -> bool:
    cutoff = time.time() - LOBBY_CHAT_MAX_AGE_SEC
    changed = False
    while LOBBY_CHAT and float(LOBBY_CHAT[0].get("ts", 0)) < cutoff:
        LOBBY_CHAT.popleft()
        changed = True
    return changed


def _lobby_chat_records() -> list[dict[str, Any]]:
    _trim_lobby_chat_by_age()
    return list(LOBBY_CHAT)


def lobby_chat_snapshot() -> list[dict[str, Any]]:
    """Public messages only; integration retry receipts stay server-side."""
    return [chat_sync.public_message(raw) for raw in _lobby_chat_records()]


async def _append_lobby_chat(msg: dict[str, Any]) -> None:
    # Caller holds LOBBY_CHAT_LOCK and shields the full publication operation.
    if post_redis.is_configured():
        try:
            await asyncio.to_thread(post_redis.append_chat_message, msg, max_messages=LOBBY_CHAT_MAX_MESSAGES)
        except Exception:
            raise HTTPException(503, "chat storage unavailable") from None
    LOBBY_CHAT.append(msg)
    if _trim_lobby_chat_by_age():
        await _sync_chat_to_redis()
    public = chat_sync.public_message(msg)
    INTEGRATIONS.chat_created(public)
    await HUB.publish("chat_message", public)


def _normalize_chat_text(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _validate_chat_text(text: str) -> str:
    normalized = _normalize_chat_text(text).strip()
    if not normalized:
        raise HTTPException(status_code=422, detail="empty message")
    if len(normalized) > LOBBY_CHAT_MAX_TEXT:
        raise HTTPException(status_code=422, detail="message too long")
    line_count = normalized.count("\n") + 1
    if line_count > LOBBY_CHAT_MAX_LINES:
        raise HTTPException(status_code=422, detail="too many lines")
    return normalized


async def cleanup_loop() -> None:
    while True:
        now = time.time()
        stale_ids = [
            post_id
            for post_id, rec in list(RECORDS.items())
            if (now - rec.post.updated_at) >= post_record_ttl(rec)
        ]
        for post_id in stale_ids:
            RECORDS.pop(post_id, None)
            cleanup_message_state_for_post(post_id)
            await _delete_persisted_post(post_id)
            await HUB.publish("close", {"id": post_id, "reason": "ttl_expired", "ts": now_ts()})
        await asyncio.sleep(CLEANUP_INTERVAL_SEC)


async def guest_probe_loop() -> None:
    """各募集ホストへ soku echo を送り、対戦中ゲスト IP を定期的に取得する。

    送信元 UDP ポート固定のためプローブ本体は直列だが、全件を一括で回すのではなく
    ラウンドロビンで分散し、募集作成時の到達性検証とのロック競合を減らす。
    """
    if not HOSTCHECK_ENABLED:
        return

    cursor = 0
    while True:
        tick_sleep = GUEST_PROBE_ROUND_SEC
        try:
            records = probe_target_records()
            n = len(records)
            if n == 0:
                await asyncio.sleep(GUEST_PROBE_ROUND_SEC)
                continue

            tick_sleep = guest_probe_tick_sleep_sec(n)
            rec = records[cursor % n]
            cursor = (cursor + 1) % n
            post = rec.post
            host, port = parse_probe_addr(post)
            if host is None:
                await asyncio.sleep(tick_sleep)
                continue

            await probe_guest_for_record(rec)
        except Exception as e:
            print(f"guest_probe_loop error: {e}")

        await asyncio.sleep(tick_sleep)


def run_migrations() -> None:
    """Alembic マイグレーションを head まで適用する (起動時に別スレッドで実行)。"""
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(APP_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(APP_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", DATABASE_URL)
    command.upgrade(cfg, "head")


@asynccontextmanager
async def lifespan(app: FastAPI):
    global SERVER_STARTED_AT
    if DATABASE_URL:
        await asyncio.to_thread(run_migrations)
        db.init_engine(DATABASE_URL)
    if await asyncio.to_thread(geoip.ensure_geoip_db):
        await asyncio.to_thread(geoip.init_geoip)
    await _hydrate_records_from_redis()
    await _hydrate_chat_from_redis()
    await asyncio.to_thread(_hydrate_announcement)
    SERVER_STARTED_AT = time.time()
    await client_release.get_latest_release()
    cleanup_task = asyncio.create_task(cleanup_loop())
    guest_probe_task = asyncio.create_task(guest_probe_loop())
    try:
        await INTEGRATIONS.start()
        await UDP_LOBBY.start()
        yield
    finally:
        cleanup_task.cancel()
        guest_probe_task.cancel()
        await UDP_LOBBY.stop()
        await INTEGRATIONS.stop()
        await asyncio.gather(cleanup_task, guest_probe_task, return_exceptions=True)
        await asyncio.to_thread(close_transports)
        if db.is_configured():
            await db.dispose()


def integration_posts() -> list[dict[str, Any]]:
    """Do not export expired listings while waiting for the cleanup tick."""
    now = time.time()
    return [
        {**asdict(rec.post), **integrations.author_fields(rec)} for rec in list(RECORDS.values())
        if record_is_listed(rec) and now - rec.post.updated_at < post_record_ttl(rec)
    ]


INTEGRATIONS = integrations.IntegrationService(integration_posts, PUBLIC_BASE_URL)


def make_udp_record(body: udp_lobby.Registration, monitor: udp_lobby.Monitor) -> PostRecord:
    now = now_ts()
    post = Post(
        rank="", post_type="casual", addr=body.addr, owner_name=body.owner_name,
        comment=body.comment, stream_url=body.stream_url,
        created_at=now, updated_at=now, supports_messages=False, ping_warn_enabled=False,
    )
    geoip.apply_country_from_addr(post, addr=post.addr)
    # external_user_id is namespaced by the trusted integration, NOT an asobby
    # account/Discord identity. Do not touch user IP history or rank tables.
    return PostRecord(post=post, owner_token=secrets.token_urlsafe(24), creator_ip="", monitor=monitor)


UDP_LOBBY = udp_lobby.Service(
    records=RECORDS, integrations=INTEGRATIONS, make_record=make_udp_record,
    save=lambda rec: post_redis.save_record_dict(post_record_to_dict(rec), ttl_sec=None),
    delete=post_redis.delete_record, publish=HUB.publish,
    probe=lambda addr, **kwargs: udp_probe.check(
        addr, echo=soku_echo_packet(), lock=_probe_lock,
        bind_host=_probe_bind_addr(), bind_port=PROBE_BIND_PORT,
        relay=AUTOPUNCH_RELAY, **kwargs,
    ),
    enabled=lambda: HOSTCHECK_ENABLED,
    stream_allowed=lambda value: is_allowed_stream_url(value),
)
app = FastAPI(title="asobby api", version="0.2", lifespan=lifespan)
CHAT_SYNC = chat_sync.Service(
    integrations=INTEGRATIONS, read=_lobby_chat_records, append=_append_lobby_chat,
    validate=_validate_chat_text, lock=LOBBY_CHAT_LOCK,
)
app.include_router(chat_sync.build_router(CHAT_SYNC))
app.include_router(udp_lobby.build_router(UDP_LOBBY))
app.include_router(integrations.build_router(
    INTEGRATIONS,
    lambda request: resolve_session(request),
    lambda user_id: is_admin_user(user_id),
))

CANONICAL_HOST = (urlparse(PUBLIC_BASE_URL).hostname or "").lower()


@app.middleware("http")
async def redirect_to_canonical_host(request: Request, call_next):
    """fly.dev 等の代替ホストはカスタムドメインへ寄せる (OAuth / Cookie 整合)。"""
    if not CANONICAL_HOST:
        return await call_next(request)
    host = (request.headers.get("host") or "").split(":")[0].lower()
    if host.endswith(".fly.dev") and host != CANONICAL_HOST:
        target = PUBLIC_BASE_URL.rstrip("/") + request.url.path
        if request.url.query:
            target += "?" + request.url.query
        return RedirectResponse(target, status_code=301)
    return await call_next(request)


@app.middleware("http")
async def client_update_headers(request: Request, call_next):
    response = await call_next(request)
    client_ver = (request.headers.get("X-Asobby-Client-Version") or "").strip()
    if not client_ver:
        return response
    latest = client_release.cached_latest()
    if latest is None:
        latest = await client_release.get_latest_release()
    if latest and client_release.is_older(client_ver, latest["version"]):
        response.headers["X-Asobby-Client-Update"] = latest["tag"]
        download = latest.get("html_url") or latest.get("download_url") or ""
        if download:
            response.headers["X-Asobby-Client-Download"] = download
    return response


def client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for")
    if xff:
        ip = xff.split(",")[0].strip()
        if ip:
            return ip

    xri = request.headers.get("x-real-ip")
    if xri:
        return xri.strip()

    return request.client.host if request.client else ""


def client_version_from_request(request: Request) -> str:
    return (request.headers.get("X-Asobby-Client-Version") or "").strip()[:32]


def _min_client_enforce_active() -> bool:
    """旧クライアント拒否期限を過ぎているか。期限未設定なら拒否しない。"""
    if not MIN_CLIENT_ENFORCE_AT:
        return False
    try:
        enforce_at = datetime.fromisoformat(MIN_CLIENT_ENFORCE_AT)
    except ValueError:
        return False
    if enforce_at.tzinfo is None:
        enforce_at = enforce_at.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) >= enforce_at


async def enforce_min_client_version(request: Request) -> None:
    """最低バージョン未満のクライアントの操作を 426 で拒否する (期限後のみ)。

    バージョンヘッダーなし = 対応前の旧クライアントとして扱う。
    """
    if not MIN_CLIENT_VERSION or not _min_client_enforce_active():
        return
    client_ver = client_version_from_request(request)
    if client_ver and not client_release.is_older(client_ver, MIN_CLIENT_VERSION):
        return
    latest = await client_release.get_latest_release()
    download = ""
    if latest:
        download = latest.get("html_url") or latest.get("download_url") or ""
    raise HTTPException(
        status_code=426,
        detail={
            "reason": "client_outdated",
            "min_version": MIN_CLIENT_VERSION,
            "download_url": download,
        },
    )


# ----------------------------
# お知らせ (管理者が設定する重要告知)
# ----------------------------
ANNOUNCEMENT: dict[str, Any] | None = None


def _hydrate_announcement() -> None:
    global ANNOUNCEMENT
    try:
        ANNOUNCEMENT = post_redis.load_announcement()
    except Exception as e:
        print(f"announcement load error: {e}")


def _persist_announcement() -> None:
    try:
        post_redis.save_announcement(ANNOUNCEMENT)
    except Exception as e:
        print(f"announcement save error: {e}")


def sorted_public_posts() -> list[dict[str, Any]]:
    return sorted(
        (asdict(r.post) for r in RECORDS.values() if record_is_listed(r)),
        key=post_sort_key,
    )


def user_has_other_posts(user_id: str) -> bool:
    if not user_id:
        return False
    return any(record_is_listed(rec) and rec.owner_user_id != user_id for rec in RECORDS.values())


def is_other_post(rec: PostRecord, user_id: str, user_name: str) -> bool:
    if user_id and rec.owner_user_id == user_id:
        return False
    if user_name and rec.post.owner_name == user_name:
        return False
    return True


def ping_passes_notify(prefs: dict[str, Any], ping_ms: Optional[int]) -> bool:
    max_ping = int(prefs.get("max_ping_ms", 60))
    if prefs.get("require_ping"):
        return ping_ms is not None and ping_ms <= max_ping
    if ping_ms is not None and ping_ms > max_ping:
        return False
    return True


def classify_post_notify(
    post: Post,
    *,
    prefs: dict[str, Any],
    viewer_rank: str,
    ping_ms: Optional[int] = None,
) -> tuple[bool, bool]:
    """Returns (ranked_notify, casual_notify) for a single post."""
    if prefs.get("exclude_in_battle") and (
        post.guest_connected or post.net_status == NET_BATTLE
    ):
        return False, False
    if not ping_passes_notify(prefs, ping_ms):
        return False, False

    post_type = post.post_type or "casual"
    ranked = False
    casual = False
    if post_type == "ranked":
        if prefs.get("ranked_enabled", True):
            if prefs.get("ranked_same_band_only", True):
                band = (viewer_rank or "").lower()
                if band and (post.rank or "easy").lower() == band:
                    ranked = True
            else:
                ranked = True
    elif prefs.get("casual_enabled", True):
        casual = True
    return ranked, casual


def compute_favicon_badges(
    user_id: str,
    user_name: str,
    viewer_rank: str,
    prefs: dict[str, Any],
    ping_by_post_id: Optional[dict[str, Optional[int]]] = None,
) -> dict[str, bool]:
    ranked_any = False
    casual_any = False
    pings = ping_by_post_id or {}
    for rec in RECORDS.values():
        if not record_is_listed(rec):
            continue
        if not is_other_post(rec, user_id, user_name):
            continue
        ping_ms = pings.get(rec.post.id)
        ranked, casual = classify_post_notify(
            rec.post,
            prefs=prefs,
            viewer_rank=viewer_rank,
            ping_ms=ping_ms,
        )
        ranked_any = ranked_any or ranked
        casual_any = casual_any or casual
    return {"ranked": ranked_any, "casual": casual_any}


def get_record_or_raise(post_id: str, owner_token: str) -> PostRecord:
    rec = RECORDS.get(post_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="post not found")
    if not secrets.compare_digest(rec.owner_token, owner_token):
        raise HTTPException(status_code=403, detail="invalid owner_token")
    return rec


def post_ping_warn_threshold(post: Post) -> int:
    if not post.ping_warn_enabled:
        return PING_WARN_MS_MAX + 1
    if post.giuroll:
        return int(post.ping_warn_giuroll_ms or PING_WARN_GIUROLL_MS_DEFAULT)
    return int(post.ping_warn_ms or PING_WARN_MS_DEFAULT)


def viewer_may_report_ping(rec: PostRecord, user_id: str, ip: str) -> bool:
    """接続中ゲスト本人だけが ping-report できる。"""
    if rec.guest_user_id:
        return rec.guest_user_id == user_id
    if rec.guest_ip:
        return rec.guest_ip == ip
    return False


def cleanup_message_state_for_post(post_id: str) -> None:
    """投稿削除時に MESSAGE_LAST_SENT / PING_REPORT_LAST の該当エントリを掃除する。"""
    for key in [k for k in MESSAGE_LAST_SENT if k[1] == post_id]:
        MESSAGE_LAST_SENT.pop(key, None)
    for key in [k for k in PING_REPORT_LAST if k[1] == post_id]:
        PING_REPORT_LAST.pop(key, None)


# ----------------------------
# Routes
# ----------------------------
@app.get("/stats")
async def stats_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "stats.html")


@app.get("/guide")
async def guide_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "guide.html")


@app.get("/privacy", include_in_schema=False)
async def privacy_page(lang: str = "ja") -> FileResponse:
    # Public even when OAuth/DB is unavailable. Never interpolate user input
    # into a filename; both languages work without JS, cookies or analytics.
    filename = "privacy-en.html" if lang == "en" else "privacy.html"
    return FileResponse(
        STATIC_DIR / filename,
        headers={"Cache-Control": "no-cache", "Referrer-Policy": "no-referrer"},
    )


@app.get("/settings")
async def settings_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "settings.html")


@app.get("/players")
@app.get("/players/{user_id}")
@app.get("/profile")
async def players_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "players.html")


async def refresh_profile_names(user: db.User) -> None:
    """Persist and broadcast name changes, including already active listings."""
    for rec in list(RECORDS.values()):
        changed = False
        if rec.monitor is None and rec.owner_user_id == user.id:
            rec.post.owner_name = db.lobby_display_name(user)
            rec.post.owner_profile_url = f"/players/{quote(user.id, safe='')}"
            changed = True
        if rec.post.guest_user_id == user.id:
            rec.post.guest_name = db.lobby_display_name(user)
            changed = True
        if changed:
            await _persist_record(rec)
            await HUB.publish("upsert", asdict(rec.post))


app.include_router(player_profiles.build_router(resolve_session, refresh_profile_names))


@app.get("/favicon.ico", include_in_schema=False)
async def favicon_ico() -> FileResponse:
    return FileResponse(STATIC_DIR / "favicon.ico", media_type="image/x-icon")


def _match_is_win(match: db.Match, user_id: str) -> bool:
    if match.host_user_id == user_id:
        return match.winner == "host"
    return match.winner == "guest"


async def evaluate_rank(user_id: str) -> Optional[str]:
    """現ランクでの直近ランクマ勝率に基づき昇降格する。変更があれば新ランクを返す。"""
    user = await db.get_user(user_id)
    if user is None:
        return None
    rank = user.rank
    if rank == "ph":
        return None

    rules = RANK_LADDER.get(rank)
    if rules is None:
        return None

    matches = await db.fetch_ranked_matches_at_current_rank(
        user_id, limit=RANKED_EVAL_WINDOW
    )
    games = len(matches)
    if games < RANKED_EVAL_MIN_GAMES:
        return None

    wins = sum(1 for m in matches if _match_is_win(m, user_id))
    win_rate = wins / games

    new_rank: Optional[str] = None
    demote_at = rules.get("demote_at")
    if demote_at is not None and win_rate < demote_at:
        new_rank = rules.get("demote_to")
    else:
        promote_at = rules.get("promote_at")
        if promote_at is not None and win_rate >= promote_at:
            new_rank = rules.get("promote_to")

    if new_rank and new_rank != rank:
        if not await db.set_user_rank(user_id, new_rank, expected_state=(rank, user.rank_changed_at)):
            return None  # A manual choice or another evaluation already won.
        print(f"rank change: user={user_id} {rank} -> {new_rank} (win_rate={win_rate:.3f}, games={games})")
        return new_rank
    return None


async def update_trueskill_ratings(
    host_user_id: str,
    guest_user_id: str,
    winner: str,
    host_char: Optional[int] = None,
    guest_char: Optional[int] = None,
) -> None:
    """ph 同士のランクマ対戦確定時にキャラ別 TrueSkill レートを更新する。"""
    if not valid_ph_char(host_char) or not valid_ph_char(guest_char):
        return
    assert host_char is not None and guest_char is not None

    host_info = await db.get_user_rank(host_user_id)
    guest_info = await db.get_user_rank(guest_user_id)
    if host_info is None or guest_info is None:
        return
    host_rank, host_mu, host_sigma = host_info
    guest_rank, guest_mu, guest_sigma = guest_info
    if host_rank != "ph" or guest_rank != "ph":
        return

    host_char_info = await db.get_char_rating(host_user_id, host_char)
    guest_char_info = await db.get_char_rating(guest_user_id, guest_char)
    if host_char_info is None:
        await db.init_ph_char_ratings(host_user_id, host_mu, host_sigma)
        host_char_info = (host_mu, host_sigma)
    if guest_char_info is None:
        await db.init_ph_char_ratings(guest_user_id, guest_mu, guest_sigma)
        guest_char_info = (guest_mu, guest_sigma)

    host_rating = trueskill.Rating(mu=host_char_info[0], sigma=host_char_info[1])
    guest_rating = trueskill.Rating(mu=guest_char_info[0], sigma=guest_char_info[1])

    if winner == "draw":
        new_host, new_guest = trueskill.rate_1vs1(host_rating, guest_rating, drawn=True)
    elif winner == "host":
        new_host, new_guest = trueskill.rate_1vs1(host_rating, guest_rating)
    else:
        new_guest, new_host = trueskill.rate_1vs1(guest_rating, host_rating)

    await db.set_char_rating(host_user_id, host_char, new_host.mu, new_host.sigma)
    await db.set_char_rating(guest_user_id, guest_char, new_guest.mu, new_guest.sigma)
    await db.sync_user_aggregate_rating(host_user_id)
    await db.sync_user_aggregate_rating(guest_user_id)


def compute_ranked_stats(matches: list[db.Match], user_id: str) -> dict[str, Any]:
    total = _bucket_stats(matches, user_id)
    recent = _bucket_stats(matches[:RANKED_EVAL_WINDOW], user_id)
    return {
        "total": total,
        "recent50": {
            "games": recent["games"],
            "wins": recent["wins"],
            "win_rate": recent["win_rate"],
        },
    }


async def host_rank_for_post(owner_user_id: str) -> dict[str, Any]:
    """Server-owned rank evidence; never infer intent from an initial choice."""
    rank_info = (
        await db.get_user_rank_evidence(owner_user_id)
        if owner_user_id and db.is_configured() else None
    )
    if rank_info is None:
        return {"rank": "normal", "rating": None, "rank_status": "unknown", "ranked_games": None}
    rank, mu, sigma, locked, games = rank_info
    rating = display_rating(mu, sigma) if rank == "ph" else None
    status = (
        "ranked" if games >= RANKED_EVAL_MIN_GAMES else
        "provisional" if games > 0 else
        "initial" if locked else "unset"
    )
    return {"rank": rank, "rating": rating, "rank_status": status, "ranked_games": games}


def apply_post_rank(rec: PostRecord, details: dict[str, Any]) -> bool:
    changed = any(getattr(rec.post, key) != value for key, value in details.items())
    old_rank = rec.post.rank
    for key, value in details.items():
        setattr(rec.post, key, value)
    if old_rank != rec.post.rank:
        refresh_ranked_active(rec)
    return changed


async def refresh_active_post_ranks(user_ids: set[str]) -> None:
    """Publish choices/results immediately without renewing a host's lease."""
    for user_id in user_ids - {""}:
        records = [r for r in RECORDS.values() if r.monitor is None
                   and user_id in (r.owner_user_id, r.guest_user_id)]
        if not records:
            continue
        details = await host_rank_for_post(user_id)
        for rec in records:
            if RECORDS.get(rec.post.id) is not rec:
                continue
            changed = apply_post_rank(rec, details) if rec.owner_user_id == user_id else False
            if rec.guest_user_id == user_id and rec.guest_rank != details["rank"]:
                rec.guest_rank = details["rank"]
                refresh_ranked_active(rec)
                changed = True
            if changed:
                await _persist_record(rec)
                if RECORDS.get(rec.post.id) is rec:
                    await HUB.publish("upsert", asdict(rec.post))


def _match_user_view(
    match: db.Match, user_id: str
) -> tuple[Optional[int], Optional[int], str, bool, bool, bool]:
    """視点変換: (自キャラ, 相手キャラ, 相手プロファイル, 勝ち, 負け, 分)"""
    if match.host_user_id == user_id:
        return (
            match.host_char,
            match.guest_char,
            match.guest_profile or "",
            match.winner == "host",
            match.winner == "guest",
            match.winner == "draw",
        )
    return (
        match.guest_char,
        match.host_char,
        match.host_profile or "",
        match.winner == "guest",
        match.winner == "host",
        match.winner == "draw",
    )


def _bucket_stats(matches: list[db.Match], user_id: str) -> dict[str, Any]:
    games = len(matches)
    wins = losses = draws = 0
    for m in matches:
        _, _, _, is_win, is_loss, is_draw = _match_user_view(m, user_id)
        if is_win:
            wins += 1
        elif is_loss:
            losses += 1
        elif is_draw:
            draws += 1
    win_rate = round(wins / games, 4) if games else 0.0
    return {
        "games": games,
        "wins": wins,
        "losses": losses,
        "draws": draws,
        "win_rate": win_rate,
    }


def _personal_win_rate(wins: int, losses: int) -> float:
    """Match the personal Web and Windows views. Draws are games, not decisions."""
    return round(wins / (wins + losses), 4) if wins + losses else 0.0


def _group_by_char(
    matches: list[db.Match], user_id: str, *, mine: bool
) -> list[dict[str, Any]]:
    buckets: dict[int, dict[str, int]] = {}
    for m in matches:
        my_char, opp_char, _, is_win, is_loss, is_draw = _match_user_view(m, user_id)
        char = my_char if mine else opp_char
        if char is None:
            continue
        b = buckets.setdefault(char, {"games": 0, "wins": 0, "losses": 0, "draws": 0})
        b["games"] += 1
        if is_win:
            b["wins"] += 1
        elif is_loss:
            b["losses"] += 1
        elif is_draw:
            b["draws"] += 1
    out = []
    for char, b in buckets.items():
        out.append({
            "char": char,
            "games": b["games"],
            "wins": b["wins"],
            "losses": b["losses"],
            "draws": b["draws"],
            "win_rate": _personal_win_rate(b["wins"], b["losses"]),
        })
    out.sort(key=lambda x: x["games"], reverse=True)
    return out


def _group_by_profile(
    matches: list[db.Match], user_id: str
) -> list[dict[str, Any]]:
    buckets: dict[str, dict[str, int]] = {}
    for m in matches:
        _, _, opp_profile, is_win, is_loss, is_draw = _match_user_view(m, user_id)
        if not opp_profile:
            continue
        b = buckets.setdefault(opp_profile, {"games": 0, "wins": 0, "losses": 0, "draws": 0})
        b["games"] += 1
        if is_win:
            b["wins"] += 1
        elif is_loss:
            b["losses"] += 1
        elif is_draw:
            b["draws"] += 1
    out = []
    for profile, b in buckets.items():
        out.append({
            "profile": profile,
            "games": b["games"],
            "wins": b["wins"],
            "losses": b["losses"],
            "draws": b["draws"],
            "win_rate": _personal_win_rate(b["wins"], b["losses"]),
        })
    out.sort(key=lambda x: x["games"], reverse=True)
    return out


def compute_user_stats(matches: list[db.Match], user_id: str) -> dict[str, Any]:
    total = _bucket_stats(matches, user_id)
    total["win_rate"] = _personal_win_rate(total["wins"], total["losses"])
    recent: dict[str, dict[str, Any]] = {}
    for n in (30, 50, 100):
        subset = _bucket_stats(matches[:n], user_id)
        recent[str(n)] = {
            "games": subset["games"],
            "wins": subset["wins"],
            "win_rate": _personal_win_rate(subset["wins"], subset["losses"]),
        }
    return {
        "total": total,
        "recent": recent,
        "by_my_char": _group_by_char(matches, user_id, mine=True),
        "by_opp_char": _group_by_char(matches, user_id, mine=False),
        "by_opp_profile": _group_by_profile(matches, user_id),
    }


def _filetime_to_played_at(ft: int) -> datetime:
    """天則観 FILETIME (JST 壁時計) を UTC の played_at に変換する。"""
    unix_like = ft / 10_000_000 - 11644473600
    jst_dt = datetime.fromtimestamp(unix_like, tz=timezone.utc).replace(tzinfo=JST)
    return jst_dt.astimezone(timezone.utc)


def _decode_tsk_name(raw: bytes | str | None) -> str:
    """天則観の CP932 プロファイル名をデコードする。"""
    if raw is None:
        return ""
    if isinstance(raw, str):
        return raw[:64]
    try:
        return raw.decode("cp932", errors="replace")[:64]
    except Exception:
        return ""


def _tsk_match_id(user_id: str, ft: int) -> str:
    return hashlib.md5(f"tsk:{user_id}:{ft}".encode()).hexdigest()


def _dt_ts(dt: datetime) -> float:
    """datetime を UTC タイムスタンプに正規化する (naive は UTC 扱い)。"""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc).timestamp()
    return dt.timestamp()


def _is_near_existing(
    played_at: datetime,
    existing_ts: list[float],
    *,
    window_sec: int = 30,
) -> bool:
    """existing_ts (昇順) に ±window_sec 以内の時刻があるか bisect で判定する。"""
    if not existing_ts:
        return False
    ts = _dt_ts(played_at)
    lo = bisect.bisect_left(existing_ts, ts - window_sec)
    hi = bisect.bisect_right(existing_ts, ts + window_sec)
    for i in range(lo, hi):
        if abs(existing_ts[i] - ts) <= window_sec:
            return True
    return False


def _parse_tsk_db(
    data: bytes,
    user_id: str,
    existing_ids: set[str],
    existing_ts: list[float],
    now_ft: int,
) -> tuple[list[dict[str, Any]], int, int, int]:
    """天則観 SQLite を解析し、(insert 行, skipped_duplicate, skipped_invalid, total) を返す。"""
    skipped_duplicate = 0
    skipped_invalid = 0
    total = 0
    to_insert: list[dict[str, Any]] = []
    seen_ids: set[str] = set(existing_ids)

    tmp_path: Optional[str] = None
    conn: Optional[sqlite3.Connection] = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            tmp.write(data)
            tmp_path = tmp.name

        conn = sqlite3.connect(f"file:{tmp_path}?mode=ro", uri=True)
        conn.text_factory = bytes
        cur = conn.cursor()

        try:
            cur.execute("SELECT COUNT(*) FROM trackrecord123")
            total = int(cur.fetchone()[0])
        except sqlite3.Error as e:
            raise HTTPException(status_code=422, detail=f"invalid tsk database: {e}") from e

        if total > TSK_IMPORT_MAX_ROWS:
            raise HTTPException(status_code=413, detail="too many rows in tsk database")

        cur.execute(
            "SELECT timestamp, p1name, p1id, p1win, p2name, p2id, p2win "
            "FROM trackrecord123"
        )
        for row in cur.fetchall():
            ft, p1name, p1id, p1win, p2name, p2id, p2win = row

            if not isinstance(ft, int):
                skipped_invalid += 1
                continue
            if ft < TSK_FILETIME_MIN or ft > now_ft:
                skipped_invalid += 1
                continue

            try:
                p1id = int(p1id)
                p2id = int(p2id)
                p1win = int(p1win)
                p2win = int(p2win)
            except (TypeError, ValueError):
                skipped_invalid += 1
                continue

            if not (0 <= p1win <= 9 and 0 <= p2win <= 9):
                skipped_invalid += 1
                continue
            if p1win == p2win or max(p1win, p2win) < 2:
                skipped_invalid += 1
                continue
            if not (0 <= p1id <= 19 and 0 <= p2id <= 19):
                skipped_invalid += 1
                continue

            match_id = _tsk_match_id(user_id, ft)
            if match_id in seen_ids:
                skipped_duplicate += 1
                continue

            played_at = _filetime_to_played_at(ft)
            if _is_near_existing(played_at, existing_ts):
                skipped_duplicate += 1
                continue

            winner = "host" if p1win > p2win else "guest"
            to_insert.append({
                "id": match_id,
                "host_user_id": user_id,
                "guest_user_id": None,
                "host_ip": "",
                "guest_ip": "",
                "winner": winner,
                "host_char": p1id,
                "guest_char": p2id,
                "host_wins": p1win,
                "guest_wins": p2win,
                "host_profile": _decode_tsk_name(p1name),
                "guest_profile": _decode_tsk_name(p2name),
                "ranked": False,
                "source": "import",
                "played_at": played_at,
            })
            seen_ids.add(match_id)
            bisect.insort(existing_ts, _dt_ts(played_at))

        return to_insert, skipped_duplicate, skipped_invalid, total
    finally:
        if conn is not None:
            conn.close()
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


@app.post("/import/tensokukan")
async def import_tensokukan(request: Request) -> dict[str, Any]:
    """天則観 (tsk) の SQLite 戦績 DB をインポートする。"""
    sess = await resolve_session(request)
    if sess is None:
        raise HTTPException(status_code=401, detail="invalid or expired session")
    if not db.is_configured():
        return {"ok": True, "imported": 0}

    data = await request.body()
    if not data:
        raise HTTPException(status_code=422, detail="empty body")
    if len(data) > TSK_IMPORT_MAX_BYTES:
        raise HTTPException(status_code=413, detail="tsk database too large")
    if not data.startswith(TSK_SQLITE_MAGIC):
        raise HTTPException(status_code=422, detail="not a sqlite database")

    user_id = sess["id"]
    # 現在+1日を FILETIME 上限にする (JST 壁時計)
    now_jst = datetime.now(JST)
    now_unix_like = datetime(
        now_jst.year, now_jst.month, now_jst.day,
        now_jst.hour, now_jst.minute, now_jst.second,
        tzinfo=timezone.utc,
    ).timestamp() + 86400
    now_ft = int((now_unix_like + 11644473600) * 10_000_000)

    existing_times = await db.fetch_user_match_times(user_id, exclude_source="import")
    existing_ts = [_dt_ts(t) for t in existing_times]

    # 解析は CPU/IO を食うのでワーカースレッドで行う (イベントループを塞がない)
    parsed, dup1, inv, total = await asyncio.to_thread(
        _parse_tsk_db, data, user_id, set(), list(existing_ts), now_ft
    )
    skipped_duplicate = dup1
    skipped_invalid = inv

    if parsed:
        candidate_ids = [r["id"] for r in parsed]
        existing_ids = await db.filter_existing_match_ids(candidate_ids)
        if existing_ids:
            filtered: list[dict[str, Any]] = []
            for row in parsed:
                if row["id"] in existing_ids:
                    skipped_duplicate += 1
                else:
                    filtered.append(row)
            parsed = filtered

    imported = await db.bulk_insert_matches(parsed)
    return {
        "ok": True,
        "imported": imported,
        "skipped_duplicate": skipped_duplicate,
        "skipped_invalid": skipped_invalid,
        "total": total,
    }


def _sync_match_id(user_id: str, client_id: str) -> str:
    return hashlib.md5(f"sync:{user_id}:{client_id}".encode()).hexdigest()


def _parse_sync_played_at(ts: float) -> Optional[datetime]:
    """unix 秒を UTC datetime に変換。2004 年以前や未来+1 日は None。"""
    try:
        dt = datetime.fromtimestamp(ts, tz=timezone.utc)
    except (OSError, OverflowError, ValueError):
        return None
    if dt < _SYNC_PLAYED_AT_MIN:
        return None
    if dt > db.utcnow() + timedelta(days=1):
        return None
    return dt


def _resolve_report_played_at(ts: float) -> datetime:
    parsed = _parse_sync_played_at(ts)
    return parsed if parsed is not None else db.utcnow()


async def _find_dedup_match(
    played_at: datetime,
    winner: str,
    host_profile: str,
    guest_profile: str,
    *,
    my_side: Literal["host", "guest", "client"],
    reporter_id: str = "",
) -> Optional[db.Match]:
    """Legacy-only, bounded matching. Never fall back to an unrelated past game."""
    near = await db.find_near_match_by_profiles(
        played_at,
        winner,
        host_profile,
        guest_profile,
        window_sec=db.MATCH_DEDUP_WINDOW_SEC,
        reporter_id=reporter_id,
        side="host" if my_side == "host" else "guest",
    )
    if near is not None:
        return near
    return None


async def _submit_identified_result(user_id: str, side: str, body: ResultIdentityIn, payload: dict) -> dict:
    if not body.client_id:
        raise HTTPException(status_code=422, detail="report v2 requires client_id")
    try:
        result = await match_identity.submit(
            user_id=user_id, client_id=body.client_id, match_id=body.match_id,
            side=side, payload=payload, ranked_limit=RANKED_SESSION_MAX_GAMES,
            gap_minutes=RANKED_SESSION_GAP_MINUTES,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if result.get("recorded") and result.get("ranked"):
        match = await db.get_match_by_id(result["match_id"])
        if match is not None:
            ses = await get_or_create_ranked_session(match.host_user_id, match.guest_user_id, match.match_rank)
            ses.games = await db.count_ranked_pair_streak_before(
                match.host_user_id, match.guest_user_id,
                before=db.utcnow() + timedelta(microseconds=1), match_rank=match.match_rank,
                gap_minutes=RANKED_SESSION_GAP_MINUTES,
            )
            ses.last_game_at = time.time()
            result["ranked_session"] = ses.info()
            for rec in RECORDS.values():
                if (rec.owner_user_id, rec.guest_user_id) == (match.host_user_id, match.guest_user_id):
                    rec.session_games = ses.games
            # Rank evaluation is repeatable; TrueSkill and rank locking already
            # happened atomically with the unique match insert.
            for uid in (match.host_user_id, match.guest_user_id):
                if uid:
                    await evaluate_rank(uid)
            await refresh_active_post_ranks({match.host_user_id, match.guest_user_id})
    return result


async def _legacy_clock_guard(user_id: str, side: str, payload: dict, *, live: bool = True, client_id: str = "") -> Optional[dict]:
    reported_at = match_identity.client_time(payload)
    if live and reported_at is not None and abs((db.utcnow() - reported_at).total_seconds()) > 90:
        return await match_identity.quarantine(user_id, side, payload, "legacy_clock_skew_or_delay", client_id)
    reported_at = reported_at or db.utcnow()
    if payload.get("host_profile") and payload.get("guest_profile"):
        async with db.session() as s:
            identity_column = db.BattleTicket.host_user_id if side == "host" else db.BattleTicket.guest_user_id
            active_v2 = await s.scalar(select(db.BattleTicket).where(
                identity_column == user_id,
                db.BattleTicket.host_profile == payload["host_profile"],
                db.BattleTicket.guest_profile == payload["guest_profile"],
                db.BattleTicket.started_at >= db.utcnow() - timedelta(hours=2),
            ).limit(1))
            if active_v2 is not None:
                return await match_identity.quarantine(user_id, side, payload, "legacy_missing_shared_id", client_id)
            identity_column = db.Match.host_user_id if side == "host" else db.Match.guest_user_id
            candidates = list((await s.scalars(select(db.Match).where(
                (identity_column == user_id) | identity_column.is_(None),
                db.Match.host_profile == payload["host_profile"],
                db.Match.guest_profile == payload["guest_profile"],
                db.Match.played_at >= reported_at - timedelta(seconds=90),
                db.Match.played_at <= reported_at + timedelta(seconds=90),
            ).limit(3))).all())
        if candidates:
            compatible = [m for m in candidates if abs((match_identity.utc(m.played_at) - reported_at).total_seconds()) <= db.MATCH_DEDUP_WINDOW_SEC
                          and m.winner == payload.get("winner")
                          and all(_actual_character(m, side) == payload.get(f"{side}_char") for side in ("host", "guest"))]
            if len(compatible) != 1:
                return await match_identity.quarantine(user_id, side, payload, "legacy_ambiguous_match", client_id)
    return None


def _actual_character(match: db.Match, side: str) -> Optional[int]:
    actual = getattr(match, f"{side}_actual_char", None)
    return actual if actual is not None else getattr(match, f"{side}_char")


def _match_character_metadata(match: db.Match) -> dict[str, Any]:
    return {f"{side}_{field}": getattr(match, f"{side}_{field}", None)
            for side in ("host", "guest") for field in ("actual_char", "random")}


def _match_to_stats_item(match: db.Match, user_id: str, has_replay: bool) -> dict[str, Any]:
    my_side = "host" if match.host_user_id == user_id else "client"
    return {
        "id": match.id,
        "played_at": _dt_ts(match.played_at) if match.played_at else 0.0,
        "my_side": my_side,
        "winner": match.winner,
        "host_char": match.host_char,
        "guest_char": match.guest_char,
        **_match_character_metadata(match),
        "host_profile": match.host_profile or "",
        "guest_profile": match.guest_profile or "",
        "ranked": match.ranked,
        "match_rank": match.match_rank,
        "host_wins": match.host_wins,
        "guest_wins": match.guest_wins,
        "source": match.source,
        "has_replay": has_replay,
    }


def _content_disposition_attachment(filename: str) -> str:
    """RFC 5987 対応の Content-Disposition を生成する。"""
    safe_ascii = _FILENAME_UNSAFE_RE.sub("_", filename or "replay.rep")
    try:
        safe_ascii.encode("ascii")
        ascii_name = safe_ascii
    except UnicodeEncodeError:
        ext = os.path.splitext(safe_ascii)[1]
        ascii_name = "replay" + (ext if ext.isascii() else ".rep")
    if ascii_name != filename:
        return (
            f'attachment; filename="{ascii_name}"; '
            f"filename*=UTF-8''{quote(filename)}"
        )
    return f'attachment; filename="{ascii_name}"'


def _parse_jst_date_start(date_str: str) -> Optional[datetime]:
    """YYYY-MM-DD を JST 00:00:00 として UTC datetime に変換する。"""
    try:
        dt = datetime.strptime(date_str.strip(), "%Y-%m-%d")
    except ValueError:
        return None
    return dt.replace(tzinfo=JST).astimezone(timezone.utc)


def _parse_jst_date_end(date_str: str) -> Optional[datetime]:
    """YYYY-MM-DD を JST 23:59:59 として UTC datetime に変換する。"""
    try:
        dt = datetime.strptime(date_str.strip(), "%Y-%m-%d")
    except ValueError:
        return None
    return dt.replace(hour=23, minute=59, second=59, tzinfo=JST).astimezone(timezone.utc)


def _participant_rank_key(user: Optional[db.User]) -> tuple[int, float]:
    """ランクソート用キー (rank_order, rating)。ユーザー不明は最低。"""
    if user is None:
        return (-1, -1.0)
    rank_order = RANK_ORDER.get(user.rank, -1)
    rating = display_rating(user.ts_mu, user.ts_sigma) if user.rank == "ph" else -1.0
    return (rank_order, rating)


def _match_rank_sort_key(
    host_user: Optional[db.User], guest_user: Optional[db.User]
) -> tuple[int, float]:
    """参加者の高い方の (rank_order, rating) を返す。"""
    return max(_participant_rank_key(host_user), _participant_rank_key(guest_user))


def _user_rank_rating(user: Optional[db.User]) -> tuple[Optional[str], Optional[float]]:
    if user is None:
        return None, None
    rating = display_rating(user.ts_mu, user.ts_sigma) if user.rank == "ph" else None
    return user.rank, rating


def _replay_search_item(
    match: db.Match,
    filename: str,
    host_user: Optional[db.User],
    guest_user: Optional[db.User],
) -> dict[str, Any]:
    host_rank, host_rating = _user_rank_rating(host_user)
    guest_rank, guest_rating = _user_rank_rating(guest_user)
    return {
        "match_id": match.id,
        "played_at": _dt_ts(match.played_at) if match.played_at else 0.0,
        "winner": match.winner,
        "host_char": match.host_char,
        "guest_char": match.guest_char,
        **_match_character_metadata(match),
        "host_profile": match.host_profile or "",
        "guest_profile": match.guest_profile or "",
        "host_name": host_user.name if host_user else None,
        "guest_name": guest_user.name if guest_user else None,
        "host_rank": host_rank,
        "guest_rank": guest_rank,
        "host_rating": host_rating,
        "guest_rating": guest_rating,
        "filename": filename,
        "ranked": match.ranked,
        "match_rank": match.match_rank,
    }


def _sync_row_from_item(user_id: str, item: SyncMatchIn, match_id: str, played_at: datetime) -> dict[str, Any]:
    my_char = _normalize_char(item.my_char)
    opp_char = _normalize_char(item.opp_char)
    score = _score_kwargs(item.host_wins, item.guest_wins)
    if item.my_side == "host":
        return {
            "id": match_id,
            "host_user_id": user_id,
            "guest_user_id": None,
            "host_ip": "",
            "guest_ip": "",
            "winner": item.winner,
            "host_char": my_char,
            "guest_char": opp_char,
            "host_profile": item.my_profile,
            "guest_profile": item.opp_profile,
            "ranked": item.ranked,
            "match_rank": item.match_rank,
            "source": "sync",
            "played_at": played_at,
            **score,
        }
    return {
        "id": match_id,
        "host_user_id": None,
        "guest_user_id": user_id,
        "host_ip": "",
        "guest_ip": "",
        "winner": item.winner,
        "host_char": opp_char,
        "guest_char": my_char,
        "host_profile": item.opp_profile,
        "guest_profile": item.my_profile,
        "ranked": item.ranked,
        "match_rank": item.match_rank,
        "source": "sync",
        "played_at": played_at,
        **score,
    }


@app.get("/stats/me/matches")
async def stats_me_matches(
    request: Request,
    response: Response,
    since: float = 0,
    limit: int = 500,
    date_from: str = "",
    date_to: str = "",
) -> dict[str, Any]:
    """確定行だけを同期する。個人用の未確定報告は別の経路で取得する。"""
    response.headers["Cache-Control"] = "private, no-store"
    sess = await resolve_session(request)
    if sess is None:
        raise HTTPException(status_code=401, detail="invalid or expired session")
    if not db.is_configured():
        return {"ok": True, "user_id": sess["id"], "matches": [], "total": 0}

    limit = min(max(1, limit), 5000)
    dt_from = _parse_jst_date_start(date_from) if date_from.strip() else None
    dt_to = _parse_jst_date_end(date_to) if date_to.strip() else None
    rows = await db.fetch_user_matches_since(
        sess["id"],
        since_ts=since,
        limit=limit,
        date_from=dt_from,
        date_to=dt_to,
    )
    matches = [_match_to_stats_item(m, sess["id"], has_replay) for m, has_replay in rows]
    async with db.session() as s:
        reports = (await s.scalars(select(db.MatchReport).where(
            db.MatchReport.user_id == sess["id"],
            db.MatchReport.match_id.in_([item["id"] for item in matches]),
            db.MatchReport.status == "confirmed",
        ))).all()
    report_ids = {r.match_id: r.client_id for r in reports}
    for item in matches:
        if item["id"] in report_ids:
            item.update(report_version=2, client_id=report_ids[item["id"]])
    total = await db.count_user_matches(sess["id"])
    return {"ok": True, "user_id": sess["id"], "matches": matches, "total": total}


@app.get("/replays")
async def replays_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "replays.html")


@app.get("/replays/search")
async def search_replays(
    player: str = "",
    char1: Optional[int] = Query(None, ge=0, le=20),
    char2: Optional[int] = Query(None, ge=0, le=20),
    date_from: str = "",
    date_to: str = "",
    sort: Literal["date", "rank"] = "date",
    order: Literal["asc", "desc"] = "desc",
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """リプレイ付き対戦を検索する (公開・ログイン不要)。"""
    if not db.is_configured():
        return {"ok": True, "total": 0, "replays": []}

    norm_char1, norm_char2 = char1, char2  # Query-validated; 20 searches Random selections.
    dt_from = _parse_jst_date_start(date_from) if date_from.strip() else None
    dt_to = _parse_jst_date_end(date_to) if date_to.strip() else None
    player_q = player.strip()

    rows = await db.search_replay_matches(
        player=player_q or None,
        char1=norm_char1,
        char2=norm_char2 if norm_char1 is not None else None,
        date_from=dt_from,
        date_to=dt_to,
    )

    reverse = order == "desc"
    if sort == "rank":
        rows.sort(
            key=lambda r: _match_rank_sort_key(r[2], r[3]),
            reverse=reverse,
        )
    else:
        rows.sort(
            key=lambda r: _dt_ts(r[0].played_at) if r[0].played_at else 0.0,
            reverse=reverse,
        )

    total = len(rows)
    page_limit = min(max(1, limit), 100)
    page_offset = max(0, offset)
    page = rows[page_offset : page_offset + page_limit]

    return {
        "ok": True,
        "total": total,
        "replays": [
            _replay_search_item(match, filename, host_user, guest_user)
            for match, filename, host_user, guest_user in page
        ],
    }


@app.get("/replays/players")
async def suggest_replay_players(
    q: str = "",
    limit: int = 10,
) -> dict[str, Any]:
    """リプレイ検索用のプレイヤー名候補 (公開・ログイン不要)。"""
    player_q = q.strip()
    if not player_q:
        return {"ok": True, "suggestions": []}
    if not db.is_configured():
        return {"ok": True, "suggestions": []}

    page_limit = min(max(1, limit), 20)
    users, profiles = await db.suggest_replay_players(player_q, page_limit)

    suggestions: list[dict[str, Any]] = []
    for user in users:
        suggestions.append({
            "kind": "user",
            "name": user.name,
            "user_id": user.id,
            "avatar": user.avatar or None,
        })
    for name in profiles:
        suggestions.append({
            "kind": "profile",
            "name": name,
        })
    return {"ok": True, "suggestions": suggestions[:page_limit]}


@app.get("/replays/{match_id}")
async def download_replay(match_id: str) -> Response:
    """リプレイ (.rep) をダウンロードする (公開・ログイン不要)。"""
    if not db.is_configured():
        raise HTTPException(status_code=404, detail="not found")

    match = await db.get_match_by_id(match_id)
    if match is None:
        raise HTTPException(status_code=404, detail="not found")

    replay = await db.get_replay_for_match(match_id)
    if replay is None:
        raise HTTPException(status_code=404, detail="not found")

    return Response(
        content=replay.data,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": _content_disposition_attachment(replay.filename),
        },
    )


@app.post("/matches/sync")
async def sync_matches(body: SyncMatchesIn, request: Request) -> dict[str, Any]:
    """クライアントのローカル戦績を一括登録する。"""
    sess = await resolve_session(request)
    if sess is None:
        raise HTTPException(status_code=401, detail="invalid or expired session")
    if not db.is_configured():
        return {"ok": True, "results": []}

    user_id = sess["id"]
    results: list[dict[str, Any]] = []

    # Serialize the check and insert for ONE game. A large backlog must
    # yield the lock between rows to time-sensitive live starts and results.
    for item in body.matches:
        identified = item.report_version == 2 or bool(item.match_id)
        async with _match_write("sync", user_id if identified else None):
            if identified:
                host_side = item.my_side == "host"
                payload = {
                    "winner": item.winner, "played_at": item.played_at,
                    "match_id": item.match_id,
                    "duration_sec": item.duration_sec,
                    "host_char": item.my_char if host_side else item.opp_char,
                    "guest_char": item.opp_char if host_side else item.my_char,
                    "host_random": item.host_random, "guest_random": item.guest_random,
                    "host_profile": item.my_profile if host_side else item.opp_profile,
                    "guest_profile": item.opp_profile if host_side else item.my_profile,
                    "host_wins": item.host_wins, "guest_wins": item.guest_wins,
                }
                result = await _submit_identified_result(user_id, "host" if host_side else "guest", item, payload)
                results.append({"client_id": item.client_id, "server_id": result["match_id"],
                                "status": ("imported" if result["newly_recorded"] else "duplicate") if result["recorded"] else result["status"],
                                "reason": result["reason"]})
                continue
            match_id = _sync_match_id(user_id, item.client_id)
            # Another batch could have inserted this legacy ID between rows.
            if await db.get_match_by_id(match_id) is not None:
                results.append({
                    "client_id": item.client_id,
                    "server_id": match_id,
                    "status": "duplicate",
                })
                continue

            played_at = _parse_sync_played_at(item.played_at)
            if played_at is None:
                results.append({
                    "client_id": item.client_id,
                    "server_id": None,
                    "status": "invalid",
                })
                continue

            # A quarantined live report must not re-enter via the old client's
            # delayed/batch sync using a different local UUID.
            async with db.session() as s:
                held = await s.scalar(select(db.MatchReport).where(
                    db.MatchReport.user_id == user_id,
                    db.MatchReport.client_played_at == played_at,
                    db.MatchReport.status.in_(("pending", "conflict")),
                ).limit(1))
            if held is not None:
                result = await match_identity.quarantine(user_id, "host" if item.my_side == "host" else "guest",
                                                        item.model_dump(), held.reason, item.client_id)
                results.append({"client_id": item.client_id, "server_id": None,
                                "status": result["status"], "reason": result["reason"]})
                continue

            host_side = item.my_side == "host"
            guarded = await _legacy_clock_guard(user_id, "host" if host_side else "guest", {
                "winner": item.winner, "played_at": item.played_at,
                "host_profile": item.my_profile if host_side else item.opp_profile,
                "guest_profile": item.opp_profile if host_side else item.my_profile,
                "host_char": item.my_char if host_side else item.opp_char,
                "guest_char": item.opp_char if host_side else item.my_char,
                "host_wins": item.host_wins, "guest_wins": item.guest_wins,
            }, live=False, client_id=item.client_id)
            if guarded is not None:
                results.append({"client_id": item.client_id, "server_id": None,
                                "status": guarded["status"], "reason": guarded["reason"]})
                continue

            # user_id で照合できない相手側報告 (ゲスト未同定の host 報告など)
            # ともプロファイルで照合する
            if item.my_side == "host":
                hp, gp = item.my_profile, item.opp_profile
            else:
                hp, gp = item.opp_profile, item.my_profile
            near_match = await _find_dedup_match(
                played_at, item.winner, hp, gp, my_side=item.my_side, reporter_id=user_id
            )
            if near_match is not None:
                # 既存行に自分の側が未同定で残っていれば紐付ける
                side = "guest" if item.my_side == "client" else item.my_side
                guest_uid = near_match.guest_user_id
                if item.my_side == "host" and not guest_uid:
                    guest_uid = await db.find_guest_user_id_by_profiles(
                        item.my_profile, item.opp_profile
                    )
                is_ranked = item.ranked
                match_rank = item.match_rank
                if item.my_side == "host":
                    host_rec = _find_host_ranked_post(user_id)
                    wants_ranked = bool(
                        item.ranked or (host_rec is not None and guest_uid)
                    )
                    is_ranked, match_rank = await resolve_ranked_for_host_session(
                        user_id,
                        guest_user_id=guest_uid,
                        host_profile=item.my_profile,
                        guest_profile=item.opp_profile,
                        client_wants_ranked=wants_ranked,
                        match_rank=item.match_rank or (host_rec.post.rank if host_rec else None),
                        played_at=played_at,
                        reporting_rec=host_rec,
                    )
                if (
                    side == "host"
                    and near_match.source in ("guest", "sync")
                    and not near_match.host_user_id
                    and item.my_side == "host"
                ):
                    await db.promote_guest_match(
                        near_match.id,
                        host_user_id=user_id,
                        host_ip="",
                        winner=item.winner,
                        host_char=_normalize_char(item.my_char),
                        guest_char=_normalize_char(item.opp_char),
                        host_profile=item.my_profile,
                        guest_profile=item.opp_profile,
                        ranked=is_ranked,
                        match_rank=match_rank if is_ranked else None,
                        played_at=played_at,
                        **_score_kwargs(item.host_wins, item.guest_wins),
                    )
                    if is_ranked:
                        await _bump_session_games(user_id, guest_uid)
                    # ホスト側の結果報告 (/posts/result) を経ずに sync が
                    # ゲスト行を昇格させた = ホストに投稿が無かった可能性が高い
                    _diag_log(
                        f"sync_promote_diag: host={user_id} guest={guest_uid or '-'} "
                        f"match={near_match.id} ranked={is_ranked} "
                        f"active_ranked_post={'yes' if host_rec is not None else 'no'} "
                        f"client_ranked={item.ranked} played_at={played_at:%H:%M:%S}"
                    )
                elif (
                    item.my_side == "host"
                    and near_match.host_user_id == user_id
                    and not near_match.ranked
                    and is_ranked
                ):
                    await db.promote_guest_match(
                        near_match.id,
                        host_user_id=user_id,
                        host_ip="",
                        winner=item.winner,
                        host_char=_normalize_char(item.my_char),
                        guest_char=_normalize_char(item.opp_char),
                        host_profile=item.my_profile,
                        guest_profile=item.opp_profile,
                        ranked=True,
                        match_rank=match_rank,
                        played_at=played_at,
                        **_score_kwargs(item.host_wins, item.guest_wins),
                    )
                    await _bump_session_games(user_id, guest_uid)
                    if guest_uid:
                        await db.claim_match_side(near_match.id, "guest", guest_uid)
                else:
                    await db.claim_match_side(near_match.id, side, user_id)
                results.append({
                    "client_id": item.client_id,
                    "server_id": near_match.id,
                    "status": "duplicate",
                })
                continue

            row = _sync_row_from_item(user_id, item, match_id, played_at)
            if item.my_side == "host":
                guest_uid = await db.find_guest_user_id_by_profiles(
                    item.my_profile, item.opp_profile
                )
                host_rec = _find_host_ranked_post(user_id)
                wants_ranked = bool(
                    item.ranked or (host_rec is not None and guest_uid)
                )
                is_ranked, match_rank = await resolve_ranked_for_host_session(
                    user_id,
                    guest_user_id=guest_uid,
                    host_profile=item.my_profile,
                    guest_profile=item.opp_profile,
                    client_wants_ranked=wants_ranked,
                    match_rank=item.match_rank or (host_rec.post.rank if host_rec else None),
                    played_at=played_at,
                    reporting_rec=host_rec,
                )
                row["ranked"] = is_ranked
                row["match_rank"] = match_rank if is_ranked else None
                if is_ranked:
                    await _bump_session_games(user_id, guest_uid)
            # Make earlier rows of this SAME batch visible to subsequent dedup
            # queries; delaying all inserts until the end missed these rows.
            await db.bulk_insert_matches([row])
            results.append({
                "client_id": item.client_id,
                "server_id": match_id,
                "status": "imported",
            })

    return {"ok": True, "results": results}


@app.get("/matches/protocol")
async def match_protocol() -> dict:
    return {"report_version": 2, "random_selection": True}


@app.get("/matches/reports")
async def my_match_reports(request: Request, limit: int = Query(100, ge=1, le=500),
                           client_id: list[str] = Query(default=[], max_length=100)) -> dict:
    """Own durable report status; pending/conflict reports are not match statistics."""
    sess = await resolve_session(request)
    if sess is None:
        raise HTTPException(status_code=401, detail="invalid or expired session")
    if not db.is_configured():
        return {"ok": True, "reports": []}
    async with db.session() as s:
        query = select(db.MatchReport).where(db.MatchReport.user_id == sess["id"])
        if client_id:
            query = query.where(db.MatchReport.client_id.in_(client_id))
        reports = (await s.scalars(query.order_by(db.MatchReport.received_at.desc()).limit(limit))).all()
        confirmed = {m.id: m for m in (await s.scalars(select(db.Match).where(
            db.Match.id.in_([r.match_id for r in reports if r.status == "confirmed"])
        ))).all()}
    return {"ok": True, "reports": [{"client_id": r.client_id, "match_id": r.match_id,
            "status": r.status, "reason": r.reason, "received_at": _dt_ts(r.received_at),
            "has_conflict": r.conflict_payload is not None,
            "client_played_at": _dt_ts(r.client_played_at) if r.client_played_at else None,
            "match": {**_match_to_stats_item(confirmed[r.match_id], sess["id"], False),
                      "report_version": 2, "client_id": r.client_id} if r.match_id in confirmed else None,
            } for r in reports]}


def _private_report_item(report: db.MatchReport) -> dict[str, Any]:
    """Only the reporter's original, displayable observations. Never serve raw payloads."""
    payload = report.payload
    host = report.side == "host"
    item = {
        "client_id": report.client_id, "match_id": report.match_id,
        "status": report.status, "reason": report.reason,
        "received_at": _dt_ts(report.received_at),
        "client_played_at": _dt_ts(report.client_played_at) if report.client_played_at else None,
        "my_side": "host" if host else "client",
        "winner": payload.get("winner") if payload.get("winner") in ("host", "guest", "draw") else None,
    }
    for side in ("host", "guest"):
        # Older batches may store relative fields instead of host/guest fields.
        rel = "my" if (side == "host") == host else "opp"
        char = payload.get(f"{side}_char", payload.get(f"{rel}_char"))
        if type(char) is not int or not 0 <= char <= 20:
            char = None
        elif payload.get(f"{side}_random") is True:
            char = 20
        item[f"{side}_char"] = char
        profile = payload.get(f"{side}_profile", payload.get(f"{rel}_profile"))
        item[f"{side}_profile"] = profile[:64] if isinstance(profile, str) else ""
        wins = payload.get(f"{side}_wins")
        item[f"{side}_wins"] = wins if type(wins) is int and 0 <= wins <= 9 else None
    return item


@app.get("/stats/me/unconfirmed")
async def unconfirmed_reports(request: Request, limit: int = Query(50, ge=1, le=100),
                              before: str | None = Query(None, max_length=85)) -> JSONResponse:
    """Private, read-only history of receipts excluded from all canonical statistics."""
    sess = await resolve_session(request)
    if sess is None:
        raise HTTPException(status_code=401, detail="invalid or expired session")
    r = db.MatchReport
    query = select(r).where(r.user_id == sess["id"], r.status.in_(("pending", "conflict")))
    if before is not None:
        # Keyset pagination stays stable if a report confirms between page loads.
        if not re.fullmatch(r"[0-9]{20}-[0-9a-f]{32,64}", before):
            raise HTTPException(status_code=422, detail="invalid report cursor")
        stamp, cid = before.split("-")
        try:
            ts = datetime.strptime(stamp, "%Y%m%d%H%M%S%f").replace(tzinfo=timezone.utc)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="invalid report cursor") from exc
        query = query.where((r.received_at < ts) | ((r.received_at == ts) & (r.client_id < cid)))
    async with db.session() as s:
        rows = (await s.scalars(query.order_by(r.received_at.desc(), r.client_id.desc()).limit(limit + 1))).all()
    cursor = None
    if len(rows) > limit:
        last = rows[limit - 1]
        cursor = f"{match_identity.utc(last.received_at):%Y%m%d%H%M%S%f}-{last.client_id}"
    return JSONResponse({
        "user_id": sess["id"], "reports": [_private_report_item(row) for row in rows[:limit]],
        "next_cursor": cursor,
    }, headers={"Cache-Control": "private, no-store"})


async def _personal_history(user_id: str) -> list[db.Match]:
    """Merge private observations into the owner's statistics only. Never persist this view."""
    m, r = db.Match, db.MatchReport
    async with db.session() as s:
        # Read pending first. If a match confirms between queries, the confirmed
        # result wins even when the first receipt did not yet have a match ID.
        reports = (await s.scalars(select(r).where(
            r.user_id == user_id, r.status.in_(("pending", "conflict"))
        ).order_by(r.received_at.desc(), r.client_id.desc()))).all()
        query = select(m, r.client_id).outerjoin(
            r, (r.match_id == m.id) & (r.user_id == user_id) & (r.status == "confirmed")
        ).where(
            ((m.host_user_id == user_id) | (m.guest_user_id == user_id)) & (m.winner != "")
        ).options(load_only(m.id, m.host_user_id, m.winner, m.played_at, m.ranked,
                           m.host_profile, m.guest_profile, m.host_char, m.guest_char))
        confirmed = (await s.execute(query)).all()
    known = {match.id: match for match, _ in confirmed}
    seen_matches = set(known)
    seen_clients = {cid for _, cid in confirmed if cid}
    rows = list(known.values())
    for report in reports:
        if report.client_id in seen_clients or report.match_id in seen_matches:
            continue
        item = _private_report_item(report)
        if item["winner"] is None:
            continue  # Incomplete legacy payload. Keep visible for diagnosis only.
        if report.match_id:
            seen_matches.add(report.match_id)
        host = report.side == "host"
        rows.append(db.Match(
            host_user_id=user_id if host else None, guest_user_id=None if host else user_id,
            played_at=report.client_played_at or report.received_at, ranked=False,
            winner=item["winner"], host_char=item["host_char"], guest_char=item["guest_char"],
            host_profile=item["host_profile"], guest_profile=item["guest_profile"],
        ))
    rows.sort(key=lambda row: _dt_ts(row.played_at) if row.played_at else 0, reverse=True)
    return rows


@app.get("/stats/me")
async def stats_me(request: Request, response: Response) -> dict[str, Any]:
    sess = await resolve_session(request)
    if sess is None:
        raise HTTPException(status_code=401, detail="invalid or expired session")
    response.headers["Cache-Control"] = "private, no-store"
    matches = await _personal_history(sess["id"])
    stats = compute_user_stats(matches, sess["id"])
    ranked_matches = [m for m in matches if m.ranked]
    ranked_stats = compute_ranked_stats(ranked_matches, sess["id"])
    char_ratings: Optional[list[dict[str, Any]]] = None
    if sess["rank"] == "ph":
        char_ratings = await ph_char_ratings_payload(sess["id"])
    return {
        "user": sess,
        **stats,
        "ranked": {
            "rank": sess["rank"],
            "rating": sess["rating"],
            **ranked_stats,
            "char_ratings": char_ratings,
        },
    }


def _prune_presence_local(now: float) -> None:
    cutoff = now - PRESENCE_TTL_SEC
    stale = [k for k, ts in PRESENCE_LOCAL.items() if ts < cutoff]
    for k in stale:
        del PRESENCE_LOCAL[k]


def _valid_visitor_id(raw: str | None) -> str | None:
    raw = (raw or "").strip()
    if _VISITOR_ID_RE.fullmatch(raw):
        return raw
    return None


def _new_visitor_id() -> str:
    return secrets.token_urlsafe(16)


def _resolve_visitor_id(request: Request) -> tuple[str, bool]:
    existing = _valid_visitor_id(request.cookies.get(VISITOR_COOKIE))
    if existing:
        return existing, False
    return _new_visitor_id(), True


def _set_visitor_cookie(response: Response, visitor_id: str) -> None:
    response.set_cookie(
        key=VISITOR_COOKIE,
        value=visitor_id,
        httponly=True,
        secure=True,
        samesite="lax",
        max_age=86400 * 30,
        path="/",
    )


async def _presence_touch(visitor_id: str) -> int:
    now = time.time()
    if post_redis.is_redis_configured():
        return await asyncio.to_thread(post_redis.presence_touch, visitor_id, now=now)
    with _PRESENCE_LOCK:
        PRESENCE_LOCAL[visitor_id] = now
        _prune_presence_local(now)
        return len(PRESENCE_LOCAL)


async def _presence_count() -> int:
    now = time.time()
    if post_redis.is_redis_configured():
        return await asyncio.to_thread(post_redis.presence_count, now=now)
    with _PRESENCE_LOCK:
        _prune_presence_local(now)
        return len(PRESENCE_LOCAL)


@app.post("/presence/heartbeat")
async def presence_heartbeat(request: Request) -> JSONResponse:
    """ページ閲覧中の訪問者を記録する (cookie + TTL)。"""
    visitor_id, set_cookie = _resolve_visitor_id(request)
    count = await _presence_touch(visitor_id)
    resp = JSONResponse({"ok": True, "count": count})
    if set_cookie:
        _set_visitor_cookie(resp, visitor_id)
    return resp


@app.get("/presence/count")
async def presence_count_endpoint() -> dict[str, Any]:
    """TTL 内に asobby.com を閲覧中の人数。"""
    count = await _presence_count()
    return {"ok": True, "count": count}


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/client/latest")
async def client_latest(
    request: Request,
    current: str = "",
) -> dict[str, Any]:
    """Web / クライアント向け: 最新リリース情報 (キャッシュ)。

    `current` クエリまたは `X-Asobby-Client-Version` ヘッダーで
    実行中バージョンを渡すと `update_available` / `outdated` を付与する。
    """
    info = await client_release.get_latest_release()
    if info is None:
        return {"ok": False}
    cur = (current or request.headers.get("X-Asobby-Client-Version") or "").strip()
    payload = client_release.update_info_for_current(info, cur)
    return {"ok": True, **payload}


@app.get("/myip")
async def get_myip(request: Request) -> dict[str, str]:
    return {"ip": client_ip(request)}


# ----------------------------
# Auth routes
# ----------------------------
@app.post("/auth/device")
async def auth_device_start() -> dict[str, Any]:
    """クライアントがログインを開始する。verify_url をブラウザで開かせ、
    device_code で /auth/device/poll をポーリングする。"""
    require_discord_configured()
    cleanup_device_logins()

    login = DeviceLogin(
        device_code=secrets.token_urlsafe(32),
        web_code=secrets.token_urlsafe(24),
        created_at=time.time(),
    )
    DEVICE_LOGINS[login.web_code] = login
    return {
        "device_code": login.device_code,
        "verify_url": f"{PUBLIC_BASE_URL}/auth/discord/start?code={login.web_code}",
        "expires_in": DEVICE_CODE_TTL_SEC,
        "interval": DEVICE_POLL_INTERVAL_SEC,
    }


@app.get("/auth/discord/start")
async def auth_discord_start(code: str) -> RedirectResponse:
    require_discord_configured()
    cleanup_device_logins()
    cleanup_web_logins()
    if code not in DEVICE_LOGINS:
        raise HTTPException(status_code=404, detail="login request expired")

    params = urlencode({
        "client_id": DISCORD_CLIENT_ID,
        "redirect_uri": f"{PUBLIC_BASE_URL}/auth/discord/callback",
        "response_type": "code",
        "scope": "identify",
        "state": code,
        "prompt": "none",
    })
    return RedirectResponse(f"{DISCORD_AUTHORIZE_URL}?{params}", status_code=302)


@app.get("/auth/discord/web")
async def auth_discord_web(next: str = "/", force: bool = False) -> RedirectResponse:
    """Web ページ閲覧用の Discord ログイン。完了後はクッキーセッションを発行する。"""
    require_discord_configured()
    cleanup_web_logins()
    # オープンリダイレクト防止: サイト内パスのみ許可
    if not next.startswith("/") or next.startswith("//"):
        next = "/"
    state = "w-" + secrets.token_urlsafe(24)
    WEB_LOGINS[state] = (time.time(), next)
    params = urlencode({
        "client_id": DISCORD_CLIENT_ID,
        "redirect_uri": f"{PUBLIC_BASE_URL}/auth/discord/callback",
        "response_type": "code",
        "scope": "identify",
        "state": state,
        "prompt": "select_account" if force else "none",
    })
    return RedirectResponse(f"{DISCORD_AUTHORIZE_URL}?{params}", status_code=302)


@app.get("/auth/discord/callback", response_model=None)
async def auth_discord_callback(
    request: Request,
    state: str,
    code: str = "",
    error: str = "",
) -> Response:
    require_discord_configured()
    cleanup_device_logins()
    cleanup_web_logins()

    is_web = state in WEB_LOGINS
    login = DEVICE_LOGINS.get(state)
    if not is_web and login is None:
        raise HTTPException(status_code=404, detail="login request expired")
    if error or not code:
        WEB_LOGINS.pop(state, None)
        DEVICE_LOGINS.pop(state, None)
        return _login_result_page(ok=False, message_key="auth.cancelled")

    async with httpx.AsyncClient(timeout=10.0) as http:
        token_res = await http.post(
            DISCORD_TOKEN_URL,
            data={
                "client_id": DISCORD_CLIENT_ID,
                "client_secret": DISCORD_CLIENT_SECRET,
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": f"{PUBLIC_BASE_URL}/auth/discord/callback",
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if token_res.status_code != 200:
            if is_web:
                WEB_LOGINS.pop(state, None)
            return _login_result_page(ok=False, message_key="auth.discordFailed")
        access_token = token_res.json().get("access_token", "")

        me_res = await http.get(
            DISCORD_ME_URL,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if me_res.status_code != 200:
            if is_web:
                WEB_LOGINS.pop(state, None)
            return _login_result_page(ok=False, message_key="auth.discordUserFailed")
        me = me_res.json()

    user = {
        "id": str(me.get("id", "")),
        "name": str(me.get("global_name") or me.get("username") or ""),
    }
    avatar = str(me.get("avatar") or "")
    if not user["id"] or not user["name"]:
        if is_web:
            WEB_LOGINS.pop(state, None)
        return _login_result_page(ok=False, message_key="auth.discordUserInvalid")

    if is_web:
        _, next_path = WEB_LOGINS.pop(state, (0.0, "/"))
        user_row = await db.upsert_user_on_login(
            user["id"], user["name"], ip=client_ip(request), avatar=avatar,
            discord_username=str(me.get("username") or ""),
        )
        token = make_session_token(user, user_row.token_version)
        response = RedirectResponse(next_path or "/", status_code=302)
        response.set_cookie(
            key="asobby_session",
            value=token,
            httponly=True,
            secure=True,
            samesite="lax",
            max_age=2592000,
            path="/",
        )
        return response

    # デバイスコードフロー: users テーブルに upsert。IP はブラウザ経由の
    # 可能性があるため、クライアント本体からのポーリング時に更新する。
    user_row = await db.upsert_user_on_login(
        user["id"], user["name"], ip="", avatar=avatar,
        discord_username=str(me.get("username") or ""),
    )

    login.user = user
    login.session_token = make_session_token(user, user_row.token_version)
    return _login_result_page(
        ok=True,
        message_key="auth.loginSuccess",
        message_params={"name": user["name"]},
    )


@app.get("/auth/logout")
async def auth_logout(request: Request) -> RedirectResponse:
    revoke_session_token(session_token_from_request(request))
    response = RedirectResponse("/", status_code=302)
    clear_session_cookie(response)
    return response


@app.post("/auth/logout")
async def auth_logout_api(request: Request) -> dict[str, Any]:
    """クライアント Bearer セッションの失効 (Web クッキーは /auth/logout GET で別途削除)。"""
    token = session_token_from_request(request)
    if not token or verify_session_token(token) is None:
        raise HTTPException(status_code=401, detail="invalid or expired session")
    revoke_session_token(token)
    return {"ok": True}


def _login_result_page(
    *,
    ok: bool,
    message_key: str,
    message_params: dict[str, str] | None = None,
) -> HTMLResponse:
    import json

    color = "#57c07d" if ok else "#e06c75"
    heading_key = "auth.loginOk" if ok else "auth.loginFail"
    params_json = json.dumps(message_params or {}, ensure_ascii=False)
    return HTMLResponse(f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>asobby</title>
<script src="/static/i18n.js?v=0.5.1.1"></script></head>
<body style="background:#14171c;color:#d8dee9;font-family:sans-serif;
display:flex;align-items:center;justify-content:center;height:100vh;margin:0">
<div style="text-align:center">
<h1 id="heading" style="color:{color}"></h1>
<p id="message"></p>
<p id="close-hint" style="color:#7b8794"></p>
<button type="button" id="lang-toggle" style="margin-top:16px;padding:4px 10px;
background:transparent;color:#6ab0f3;border:1px solid #2c3440;border-radius:6px;cursor:pointer"></button>
</div>
<script>
const messageKey = {json.dumps(message_key, ensure_ascii=False)};
const messageParams = {params_json};
applyDocumentI18n();
document.getElementById("heading").textContent = t("{heading_key}");
document.getElementById("message").textContent = t(messageKey, messageParams);
document.getElementById("close-hint").textContent = t("auth.closeTab");
initLangToggle();
</script>
</body></html>""")


@app.post("/auth/device/poll")
async def auth_device_poll(body: DevicePollIn, request: Request) -> dict[str, Any]:
    cleanup_device_logins()
    for web_code, login in list(DEVICE_LOGINS.items()):
        if secrets.compare_digest(login.device_code, body.device_code):
            if not login.session_token:
                return {"status": "pending"}
            DEVICE_LOGINS.pop(web_code, None)  # ワンショット
            # ポーリング元 = クライアント本体なので、この IP を記録する
            if login.user:
                await db.touch_user(
                    login.user["id"],
                    client_ip(request),
                    client_version=client_version_from_request(request),
                )
            return {
                "status": "ok",
                "session_token": login.session_token,
                "user": login.user,
            }
    raise HTTPException(status_code=404, detail="login request expired")


@app.get("/auth/me")
async def auth_me(request: Request) -> dict[str, Any]:
    """セッション検証。クライアントは起動時に呼び、その都度 IP が最新化される。"""
    sess = await resolve_session(request)
    if sess is None:
        raise HTTPException(status_code=401, detail="invalid or expired session")
    settings = await db.get_user_settings(sess["id"])
    prefs = settings["favicon_notify"]
    badges = compute_favicon_badges(
        sess["id"],
        sess.get("name") or "",
        sess.get("rank") or "",
        prefs,
    )
    return {
        **sess,
        "settings": settings,
        "favicon_badges": badges,
        "has_other_posts": badges["ranked"] or badges["casual"],
        "is_admin": is_admin_user(sess["id"]),
    }


class AnnouncementIn(BaseModel):
    text: str = Field(default="", max_length=500)
    level: Literal["info", "warn"] = "info"


class FeedbackIn(BaseModel):
    category: Literal["bug", "feature", "other"]
    text: str = Field(..., min_length=1, max_length=FEEDBACK_MAX_TEXT)

    @field_validator("text")
    @classmethod
    def strip_text(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("empty")
        return s


async def _notify_feedback_webhook(entry: dict[str, Any]) -> None:
    url = FEEDBACK_WEBHOOK_URL
    if not url:
        return
    cat = FEEDBACK_CATEGORY_LABELS.get(str(entry.get("category")), "?")
    user_name = str(entry.get("user_name") or "?")
    user_id = str(entry.get("user_id") or "?")
    client_ver = str(entry.get("client_version") or "不明")
    latest_ver = str(entry.get("latest_client_version") or "")
    text = str(entry.get("text") or "")[:1900]
    ts = entry.get("ts")
    try:
        ts_iso = (
            datetime.fromtimestamp(float(ts), tz=timezone.utc).isoformat()
            if ts is not None
            else datetime.now(timezone.utc).isoformat()
        )
    except (TypeError, ValueError, OSError):
        ts_iso = datetime.now(timezone.utc).isoformat()
    fields = [
        {"name": "投稿者", "value": f"{user_name} (`{user_id}`)", "inline": True},
        {"name": "クライアント", "value": client_ver or "不明", "inline": True},
    ]
    if latest_ver:
        fields.append(
            {"name": "最新クライアント", "value": latest_ver, "inline": True},
        )
    embed = {
        "title": f"asobby 意見・報告 ({cat})",
        "description": text,
        "color": 0x6AB0F3,
        "fields": fields,
        "timestamp": ts_iso,
    }
    try:
        async with httpx.AsyncClient(timeout=10.0) as http:
            await http.post(url, json={"embeds": [embed]})
    except Exception as e:
        print(f"feedback webhook error: {e}")


@app.get("/announcement")
async def get_announcement() -> dict[str, Any]:
    """現在のお知らせ (なければ null)。Web バナー・クライアント通知用。"""
    return {"announcement": ANNOUNCEMENT}


@app.post("/admin/announcement")
async def set_announcement(body: AnnouncementIn, request: Request) -> dict[str, Any]:
    """管理者がお知らせを設定・解除する (text 空で解除)。"""
    global ANNOUNCEMENT
    sess = await resolve_session(request)
    if sess is None:
        raise HTTPException(status_code=401, detail="login required")
    if not is_admin_user(sess["id"]):
        raise HTTPException(status_code=403, detail="admin only")

    text = body.text.strip()
    if not text:
        ANNOUNCEMENT = None
    else:
        ANNOUNCEMENT = {
            "id": uuid4().hex,
            "text": text,
            "level": body.level,
            "updated_at": now_ts(),
            "updated_by": sess.get("name") or sess["id"],
        }
    await asyncio.to_thread(_persist_announcement)
    return {"ok": True, "announcement": ANNOUNCEMENT}


@app.get("/admin")
async def admin_page() -> FileResponse:
    """管理ページ (お知らせ・外部連携管理)。権限チェックは API 側で行う。"""
    return FileResponse(STATIC_DIR / "admin.html")


@app.get("/feedback")
async def feedback_page() -> FileResponse:
    """意見・報告フォーム (Discord ログイン必須)。"""
    return FileResponse(STATIC_DIR / "feedback.html")


@app.post("/feedback")
async def submit_feedback(body: FeedbackIn, request: Request) -> dict[str, Any]:
    sess = await resolve_session(request)
    if sess is None:
        raise HTTPException(status_code=401, detail="login required")

    remaining = await asyncio.to_thread(
        post_redis.feedback_cooldown_remaining, sess["id"]
    )
    if remaining > 0:
        raise HTTPException(
            status_code=429,
            detail={
                "reason": "cooldown",
                "retry_after_sec": int(remaining + 0.999),
            },
        )

    user_row = await db.get_user(sess["id"])
    client_version = (user_row.client_version if user_row else "") or ""
    latest_info = await client_release.get_latest_release()
    latest_version = ""
    if latest_info:
        latest_version = str(latest_info.get("version") or "")

    entry = {
        "id": uuid4().hex,
        "ts": now_ts(),
        "category": body.category,
        "text": body.text,
        "user_id": sess["id"],
        "user_name": sess.get("name") or sess["id"],
        "client_version": client_version,
        "latest_client_version": latest_version,
    }
    await asyncio.to_thread(post_redis.append_feedback_entry, entry)
    await asyncio.to_thread(
        post_redis.feedback_cooldown_mark, sess["id"], FEEDBACK_COOLDOWN_SEC
    )
    asyncio.create_task(_notify_feedback_webhook(entry))
    return {"ok": True, "id": entry["id"], "cooldown_sec": FEEDBACK_COOLDOWN_SEC}


@app.get("/admin/feedback")
async def admin_list_feedback(
    request: Request,
    limit: int = Query(100, ge=1, le=200),
) -> dict[str, Any]:
    sess = await resolve_session(request)
    if sess is None:
        raise HTTPException(status_code=401, detail="login required")
    if not is_admin_user(sess["id"]):
        raise HTTPException(status_code=403, detail="admin only")
    entries = await asyncio.to_thread(post_redis.load_feedback_entries, limit)
    return {"entries": entries}


@app.get("/user/settings")
async def get_user_settings(request: Request) -> dict[str, Any]:
    sess = await resolve_session(request)
    if sess is None:
        raise HTTPException(status_code=401, detail="login required")
    return await db.get_user_settings(sess["id"])


@app.patch("/user/settings")
async def patch_user_settings(
    body: UserSettingsPatchIn, request: Request
) -> dict[str, Any]:
    sess = await resolve_session(request)
    if sess is None:
        raise HTTPException(status_code=401, detail="login required")
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="database not configured")
    patch: dict[str, Any] = {}
    if body.favicon_notify is not None:
        patch["favicon_notify"] = body.favicon_notify.model_dump(exclude_none=True)
    if body.replay_refusal_until is not None:
        patch["replay_refusal_until"] = body.replay_refusal_until
    try:
        return await db.update_user_settings(sess["id"], patch)
    except ValueError:
        raise HTTPException(status_code=404, detail="user not found")


@app.get("/auth/client/handoff")
async def auth_client_handoff(
    request: Request,
    port: int,
    force: bool = False,
) -> RedirectResponse:
    """ブラウザのクッキーセッションをクライアントへ引き渡す。

    クライアントは 127.0.0.1:{port} で待ち受けてからこの URL をブラウザで開く。
    Web 側でログイン済みならワンタイムコード付きで即 localhost へリダイレクトされ、
    未ログインなら Discord ログインを挟んでからここへ戻ってくる。
    force=1 のときは既存 Web セッションを破棄し Discord アカウント選択を表示する。
    """
    require_discord_configured()
    cleanup_handoff_codes()
    if not (1024 <= port <= 65535):
        raise HTTPException(status_code=400, detail="invalid port")

    if force:
        next_url = quote(f"/auth/client/handoff?port={port}", safe="")
        response = RedirectResponse(
            f"/auth/discord/web?next={next_url}&force=1", status_code=302
        )
        revoke_session_token(session_token_from_request(request))
        clear_session_cookie(response)
        return response

    sess = await resolve_session(request)
    if sess is None:
        next_url = quote(f"/auth/client/handoff?port={port}", safe="")
        return RedirectResponse(
            f"/auth/discord/web?next={next_url}", status_code=302
        )

    code = secrets.token_urlsafe(32)
    CLIENT_HANDOFF_CODES[code] = HandoffCode(
        user_id=sess["id"], created_at=time.time()
    )
    return RedirectResponse(
        f"http://127.0.0.1:{port}/auth?code={quote(code, safe='')}",
        status_code=302,
    )


@app.post("/auth/client/exchange")
async def auth_client_exchange(body: ClientExchangeIn, request: Request) -> dict[str, Any]:
    """ワンタイムコードをクライアントのセッショントークンに交換する。"""
    cleanup_handoff_codes()
    handoff = CLIENT_HANDOFF_CODES.pop(body.code, None)
    if handoff is None:
        raise HTTPException(status_code=404, detail="code expired")

    user_row = await db.get_user(handoff.user_id)
    if user_row is None:
        raise HTTPException(status_code=404, detail="user not found")

    # 交換リクエストはクライアント本体 (IPv4 強制) から来るので IP を記録する
    await db.touch_user(
        user_row.id,
        client_ip(request),
        client_version=client_version_from_request(request),
    )
    user = {"id": user_row.id, "name": user_row.name}
    return {
        "status": "ok",
        "session_token": make_session_token(user, user_row.token_version),
        "user": user,
    }


@app.post("/rank/initial")
async def choose_initial_rank(body: ChooseRankIn, request: Request) -> dict[str, Any]:
    """初回のみ開始ランクを選択する。"""
    sess = await resolve_session(request)
    if sess is None:
        raise HTTPException(status_code=401, detail="invalid or expired session")
    if not await db.choose_initial_rank(sess["id"], body.rank):
        raise HTTPException(status_code=409, detail="rank already locked")
    await refresh_active_post_ranks({sess["id"]})
    return {"ok": True, "rank": body.rank}


@app.post("/rank/change")
async def change_rank_once(body: ChangeRankIn, request: Request) -> dict[str, Any]:
    """初回選択とは別に一度だけ手動変更。現在 Ph のユーザーは対象外。"""
    sess = await resolve_session(request)
    if sess is None:
        raise HTTPException(status_code=401, detail="invalid or expired session")
    error = await db.change_user_rank_once(sess["id"], body.rank)
    if error is not None:
        status = 403 if error == "ph rank cannot be changed manually" else 409
        if error == "user not found":
            status = 404
        raise HTTPException(status_code=status, detail=error)
    await refresh_active_post_ranks({sess["id"]})
    return {"ok": True, "rank": body.rank, "can_change_rank": False}


@app.get("/posts")
async def list_posts(request: Request) -> list[dict[str, Any]]:
    # 募集一覧 (カジュアル/ランクマとも) の閲覧はログイン必須
    if await resolve_session(request) is None:
        raise HTTPException(status_code=401, detail="login required")
    return sorted_public_posts()


@app.post("/posts")
async def create_post(body: CreatePostIn, request: Request) -> dict[str, Any]:
    await enforce_min_client_version(request)
    if not is_allowed_stream_url(body.stream_url):
        raise HTTPException(
            status_code=422,
            detail="stream_url must be youtube, twitch, or niconico",
        )

    parse_ipv4_addr_or_raise(body.addr)

    sess = await resolve_session(request)
    if sess is None:
        raise HTTPException(status_code=401, detail="discord login required")

    owner_name = sess.get("lobby_name", sess["name"])
    owner_avatar = sess["avatar"]
    owner_user_id = sess["id"]

    ip = client_ip(request)
    now = now_ts()

    last = LAST_CREATE_AT.get(ip, 0.0)
    if (now - last) < CREATE_MIN_INTERVAL_SEC:
        raise HTTPException(status_code=429, detail="too many create requests")

    active = sum(1 for r in RECORDS.values() if r.creator_ip == ip)
    if active >= MAX_ACTIVE_POSTS_PER_IP:
        raise HTTPException(status_code=429, detail="too many active posts")

    check_addr = probe_addr_for_hostcheck(body.addr, fallback_host=ip)
    if any(r.monitor is not None and udp_probe.same_address(r.post.addr, body.addr) for r in RECORDS.values()):
        raise HTTPException(409, "this host already has a listing")
    try:
        direct_reachable, autopunch_effective, reachability_uncertain = (
            await verify_hostable_for_create(
                check_addr, autopunch=body.autopunch, giuroll=body.giuroll
            )
        )
    except HTTPException as exc:
        _diag_log(
            f"create_diag: user={owner_user_id or '-'} name={owner_name} "
            f"type={body.post_type} addr={check_addr} result=hostcheck_fail "
            f"status={exc.status_code} autopunch={body.autopunch} giuroll={body.giuroll} "
            f"attempts={CREATE_HOSTCHECK_ATTEMPTS}"
        )
        raise

    LAST_CREATE_AT[ip] = now

    rank_details = await host_rank_for_post(owner_user_id)

    # Registration can be accepted while the native client's probe is running.
    if any(r.monitor is not None and udp_probe.same_address(r.post.addr, body.addr) for r in RECORDS.values()):
        raise HTTPException(409, "this host already has a listing")
    post = Post(
        **rank_details,
        post_type=body.post_type,
        addr=body.addr,
        comment=body.comment,
        stream_url=body.stream_url,
        giuroll=body.giuroll,
        autopunch=autopunch_effective,
        direct_reachable=direct_reachable,
        reachability_uncertain=reachability_uncertain,
        match_status=body.match_status,
        net_status=body.net_status,
        ping_warn_enabled=body.ping_warn_enabled,
        ping_warn_ms=body.ping_warn_ms,
        ping_warn_giuroll_ms=body.ping_warn_giuroll_ms,
        owner_name=owner_name,
        owner_profile_url=f"/players/{quote(owner_user_id, safe='')}",
        owner_avatar=owner_avatar,
        updated_at=now,
        created_at=now,
    )
    geoip.apply_country_from_addr(post, addr=post.addr)
    rec = PostRecord(
        post=post,
        owner_token=secrets.token_urlsafe(24),
        creator_ip=ip,
        owner_user_id=owner_user_id,
        last_hostcheck_at=now,
    )
    RECORDS[post.id] = rec
    INTEGRATIONS.post_created(post.id)

    await _persist_record(rec)
    await HUB.publish("upsert", asdict(post))
    _diag_log(
        f"create_diag: user={owner_user_id or '-'} name={owner_name} "
        f"type={post.post_type} addr={post.addr} result=ok post={post.id} "
        f"direct={direct_reachable} ap={autopunch_effective}"
    )
    return {"post": asdict(post), "owner_token": rec.owner_token}


@app.post("/posts/update")
async def update_post(body: UpdatePostIn) -> dict[str, Any]:
    try:
        return await _update_post_inner(body)
    except HTTPException as exc:
        if exc.status_code in (403, 404):
            # クライアントが失効した投稿を更新し続けているケースの痕跡
            _diag_log(
                f"update_reject: post={body.id} status={exc.status_code} "
                f"net_status={body.net_status}"
            )
        raise


async def _update_post_inner(body: UpdatePostIn) -> dict[str, Any]:
    if not is_allowed_stream_url(body.stream_url):
        raise HTTPException(
            status_code=422,
            detail="stream_url must be youtube, twitch, or niconico",
        )

    parse_ipv4_addr_or_raise(body.addr)

    rec = get_record_or_raise(body.id, body.owner_token)
    p = rec.post
    now = now_ts()

    if any(r is not rec and r.monitor is not None and udp_probe.same_address(r.post.addr, body.addr) for r in RECORDS.values()):
        raise HTTPException(409, "this host already has a listing")
    reverify = should_reverify_host_on_update(
        rec,
        addr=body.addr,
        net_status=body.net_status,
        now=now,
    )
    if reverify:
        addr_changed = body.addr != rec.post.addr
        giuroll = bool(body.giuroll or p.giuroll)
        was_ap_only = not p.direct_reachable and (p.autopunch or body.autopunch)
        check_addr = probe_addr_for_hostcheck(body.addr, fallback_host=rec.creator_ip)
        try:
            direct_reachable, autopunch_effective, reachability_uncertain = await verify_hostable_or_raise(
                check_addr,
                autopunch=body.autopunch,
                ap_check=addr_changed,
                consecutive=False,
                giuroll=giuroll,
            )
        except HTTPException as exc:
            # heartbeat 再検証の一時的な失敗 (giuroll 等) で募集を落とさない
            if exc.status_code == 409 and not addr_changed:
                # ただし連続で失敗が続く場合は「到達性喪失」としてマークする
                # (募集中にポート開放が切れた・AutoPunch が落ちた等の検知)
                rec.hostcheck_fail_streak += 1
                if (
                    rec.hostcheck_fail_streak >= HOSTCHECK_LOST_AFTER_FAILS
                    and not p.reachability_lost
                ):
                    p.reachability_lost = True
            else:
                raise
        else:
            rec.hostcheck_fail_streak = 0
            p.reachability_lost = False
            if (
                was_ap_only
                and not addr_changed
                and direct_reachable
                and not autopunch_effective
            ):
                # heartbeat 再検証の direct 誤判定で AP-only 表示を消さない
                p.autopunch = True
                p.direct_reachable = False
                p.reachability_uncertain = (
                    reachability_uncertain or p.reachability_uncertain
                )
            else:
                p.direct_reachable = direct_reachable
                p.autopunch = autopunch_effective
                p.reachability_uncertain = reachability_uncertain
        rec.last_hostcheck_at = now

    if any(r is not rec and r.monitor is not None and udp_probe.same_address(r.post.addr, body.addr) for r in RECORDS.values()):
        raise HTTPException(409, "this host already has a listing")
    if body.autopunch and not p.direct_reachable:
        p.autopunch = True
        p.reachability_uncertain = True

    p.post_type = body.post_type
    p.ping_warn_enabled = body.ping_warn_enabled
    p.ping_warn_ms = body.ping_warn_ms
    p.ping_warn_giuroll_ms = body.ping_warn_giuroll_ms
    p.addr = body.addr
    p.comment = body.comment
    p.stream_url = body.stream_url
    p.giuroll = body.giuroll
    p.match_status = body.match_status
    if body.host_profile and body.guest_profile:
        rec.host_profile = body.host_profile
        rec.guest_profile = body.guest_profile
    else:
        rec.host_profile, rec.guest_profile = _profiles_from_match_status(
            body.match_status
        )
    old_net_status = p.net_status
    p.net_status = body.net_status
    p.updated_at = now
    geoip.apply_country_from_addr(p, addr=p.addr)
    if rec.owner_user_id:
        apply_post_rank(rec, await host_rank_for_post(rec.owner_user_id))
    entering_battle = (
        body.net_status in (NET_CHECKING, NET_BATTLE)
        and old_net_status not in (NET_CHECKING, NET_BATTLE)
    )
    leaving_connection = (
        old_net_status in (NET_CHECKING, NET_BATTLE)
        and body.net_status not in (NET_CHECKING, NET_BATTLE)
    )
    if leaving_connection:
        _clear_guest_connection_display(rec)
        rec.host_profile = ""
        rec.guest_profile = ""
    if entering_battle or (
        not rec.guest_ip and body.net_status in (NET_CHECKING, NET_BATTLE)
    ):
        await probe_guest_for_record(rec, force=entering_battle)
    if rec.guest_ip and not rec.guest_user_id:
        await _retry_guest_identity_from_ip(rec)
        if rec.guest_user_id:
            refresh_ranked_active(rec)

    session_info: Optional[dict[str, Any]] = None
    if p.ranked_active:
        ses = await ranked_session_for_record(rec)
        if ses is not None:
            session_info = ses.info()

    messages = list(rec.pending_messages)
    rec.pending_messages.clear()
    ping_warnings = list(rec.pending_ping_warnings)
    rec.pending_ping_warnings.clear()
    data = asdict(p)
    data["messages"] = messages
    data["ping_warnings"] = ping_warnings
    data["ranked_session"] = session_info
    await _persist_record(rec)
    await HUB.publish("upsert", asdict(p))
    return data


@app.post("/posts/{post_id}/message")
async def post_message(post_id: str, body: PostMessageIn, request: Request) -> dict[str, Any]:
    """Web ロビー閲覧者がホストへ定型メッセージを送る。"""
    sess = await resolve_session(request)
    if sess is None:
        raise HTTPException(status_code=401, detail="invalid or expired session")

    rec = RECORDS.get(post_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="post not found")

    if rec.owner_user_id == sess["id"]:
        raise HTTPException(status_code=400, detail="cannot message your own post")

    post = rec.post
    if not post.supports_messages:
        raise HTTPException(status_code=409, detail="host cannot receive messages")
    if body.type == "giuroll_request":
        if post.giuroll:
            raise HTTPException(status_code=409, detail="giuroll is already enabled")
    elif body.type == "casual_invite":
        if post.post_type != "ranked":
            raise HTTPException(status_code=409, detail="not a ranked post")

    now = now_ts()
    cooldown_key = (sess["id"], post_id)
    last_sent = MESSAGE_LAST_SENT.get(cooldown_key, 0.0)
    elapsed = now - last_sent
    if elapsed < MESSAGE_COOLDOWN_SEC:
        retry_after = int(MESSAGE_COOLDOWN_SEC - elapsed + 0.999)
        raise HTTPException(
            status_code=429,
            detail="please wait before sending another message",
            headers={"Retry-After": str(retry_after)},
        )

    message_id = uuid4().hex
    rec.pending_messages.append({
        "id": message_id,
        "type": body.type,
        "from_name": sess["name"],
        "from_user_id": sess["id"],
        "sent_at": now,
    })
    if len(rec.pending_messages) > MESSAGE_MAX_PENDING:
        rec.pending_messages = rec.pending_messages[-MESSAGE_MAX_PENDING:]

    if body.type in ("giuroll_request", "casual_invite"):
        rec.sent_log[message_id] = {
            "from_user_id": sess["id"],
            "from_name": sess["name"],
            "type": body.type,
            "replied": False,
        }
        while len(rec.sent_log) > MESSAGE_SENT_LOG_MAX:
            oldest = next(iter(rec.sent_log))
            del rec.sent_log[oldest]

    MESSAGE_LAST_SENT[cooldown_key] = now
    await _persist_record(rec)
    return {"ok": True, "cooldown_sec": int(MESSAGE_COOLDOWN_SEC)}


@app.post("/posts/{post_id}/ping-report")
async def report_high_ping(
    post_id: str,
    body: PingReportIn,
    request: Request,
) -> dict[str, Any]:
    """閲覧者のローカル Ping 計測が閾値以上のとき、ホストへ警告をキューする。"""
    sess = await resolve_session(request)
    if sess is None:
        raise HTTPException(status_code=401, detail="invalid or expired session")

    rec = RECORDS.get(post_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="post not found")

    if rec.owner_user_id == sess["id"]:
        raise HTTPException(status_code=400, detail="cannot report ping to your own post")

    if not rec.post.ping_warn_enabled:
        raise HTTPException(status_code=409, detail="ping warnings disabled for this post")

    if not rec.post.guest_connected:
        raise HTTPException(status_code=409, detail="host has no connected guest")

    if not viewer_may_report_ping(rec, sess["id"], client_ip(request)):
        raise HTTPException(status_code=403, detail="only the connected guest may report ping")

    threshold = post_ping_warn_threshold(rec.post)
    if body.rtt_ms < threshold:
        raise HTTPException(status_code=422, detail="rtt below warning threshold")

    now = now_ts()
    cooldown_key = (sess["id"], post_id)
    last_sent = PING_REPORT_LAST.get(cooldown_key, 0.0)
    elapsed = now - last_sent
    if elapsed < PING_REPORT_COOLDOWN_SEC:
        retry_after = int(PING_REPORT_COOLDOWN_SEC - elapsed + 0.999)
        raise HTTPException(
            status_code=429,
            detail="please wait before reporting ping again",
            headers={"Retry-After": str(retry_after)},
        )

    rec.pending_ping_warnings.append({
        "from_user_id": sess["id"],
        "from_name": sess["name"],
        "rtt_ms": body.rtt_ms,
        "threshold_ms": threshold,
        "sent_at": now,
    })
    if len(rec.pending_ping_warnings) > PING_WARN_MAX_PENDING:
        rec.pending_ping_warnings = rec.pending_ping_warnings[-PING_WARN_MAX_PENDING:]

    PING_REPORT_LAST[cooldown_key] = now
    await _persist_record(rec)
    return {"ok": True, "cooldown_sec": int(PING_REPORT_COOLDOWN_SEC)}


@app.post("/posts/reply")
async def reply_post_message(body: PostReplyIn) -> dict[str, Any]:
    """ホストが閲覧者からのリクエストメッセージへ承諾/拒否を返す。"""
    rec = get_record_or_raise(body.id, body.owner_token)
    entry = rec.sent_log.get(body.message_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="message not found")
    if entry.get("replied"):
        raise HTTPException(status_code=409, detail="already replied")

    entry["replied"] = True
    await _persist_record(rec)
    await HUB.publish(
        "message_reply",
        {
            "to_user_id": entry["from_user_id"],
            "from_name": rec.post.owner_name,
            "req_type": entry["type"],
            "reply": body.reply,
            "ts": now_ts(),
        },
    )
    return {"ok": True}


@app.post("/posts/close")
async def close_post(body: ClosePostIn) -> dict[str, Any]:
    _ = get_record_or_raise(body.id, body.owner_token)

    del RECORDS[body.id]
    cleanup_message_state_for_post(body.id)
    await _delete_persisted_post(body.id)
    await HUB.publish("close", {"id": body.id, "reason": body.reason, "ts": now_ts()})
    return {"ok": True, "id": body.id}


def _sanitize_profile_for_filename(profile: str) -> str:
    """ファイル名に使うプロファイル名をサニタイズする。"""
    s = _FILENAME_UNSAFE_RE.sub("_", profile or "").strip()
    if not s:
        return "unknown"
    return s[:32]


def _char_label(char_id: Optional[int]) -> str:
    if char_id is None:
        return "Unknown"
    return CHAR_NAME.get(char_id, "Unknown")


def build_replay_filename(match: db.Match) -> str:
    """リプレイファイル名を生成する。"""
    played = match.played_at or db.utcnow()
    ts = played.astimezone(JST).strftime("%Y%m%d%H%M%S")
    host_char = _char_label(_actual_character(match, "host"))
    guest_char = _char_label(_actual_character(match, "guest"))
    host_profile = _sanitize_profile_for_filename(match.host_profile)
    guest_profile = _sanitize_profile_for_filename(match.guest_profile)
    if match.winner == "host":
        result = "ox"
    elif match.winner == "guest":
        result = "xo"
    else:
        result = "xx"
    return (
        f"{ts}_{host_profile}-{host_char}_vs_"
        f"{guest_profile}-{guest_char}_{result}.rep"
    )


@app.post("/replays/upload")
async def upload_replay(
    request: Request,
    battle_ts: float = 0,
    host_profile: str = "",
    guest_profile: str = "",
    winner: str = "",
    my_side: str = "",
    match_id: str = "",
    client_id: str = "",
) -> dict[str, Any]:
    """ログインユーザーの直近対戦リプレイを受け取る。

    battle_ts (unix 秒; 対戦終了時刻) が付いていればその時刻の周辺で
    match を照合する。時刻で絞らないと、リトライや同定遅れの際に
    別の古い match へ誤紐付けされる。"""
    sess = await resolve_session(request)
    if sess is None:
        raise HTTPException(status_code=401, detail="invalid or expired session")

    data = await request.body()
    if not data:
        raise HTTPException(status_code=422, detail="empty body")
    if len(data) > REPLAY_MAX_BYTES:
        raise HTTPException(status_code=413, detail="replay too large")

    content_sha256 = db.replay_content_sha256(data)
    if await db.find_replay_by_content_hash(content_sha256) is not None:
        return {"ok": True, "stored": False, "reason": "duplicate"}

    uploader_settings = await db.get_user_settings(sess["id"])
    if db.is_replay_refusal_active(uploader_settings["replay_refusal_until"]):
        return {"ok": True, "stored": False, "reason": "refused"}

    now = db.utcnow()
    around = now
    if battle_ts > 0:
        try:
            candidate = datetime.fromtimestamp(battle_ts, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            candidate = now
        # 過去24時間以内かつ未来でなければ採用
        if now - timedelta(hours=24) <= candidate <= now + timedelta(minutes=5):
            around = candidate

    # battle_ts なし (旧クライアント) はアップロード遅延分だけ窓を広げる
    window = 180 if battle_ts > 0 else 240
    if client_id:
        async with db.session() as s:
            ticket = await s.get(db.BattleTicket, (sess["id"], client_id))
        if ticket is None or (match_id and ticket.match_id != match_id):
            return {"ok": True, "stored": False, "reason": "no_match"}
        match_id = ticket.match_id
    if match_id:
        match = await db.get_match_by_id(match_id)
        if match is not None and sess["id"] not in (match.host_user_id, match.guest_user_id):
            raise HTTPException(status_code=403, detail="not a participant")
        if match is None:
            return {"ok": True, "stored": False, "reason": "no_match"}
    else:
        match = await db.find_match_for_replay(sess["id"], around, window_sec=window)
    if not match_id and match is None and host_profile and guest_profile and winner in ("host", "guest"):
        match = await db.find_match_for_replay_by_profiles(
            sess["id"],
            around,
            window_sec=window,
            host_profile=host_profile,
            guest_profile=guest_profile,
            winner=winner,
            my_side=my_side,
        )
    if match is None:
        recent = await db.find_match_for_replay(
            sess["id"], around, window_sec=window, require_no_replay=False
        )
        if recent is not None and await db.replay_count_for_match(recent.id) > 0:
            return {"ok": True, "stored": False, "reason": "duplicate"}
        return {"ok": True, "stored": False, "reason": "no_match"}

    if not db.match_replay_both_asobby(match):
        return {"ok": True, "stored": False, "reason": "opponent_not_asobby"}

    if await db.match_replay_blocked(match):
        return {"ok": True, "stored": False, "reason": "refused"}

    filename = build_replay_filename(match)
    stored = await db.insert_replay(match.id, filename, data)
    if not stored:
        return {"ok": True, "stored": False, "reason": "duplicate"}
    return {"ok": True, "stored": True, "filename": filename}


class PresenceIn(BaseModel):
    """対戦中クライアントの自己申告 (プロファイルペア付き)。旧クライアントはボディなし。"""

    host_profile: str = Field(default="", max_length=64)
    guest_profile: str = Field(default="", max_length=64)
    my_side: str = Field(default="", max_length=8)
    client_id: str = Field(default="", pattern=r"^(?:[0-9a-f]{32})?$")
    post_id: str = Field(default="", max_length=32)
    ended: bool = False
    start_age_sec: float = Field(default=0, ge=0, le=7200, allow_inf_nan=False)


@app.post("/matches/presence")
async def net_battle_presence(
    request: Request, body: Optional[PresenceIn] = None
) -> dict[str, Any]:
    """対戦中ゲストの自己申告。同定を反映し、ランクマセッション状態を返す。"""
    received_at = db.utcnow()
    sess = await resolve_session(request)
    if sess is None:
        raise HTTPException(status_code=401, detail="invalid or expired session")
    guest_user = await db.get_user(sess["id"])
    linked: Optional[PostRecord] = None
    if guest_user is not None and not (body and (body.my_side == "host" or body.ended)):
        linked = await _link_guest_to_active_posts(
            guest_user,
            client_ip(request),
            host_profile=body.host_profile if body else "",
            guest_profile=body.guest_profile if body else "",
        )
    session_info: Optional[dict[str, Any]] = None
    if body and body.my_side == "host":
        linked = next((rec for rec in RECORDS.values()
                       if rec.owner_user_id == sess["id"] and rec.post.id == body.post_id), None)
        if linked is not None and body.client_id and not body.ended:
            linked.host_profile, linked.guest_profile = body.host_profile, body.guest_profile
    if linked is not None:
        ses = await ranked_session_for_record(linked)
        if ses is not None:
            session_info = ses.info()
    match_id = None
    if body and body.client_id and db.is_configured() and (linked is not None or body.start_age_sec >= 10 or body.ended):
        if body.my_side not in ("host", "guest", "client"):
            raise HTTPException(status_code=422, detail="invalid battle side")
        side = "host" if body.my_side == "host" else "guest"
        try:
            peer_id = None
            if linked is not None:
                peer_id = linked.owner_user_id if side == "guest" else linked.guest_user_id
            async with _match_write("presence", sess["id"], peer_id):
                guest_id = sess["id"] if side == "guest" else None
                guest_hint = None
                if side == "host" and linked and linked.post.guest_connected:
                    if linked.guest_identity_confirmed:
                        guest_id = linked.guest_user_id or None
                    else:
                        guest_hint = linked.guest_user_id or None
                match_id = await match_identity.announce(
                    user_id=sess["id"], client_id=body.client_id, side=side,
                    post_id=linked.post.id if linked else "",
                    host_user_id=linked.owner_user_id if linked else (sess["id"] if side == "host" else None),
                    guest_user_id=guest_id, guest_hint=guest_hint,
                    host_profile=body.host_profile, guest_profile=body.guest_profile,
                    match_rank=linked.post.rank if linked and linked.post.post_type == "ranked" else None,
                    ended=body.ended,
                    start_age_sec=body.start_age_sec, received_at=received_at,
                )
                if match_id and not body.ended and body.start_age_sec <= match_identity.MAX_START_AGE_SEC:
                    # An accepted result is only polled by existing clients.
                    # Reuse the normal confirmation and ranking path if it arrived first.
                    early = await match_identity.early_result(sess["id"], body.client_id, side, match_id)
                    if early is not None:
                        identity = ResultIdentityIn(report_version=2, client_id=body.client_id, match_id=match_id)
                        await _submit_identified_result(sess["id"], side, identity, early)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {
        "ok": True,
        "identified": linked is not None,
        "ranked_session": session_info,
        "match_id": match_id,
        "report_version": 2,
    }


@app.post("/matches/report")
async def report_guest_match(body: GuestReportIn, request: Request) -> dict[str, Any]:
    """ログイン済みゲストが自分のクライアントから対戦結果を補完報告する。"""
    sess = await resolve_session(request)
    if sess is None:
        raise HTTPException(status_code=401, detail="invalid or expired session")
    if not db.is_configured():
        return {"ok": True, "recorded": False}

    uid = sess["id"]
    if body.report_version == 2 or body.client_id or body.match_id:
        async with _match_write("report", uid):
            return await _submit_identified_result(uid, "guest", body, body.model_dump())
    guarded = await _legacy_clock_guard(uid, "guest", body.model_dump())
    if guarded is not None:
        return guarded
    played_at = _resolve_report_played_at(body.played_at)
    guest_ip = client_ip(request)
    guest_user = await db.get_user(uid)
    if guest_user is not None:
        await _link_guest_to_active_posts(guest_user, guest_ip)

    # ゲスト未同定の host 報告と重複しないようプロファイルでも照合する
    async with _match_write("report"):
        guarded = await _legacy_clock_guard(uid, "guest", body.model_dump())
        if guarded is not None:
            return guarded
        near = await _find_dedup_match(
            played_at,
            body.winner,
            body.host_profile,
            body.guest_profile,
            my_side="guest",
            reporter_id=uid,
        )
        if near is not None:
            await db.claim_match_side(near.id, "guest", uid)
            _diag_log(
                f"guest_report_diag: uid={uid} dedup=near match={near.id} "
                f"src={near.source} played_at={played_at:%H:%M:%S}"
            )
            return {
                "ok": True,
                "recorded": False,
                "reason": "duplicate",
                "match_id": near.id,
            }

        match_id = await db.insert_match_result(
            host_user_id=None,
            guest_user_id=uid,
            host_ip="",
            guest_ip=client_ip(request),
            winner=body.winner,
            host_char=body.host_char,
            guest_char=body.guest_char,
            host_profile=body.host_profile,
            guest_profile=body.guest_profile,
            ranked=False,
            source="guest",
            played_at=played_at,
            **_score_kwargs(body.host_wins, body.guest_wins),
        )
        _diag_log(
            f"guest_report_diag: uid={uid} dedup=miss inserted={match_id} "
            f"winner={body.winner} prof={body.host_profile}/{body.guest_profile} "
            f"played_at={played_at:%H:%M:%S}"
        )
    ranked_session = _guest_ranked_session_rank(uid, client_ip(request))
    return {
        "ok": True,
        "recorded": True,
        "match_id": match_id,
        "ranked_session": ranked_session,
    }


@app.post("/posts/result")
async def report_result(body: ReportResultIn) -> dict[str, Any]:
    try:
        return await _report_result_inner(body)
    except HTTPException as exc:
        # 404 (投稿消失) / 403 (token 不一致) も痕跡を残す
        _diag_log(
            f"result_reject: post={body.id} status={exc.status_code} "
            f"winner={body.winner} prof={body.host_profile}/{body.guest_profile}"
        )
        raise
    except Exception as exc:
        _diag_log(
            f"result_error: post={body.id} err={type(exc).__name__}: {exc}"
        )
        raise


async def _report_result_inner(body: ReportResultIn) -> dict[str, Any]:
    rec = get_record_or_raise(body.id, body.owner_token)
    if not db.is_configured():
        return {"ok": True, "recorded": False}

    if body.report_version == 2 or body.client_id or body.match_id:
        if not rec.owner_user_id:
            raise HTTPException(status_code=401, detail="login required for identified results")
        async with _match_write("result", rec.owner_user_id):
            return await _submit_identified_result(rec.owner_user_id, "host", body, body.model_dump(exclude={"owner_token"}))
    if rec.owner_user_id:
        guarded = await _legacy_clock_guard(rec.owner_user_id, "host", body.model_dump(exclude={"owner_token"}))
        if guarded is not None:
            return guarded

    played_at = _resolve_report_played_at(body.played_at)
    score = _score_kwargs(body.host_wins, body.guest_wins)

    post = rec.post
    host_ip, _, _ = post.addr.partition(":")

    # 接続時点で同定できなかったゲストを再試行する
    # (プローブを逃したセッションや last_ip 到着後の初回報告)
    await _ensure_guest_identification(rec)
    await _assign_guest_from_ip(rec, guest_profile=body.guest_profile)
    await _assign_guest_from_profiles(
        rec,
        host_profile=body.host_profile,
        guest_profile=body.guest_profile,
    )

    near_for_gate = None
    if not rec.guest_user_id:
        near_for_gate = await _find_dedup_match(
            played_at,
            body.winner,
            body.host_profile,
            body.guest_profile,
            my_side="host",
            reporter_id=rec.owner_user_id,
        )
        if near_for_gate is not None and near_for_gate.guest_user_id:
            rec.guest_user_id = near_for_gate.guest_user_id
            guest_user = await db.get_user(near_for_gate.guest_user_id)
            if guest_user is not None:
                rec.guest_rank = guest_user.rank

    can_record = bool(
        rec.guest_ip
        or rec.guest_user_id
        or (
            near_for_gate is not None
            and near_for_gate.source in ("guest", "sync")
        )
    )
    if not can_record:
        _diag_log(
            f"ranked_diag: post={post.id} guest=- guest_rank=- "
            f"post_rank={post.rank} post_type={post.post_type} ranked=False "
            f"match_rank=None reason=no_guest_info path=skip "
            f"match_id=- played_at={played_at:%H:%M:%S}"
        )
        return {"ok": True, "recorded": False, "reason": "no_guest_info"}

    diag: dict[str, Any] = {}
    refresh_ranked_active(rec)
    if not post.ranked_active:
        if post.post_type != "ranked":
            diag["live_reason"] = "not_ranked_post"
        elif not rec.guest_user_id:
            diag["live_reason"] = "no_guest_user_id"
        elif not rec.guest_rank:
            diag["live_reason"] = "guest_rank_empty"
        elif rec.guest_rank != post.rank:
            diag["live_reason"] = (
                f"band_mismatch(guest_rank={rec.guest_rank}, post_rank={post.rank})"
            )

    ranked_session: Optional[RankedSession] = None
    if post.ranked_active and rec.owner_user_id and rec.guest_user_id:
        # セッション成立済み: 3 戦上限はセッションのゲーム数で判定する
        ranked_session = await ranked_session_for_record(rec)
    if ranked_session is not None:
        limit_reached = ranked_session.limit_reached()
        if limit_reached:
            diag["live_reason"] = f"session_limit(session={ranked_session.games})"
    else:
        limit_reached = await ranked_session_limit_reached(
            rec.owner_user_id,
            guest_user_id=rec.guest_user_id or None,
            host_profile=body.host_profile,
            guest_profile=body.guest_profile,
            match_rank=post.rank,
            played_at=played_at,
            session_games=rec.session_games,
            diag=diag,
        )
        if limit_reached and post.ranked_active:
            streak = diag.get("streak")
            if streak is not None:
                diag["live_reason"] = f"session_limit(streak={streak})"
            else:
                diag["live_reason"] = (
                    f"session_limit(session_games={rec.session_games})"
                )
    is_ranked = post.ranked_active and not limit_reached
    match_rank = post.rank if is_ranked else None

    if not is_ranked and post.post_type == "ranked":
        guest_uid = rec.guest_user_id
        if not guest_uid:
            guest_uid = await db.find_guest_user_id_by_profiles(
                body.host_profile, body.guest_profile
            )
            if guest_uid:
                rec.guest_user_id = guest_uid
                guest_user = await db.get_user(guest_uid)
                if guest_user is not None:
                    rec.guest_rank = guest_user.rank
    is_ranked, match_rank = await _resolve_host_result_ranked(
        rec,
        host_profile=body.host_profile,
        guest_profile=body.guest_profile,
        played_at=played_at,
        is_ranked=is_ranked,
        match_rank=match_rank,
        diag=diag,
    )

    async with _match_write("result"):
        if rec.owner_user_id:
            guarded = await _legacy_clock_guard(rec.owner_user_id, "host", body.model_dump(exclude={"owner_token"}))
            if guarded is not None:
                return guarded
        match_id: Optional[str] = None
        promoted = False
        newly_recorded = False
        dedup_casual = False
        if rec.guest_user_id:
            guest_match = await db.find_recent_guest_reported_match(
                rec.guest_user_id,
                winner=body.winner,
                host_profile=body.host_profile,
                guest_profile=body.guest_profile,
                played_at=played_at,
            )
            if guest_match is not None:
                promote_ranked, promote_match_rank = await _resolve_host_result_ranked(
                    rec,
                    host_profile=body.host_profile,
                    guest_profile=body.guest_profile,
                    played_at=played_at,
                    is_ranked=is_ranked,
                    match_rank=match_rank,
                    diag=diag,
                )
                await db.promote_guest_match(
                    guest_match.id,
                    host_user_id=rec.owner_user_id,
                    host_ip=host_ip,
                    winner=body.winner,
                    host_char=body.host_char,
                    guest_char=body.guest_char,
                    host_profile=body.host_profile,
                    guest_profile=body.guest_profile,
                    ranked=promote_ranked,
                    match_rank=promote_match_rank if promote_ranked else None,
                    played_at=played_at,
                    **score,
                )
                is_ranked = promote_ranked
                match_rank = promote_match_rank
                match_id = guest_match.id
                promoted = True
                newly_recorded = True

        if not promoted:
            near = await _find_dedup_match(
                played_at,
                body.winner,
                body.host_profile,
                body.guest_profile,
                my_side="host",
                reporter_id=rec.owner_user_id,
            )
            if near is not None:
                if near.source in ("sync", "guest"):
                    promote_ranked, promote_match_rank = await _resolve_host_result_ranked(
                        rec,
                        host_profile=body.host_profile,
                        guest_profile=body.guest_profile,
                        played_at=played_at,
                        is_ranked=is_ranked,
                        match_rank=match_rank,
                        diag=diag,
                    )
                    await db.promote_guest_match(
                        near.id,
                        host_user_id=rec.owner_user_id,
                        host_ip=host_ip,
                        winner=body.winner,
                        host_char=body.host_char,
                        guest_char=body.guest_char,
                        host_profile=body.host_profile,
                        guest_profile=body.guest_profile,
                        ranked=promote_ranked,
                        match_rank=promote_match_rank if promote_ranked else None,
                        played_at=played_at,
                        **score,
                    )
                    is_ranked = promote_ranked
                    match_rank = promote_match_rank
                    if rec.guest_user_id:
                        await db.claim_match_side(near.id, "guest", rec.guest_user_id)
                    match_id = near.id
                    promoted = True
                    newly_recorded = True
                elif near.host_user_id == rec.owner_user_id:
                    if not near.ranked:
                        promote_ranked, promote_match_rank = await _resolve_host_result_ranked(
                            rec,
                            host_profile=body.host_profile,
                            guest_profile=body.guest_profile,
                            played_at=played_at,
                            is_ranked=is_ranked,
                            match_rank=match_rank,
                            diag=diag,
                        )
                        if promote_ranked:
                            await db.promote_guest_match(
                                near.id,
                                host_user_id=rec.owner_user_id,
                                host_ip=host_ip,
                                winner=body.winner,
                                host_char=body.host_char,
                                guest_char=body.guest_char,
                                host_profile=body.host_profile,
                                guest_profile=body.guest_profile,
                                ranked=True,
                                match_rank=promote_match_rank,
                                played_at=played_at,
                                **score,
                            )
                            is_ranked = promote_ranked
                            match_rank = promote_match_rank
                            newly_recorded = True
                        else:
                            dedup_casual = True
                    if rec.guest_user_id:
                        await db.claim_match_side(near.id, "guest", rec.guest_user_id)
                    match_id = near.id
                    promoted = True

        if not promoted:
            match_id = await db.insert_match_result(
                host_user_id=rec.owner_user_id,
                guest_user_id=rec.guest_user_id or None,
                host_ip=host_ip,
                guest_ip=rec.guest_ip or "",
                winner=body.winner,
                host_char=body.host_char,
                guest_char=body.guest_char,
                host_profile=body.host_profile,
                guest_profile=body.guest_profile,
                ranked=is_ranked,
                match_rank=match_rank,
                source="host",
                played_at=played_at,
                **score,
            )
            newly_recorded = True

    if is_ranked:
        ranked_reason: Optional[str] = "ok"
    elif dedup_casual:
        resolve_reason = diag.get("reason") or diag.get("live_reason") or "unknown"
        ranked_reason = f"dedup_casual: {resolve_reason}"
    else:
        ranked_reason = diag.get("reason") or diag.get("live_reason")

    if newly_recorded:
        rec.session_games += 1

        if is_ranked and rec.owner_user_id and rec.guest_user_id:
            ranked_session = await _record_ranked_game(
                rec.owner_user_id, rec.guest_user_id, match_rank or post.rank
            )

        if is_ranked:
            if rec.owner_user_id:
                await db.lock_user_rank(rec.owner_user_id)
            if rec.guest_user_id:
                await db.lock_user_rank(rec.guest_user_id)
            if rec.owner_user_id:
                await evaluate_rank(rec.owner_user_id)
            if rec.guest_user_id:
                await evaluate_rank(rec.guest_user_id)
            if rec.guest_user_id:
                await update_trueskill_ratings(
                    rec.owner_user_id,
                    rec.guest_user_id,
                    body.winner,
                    body.host_char,
                    body.guest_char,
                )
            await refresh_active_post_ranks({rec.owner_user_id, rec.guest_user_id})

    await _persist_record(rec)
    result_path = "promote" if promoted else "insert"
    _diag_log(
        f"ranked_diag: post={post.id} guest={rec.guest_user_id or '-'} "
        f"guest_rank={rec.guest_rank or '-'} post_rank={post.rank} "
        f"post_type={post.post_type} ranked={is_ranked} match_rank={match_rank} "
        f"reason={ranked_reason} path={result_path} "
        f"match_id={match_id or '-'} played_at={played_at:%H:%M:%S}"
    )
    return {
        "ok": True,
        "recorded": True,
        "ranked": is_ranked,
        "match_id": match_id,
        "match_rank": match_rank,
        "duplicate": promoted and not newly_recorded,
        "ranked_reason": ranked_reason,
        "ranked_session": ranked_session.info() if ranked_session else None,
    }


@app.post("/posts/upsert")
async def legacy_upsert() -> None:
    raise HTTPException(
        status_code=410,
        detail="this client version is no longer supported; please update asobby",
    )


@app.get("/lobby/players/suggest")
async def suggest_lobby_players(
    request: Request,
    q: str = "",
    limit: int = 10,
) -> dict[str, Any]:
    """ロビーチャットの @ メンション補完 (Discord ユーザー名)。"""
    if await resolve_session(request) is None:
        raise HTTPException(status_code=401, detail="invalid or expired session")
    if not db.is_configured():
        return {"ok": True, "suggestions": []}
    player_q = q.strip()
    if not player_q:
        return {"ok": True, "suggestions": []}
    page_limit = min(max(1, limit), 20)
    users = await db.suggest_users_by_name(player_q, page_limit)
    suggestions = [
        {
            "kind": "user",
            "name": user.name,
            "user_id": user.id,
            "avatar": user.avatar or None,
        }
        for user in users
    ]
    return {"ok": True, "suggestions": suggestions}


@app.post("/lobby/chat")
async def post_lobby_chat(body: ChatMessageIn, request: Request) -> dict[str, Any]:
    sess = await resolve_session(request)
    if sess is None:
        raise HTTPException(status_code=401, detail="invalid or expired session")
    return await chat_sync.durable(_post_lobby_chat(body, sess))


async def _post_lobby_chat(body: ChatMessageIn, sess: dict[str, Any]) -> dict[str, Any]:
    async with LOBBY_CHAT_LOCK:
        return await _post_lobby_chat_locked(body, sess)


async def _post_lobby_chat_locked(body: ChatMessageIn, sess: dict[str, Any]) -> dict[str, Any]:
    text = _validate_chat_text(body.text)
    uid = sess["id"]
    now = time.time()
    if post_redis.is_configured():
        remaining = post_redis.chat_cooldown_remaining(uid)
        if remaining > 0:
            raise HTTPException(
                status_code=429,
                detail="please wait before sending another message",
                headers={"Retry-After": str(int(remaining) + 1)},
            )
    else:
        last = LOBBY_CHAT_LAST_SENT.get(uid, 0.0)
        if (now - last) < LOBBY_CHAT_COOLDOWN_SEC:
            retry_after = int(LOBBY_CHAT_COOLDOWN_SEC - (now - last) + 0.999)
            raise HTTPException(
                status_code=429,
                detail="please wait before sending another message",
                headers={"Retry-After": str(retry_after)},
            )

    mentions: list[dict[str, str]] = []
    if db.is_configured():
        for user in await db.users_mentioned_in_text(text):
            mentions.append({"user_id": user.id, "name": user.name})

    # チャンネルは単一化済み。lang フィールドは旧ページ互換のために残す
    # (body.lang は無視して常に単一チャンネルへ)。
    msg = {
        "id": uuid4().hex,
        "user_id": uid,
        "name": sess["name"],
        "avatar": sess.get("avatar") or "",
        "text": text,
        "mentions": mentions,
        "lang": LOBBY_CHAT_STORE_LANG,
        "ts": now,
    }
    await _append_lobby_chat(msg)
    if post_redis.is_configured():
        await asyncio.to_thread(post_redis.chat_cooldown_mark, uid, LOBBY_CHAT_COOLDOWN_SEC)
    else:
        LOBBY_CHAT_LAST_SENT[uid] = now
    return {"ok": True, "message": chat_sync.public_message(msg)}


@app.get("/sse/posts")
async def sse_posts(request: Request):
    # 募集一覧の閲覧はログイン必須
    if await resolve_session(request) is None:
        raise HTTPException(status_code=401, detail="login required")
    q = await HUB.subscribe()

    async def gen():
        try:
            # 購読開始後にスナップショットを送ることで、接続直後の
            # イベント取りこぼしをなくす（重複 upsert は冪等なので無害）。
            yield format_sse("snapshot", sorted_public_posts())
            yield format_sse("chat_snapshot", lobby_chat_snapshot())

            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=SSE_PING_INTERVAL_SEC)
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
                    continue
                yield msg
        finally:
            await HUB.unsubscribe(q)

    return StreamingResponse(gen(), media_type="text/event-stream")


# ----------------------------
# Hostability check
# ----------------------------
def soku_echo_packet(
    should_match: bool = False,
    profile_name: str = "asobby",
) -> bytes:
    profile_name_bytes = str.encode(profile_name, "shift-jis")
    return bytes.fromhex(
        "05"
        "6e7365d9" "ffc46e48" "8d7ca192" "31347295"
        "00000000" "28000000"
        f"{int(should_match):02}"
        f"{len(profile_name_bytes).to_bytes(1, 'big').hex()}"
        f"{profile_name_bytes.hex():0<48}"
        "00000000" "00000000" "00000000" "0000"
    )


def is_valid_reply(data: bytes) -> bool:
    return data == udp_probe.GIUROLL_PONG or udp_probe.game_state(data) is not None


def parse_matched_client(data: bytes) -> Optional[tuple[str, int]]:
    """0x08 応答から接続中クライアントの (ip, port) を取り出す。"""
    if len(data) < 13 or data[0] != 0x08:
        return None
    port = int.from_bytes(data[7:9], "big")
    ip = str(ipaddress.IPv4Address(data[9:13]))
    return ip, port


def _autopunch_nat_port(host: str, port: int) -> Optional[int]:
    """Lookup and later probes share the persistent socket/NAT mapping."""
    sock = udp_probe.get_transport(_probe_bind_addr(), PROBE_BIND_PORT)
    relay_host, relay_port = AUTOPUNCH_RELAY.rsplit(":", 1)
    try:
        relay_addr = (socket.gethostbyname(relay_host), int(relay_port))
        lookup = struct.pack("!H4sH", sock.getsockname()[1], socket.inet_aton(host), port)

        def valid(data):
            return (
                len(data) == 8 and data[4:8] == socket.inet_aton(host)
                and int.from_bytes(data[2:4], "big") > 0
                and port in (int.from_bytes(data[:2], "big"), int.from_bytes(data[2:4], "big"))
            )

        for _ in range(2):
            reply = udp_probe.exchange(sock, relay_addr, lookup, valid, 0.7)
            if reply is not None:
                return int.from_bytes(reply[2:4], "big")
    except (OSError, ValueError):
        pass
    return None


def parse_probe_addr(post: Post) -> Optional[tuple[str, int]]:
    try:
        host, port_s = post.addr.rsplit(":", 1)
        port = int(port_s)
        if not (0 < port < 65536):
            return None
        socket.inet_aton(host)
    except (ValueError, OSError):
        return None
    return host, port


def host_connection_in_progress(
    rec: PostRecord,
    *,
    net_status: int | None = None,
) -> bool:
    """ゲスト接続〜対戦中は UDP プローブを避ける。"""
    post = rec.post
    ns = getattr(post, "net_status", NET_ALIVE) if net_status is None else net_status
    if ns in (NET_CHECKING, NET_BATTLE):
        return True
    return bool(getattr(post, "guest_connected", False) or getattr(rec, "guest_ip", ""))


def guest_probe_paused(rec: PostRecord) -> bool:
    """ゲスト echo プローブを止めるべきか。

    待機状態はクライアントが通知済み。接続相手の同定が必要な時だけ問い合わせる。
    """
    if not host_connection_in_progress(rec):
        return True
    return bool(rec.guest_ip and rec.guest_user_id)


def probe_target_records() -> list[PostRecord]:
    out: list[PostRecord] = []
    for rec in RECORDS.values():
        if getattr(rec, "monitor", None) is not None:
            continue  # UDP_LOBBY owns all monitoring, including after a match
        if RECORDS.get(rec.post.id) is not rec:
            continue
        if parse_probe_addr(rec.post) is None:
            continue
        if guest_probe_paused(rec):
            continue
        out.append(rec)
    out.sort(key=lambda rec: rec.post.id)
    return out


def guest_probe_tick_sleep_sec(post_count: int) -> float:
    if post_count <= 0:
        return GUEST_PROBE_ROUND_SEC
    return max(GUEST_PROBE_MIN_TICK_SEC, GUEST_PROBE_ROUND_SEC / post_count)


def probe_post_status(
    host: str,
    port: int,
    autopunch: bool,
    *,
    timeout_sec: float = GUEST_PROBE_TIMEOUT_SEC,
    still_current=None,
) -> Optional[bytes]:
    """soku echo でホスト状態を 1 回プローブする（スレッド内で呼ぶ）。"""
    with _probe_lock:
        if still_current is not None and not still_current():
            return None
        probe_port = port
        if autopunch:
            nat_port = _autopunch_nat_port(host, port)
            if nat_port is None:
                return None
            probe_port = nat_port

        try:
            if still_current is not None and not still_current():
                return None
            # This is peer identification, NOT liveness. A pong has no peer IP.
            sock = udp_probe.get_transport(_probe_bind_addr(), PROBE_BIND_PORT)
            return udp_probe.exchange(
                sock, (host, probe_port), soku_echo_packet(),
                lambda data: udp_probe.game_state(data) is not None, timeout_sec,
            )
        except OSError:
            return None


async def probe_guest_for_record(rec: PostRecord, *, force: bool = False) -> None:
    """募集 1 件に対して echo プローブを 1 回実行する (heartbeat 用)。"""
    if getattr(rec, "monitor", None) is not None or RECORDS.get(rec.post.id) is not rec:
        return
    if not force and guest_probe_paused(rec):
        return
    now = time.monotonic()
    if rec.guest_probe_pending or (
        not force and now - rec.last_guest_probe_at < GUEST_PROBE_ROUND_SEC
    ):
        return
    parsed = parse_probe_addr(rec.post)
    if parsed is None:
        return
    host, port = parsed
    addr = rec.post.addr
    def still_current():
        return RECORDS.get(rec.post.id) is rec and rec.post.addr == addr
    rec.last_guest_probe_at = now
    rec.guest_probe_pending = True
    try:
        worker = asyncio.create_task(asyncio.to_thread(
            probe_post_status, host, port, rec.post.autopunch, still_current=still_current,
        ))
        try:
            reply = await asyncio.shield(worker)
        except asyncio.CancelledError:
            await worker  # Keep single-flight ownership until the UDP work ends.
            raise
        if still_current():
            await apply_guest_probe(rec, reply)
    finally:
        rec.guest_probe_pending = False


async def apply_guest_probe(rec: PostRecord, reply: Optional[bytes]) -> None:
    """プローブ応答を PostRecord に反映し、必要なら SSE を更新する。"""
    if reply is None:
        return

    post = rec.post
    matched = parse_matched_client(reply)

    if matched is None:
        if (
            len(reply) >= 1
            and reply[0] == 0x07
            and rec.guest_ip
            and rec.post.net_status not in (NET_CHECKING, NET_BATTLE)
        ):
            if _clear_guest_connection_display(rec):
                await _persist_record(rec)
                await HUB.publish("upsert", asdict(post))
        return

    ip, _port = matched
    if ip == rec.guest_ip:
        if not rec.guest_user_id and await _retry_guest_identity_from_ip(rec):
            refresh_ranked_active(rec)
            await _persist_record(rec)
            await HUB.publish("upsert", asdict(post))
        return

    prev_uid = rec.guest_user_id
    prev_rank = rec.guest_rank
    prev_session = rec.session_games
    # presence で確定済みの同定のみ IP 変化 (NAT 再バインド等) 後も復元候補にする。
    # IP 推論由来の同定を復元すると誤同定 (傍観者 C) が残留する。
    prev_confirmed = rec.guest_identity_confirmed
    rec.guest_ip = ip
    rec.guest_user_id = ""
    rec.guest_rank = ""
    rec.guest_identity_confirmed = False  # 接続が変わったので presence の再確認を待つ
    rec.session_games = 0
    post.guest_user_id = ""
    post.guest_name = ""
    post.guest_avatar = ""
    if not await _retry_guest_identity_from_ip(rec) and prev_uid and prev_confirmed:
        guest = await db.get_user(prev_uid)
        if guest is not None and (
            rec.post.post_type != "ranked" or guest.rank == rec.post.rank
        ):
            rec.guest_user_id = prev_uid
            rec.guest_rank = prev_rank or guest.rank
            rec.session_games = prev_session
            post.guest_user_id = prev_uid
            post.guest_name = guest.name
            post.guest_avatar = discord_avatar_url(guest.id, guest.avatar)

    post.guest_connected = True
    refresh_ranked_active(rec)

    await _persist_record(rec)
    await HUB.publish("upsert", asdict(post))


_probe_bind_addr_cache: Optional[str] = None
# 送信元ポートを固定する場合、同時プローブは同じポートを取り合うので直列化する
_probe_lock = threading.Lock()


def _probe_bind_addr() -> Optional[str]:
    """PROBE_BIND_HOST の解決結果 (IPv4) を返す。未設定なら None。"""
    global _probe_bind_addr_cache
    if not PROBE_BIND_HOST:
        return None
    if _probe_bind_addr_cache is None:
        infos = socket.getaddrinfo(PROBE_BIND_HOST, None, socket.AF_INET, socket.SOCK_DGRAM)
        _probe_bind_addr_cache = infos[0][4][0]
    return _probe_bind_addr_cache


def probe_host_once(
    host: str,
    port: int,
    packet: bytes,
    *,
    timeout_sec: float = 0.2,
    giuroll: bool = False,
) -> Optional[bytes]:
    """Liveness first: a Giuroll pong needs no spectator INIT_REQUEST."""
    try:
        sock = udp_probe.get_transport(_probe_bind_addr(), PROBE_BIND_PORT)
        reply, _, _ = udp_probe.probe_reply(
            sock, (host, port), packet, timeout=timeout_sec, known_giuroll=giuroll,
        )
        return reply
    except OSError:
        return None


def check_hostable_consecutive(
    host: str,
    port: int,
    *,
    should_match: bool = False,
    profile_name: str = "asobby",
    attempts: int = 5,
    interval_sec: float = 0.1,
    timeout_sec: float = 0.2,
    needed_consecutive: int = 2,
    giuroll: bool = False,
) -> bool:
    packet = soku_echo_packet(
        should_match=should_match,
        profile_name=profile_name,
    )

    consecutive = 0

    with _probe_lock:
        for i in range(attempts):
            reply = probe_host_once(
                host,
                port,
                packet,
                timeout_sec=timeout_sec,
                giuroll=giuroll,
            )

            if reply is not None and is_valid_reply(reply):
                consecutive += 1
            else:
                consecutive = 0

            if consecutive >= needed_consecutive:
                return True

            remaining = attempts - i - 1
            if consecutive + remaining < needed_consecutive:
                return False
            time.sleep(interval_sec)

    return False


def check_hostable_once(
    host: str,
    port: int,
    *,
    should_match: bool = False,
    profile_name: str = "asobby",
    timeout_sec: float = 0.2,
    giuroll: bool = False,
) -> bool:
    """単発 ping (通常ホストのみ観戦要求にフォールバック)。"""
    packet = soku_echo_packet(
        should_match=should_match,
        profile_name=profile_name,
    )
    with _probe_lock:
        reply = probe_host_once(
            host,
            port,
            packet,
            timeout_sec=timeout_sec,
            giuroll=giuroll,
        )
    return reply is not None and is_valid_reply(reply)


def compute_reachability_uncertain(
    *,
    direct_reachable: bool,
    autopunch: bool,
    ap_verified: bool = True,
) -> bool:
    """AP 必須ホストで接続可否が保証できないか。

    ポート制限 NAT など直結不可の環境は AP 経由でも相手から繋がらないことがある。
    AP-only (direct 不可) の募集には ❓ を付ける。AP 検証をスキップした場合も ❓。
    """
    if direct_reachable or not autopunch:
        return False
    if not ap_verified:
        return True
    return True  # AP-only はポート制限 NAT 等を含め接続保証なし


def check_hostable_autopunch(host: str, port: int, *, giuroll=False) -> tuple[bool, bool]:
    """Verify an AutoPunch host using the same persistent lookup/probe socket."""
    with _probe_lock:
        try:
            nat_port = _autopunch_nat_port(host, port)
            if nat_port is None:
                return False, True
            for _ in range(2):
                reply = probe_host_once(host, nat_port, soku_echo_packet(), timeout_sec=0.4, giuroll=giuroll)
                if reply is not None and is_valid_reply(reply):
                    return True, True
            return False, True
        except OSError:
            return False, False


def parse_ipv4_addr_or_raise(addr: str) -> tuple[str, int]:
    """'IPv4:port' 形式を検証する。非想天則は IPv4 のみ対応のため、
    IPv6 アドレス (クライアントが IPv6 でサーバーに接続した場合など) は弾く。"""
    try:
        host, port_s = addr.rsplit(":", 1)
        port = int(port_s)
        if not (0 < port < 65536):
            raise ValueError
        socket.inet_aton(host)  # IPv4 表記のみ許可
        if host.count(".") != 3:
            raise ValueError  # "127.1" のような省略表記は弾く
    except (ValueError, OSError):
        raise HTTPException(
            status_code=422,
            detail="addr must be IPv4:port (IPv6 is not supported by the game)",
        )
    return host, port


def probe_addr_for_hostcheck(addr: str, *, fallback_host: str = "") -> str:
    """到達性プローブ用アドレス。0.0.0.0 はクライアント未取得時の placeholder。"""
    host, port = parse_ipv4_addr_or_raise(addr)
    fb = (fallback_host or "").strip()
    if host == "0.0.0.0" and fb:
        try:
            socket.inet_aton(fb)
        except OSError:
            return addr
        else:
            host = fb
    return f"{host}:{port}"


def should_reverify_host_on_update(
    rec: PostRecord,
    *,
    addr: str,
    net_status: int,
    now: float,
    interval_sec: float = HOSTCHECK_UPDATE_INTERVAL_SEC,
) -> bool:
    """募集 heartbeat 更新時に到達性を再検証すべきか。"""
    if not HOSTCHECK_ENABLED:
        return False
    if host_connection_in_progress(rec, net_status=net_status):
        return False
    if addr != rec.post.addr:
        return True
    if (
        SERVER_STARTED_AT > 0
        and (now - SERVER_STARTED_AT) < HOSTCHECK_STARTUP_GRACE_SEC
    ):
        return False
    return now - rec.last_hostcheck_at >= interval_sec


def host_probe_kwargs(*, giuroll: bool = False) -> dict[str, float | int]:
    """Dedicated Giuroll ping retries; no spectator fallback on known hosts."""
    if giuroll:
        return {
            "attempts": 8,
            "interval_sec": 0.12,
            "timeout_sec": 0.35,
            "needed_consecutive": 1,
            "giuroll": True,
        }
    return {
        "attempts": 6,
        "interval_sec": 0.1,
        "timeout_sec": 0.25,
        "needed_consecutive": 2,
    }


async def verify_hostable_for_create(
    addr: str,
    *,
    autopunch: bool = False,
    giuroll: bool = False,
) -> tuple[bool, bool, bool]:
    """create 専用: 到達性検証を短い間隔で数回試す (初回のみ)。"""
    last_exc: Optional[HTTPException] = None
    for attempt in range(CREATE_HOSTCHECK_ATTEMPTS):
        try:
            return await verify_hostable_or_raise(
                addr, autopunch=autopunch, giuroll=giuroll
            )
        except HTTPException as exc:
            last_exc = exc
            if exc.status_code != 409 or attempt + 1 >= CREATE_HOSTCHECK_ATTEMPTS:
                raise
            _diag_log(
                f"create_hostcheck_retry: attempt={attempt + 1} "
                f"addr={addr} autopunch={autopunch} giuroll={giuroll}"
            )
            await asyncio.sleep(CREATE_HOSTCHECK_RETRY_SEC)
    if last_exc is not None:
        raise last_exc
    raise HTTPException(status_code=409, detail={"message": "host not reachable"})


async def verify_hostable_or_raise(
    addr: str,
    *,
    autopunch: bool = False,
    ap_check: bool = True,
    consecutive: bool = True,
    giuroll: bool = False,
) -> tuple[bool, bool, bool]:
    """到達性を検証する。

    戻り値は (direct_reachable, autopunch, reachability_uncertain)。
    直接 UDP で届かず AutoPunch リレー経由のみ到達できるホストは
    autopunch=True, direct_reachable=False になる。
    """
    host, port = parse_ipv4_addr_or_raise(addr)

    if not HOSTCHECK_ENABLED:
        uncertain = compute_reachability_uncertain(
            direct_reachable=True,
            autopunch=bool(autopunch),
            ap_verified=True,
        )
        return True, bool(autopunch), uncertain

    probe_kwargs = host_probe_kwargs(giuroll=giuroll)
    strict_kwargs = {
        **probe_kwargs,
        "needed_consecutive": 3,
        "attempts": max(8, int(probe_kwargs["attempts"])),
    }

    async def run_direct(kwargs: dict[str, float | int]) -> bool:
        if consecutive:
            return await asyncio.to_thread(
                check_hostable_consecutive,
                host,
                port,
                **kwargs,
            )
        return await asyncio.to_thread(
            check_hostable_once,
            host,
            port,
            timeout_sec=float(kwargs["timeout_sec"]),
            giuroll=giuroll,
        )

    # Do not start a relay lookup before direct verification has failed.
    # Cancelling to_thread never stopped its UDP worker, and a parallel AP
    # lookup could open a NAT hole during the supposedly direct check.
    direct_lenient = await run_direct(probe_kwargs)
    direct_strict = direct_lenient and (
        not consecutive or await run_direct(strict_kwargs)
    )
    if direct_strict:
        return True, False, False

    ap_ok, ap_verified = await asyncio.to_thread(check_hostable_autopunch, host, port, giuroll=giuroll)

    if ap_ok:
        uncertain = compute_reachability_uncertain(
            direct_reachable=False,
            autopunch=True,
            ap_verified=ap_verified,
        )
        return False, True, uncertain

    # lenient direct だけでは direct 到達と判定しない (AP 必須なのに REQUIRE 空になるのを防ぐ)
    if autopunch and ap_check:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "autopunch host not reachable (is autopunch running?)",
            },
        )

    raise HTTPException(
        status_code=409,
        detail={
            "message": "host not reachable",
        },
    )


def is_allowed_stream_url(url: str) -> bool:
    url = (url or "").strip()
    if not url:
        return True  # 空は許可

    try:
        parsed = urlparse(url)
    except Exception:
        return False

    if parsed.scheme not in ("http", "https"):
        return False

    host = (parsed.netloc or "").lower().strip()
    if not host:
        return False

    # :443 みたいな port を除去
    if ":" in host:
        host = host.split(":", 1)[0]

    return host in ALLOWED_STREAM_DOMAINS


if DATA_DIR.is_dir():

    @app.get("/data", include_in_schema=False)
    async def data_redirect() -> RedirectResponse:
        return RedirectResponse("/data/", status_code=301)

    app.mount("/data", StaticFiles(directory=DATA_DIR, html=True), name="data")

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
