"""Offline tests for the YouTube / Meta / TikTok publishers.

All HTTP is faked; the session network guard would block real calls anyway.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import requests  # noqa: E402

from lib import social_auth as sa  # noqa: E402
from schemas.artifacts import validate_artifact  # noqa: E402
from tools.base_tool import ToolStatus, ToolTier  # noqa: E402
from tools.publishers import meta_publisher, tiktok_publisher, youtube_publisher  # noqa: E402
from tools.publishers.meta_publisher import MetaPublisher  # noqa: E402
from tools.publishers.tiktok_publisher import TikTokPublisher  # noqa: E402
from tools.publishers.youtube_publisher import YouTubePublisher  # noqa: E402
from tools.tool_registry import ToolRegistry  # noqa: E402


class FakeResp:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code = status
        self._body = body if body is not None else {}
        self.headers = headers or {}
        self.text = json.dumps(self._body)

    def json(self):
        return self._body


class FakeHTTP:
    """Routes requests.{get,post,put} to handlers keyed by URL substring."""

    def __init__(self, monkeypatch):
        self.routes: list[tuple[str, str, object]] = []
        self.calls: list[tuple[str, str, dict]] = []
        for method in ("get", "post", "put"):
            monkeypatch.setattr(requests, method, self._make(method))

    def on(self, method, fragment, handler):
        self.routes.insert(0, (method, fragment, handler))

    def _make(self, method):
        def call(url, *args, **kwargs):
            if "data" in kwargs and hasattr(kwargs["data"], "read"):
                kwargs["data"] = kwargs["data"].read()
            self.calls.append((method, url, kwargs))
            for m, frag, handler in self.routes:
                if m == method and frag in url:
                    return handler(url, kwargs) if callable(handler) else handler
            raise AssertionError(f"unexpected {method.upper()} {url}")
        return call


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("SOCIAL_SECRETS_DIR", str(tmp_path / "secrets"))
    for k in ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "META_APP_ID", "META_APP_SECRET",
              "TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET"):
        monkeypatch.setenv(k, "test-value")
    monkeypatch.setenv("META_POLL_SECONDS", "0")
    monkeypatch.setenv("TIKTOK_POLL_SECONDS", "0")
    video = tmp_path / "final.mp4"
    video.write_bytes(b"\x00" * 1024)
    return video


# ---------------------------------------------------------------- shared


@pytest.mark.parametrize("cls", [YouTubePublisher, MetaPublisher, TikTokPublisher])
def test_contract_and_registry(cls):
    tool = cls()
    assert tool.tier == ToolTier.PUBLISH
    assert tool.capability == "publish"
    assert "user_approved" in tool.input_schema["required"]
    assert "client" in tool.input_schema["required"]
    reg = ToolRegistry()
    reg.discover("tools.publishers")
    assert tool.name in reg.list_all()


@pytest.mark.parametrize("cls", [YouTubePublisher, MetaPublisher, TikTokPublisher])
def test_refuses_without_approval(cls, env):
    res = cls().execute({"client": "sam-turizm", "video_path": str(env), "title": "x",
                         "targets": ["facebook"], "user_approved": False})
    assert not res.success and "user_approved" in res.error


@pytest.mark.parametrize("cls", [YouTubePublisher, MetaPublisher, TikTokPublisher])
def test_unknown_client_rejected(cls, env):
    res = cls().execute({"client": "someone-else", "video_path": str(env), "title": "x",
                         "targets": ["facebook"], "user_approved": True})
    assert not res.success and "client" in res.error


def test_missing_connection_gives_connect_hint(env):
    res = YouTubePublisher().execute({"client": "client-transport", "video_path": str(env),
                                      "title": "x", "user_approved": True})
    assert not res.success
    assert "social_connect.py youtube --client client-transport" in res.error


def test_status_unavailable_until_connected(env):
    assert YouTubePublisher().get_status() == ToolStatus.UNAVAILABLE
    sa.save_token("sam-turizm", "youtube", {"access_token": "a", "refresh_token": "r",
                                            "expires_at": time.time() + 3600})
    assert YouTubePublisher().get_status() == ToolStatus.AVAILABLE


def test_token_files_are_private_and_per_client(env):
    path = sa.save_token("sam-turizm", "tiktok", {"access_token": "a"})
    assert oct(path.stat().st_mode & 0o777) == "0o600"
    assert path.parent.name == "sam-turizm"
    assert not sa.token_path("client-transport", "tiktok").exists()


def test_pkce_hex_for_tiktok():
    import hashlib

    verifier, challenge = sa.make_pkce("hex")
    assert challenge == hashlib.sha256(verifier.encode()).hexdigest()
    assert 43 <= len(verifier) <= 128


# ---------------------------------------------------------------- youtube


def test_youtube_upload_private_with_refresh(env, monkeypatch):
    sa.save_token("sam-turizm", "youtube", {"access_token": "old", "refresh_token": "r",
                                            "expires_at": 0, "channel_title": "Şam Turizm"})
    http = FakeHTTP(monkeypatch)
    http.on("post", youtube_publisher.TOKEN_URL, FakeResp(200, {"access_token": "new", "expires_in": 3600}))
    http.on("post", youtube_publisher.UPLOAD_URL, FakeResp(200, headers={"Location": "https://up/session"}))
    http.on("put", "https://up/session", FakeResp(200, {"id": "vid123", "status": {"privacyStatus": "private"}}))

    res = YouTubePublisher().execute({"client": "sam-turizm", "video_path": str(env),
                                      "title": "دمشق", "description": "وصف",
                                      "hashtags": ["Shorts", "#Damascus"], "user_approved": True})
    assert res.success, res.error
    assert res.data["url"] == "https://youtu.be/vid123"
    init = [c for c in http.calls if c[1] == youtube_publisher.UPLOAD_URL][0][2]
    assert init["json"]["status"]["privacyStatus"] == "private"
    assert init["json"]["status"]["containsSyntheticMedia"] is False
    assert init["json"]["snippet"]["description"].endswith("#Shorts #Damascus")
    assert init["headers"]["Authorization"] == "Bearer new"
    entry = res.data["publish_log"]["entries"][0]
    assert entry["status"] == "pending_review" and entry["visibility"] == "private"
    assert sa.load_token("sam-turizm", "youtube")["access_token"] == "new"


def test_youtube_warns_when_forced_private(env, monkeypatch):
    sa.save_token("sam-turizm", "youtube", {"access_token": "a", "refresh_token": "r",
                                            "expires_at": time.time() + 3600})
    http = FakeHTTP(monkeypatch)
    http.on("post", youtube_publisher.UPLOAD_URL, FakeResp(200, headers={"Location": "https://up/s"}))
    http.on("put", "https://up/s", FakeResp(201, {"id": "v", "status": {"privacyStatus": "private"}}))
    res = YouTubePublisher().execute({"client": "sam-turizm", "video_path": str(env), "title": "t",
                                      "privacy": "public", "user_approved": True})
    assert res.success and res.data["warnings"]


# ---------------------------------------------------------------- meta


def _meta_token():
    sa.save_token("sam-turizm", "meta", {"default_page_id": "P1", "pages": [{
        "id": "P1", "name": "Şam Turizm", "access_token": "PAGE", "ig_user_id": "IG1",
        "ig_username": "samturizmtr"}]})


def test_meta_facebook_draft_then_instagram(env, monkeypatch):
    _meta_token()
    http = FakeHTTP(monkeypatch)
    g = meta_publisher.graph

    def reels(url, kw):
        if kw["data"]["upload_phase"] == "start":
            return FakeResp(200, {"video_id": "FBV", "upload_url": "https://rupload.facebook.com/video-upload/x/FBV"})
        assert kw["data"]["video_state"] == "DRAFT"
        return FakeResp(200, {"success": True})

    http.on("post", g("P1/video_reels"), reels)
    http.on("post", "rupload.facebook.com", FakeResp(200, {"success": True}))
    http.on("post", g("IG1/media"), FakeResp(200, {"id": "C1", "uri": "https://rupload.facebook.com/ig-api-upload/x/C1"}))
    http.on("get", g("C1"), FakeResp(200, {"status_code": "FINISHED"}))
    http.on("post", g("IG1/media_publish"), FakeResp(200, {"id": "M1"}))
    http.on("get", g("M1"), FakeResp(200, {"permalink": "https://instagram.com/reel/abc"}))

    res = MetaPublisher().execute({"client": "sam-turizm", "video_path": str(env),
                                   "targets": ["instagram", "facebook"], "caption": "احجز",
                                   "user_approved": True})
    assert res.success, res.error
    order = [c[1] for c in http.calls if c[0] == "post"]
    assert order.index(g("P1/video_reels")) < order.index(g("IG1/media"))  # facebook first
    entries = {e["platform"]: e for e in res.data["publish_log"]["entries"]}
    assert entries["facebook"]["status"] == "draft"
    assert entries["instagram"]["url"] == "https://instagram.com/reel/abc"
    rup = [c for c in http.calls if "rupload" in c[1]][0][2]["headers"]
    assert rup["Authorization"] == "OAuth PAGE" and rup["file_size"] == "1024"


def test_meta_instagram_error_is_reported(env, monkeypatch):
    _meta_token()
    http = FakeHTTP(monkeypatch)
    g = meta_publisher.graph
    http.on("post", g("IG1/media"), FakeResp(200, {"id": "C1"}))
    http.on("post", "rupload.facebook.com", FakeResp(200, {}))
    http.on("get", g("C1"), FakeResp(200, {"status_code": "ERROR", "status": "bad codec"}))
    res = MetaPublisher().execute({"client": "sam-turizm", "video_path": str(env),
                                   "targets": ["instagram"], "user_approved": True})
    assert not res.success and "bad codec" in res.error
    validate_artifact("publish_log", res.data["publish_log"])


# ---------------------------------------------------------------- tiktok


def test_tiktok_chunk_plan():
    assert tiktok_publisher.chunk_plan(1000) == (1000, 1)
    mb = 1024 * 1024
    size, count = tiktok_publisher.chunk_plan(105 * mb)
    assert size == 10 * mb and count == 10  # last chunk carries 15 MB


def test_tiktok_draft_upload(env, monkeypatch):
    sa.save_token("sam-turizm", "tiktok", {"access_token": "T", "refresh_token": "R",
                                           "expires_at": time.time() + 3600,
                                           "refresh_expires_at": time.time() + 9e6})
    http = FakeHTTP(monkeypatch)
    api = tiktok_publisher.API
    http.on("post", f"{api}/post/publish/inbox/video/init/",
            FakeResp(200, {"data": {"publish_id": "PUB1", "upload_url": "https://upload.tiktok/x"},
                           "error": {"code": "ok"}}))
    http.on("put", "https://upload.tiktok/x", FakeResp(201))
    http.on("post", f"{api}/post/publish/status/fetch/",
            FakeResp(200, {"data": {"status": "SEND_TO_USER_INBOX"}, "error": {"code": "ok"}}))
    res = TikTokPublisher().execute({"client": "sam-turizm", "video_path": str(env),
                                     "user_approved": True})
    assert res.success, res.error
    put = [c for c in http.calls if c[0] == "put"][0][2]
    assert put["headers"]["Content-Range"] == "bytes 0-1023/1024"
    entry = res.data["publish_log"]["entries"][0]
    assert entry["status"] == "draft" and entry["video_id"] == "PUB1"
    assert not any("/video/init/" in c[1] and "inbox" not in c[1] for c in http.calls)


def test_tiktok_direct_rejects_disallowed_privacy(env, monkeypatch):
    sa.save_token("sam-turizm", "tiktok", {"access_token": "T", "refresh_token": "R",
                                           "expires_at": time.time() + 3600,
                                           "refresh_expires_at": time.time() + 9e6})
    http = FakeHTTP(monkeypatch)
    http.on("post", "creator_info/query", FakeResp(200, {
        "data": {"privacy_level_options": ["SELF_ONLY"]}, "error": {"code": "ok"}}))
    res = TikTokPublisher().execute({"client": "sam-turizm", "video_path": str(env), "mode": "direct",
                                     "privacy_level": "PUBLIC_TO_EVERYONE", "user_approved": True})
    assert not res.success and "SELF_ONLY" in res.error
