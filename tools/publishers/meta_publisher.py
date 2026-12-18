"""Meta publisher — Instagram Reels and Facebook Page videos via the Graph API.

* Facebook Page: uploads as a Reel (9:16) or a regular video, **as a draft /
  unpublished by default** so the user can finish it in Meta Business Suite.
* Instagram: the API has no drafts — a successful call posts publicly. The
  approval request to the user must say so.

Videos are sent straight to Meta (resumable upload), so no public URL is needed.

Account connection (once per client):
    .venv/bin/python scripts/social_connect.py meta --client sam-turizm
"""

from __future__ import annotations

import os
import secrets
import time
import urllib.parse
from pathlib import Path
from typing import Any, Optional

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

SCOPES = [
    "pages_show_list",
    "pages_read_engagement",
    "pages_manage_posts",
    "business_management",
    "instagram_basic",
    "instagram_content_publish",
]


def graph_version() -> str:
    return os.environ.get("META_GRAPH_VERSION", "v23.0")


def graph(path: str) -> str:
    return f"https://graph.facebook.com/{graph_version()}/{path.lstrip('/')}"


def _app_credentials() -> tuple[str, str]:
    app_id, secret = sa.require_env("META_APP_ID", "META_APP_SECRET")
    return app_id, secret


# ---------------------------------------------------------------- auth (interactive)


def _long_lived_user_token(short_token: str) -> dict[str, Any]:
    import requests

    app_id, secret = _app_credentials()
    resp = requests.get(graph("oauth/access_token"), params={
        "grant_type": "fb_exchange_token",
        "client_id": app_id,
        "client_secret": secret,
        "fb_exchange_token": short_token,
    }, timeout=30)
    if resp.status_code != 200:
        raise sa.SocialAuthError("Long-lived token exchange failed: " + sa.api_error(resp))
    return resp.json()


def _fetch_pages(user_token: str) -> list[dict[str, Any]]:
    import requests

    pages: list[dict[str, Any]] = []
    url: Optional[str] = graph("me/accounts")
    params: Optional[dict[str, Any]] = {
        "fields": "id,name,access_token,instagram_business_account{id,username}",
        "limit": 100,
        "access_token": user_token,
    }
    while url:
        resp = requests.get(url, params=params, timeout=30)
        if resp.status_code != 200:
            raise sa.SocialAuthError("Could not list Pages: " + sa.api_error(resp))
        body = resp.json()
        for p in body.get("data", []):
            ig = p.get("instagram_business_account") or {}
            pages.append({
                "id": p["id"],
                "name": p.get("name", ""),
                "access_token": p["access_token"],  # derived from a long-lived user token: does not expire
                "ig_user_id": ig.get("id"),
                "ig_username": ig.get("username"),
            })
        url = body.get("paging", {}).get("next")
        params = None
    return pages


def connect(client: str, page: Optional[str] = None, pasted_token: Optional[str] = None) -> dict[str, Any]:
    """Sign in (browser, or a pasted short-lived user token) and store Page tokens."""
    import requests

    app_id, secret = _app_credentials()
    if pasted_token:
        short = pasted_token.strip()
    else:
        state = secrets.token_urlsafe(24)
        redirect = sa.REDIRECT_URIS["meta"]
        url = f"https://www.facebook.com/{graph_version()}/dialog/oauth?" + urllib.parse.urlencode({
            "client_id": app_id,
            "redirect_uri": redirect,
            "state": state,
            "scope": ",".join(SCOPES),
            "response_type": "code",
        })
        code = sa.run_loopback_login(url, state)
        resp = requests.get(graph("oauth/access_token"), params={
            "client_id": app_id,
            "client_secret": secret,
            "redirect_uri": redirect,
            "code": code,
        }, timeout=30)
        if resp.status_code != 200:
            raise sa.SocialAuthError("Code exchange failed: " + sa.api_error(resp))
        short = resp.json()["access_token"]

    long_lived = _long_lived_user_token(short)
    pages = _fetch_pages(long_lived["access_token"])
    if not pages:
        raise sa.SocialAuthError(
            "No Facebook Pages were granted. Sign in again and tick the client's Page "
            "(and its Instagram account) on the permissions screen."
        )
    if page:
        chosen = [p for p in pages if page in (p["id"], p["name"])]
        if not chosen:
            names = ", ".join(f"{p['name']} ({p['id']})" for p in pages)
            raise sa.SocialAuthError(f"Page {page!r} not found. Granted pages: {names}")
        pages = chosen
    token = {"pages": pages, "default_page_id": pages[0]["id"] if len(pages) == 1 else None,
             "connected_at": time.time()}
    sa.save_token(client, "meta", token)
    return token


def _page(client: str, page_id: Optional[str]) -> dict[str, Any]:
    token = sa.load_token(client, "meta")
    pages = token.get("pages", [])
    wanted = page_id or token.get("default_page_id")
    if not wanted:
        names = ", ".join(f"{p['name']} ({p['id']})" for p in pages)
        raise sa.SocialAuthError(f"Several Pages connected; pass page_id. Pages: {names}")
    for p in pages:
        if p["id"] == wanted:
            return p
    raise sa.SocialAuthError(f"Page {wanted} is not connected for client '{client}'.")


# ---------------------------------------------------------------- uploads


def _rupload(url: str, token: str, video: Path) -> Any:
    import requests

    size = video.stat().st_size
    with open(video, "rb") as f:
        return requests.post(url, data=f, headers={
            "Authorization": f"OAuth {token}",
            "offset": "0",
            "file_size": str(size),
            "Content-Type": "application/octet-stream",
        }, timeout=1800)


def _instagram_reel(page: dict[str, Any], video: Path, caption: str,
                    share_to_feed: bool, thumb_offset_ms: Optional[int]) -> dict[str, Any]:
    import requests

    ig_id = page.get("ig_user_id")
    if not ig_id:
        raise sa.SocialAuthError(
            f"Page '{page['name']}' has no linked Instagram Business/Creator account."
        )
    tok = page["access_token"]
    params: dict[str, Any] = {
        "media_type": "REELS",
        "upload_type": "resumable",
        "caption": caption,
        "share_to_feed": "true" if share_to_feed else "false",
        "access_token": tok,
    }
    if thumb_offset_ms is not None:
        params["thumb_offset"] = int(thumb_offset_ms)
    init = requests.post(graph(f"{ig_id}/media"), data=params, timeout=60)
    if init.status_code != 200:
        raise sa.SocialAuthError("Instagram container failed: " + sa.api_error(init))
    container = init.json()["id"]
    upload_uri = init.json().get("uri") or (
        f"https://rupload.facebook.com/ig-api-upload/{graph_version()}/{container}"
    )
    up = _rupload(upload_uri, tok, video)
    if up.status_code != 200:
        raise sa.SocialAuthError("Instagram upload failed: " + sa.api_error(up))

    deadline = time.time() + 900
    while True:
        st = requests.get(graph(container), params={"fields": "status_code,status",
                                                     "access_token": tok}, timeout=30)
        code = st.json().get("status_code") if st.status_code == 200 else None
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            raise sa.SocialAuthError(f"Instagram processing {code}: {st.json().get('status')}")
        if time.time() > deadline:
            raise sa.SocialAuthError("Instagram processing timed out (container " + container + ")")
        time.sleep(_poll_interval())

    pub = requests.post(graph(f"{ig_id}/media_publish"),
                        data={"creation_id": container, "access_token": tok}, timeout=60)
    if pub.status_code != 200:
        raise sa.SocialAuthError("Instagram publish failed: " + sa.api_error(pub))
    media_id = pub.json()["id"]
    link = requests.get(graph(media_id), params={"fields": "permalink", "access_token": tok},
                        timeout=30)
    permalink = link.json().get("permalink") if link.status_code == 200 else None
    return {"media_id": media_id, "url": permalink, "ig_username": page.get("ig_username")}


def _facebook_reel(page: dict[str, Any], video: Path, description: str, publish: bool) -> dict[str, Any]:
    import requests

    tok = page["access_token"]
    start = requests.post(graph(f"{page['id']}/video_reels"),
                          data={"upload_phase": "start", "access_token": tok}, timeout=60)
    if start.status_code != 200:
        raise sa.SocialAuthError("Facebook Reel start failed: " + sa.api_error(start))
    video_id = start.json()["video_id"]
    upload_url = start.json().get("upload_url") or (
        f"https://rupload.facebook.com/video-upload/{graph_version()}/{video_id}"
    )
    up = _rupload(upload_url, tok, video)
    if up.status_code != 200:
        raise sa.SocialAuthError("Facebook Reel upload failed: " + sa.api_error(up))
    fin = requests.post(graph(f"{page['id']}/video_reels"), data={
        "upload_phase": "finish",
        "video_id": video_id,
        "video_state": "PUBLISHED" if publish else "DRAFT",
        "description": description,
        "access_token": tok,
    }, timeout=60)
    if fin.status_code != 200:
        raise sa.SocialAuthError("Facebook Reel finish failed: " + sa.api_error(fin))
    return {"video_id": video_id, "url": f"https://www.facebook.com/reel/{video_id}"}


def _facebook_video(page: dict[str, Any], video: Path, title: str, description: str,
                    publish: bool) -> dict[str, Any]:
    import requests

    with open(video, "rb") as f:
        resp = requests.post(
            f"https://graph-video.facebook.com/{graph_version()}/{page['id']}/videos",
            data={"title": title, "description": description,
                  "published": "true" if publish else "false",
                  "access_token": page["access_token"]},
            files={"source": (video.name, f, "video/mp4")},
            timeout=1800,
        )
    if resp.status_code != 200:
        raise sa.SocialAuthError("Facebook video upload failed: " + sa.api_error(resp))
    vid = resp.json()["id"]
    return {"video_id": vid, "url": f"https://www.facebook.com/{page['id']}/videos/{vid}"}


def _poll_interval() -> float:
    return float(os.environ.get("META_POLL_SECONDS", "5"))


# ---------------------------------------------------------------- tool


class MetaPublisher(BaseTool):
    name = "meta_publisher"
    version = "0.1.0"
    tier = ToolTier.PUBLISH
    capability = "publish"
    provider = "meta"
    stability = ToolStability.EXPERIMENTAL
    execution_mode = ExecutionMode.SYNC
    determinism = Determinism.STOCHASTIC
    runtime = ToolRuntime.API

    dependencies = ["env:META_APP_ID", "env:META_APP_SECRET"]
    install_instructions = (
        "Create a Meta developer app (Business type), put META_APP_ID / META_APP_SECRET in .env, "
        "then have the user run scripts/social_connect.py meta --client <client>. "
        "See docs/social-publishing.md."
    )
    capabilities = ["instagram_reel", "facebook_reel", "facebook_video", "write_publish_log"]
    supports = {"uploads": True, "facebook_drafts": True, "instagram_drafts": False}
    best_for = ["posting an approved reel to a client's Instagram and/or Facebook Page"]
    not_good_for = ["anything not explicitly approved by the user in chat"]

    input_schema = {
        "type": "object",
        "required": ["client", "video_path", "targets", "user_approved"],
        "properties": {
            "client": sa.CLIENT_SCHEMA,
            "user_approved": sa.APPROVAL_SCHEMA,
            "video_path": {"type": "string"},
            "targets": {"type": "array", "minItems": 1,
                        "items": {"type": "string", "enum": ["instagram", "facebook"]}},
            "caption": {"type": "string", "description": "Post text (Instagram caption / Facebook description)."},
            "hashtags": {"type": "array", "items": {"type": "string"}},
            "title": {"type": "string", "description": "Facebook video title (regular videos only)."},
            "page_id": {"type": "string", "description": "Needed only if several Pages are connected."},
            "facebook_format": {"type": "string", "enum": ["reel", "video"], "default": "reel"},
            "facebook_publish": {"type": "boolean", "default": False,
                                 "description": "false = Facebook draft/unpublished (review in Business Suite)."},
            "instagram_share_to_feed": {"type": "boolean", "default": True},
            "instagram_cover_offset_ms": {"type": "integer",
                                          "description": "Frame (ms) to use as the Reel cover."},
        },
    }
    output_schema = {"type": "object", "properties": {
        "publish_log": {"type": "object"}, "results": {"type": "object"},
    }}
    resource_profile = ResourceProfile(cpu_cores=1, ram_mb=256, vram_mb=0, disk_mb=0,
                                       network_required=True)
    side_effects = [
        "Instagram: publishes a public Reel immediately",
        "Facebook: uploads a Reel/video, as a draft unless facebook_publish=true",
    ]
    user_visible_verification = ["Open the returned links and check the posts"]

    def get_status(self) -> ToolStatus:
        try:
            self.check_dependencies()
        except Exception:  # noqa: BLE001
            return ToolStatus.UNAVAILABLE
        return ToolStatus.AVAILABLE if sa.connected_clients("meta") else ToolStatus.UNAVAILABLE

    def estimate_cost(self, inputs: dict[str, Any]) -> float:
        return 0.0

    def execute(self, inputs: dict[str, Any]) -> ToolResult:
        err, video = sa.preflight(inputs)
        if err:
            return ToolResult(success=False, error=err)
        assert video is not None
        client = inputs["client"]
        hashtags = inputs.get("hashtags") or []
        caption = sa.caption_with_hashtags(inputs.get("caption", ""), hashtags)
        title = inputs.get("title", "")
        try:
            page = _page(client, inputs.get("page_id"))
        except sa.SocialAuthError as exc:
            return ToolResult(success=False, error=str(exc))

        entries = []
        results: dict[str, Any] = {}
        errors = []
        # Facebook first: it is a draft by default, so a failure there never
        # leaves a half-done public post on Instagram.
        for target in sorted(set(inputs["targets"]), key=lambda t: t != "facebook"):
            try:
                if target == "facebook":
                    publish = bool(inputs.get("facebook_publish", False))
                    if inputs.get("facebook_format", "reel") == "reel":
                        res = _facebook_reel(page, video, caption, publish)
                    else:
                        res = _facebook_video(page, video, title, caption, publish)
                    entries.append(sa.log_entry(
                        "facebook", "published" if publish else "draft", title=title,
                        description=caption, hashtags=hashtags, url=res["url"],
                        video_id=res["video_id"], visibility="public" if publish else "private"))
                else:
                    res = _instagram_reel(page, video, caption,
                                          bool(inputs.get("instagram_share_to_feed", True)),
                                          inputs.get("instagram_cover_offset_ms"))
                    entries.append(sa.log_entry(
                        "instagram", "published", title=title, description=caption,
                        hashtags=hashtags, url=res.get("url"), video_id=res["media_id"],
                        visibility="public"))
                results[target] = res
            except sa.SocialAuthError as exc:
                errors.append(f"{target}: {exc}")
                entries.append(sa.log_entry(target, "failed", title=title, description=caption,
                                            hashtags=hashtags, error=str(exc)))
        log = sa.publish_log(*entries, client=client)
        data = {"publish_log": log, "results": results, "page": page["name"]}
        if errors:
            return ToolResult(success=False, error="; ".join(errors), data=data)
        return ToolResult(success=True, data=data)
