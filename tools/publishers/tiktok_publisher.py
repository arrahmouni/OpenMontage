"""TikTok publisher — Content Posting API.

Default mode is **draft**: the video lands in the creator's TikTok inbox
(notification "your video is ready to edit"); the user adds a trending sound,
cover and caption in the app and posts it. This works for unaudited apps.

``mode: direct`` posts straight to the profile. Until TikTok audits the app,
direct posts can only be ``SELF_ONLY`` (private).

Account connection (once per client):
    .venv/bin/python scripts/social_connect.py tiktok --client sam-turizm
"""

from __future__ import annotations

import math
import os
import secrets
import time
import urllib.parse
from pathlib import Path
from typing import Any

from lib import social_auth as sa
from tools.base_tool import (
    BaseTool,
    Determinism,
    ExecutionMode,
    ResourceProfile,
    ToolResult,
    ToolRuntime,
    ToolStability,
    ToolStatus,
    ToolTier,
)

AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
API = "https://open.tiktokapis.com/v2"
MIN_CHUNK = 5 * 1024 * 1024
MAX_SINGLE = 64 * 1024 * 1024
CHUNK = 10 * 1024 * 1024


def _app_credentials() -> tuple[str, str]:
    key, secret = sa.require_env("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET")
    return key, secret


def _scopes() -> str:
    return os.environ.get("TIKTOK_SCOPES", "user.info.basic,video.upload")


def _store(client: str, tok: dict[str, Any], extra: dict[str, Any] | None = None) -> dict[str, Any]:
    now = time.time()
    token = {
        "access_token": tok["access_token"],
        "refresh_token": tok["refresh_token"],
        "open_id": tok.get("open_id"),
        "scope": tok.get("scope", ""),
        "expires_at": now + int(tok.get("expires_in", 86400)),
        "refresh_expires_at": now + int(tok.get("refresh_expires_in", 31536000)),
        **(extra or {}),
    }
    sa.save_token(client, "tiktok", token)
    return token


# ---------------------------------------------------------------- auth (interactive)


def connect(client: str) -> dict[str, Any]:
    import requests

    key, secret = _app_credentials()
    verifier, challenge = sa.make_pkce(encoding="hex")  # TikTok desktop: hex SHA-256
    state = secrets.token_urlsafe(24)
    redirect = sa.REDIRECT_URIS["tiktok"]
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_key": key,
        "scope": _scopes(),
        "response_type": "code",
        "redirect_uri": redirect,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })
    code = sa.run_loopback_login(url, state)
    resp = requests.post(f"{API}/oauth/token/", data={
        "client_key": key,
        "client_secret": secret,
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": redirect,
        "code_verifier": verifier,
    }, headers={"Content-Type": "application/x-www-form-urlencoded"}, timeout=30)
    tok = resp.json() if resp.status_code == 200 else {}
    if "access_token" not in tok:
        raise sa.SocialAuthError("TikTok token exchange failed: " + sa.api_error(resp))
    extra: dict[str, Any] = {}
    info = requests.get(f"{API}/user/info/", params={"fields": "open_id,display_name"},
                        headers={"Authorization": f"Bearer {tok['access_token']}"}, timeout=30)
    if info.status_code == 200:
        extra["display_name"] = info.json().get("data", {}).get("user", {}).get("display_name")
    return _store(client, tok, extra)


def _access_token(client: str) -> tuple[str, dict[str, Any]]:
    import requests

    token = sa.load_token(client, "tiktok")
    if sa.expires_soon(token):
        if time.time() > float(token.get("refresh_expires_at", 0)):
            raise sa.SocialAuthError("TikTok sign-in expired. " + sa.connect_hint(client, "tiktok"))
        key, secret = _app_credentials()
        resp = requests.post(f"{API}/oauth/token/", data={
            "client_key": key,
            "client_secret": secret,
            "grant_type": "refresh_token",
            "refresh_token": token["refresh_token"],
        }, headers={"Content-Type": "application/x-www-form-urlencoded"}, timeout=30)
        tok = resp.json() if resp.status_code == 200 else {}
        if "access_token" not in tok:
            raise sa.SocialAuthError(
                "TikTok token refresh failed (" + sa.api_error(resp) + "). "
                + sa.connect_hint(client, "tiktok"))
        token = _store(client, tok, {"display_name": token.get("display_name")})
    return token["access_token"], token


def chunk_plan(size: int) -> tuple[int, int]:
    """(chunk_size, total_chunk_count) per TikTok's media transfer rules."""
    if size <= MAX_SINGLE:
        return size, 1
    count = math.floor(size / CHUNK)  # the last chunk absorbs the remainder
    return CHUNK, count


def _api_ok(resp: Any) -> bool:
    if resp.status_code != 200:
        return False
    return resp.json().get("error", {}).get("code", "ok") == "ok"


# ---------------------------------------------------------------- tool


class TikTokPublisher(BaseTool):
    name = "tiktok_publisher"
    version = "0.1.0"
    tier = ToolTier.PUBLISH
    capability = "publish"
    provider = "tiktok"
    stability = ToolStability.EXPERIMENTAL
    execution_mode = ExecutionMode.SYNC
    determinism = Determinism.STOCHASTIC
    runtime = ToolRuntime.API

    dependencies = ["env:TIKTOK_CLIENT_KEY", "env:TIKTOK_CLIENT_SECRET"]
    install_instructions = (
        "Create a TikTok for Developers app with Login Kit + Content Posting API, put "
        "TIKTOK_CLIENT_KEY / TIKTOK_CLIENT_SECRET in .env, then have the user run "
        "scripts/social_connect.py tiktok --client <client>. See docs/social-publishing.md."
    )
    capabilities = ["upload_draft", "direct_post", "write_publish_log"]
    supports = {"uploads": True, "drafts": True, "direct_post_requires_audit": True}
    best_for = ["sending an approved vertical video to a client's TikTok as a draft"]
    not_good_for = ["anything not explicitly approved by the user in chat"]

    input_schema = {
        "type": "object",
        "required": ["client", "video_path", "user_approved"],
        "properties": {
            "client": sa.CLIENT_SCHEMA,
            "user_approved": sa.APPROVAL_SCHEMA,
            "video_path": {"type": "string"},
            "mode": {"type": "string", "enum": ["draft", "direct"], "default": "draft"},
            "caption": {"type": "string", "description": "direct mode only; drafts get their caption in the app."},
            "hashtags": {"type": "array", "items": {"type": "string"}},
            "privacy_level": {"type": "string", "default": "SELF_ONLY",
                              "enum": ["SELF_ONLY", "MUTUAL_FOLLOW_FRIENDS",
                                       "FOLLOWER_OF_CREATOR", "PUBLIC_TO_EVERYONE"]},
            "cover_timestamp_ms": {"type": "integer"},
            "disable_comment": {"type": "boolean", "default": False},
            "disable_duet": {"type": "boolean", "default": False},
            "disable_stitch": {"type": "boolean", "default": False},
        },
    }
    output_schema = {"type": "object", "properties": {
        "publish_log": {"type": "object"}, "publish_id": {"type": "string"}, "status": {"type": "string"},
    }}
    resource_profile = ResourceProfile(cpu_cores=1, ram_mb=256, vram_mb=0, disk_mb=0,
                                       network_required=True)
    side_effects = ["uploads a video to the client's TikTok (inbox draft by default)"]
    user_visible_verification = ["Open TikTok on the phone: inbox notification for drafts, profile for direct posts"]

    def get_status(self) -> ToolStatus:
        try:
            self.check_dependencies()
        except Exception:  # noqa: BLE001
            return ToolStatus.UNAVAILABLE
        return ToolStatus.AVAILABLE if sa.connected_clients("tiktok") else ToolStatus.UNAVAILABLE

    def estimate_cost(self, inputs: dict[str, Any]) -> float:
        return 0.0

    def execute(self, inputs: dict[str, Any]) -> ToolResult:
        import requests

        err, video = sa.preflight(inputs)
        if err:
            return ToolResult(success=False, error=err)
        assert video is not None
        client = inputs["client"]
        mode = inputs.get("mode", "draft")
        hashtags = inputs.get("hashtags") or []
        caption = sa.caption_with_hashtags(inputs.get("caption", ""), hashtags)

        try:
            access, token = _access_token(client)
        except sa.SocialAuthError as exc:
            return ToolResult(success=False, error=str(exc))
        headers = {"Authorization": f"Bearer {access}",
                   "Content-Type": "application/json; charset=UTF-8"}

        size = video.stat().st_size
        chunk_size, count = chunk_plan(size)
        body: dict[str, Any] = {"source_info": {
            "source": "FILE_UPLOAD", "video_size": size,
            "chunk_size": chunk_size, "total_chunk_count": count,
        }}
        privacy = inputs.get("privacy_level", "SELF_ONLY")
        if mode == "direct":
            info = requests.post(f"{API}/post/publish/creator_info/query/", headers=headers,
                                 timeout=30)
            if not _api_ok(info):
                return self._fail(client, caption, hashtags,
                                  "creator_info failed: " + sa.api_error(info))
            allowed = info.json().get("data", {}).get("privacy_level_options", [])
            if allowed and privacy not in allowed:
                return self._fail(client, caption, hashtags,
                                  f"privacy_level {privacy} not allowed for this account/app; "
                                  f"allowed: {allowed} (unaudited apps: SELF_ONLY only)")
            post_info: dict[str, Any] = {
                "title": caption[:2200],
                "privacy_level": privacy,
                "disable_comment": bool(inputs.get("disable_comment", False)),
                "disable_duet": bool(inputs.get("disable_duet", False)),
                "disable_stitch": bool(inputs.get("disable_stitch", False)),
            }
            if inputs.get("cover_timestamp_ms") is not None:
                post_info["video_cover_timestamp_ms"] = int(inputs["cover_timestamp_ms"])
            body["post_info"] = post_info
            init_url = f"{API}/post/publish/video/init/"
        else:
            init_url = f"{API}/post/publish/inbox/video/init/"

        init = requests.post(init_url, json=body, headers=headers, timeout=60)
        if not _api_ok(init):
            return self._fail(client, caption, hashtags, "init failed: " + sa.api_error(init))
        data = init.json()["data"]
        publish_id, upload_url = data["publish_id"], data["upload_url"]

        with open(video, "rb") as f:
            for i in range(count):
                start = i * chunk_size
                end = size - 1 if i == count - 1 else start + chunk_size - 1
                f.seek(start)
                part = f.read(end - start + 1)
                up = requests.put(upload_url, data=part, headers={
                    "Content-Type": "video/mp4",
                    "Content-Length": str(len(part)),
                    "Content-Range": f"bytes {start}-{end}/{size}",
                }, timeout=600)
                if up.status_code not in (200, 201, 206):
                    return self._fail(client, caption, hashtags,
                                      f"chunk {i + 1}/{count} failed: " + sa.api_error(up))

        status = "PROCESSING_UPLOAD"
        deadline = time.time() + float(os.environ.get("TIKTOK_STATUS_TIMEOUT", "300"))
        while time.time() < deadline:
            st = requests.post(f"{API}/post/publish/status/fetch/", json={"publish_id": publish_id},
                               headers=headers, timeout=30)
            if _api_ok(st):
                status = st.json().get("data", {}).get("status", status)
                if status in ("SEND_TO_USER_INBOX", "PUBLISH_COMPLETE"):
                    break
                if status == "FAILED":
                    reason = st.json().get("data", {}).get("fail_reason", "unknown")
                    return self._fail(client, caption, hashtags, f"TikTok processing failed: {reason}")
            time.sleep(float(os.environ.get("TIKTOK_POLL_SECONDS", "5")))

        if mode == "draft":
            log_status, visibility = "draft", "private"
        else:
            public = privacy == "PUBLIC_TO_EVERYONE" and status == "PUBLISH_COMPLETE"
            log_status = "published" if public else "pending_review"
            visibility = "public" if privacy == "PUBLIC_TO_EVERYONE" else "private"
        entry = sa.log_entry("tiktok", log_status, description=caption, hashtags=hashtags,
                             video_id=publish_id, visibility=visibility)
        return ToolResult(success=True, data={
            "publish_log": sa.publish_log(entry, client=client),
            "publish_id": publish_id,
            "status": status,
            "account": token.get("display_name"),
        })

    @staticmethod
    def _fail(client: str, caption: str, hashtags: list[str], msg: str) -> ToolResult:
        entry = sa.log_entry("tiktok", "failed", description=caption, hashtags=hashtags, error=msg)
        return ToolResult(success=False, error=msg,
                          data={"publish_log": sa.publish_log(entry, client=client)})
