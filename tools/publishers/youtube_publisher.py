"""YouTube publisher — uploads a finished render via the YouTube Data API v3.

Defaults to **private**: the user reviews it in YouTube Studio and makes it
public there (or approves `privacy: public` explicitly). Unverified Google
Cloud projects are locked to private uploads anyway until Google audits them.

Account connection (once per client):
    .venv/bin/python scripts/social_connect.py youtube --client sam-turizm
"""

from __future__ import annotations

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

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
THUMB_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set"
CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels"
SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]
CHUNK = 8 * 1024 * 1024  # multiple of 256 KiB, as the resumable protocol requires


def _client_credentials() -> tuple[str, str]:
    cid, secret = sa.require_env("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET")
    return cid, secret


# ---------------------------------------------------------------- auth (interactive)


def connect(client: str) -> dict[str, Any]:
    import requests

    cid, secret = _client_credentials()
    verifier, challenge = sa.make_pkce()
    state = secrets.token_urlsafe(24)
    redirect = sa.REDIRECT_URIS["youtube"]
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": cid,
        "redirect_uri": redirect,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent select_account",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })
    code = sa.run_loopback_login(url, state)
    resp = requests.post(TOKEN_URL, data={
        "client_id": cid,
        "client_secret": secret,
        "code": code,
        "code_verifier": verifier,
        "grant_type": "authorization_code",
        "redirect_uri": redirect,
    }, timeout=30)
    if resp.status_code != 200:
        raise sa.SocialAuthError("Token exchange failed: " + sa.api_error(resp))
    tok = resp.json()
    if not tok.get("refresh_token"):
        raise sa.SocialAuthError(
            "Google returned no refresh_token. Remove the app's access at "
            "myaccount.google.com/permissions and connect again."
        )
    token = {
        "access_token": tok["access_token"],
        "refresh_token": tok["refresh_token"],
        "expires_at": time.time() + int(tok.get("expires_in", 3600)),
    }
    ch = requests.get(CHANNELS_URL, params={"part": "snippet", "mine": "true"},
                      headers={"Authorization": f"Bearer {token['access_token']}"}, timeout=30)
    if ch.status_code == 200 and ch.json().get("items"):
        item = ch.json()["items"][0]
        token["channel_id"] = item["id"]
        token["channel_title"] = item["snippet"]["title"]
    sa.save_token(client, "youtube", token)
    return token


def _access_token(client: str) -> tuple[str, dict[str, Any]]:
    import requests

    token = sa.load_token(client, "youtube")
    if sa.expires_soon(token):
        cid, secret = _client_credentials()
        resp = requests.post(TOKEN_URL, data={
            "client_id": cid,
            "client_secret": secret,
            "refresh_token": token["refresh_token"],
            "grant_type": "refresh_token",
        }, timeout=30)
        if resp.status_code != 200:
            raise sa.SocialAuthError(
                "YouTube token refresh failed (" + sa.api_error(resp) + "). "
                + sa.connect_hint(client, "youtube")
            )
        tok = resp.json()
        token["access_token"] = tok["access_token"]
        token["expires_at"] = time.time() + int(tok.get("expires_in", 3600))
        sa.save_token(client, "youtube", token)
    return token["access_token"], token


# ---------------------------------------------------------------- tool


class YouTubePublisher(BaseTool):
    name = "youtube_publisher"
    version = "0.1.0"
    tier = ToolTier.PUBLISH
    capability = "publish"
    provider = "youtube"
    stability = ToolStability.EXPERIMENTAL
    execution_mode = ExecutionMode.SYNC
    determinism = Determinism.STOCHASTIC
    runtime = ToolRuntime.API

    dependencies = ["env:YOUTUBE_CLIENT_ID", "env:YOUTUBE_CLIENT_SECRET"]
    install_instructions = (
        "Create a Google Cloud OAuth client (Desktop app) with YouTube Data API v3 enabled, "
        "put YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET in .env, then have the user run "
        "scripts/social_connect.py youtube --client <client>. See docs/social-publishing.md."
    )
    capabilities = ["upload_video", "set_thumbnail", "write_publish_log"]
    supports = {"uploads": True, "default_private": True, "shorts": True, "scheduling": True}
    best_for = ["uploading a finished, approved render to a client's YouTube channel"]
    not_good_for = ["anything not explicitly approved by the user in chat"]

    input_schema = {
        "type": "object",
        "required": ["client", "video_path", "title", "user_approved"],
        "properties": {
            "client": sa.CLIENT_SCHEMA,
            "user_approved": sa.APPROVAL_SCHEMA,
            "video_path": {"type": "string"},
            "title": {"type": "string", "maxLength": 100},
            "description": {"type": "string", "maxLength": 5000},
            "tags": {"type": "array", "items": {"type": "string"}},
            "hashtags": {"type": "array", "items": {"type": "string"},
                         "description": "Appended to the description. Include 'Shorts' for a vertical short."},
            "privacy": {"type": "string", "enum": ["private", "unlisted", "public"],
                        "default": "private"},
            "publish_at": {"type": "string",
                           "description": "ISO-8601 UTC time to go public (forces privacy=private until then)."},
            "category_id": {"type": "string", "default": "19",
                            "description": "19 = Travel & Events."},
            "default_language": {"type": "string", "default": "ar"},
            "thumbnail_path": {"type": "string"},
            "made_for_kids": {"type": "boolean", "default": False},
        },
    }
    output_schema = {"type": "object", "properties": {
        "publish_log": {"type": "object"}, "video_id": {"type": "string"}, "url": {"type": "string"},
    }}
    resource_profile = ResourceProfile(cpu_cores=1, ram_mb=256, vram_mb=0, disk_mb=0,
                                       network_required=True)
    side_effects = ["uploads a video to the client's YouTube channel (private by default)"]
    user_visible_verification = ["Open the returned URL in YouTube Studio and check title, description, visibility"]

    def get_status(self) -> ToolStatus:
        try:
            self.check_dependencies()
        except Exception:  # noqa: BLE001
            return ToolStatus.UNAVAILABLE
        return ToolStatus.AVAILABLE if sa.connected_clients("youtube") else ToolStatus.UNAVAILABLE

    def estimate_cost(self, inputs: dict[str, Any]) -> float:
        return 0.0

    def execute(self, inputs: dict[str, Any]) -> ToolResult:
        import requests

        err, video = sa.preflight(inputs)
        if err:
            return ToolResult(success=False, error=err)
        assert video is not None
        client = inputs["client"]
        title = inputs["title"]
        privacy = inputs.get("privacy", "private")
        hashtags = inputs.get("hashtags") or []
        description = sa.caption_with_hashtags(inputs.get("description", ""), hashtags)

        try:
            access, token = _access_token(client)
        except sa.SocialAuthError as exc:
            return ToolResult(success=False, error=str(exc))

        status: dict[str, Any] = {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": bool(inputs.get("made_for_kids", False)),
            "containsSyntheticMedia": False,  # house rule: real footage only
        }
        if inputs.get("publish_at"):
            status["privacyStatus"] = "private"
            status["publishAt"] = inputs["publish_at"]
        body = {
            "snippet": {
                "title": title,
                "description": description,
                "tags": inputs.get("tags") or [],
                "categoryId": inputs.get("category_id", "19"),
                "defaultLanguage": inputs.get("default_language", "ar"),
            },
            "status": status,
        }
        size = video.stat().st_size
        auth = {"Authorization": f"Bearer {access}"}
        init = requests.post(
            UPLOAD_URL,
            params={"uploadType": "resumable", "part": "snippet,status"},
            json=body,
            headers={**auth, "X-Upload-Content-Type": "video/*",
                     "X-Upload-Content-Length": str(size)},
            timeout=60,
        )
        if init.status_code != 200 or "Location" not in init.headers:
            return self._fail(title, description, hashtags, client,
                              "upload init failed: " + sa.api_error(init))
        session = init.headers["Location"]

        result = None
        with open(video, "rb") as f:
            offset = 0
            while offset < size:
                chunk = f.read(CHUNK)
                end = offset + len(chunk) - 1
                resp = requests.put(session, data=chunk, headers={
                    **auth, "Content-Length": str(len(chunk)),
                    "Content-Range": f"bytes {offset}-{end}/{size}",
                }, timeout=600)
                if resp.status_code in (200, 201):
                    result = resp.json()
                    break
                if resp.status_code != 308:
                    return self._fail(title, description, hashtags, client,
                                      "upload failed: " + sa.api_error(resp))
                rng = resp.headers.get("Range")
                offset = int(rng.split("-")[1]) + 1 if rng else 0
                f.seek(offset)
        if not result or "id" not in result:
            return self._fail(title, description, hashtags, client, "upload ended without a video id")

        video_id = result["id"]
        warnings = []
        actual_privacy = result.get("status", {}).get("privacyStatus", status["privacyStatus"])
        if actual_privacy != privacy and not inputs.get("publish_at"):
            warnings.append(
                f"YouTube set visibility to '{actual_privacy}' (requested '{privacy}'). "
                "Unverified Google Cloud projects can only upload private videos."
            )
        thumb = inputs.get("thumbnail_path")
        if thumb and Path(thumb).expanduser().is_file():
            tr = requests.post(THUMB_URL, params={"videoId": video_id},
                               data=Path(thumb).expanduser().read_bytes(),
                               headers={**auth, "Content-Type": "image/png"
                                        if thumb.lower().endswith(".png") else "image/jpeg"},
                               timeout=120)
            if tr.status_code != 200:
                warnings.append("thumbnail not set: " + sa.api_error(tr))

        url = f"https://youtu.be/{video_id}"
        entry = sa.log_entry("youtube", "published" if actual_privacy == "public" else "pending_review",
                             title=title, description=description, hashtags=hashtags,
                             url=url, video_id=video_id, visibility=actual_privacy)
        return ToolResult(success=True, data={
            "publish_log": sa.publish_log(entry, client=client),
            "video_id": video_id,
            "url": url,
            "studio_url": f"https://studio.youtube.com/video/{video_id}/edit",
            "channel": token.get("channel_title"),
            "warnings": warnings,
        })

    @staticmethod
    def _fail(title: str, description: str, hashtags: list[str], client: str, msg: str) -> ToolResult:
        entry = sa.log_entry("youtube", "failed", title=title, description=description,
                             hashtags=hashtags, error=msg)
        return ToolResult(success=False, error=msg,
                          data={"publish_log": sa.publish_log(entry, client=client)})
