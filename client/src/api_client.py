from __future__ import annotations

import asyncio
from typing import Optional, Tuple

import httpx

from services import __version__

CREATE_POST_TIMEOUT = httpx.Timeout(connect=15.0, read=30.0, write=15.0, pool=15.0)
CREATE_POST_RETRIES = 3
CREATE_POST_RETRY_DELAY_SEC = 2.0

GITHUB_LATEST_RELEASE_URL = (
    "https://api.github.com/repos/stanak/asobby/releases/latest"
)


class ApiClient:
    def __init__(self, http: httpx.AsyncClient, base: str) -> None:
        self.http = http
        self.base = base.rstrip("/")
        self.session_token: str = ""  # Discord ログイン時のセッション（任意）
        self._match_protocol_version = 0
        self._random_selection_supported = False

    async def _require_match_identity(self, *, random_selection: bool = False) -> None:
        if self._match_protocol_version >= 2 and (not random_selection or self._random_selection_supported):
            return
        session = self.session_token
        r = await self.http.get(f"{self.base}/matches/protocol", headers=self._request_headers())
        r.raise_for_status()
        if session != self.session_token:
            raise httpx.RequestError("Session changed during protocol check", request=r.request)
        self._match_protocol_version = int(r.json().get("report_version", 0))
        self._random_selection_supported = r.json().get("random_selection") is True
        if self._match_protocol_version < 2:
            raise httpx.RequestError("Server update required for safe match reporting", request=r.request)
        if random_selection and not self._random_selection_supported:
            raise httpx.RequestError("Server update required for Random selection reporting", request=r.request)

    def _request_headers(self) -> dict:
        headers = {"X-Asobby-Client-Version": __version__}
        headers.update(self._auth_headers())
        return headers

    def _auth_headers(self) -> dict:
        if self.session_token:
            return {"Authorization": f"Bearer {self.session_token}"}
        return {}

    async def myip(self) -> str:
        r = await self.http.get(f"{self.base}/myip", headers=self._request_headers())
        r.raise_for_status()
        return r.json()["ip"]

    async def list_posts(self) -> list[dict]:
        r = await self.http.get(f"{self.base}/posts", headers=self._request_headers())
        r.raise_for_status()
        return r.json()

    async def create(self, payload: dict) -> dict:
        """投稿を新規作成する。返り値は {"post": {...}, "owner_token": "..."}"""
        last_exc: Optional[httpx.HTTPError] = None
        for attempt in range(CREATE_POST_RETRIES):
            try:
                r = await self.http.post(
                    f"{self.base}/posts",
                    json=payload,
                    headers=self._request_headers(),
                    timeout=CREATE_POST_TIMEOUT,
                )
                r.raise_for_status()
                return r.json()
            except httpx.HTTPStatusError:
                raise
            except httpx.HTTPError as e:
                last_exc = e
                if attempt + 1 < CREATE_POST_RETRIES:
                    await asyncio.sleep(
                        CREATE_POST_RETRY_DELAY_SEC * (attempt + 1)
                    )
        assert last_exc is not None
        raise last_exc

    async def update(self, post_id: str, owner_token: str, payload: dict) -> dict:
        body = {**payload, "id": post_id, "owner_token": owner_token}
        r = await self.http.post(f"{self.base}/posts/update", json=body, headers=self._request_headers())
        r.raise_for_status()
        return r.json()

    async def reply_message(
        self,
        post_id: str,
        owner_token: str,
        message_id: str,
        reply: str,
    ) -> dict:
        r = await self.http.post(
            f"{self.base}/posts/reply",
            json={
                "id": post_id,
                "owner_token": owner_token,
                "message_id": message_id,
                "reply": reply,
            },
            headers=self._request_headers(),
        )
        r.raise_for_status()
        return r.json()

    async def close(self, post_id: str, owner_token: str, reason: str = "auto") -> dict:
        r = await self.http.post(
            f"{self.base}/posts/close",
            json={"id": post_id, "owner_token": owner_token, "reason": reason},
            headers=self._request_headers(),
        )
        r.raise_for_status()
        return r.json()

    async def report_result(
        self,
        post_id: str,
        owner_token: str,
        winner: str,
        host_char: int | None = None,
        guest_char: int | None = None,
        host_profile: str = "",
        guest_profile: str = "",
        played_at: float = 0,
        host_wins: int | None = None,
        guest_wins: int | None = None,
        report_version: int = 1,
        client_id: str = "",
        match_id: str = "",
        duration_sec: float | None = None,
        host_random: bool | None = None,
        guest_random: bool | None = None,
    ) -> dict:
        if report_version == 2:
            await self._require_match_identity(random_selection=host_random is not None or guest_random is not None)
        payload: dict = {
            "id": post_id,
            "owner_token": owner_token,
            "winner": winner,
            "host_char": host_char,
            "guest_char": guest_char,
            "host_profile": host_profile,
            "guest_profile": guest_profile,
            "played_at": played_at,
            "report_version": report_version, "client_id": client_id,
            "match_id": match_id, "duration_sec": duration_sec,
            "host_random": host_random, "guest_random": guest_random,
        }
        if host_wins is not None and guest_wins is not None:
            payload["host_wins"] = host_wins
            payload["guest_wins"] = guest_wins
        r = await self.http.post(
            f"{self.base}/posts/result",
            json=payload,
            headers=self._request_headers(),
        )
        r.raise_for_status()
        return r.json()

    async def report_guest_match(
        self,
        winner: str,
        host_char: int | None = None,
        guest_char: int | None = None,
        host_profile: str = "",
        guest_profile: str = "",
        played_at: float = 0,
        host_wins: int | None = None,
        guest_wins: int | None = None,
        report_version: int = 1,
        client_id: str = "",
        match_id: str = "",
        duration_sec: float | None = None,
        host_random: bool | None = None,
        guest_random: bool | None = None,
    ) -> dict:
        if report_version == 2:
            await self._require_match_identity(random_selection=host_random is not None or guest_random is not None)
        payload: dict = {
            "winner": winner,
            "host_char": host_char,
            "guest_char": guest_char,
            "host_profile": host_profile,
            "guest_profile": guest_profile,
            "played_at": played_at,
            "report_version": report_version, "client_id": client_id,
            "match_id": match_id, "duration_sec": duration_sec,
            "host_random": host_random, "guest_random": guest_random,
        }
        if host_wins is not None and guest_wins is not None:
            payload["host_wins"] = host_wins
            payload["guest_wins"] = guest_wins
        r = await self.http.post(
            f"{self.base}/matches/report",
            json=payload,
            headers=self._request_headers(),
        )
        r.raise_for_status()
        return r.json()

    async def upload_replay(
        self,
        data: bytes,
        battle_ts: float = 0,
        *,
        host_profile: str = "",
        guest_profile: str = "",
        winner: str = "",
        my_side: str = "",
        match_id: str = "",
        client_id: str = "",
    ) -> dict:
        params: dict[str, str | float] = {}
        if match_id:
            params["match_id"] = match_id
        if client_id:
            params["client_id"] = client_id
        if battle_ts > 0:
            params["battle_ts"] = battle_ts
        if host_profile:
            params["host_profile"] = host_profile
        if guest_profile:
            params["guest_profile"] = guest_profile
        if winner in ("host", "guest"):
            params["winner"] = winner
        if my_side in ("host", "client"):
            params["my_side"] = my_side
        r = await self.http.post(
            f"{self.base}/replays/upload",
            content=data,
            params=params or None,
            headers={
                **self._request_headers(),
                "Content-Type": "application/octet-stream",
            },
        )
        r.raise_for_status()
        return r.json()

    async def patch_user_settings(self, patch: dict) -> dict:
        r = await self.http.patch(
            f"{self.base}/user/settings",
            json=patch,
            headers=self._request_headers(),
        )
        r.raise_for_status()
        return r.json()

    async def auth_client_exchange(self, code: str) -> dict:
        """ハンドオフのワンタイムコードをセッショントークンに交換する。
        {"status": "ok", "session_token", "user"}"""
        r = await self.http.post(
            f"{self.base}/auth/client/exchange",
            json={"code": code},
            headers=self._request_headers(),
        )
        r.raise_for_status()
        return r.json()

    async def auth_logout(self) -> None:
        """Bearer セッションをサーバー側で失効する。"""
        r = await self.http.post(
            f"{self.base}/auth/logout",
            headers=self._request_headers(),
        )
        r.raise_for_status()

    async def auth_me(self) -> dict:
        """セッション検証。サーバー側で IP の最新化も行われる。"""
        r = await self.http.get(f"{self.base}/auth/me", headers=self._request_headers())
        r.raise_for_status()
        return r.json()

    async def fetch_announcement(self) -> dict:
        """サーバーのお知らせ (管理者設定の重要告知) を取得する。"""
        r = await self.http.get(
            f"{self.base}/announcement", headers=self._request_headers()
        )
        r.raise_for_status()
        return r.json()

    async def announce_net_battle(
        self,
        host_profile: str = "",
        guest_profile: str = "",
        my_side: str = "",
        client_id: str = "",
        post_id: str = "",
        ended: bool = False,
        start_age_sec: float = 0,
    ) -> dict:
        """対戦中の自己申告。プロファイルペアでゲスト同定し、ランクマセッション状態を得る。"""
        r = await self.http.post(
            f"{self.base}/matches/presence",
            json={
                "host_profile": host_profile,
                "guest_profile": guest_profile,
                "my_side": my_side,
                "client_id": client_id, "post_id": post_id, "ended": ended,
                "start_age_sec": start_age_sec,
            },
            headers=self._request_headers(),
        )
        r.raise_for_status()
        return r.json()

    async def fetch_match_reports(self, client_ids: list[str]) -> dict:
        r = await self.http.get(f"{self.base}/matches/reports",
                                params=[("client_id", value) for value in client_ids],
                                headers=self._request_headers())
        r.raise_for_status()
        return r.json()

    async def fetch_my_matches(self, since: float = 0.0, limit: int = 500) -> dict:
        """自分の戦績一覧を取得する。"""
        r = await self.http.get(
            f"{self.base}/stats/me/matches",
            params={"since": since, "limit": limit},
            headers=self._request_headers(),
        )
        r.raise_for_status()
        return r.json()

    async def sync_matches(self, matches: list[dict]) -> dict:
        """未送信のローカル戦績をサーバーへ同期する。"""
        if any(row.get("report_version") == 2 for row in matches):
            await self._require_match_identity(random_selection=any(
                row.get(f"{side}_random") is not None for row in matches for side in ("host", "guest")))
        r = await self.http.post(
            f"{self.base}/matches/sync",
            json={"matches": matches},
            headers=self._request_headers(),
            timeout=httpx.Timeout(10.0, read=30.0),
        )
        r.raise_for_status()
        return r.json()

    async def check_update(self) -> Optional[Tuple[str, str]]:
        """最新版を確認する。サーバー (/client/latest) を優先し、失敗時は GitHub。"""
        try:
            r = await self.http.get(
                f"{self.base}/client/latest",
                headers=self._request_headers(),
            )
            r.raise_for_status()
            data = r.json()
            if data.get("ok") and data.get("tag"):
                url = str(data.get("html_url") or data.get("download_url") or "")
                return str(data["tag"]), url
        except Exception as e:
            self._last_update_check_error = e

        try:
            r = await self.http.get(
                GITHUB_LATEST_RELEASE_URL,
                headers={"Accept": "application/vnd.github+json"},
            )
            r.raise_for_status()
            data = r.json()
            return data["tag_name"], data["html_url"]
        except Exception as e:
            self._last_update_check_error = e
            return None
