"""Per-client OAuth token storage and loopback login for the social publishers.

The publishers (``youtube_publisher``, ``meta_publisher``, ``tiktok_publisher``)
never see a password. A human runs ``scripts/social_connect.py`` once per
client and platform, signs in in their own browser, and the resulting tokens
are written here:

    .secrets/social/<client>/<platform>.json   (chmod 600, gitignored)

One developer app per platform (keys in ``.env``) serves every client; the
*tokens* are per client, so a Şam Turizm video can never be posted with Syria
Travel's account by accident: each publish call names its client explicitly.
"""

from __future__ import annotations

import base64
import hashlib
import http.server
import json
import os
import secrets
import socketserver
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Any, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Clients this workspace publishes for. Add a new one here when a client is added.
CLIENTS = ("sam-turizm", "client-transport")
PLATFORMS = ("youtube", "meta", "tiktok")

LOOPBACK_PORT = int(os.environ.get("SOCIAL_OAUTH_PORT", "8765"))
# Exact redirect URIs to register in each developer console (see docs/social-publishing.md).
REDIRECT_URIS = {
    "youtube": f"http://127.0.0.1:{LOOPBACK_PORT}/callback",
    "meta": f"http://localhost:{LOOPBACK_PORT}/callback/",
    "tiktok": f"http://127.0.0.1:{LOOPBACK_PORT}/callback/",
}


class SocialAuthError(RuntimeError):
    """Raised with a message the agent can show the user verbatim."""


def secrets_root() -> Path:
    override = os.environ.get("SOCIAL_SECRETS_DIR")
    return Path(override).expanduser() if override else PROJECT_ROOT / ".secrets" / "social"


def check_client(client: str) -> str:
    if client not in CLIENTS:
        raise SocialAuthError(
            f"Unknown client {client!r}. Expected one of: {', '.join(CLIENTS)}."
        )
    return client


def token_path(client: str, platform: str) -> Path:
    check_client(client)
    if platform not in PLATFORMS:
        raise SocialAuthError(f"Unknown platform {platform!r}.")
    return secrets_root() / client / f"{platform}.json"


def connect_hint(client: str, platform: str) -> str:
    return (
        f"No {platform} account is connected for client '{client}'. "
        f"Ask the user to run in their own terminal: "
        f".venv/bin/python scripts/social_connect.py {platform} --client {client}"
    )


def load_token(client: str, platform: str) -> dict[str, Any]:
    path = token_path(client, platform)
    if not path.is_file():
        raise SocialAuthError(connect_hint(client, platform))
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SocialAuthError(f"Token file {path} is corrupt: {exc}") from exc


def save_token(client: str, platform: str, data: dict[str, Any]) -> Path:
    path = token_path(client, platform)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)
    return path


def connected_clients(platform: str) -> list[str]:
    return [c for c in CLIENTS if token_path(c, platform).is_file()]


def require_env(*names: str) -> list[str]:
    values = []
    missing = []
    for n in names:
        v = os.environ.get(n, "").strip()
        if not v:
            missing.append(n)
        values.append(v)
    if missing:
        raise SocialAuthError(
            f"Missing in .env: {', '.join(missing)}. See docs/social-publishing.md."
        )
    return values


def expires_soon(token: dict[str, Any], margin: int = 300) -> bool:
    exp = token.get("expires_at")
    return not exp or time.time() > float(exp) - margin


# ---------------------------------------------------------------- PKCE


def make_pkce(encoding: str = "base64url") -> tuple[str, str]:
    """Return (verifier, challenge). TikTok desktop wants a hex challenge."""
    verifier = secrets.token_urlsafe(64)[:96]
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    if encoding == "hex":
        challenge = digest.hex()
    else:
        challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


# ---------------------------------------------------------------- loopback


def run_loopback_login(authorize_url: str, state: str, timeout: int = 300) -> str:
    """Open the browser at ``authorize_url`` and wait for the redirect.

    Returns the authorization ``code``. Only for interactive use from
    ``scripts/social_connect.py`` — the user signs in themselves.
    """
    result: dict[str, Optional[str]] = {"code": None, "error": None}
    done = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 - stdlib name
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if "code" not in query and "error" not in query:
                self.send_response(404)
                self.end_headers()
                return
            if query.get("state", [None])[0] != state:
                result["error"] = "state mismatch (possible CSRF); try again"
            elif "error" in query:
                result["error"] = (
                    query.get("error_description", query["error"])[0]
                )
            else:
                result["code"] = query["code"][0]
            ok = result["code"] is not None
            body = (
                "<html><body style='font-family:sans-serif;text-align:center;padding:4em'>"
                + ("<h2>✅ تم الربط بنجاح — يمكنك إغلاق هذه الصفحة.</h2>" if ok
                   else f"<h2>❌ فشل الربط</h2><p>{result['error']}</p>")
                + "</body></html>"
            ).encode("utf-8")
            self.send_response(200 if ok else 400)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)
            done.set()

        def log_message(self, *args: Any) -> None:  # silence
            pass

    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("127.0.0.1", LOOPBACK_PORT), Handler) as httpd:
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        print("\nOpening your browser to sign in. If it does not open, visit:\n")
        print(authorize_url + "\n")
        webbrowser.open(authorize_url)
        finished = done.wait(timeout)
        httpd.shutdown()

    if not finished:
        raise SocialAuthError("Timed out waiting for the browser sign-in.")
    if result["error"]:
        raise SocialAuthError(f"Sign-in failed: {result['error']}")
    return result["code"]  # type: ignore[return-value]


def api_error(resp: Any) -> str:
    """Compact error text from a requests.Response, never echoing tokens."""
    try:
        body = resp.json()
    except Exception:  # noqa: BLE001
        body = resp.text[:500]
    return f"HTTP {resp.status_code}: {json.dumps(body, ensure_ascii=False)[:800]}"


# ---------------------------------------------------------------- publisher helpers

# Every networked publisher refuses to run without this flag. The agent may set
# it only after the user approved *this* post (file, account, caption, visibility)
# in chat — see SAM_TURIZM.md and docs/social-publishing.md.
APPROVAL_FIELD = "user_approved"

APPROVAL_SCHEMA = {
    "type": "boolean",
    "description": (
        "Must be true. Set only after the user explicitly approved this exact post "
        "(video file, client account, caption, visibility) in chat."
    ),
}

CLIENT_SCHEMA = {
    "type": "string",
    "enum": list(CLIENTS),
    "description": "Whose account to post on. Never post one client's video on another's account.",
}


def preflight(inputs: dict[str, Any]) -> tuple[Optional[str], Optional[Path]]:
    """Common checks. Returns (error, video_path)."""
    if inputs.get(APPROVAL_FIELD) is not True:
        return (
            f"Refusing to upload: '{APPROVAL_FIELD}' is not true. Ask the user to approve "
            "this exact post (file, account, caption, visibility) first.",
            None,
        )
    client = inputs.get("client", "")
    if client not in CLIENTS:
        return (f"'client' must be one of {list(CLIENTS)}; got {client!r}.", None)
    video = inputs.get("video_path")
    if video is None:
        return (None, None)
    path = Path(video).expanduser()
    if not path.is_file():
        return (f"video_path not found: {path}", None)
    return (None, path)


def log_entry(
    platform: str,
    status: str,
    *,
    title: str = "",
    description: str = "",
    hashtags: Optional[list[str]] = None,
    url: Optional[str] = None,
    video_id: Optional[str] = None,
    visibility: Optional[str] = None,
    error: Optional[str] = None,
) -> dict[str, Any]:
    from datetime import datetime, timezone

    entry: dict[str, Any] = {
        "platform": platform,
        "status": status,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "metadata_used": {
            "title": title,
            "description": description,
            "hashtags": hashtags or [],
        },
    }
    if url:
        entry["url"] = url
    if video_id:
        entry["video_id"] = str(video_id)
    if visibility:
        entry["visibility"] = visibility
    if error:
        entry["error"] = error
    return entry


def publish_log(*entries: dict[str, Any], client: str) -> dict[str, Any]:
    log = {"version": "1.0", "entries": list(entries), "metadata": {"client": client}}
    from schemas.artifacts import validate_artifact

    validate_artifact("publish_log", log)
    return log


def caption_with_hashtags(text: str, hashtags: Optional[list[str]]) -> str:
    tags = " ".join(h if h.startswith("#") else f"#{h}" for h in (hashtags or []))
    return f"{text}\n\n{tags}".strip() if tags else text
