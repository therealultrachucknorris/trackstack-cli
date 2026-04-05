"""TrackStack API client — direct HTTP calls to tRPC endpoints."""

from __future__ import annotations

import json
from urllib.parse import quote, unquote

import httpx

from .models import Artist, CanSendResult, Genre, SendResult, Track

BASE_URL = "https://rtfnuvwjkyxxu565jflhvebofe0ucesi.lambda-url.eu-west-1.on.aws"
IP_URL = "https://api.ipify.org/"


class TrackStackError(Exception):
    """Raised when the API returns an error."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class AuthExpiredError(TrackStackError):
    """Raised when auth cookies are expired (401/403)."""

    def __init__(self):
        super().__init__(
            "Auth cookies expired. Run `trackstack-cli auth` to re-authenticate.",
            status_code=401,
        )


class TrackStackClient:
    """Client for TrackStack's tRPC-style API."""

    def __init__(
        self,
        id_token: str,
        identity_id: str,
        user_id: str,
        workspace_id: str,
        sender_inbox_id: str,
    ):
        self.user_id = user_id
        self.workspace_id = workspace_id
        self.sender_inbox_id = sender_inbox_id
        self._client = httpx.AsyncClient(
            base_url=BASE_URL,
            headers={
                "Content-Type": "application/json",
                "authorization": id_token,
                "x-workspace-id": workspace_id,
            },
            timeout=30.0,
        )
        self._ip: str | None = None

    async def close(self):
        await self._client.aclose()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        await self.close()

    def _check_response(self, resp: httpx.Response) -> dict:
        if resp.status_code in (401, 403):
            # Show debug info for auth issues
            import sys
            print(f"[DEBUG] Auth failed: HTTP {resp.status_code}", file=sys.stderr)
            print(f"[DEBUG] URL: {resp.url}", file=sys.stderr)
            print(f"[DEBUG] Response: {resp.text[:300]}", file=sys.stderr)
            raise AuthExpiredError()
        if resp.status_code >= 400:
            raise TrackStackError(
                f"API error {resp.status_code}: {resp.text[:500]}",
                status_code=resp.status_code,
            )
        try:
            return resp.json()
        except Exception:
            raise TrackStackError(
                f"Invalid JSON response ({resp.status_code}): {resp.text[:200]}",
                status_code=resp.status_code,
            )

    async def _get(self, endpoint: str, input_data: dict | None = None) -> dict:
        if input_data is not None:
            encoded = quote(json.dumps(input_data, separators=(",", ":")))
            url = f"/{endpoint}?input={encoded}"
        else:
            url = f"/{endpoint}"
        resp = await self._client.get(url)
        return self._check_response(resp)

    async def _post(self, endpoint: str, body: dict) -> dict:
        resp = await self._client.post(f"/{endpoint}", json=body)
        return self._check_response(resp)

    # ── Core endpoints ──────────────────────────────────────────────

    async def discover(
        self,
        genres: list[str] | None = None,
        sort: str = "newest",
        take: int = 24,
        cursor: str | None = None,
        types: list[str] | None = None,
    ) -> tuple[list[Artist], str | None]:
        """Discover artists/labels/curators. Returns (artists, next_cursor)."""
        input_data: dict = {"take": take, "sort": sort, "filters": {}}
        if types:
            input_data["filters"]["types"] = types
        else:
            input_data["filters"]["types"] = ["ARTIST"]
        if genres:
            input_data["filters"]["genres"] = genres
        if cursor:
            input_data["cursor"] = cursor

        data = await self._get("discovery.listDirectoryInboxes", input_data)
        result = data.get("result", {}).get("data", {})
        items = result.get("items", [])
        next_cursor = result.get("nextCursor")
        artists = [Artist.from_discover(item) for item in items]
        return artists, next_cursor

    async def get_profile(self, inbox_id: str) -> Artist:
        """Get full profile for an inbox."""
        data = await self._get("inbox.getInboxProfile", {"inboxId": inbox_id})
        result = data.get("result", {}).get("data", {})
        return Artist.from_profile(result)

    async def can_send(
        self,
        inbox_id: str,
        track_ids: list[str] | None = None,
    ) -> CanSendResult:
        """Check if sending to this inbox is allowed."""
        input_data = {
            "inboxId": inbox_id,
            "trackIds": track_ids or [],
            "senderInboxId": self.sender_inbox_id,
            "submissionType": "DEMO",
            "allowDuplicates": False,
        }
        data = await self._get("inbox.canSendTracks", input_data)
        return CanSendResult.from_api(data)

    async def send(
        self,
        inbox_id: str,
        track_ids: list[str],
        title: str,
        message: str,
        allow_duplicates: bool = False,
    ) -> SendResult:
        """Send tracks to an inbox."""
        ip = await self.get_ip()
        body = {
            "inboxId": inbox_id,
            "userId": self.user_id,
            "workspaceId": self.workspace_id,
            "senderInboxId": self.sender_inbox_id,
            "trackIds": track_ids,
            "type": "DEMO",
            "title": title,
            "optionalMessage": message,
            "exclusive": False,
            "ip": ip,
            "allowDuplicates": allow_duplicates,
        }
        data = await self._post("submissions.sendSubmission", body)
        return SendResult.from_api(data)

    async def list_tracks(self) -> list[Track]:
        """List all tracks in the workspace."""
        data = await self._get(
            "workspace.listWorkspaceUploads",
            {"workspaceId": self.workspace_id, "_refreshTrigger": 0},
        )
        # Response is a direct array (not wrapped in result.data)
        items = data if isinstance(data, list) else data.get("result", {}).get("data", data)
        if isinstance(items, list):
            return [Track.from_api(item) for item in items if item.get("state") == "COMPLETE"]
        return []

    async def list_genres(self) -> list[Genre]:
        """List all available genres."""
        data = await self._get("public.listGenres")
        items = data.get("result", {}).get("data", [])
        return [Genre.from_api(item) for item in items]

    # ── Helpers ──────────────────────────────────────────────────────

    async def get_ip(self) -> str:
        """Get sender's public IP (cached per session)."""
        if self._ip is None:
            resp = await self._client.get(IP_URL)
            self._ip = resp.text.strip()
        return self._ip
