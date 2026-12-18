#!/usr/bin/env python3
"""Connect a client's social account (run this yourself, in your own terminal).

    .venv/bin/python scripts/social_connect.py youtube --client sam-turizm
    .venv/bin/python scripts/social_connect.py meta    --client sam-turizm [--page "Şam Turizm"]
    .venv/bin/python scripts/social_connect.py meta    --client sam-turizm --paste-token
    .venv/bin/python scripts/social_connect.py tiktok  --client client-transport
    .venv/bin/python scripts/social_connect.py status

Your browser opens; sign in with the CLIENT's account and approve. Tokens are
saved under .secrets/social/<client>/ (gitignored, readable only by you).
"""

from __future__ import annotations

import argparse
import getpass
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import tools.base_tool  # noqa: E402,F401 - loads .env
from lib import social_auth as sa  # noqa: E402


def status() -> None:
    for client in sa.CLIENTS:
        print(f"\n{client}")
        for platform in sa.PLATFORMS:
            path = sa.token_path(client, platform)
            if not path.is_file():
                print(f"  {platform:8} — not connected")
                continue
            tok = sa.load_token(client, platform)
            if platform == "youtube":
                who = tok.get("channel_title") or "?"
            elif platform == "meta":
                who = ", ".join(
                    f"{p['name']}" + (f" + IG @{p['ig_username']}" if p.get("ig_username") else "")
                    for p in tok.get("pages", [])
                )
            else:
                who = tok.get("display_name") or "?"
                left = (float(tok.get("refresh_expires_at", 0)) - time.time()) / 86400
                who += f" (sign-in valid ~{int(left)} more days)"
            print(f"  {platform:8} — {who}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("platform", choices=[*sa.PLATFORMS, "status"])
    ap.add_argument("--client", choices=sa.CLIENTS)
    ap.add_argument("--page", help="meta: keep only this Page (name or id)")
    ap.add_argument("--paste-token", action="store_true",
                    help="meta: paste a user token from Graph API Explorer instead of browser login")
    args = ap.parse_args()

    if args.platform == "status":
        status()
        return 0
    if not args.client:
        ap.error("--client is required")

    try:
        if args.platform == "youtube":
            from tools.publishers.youtube_publisher import connect
            tok = connect(args.client)
            print(f"\n✅ YouTube connected for {args.client}: {tok.get('channel_title', '?')}")
        elif args.platform == "meta":
            from tools.publishers.meta_publisher import connect
            pasted = getpass.getpass("Paste the user access token (hidden): ") if args.paste_token else None
            tok = connect(args.client, page=args.page, pasted_token=pasted)
            print(f"\n✅ Meta connected for {args.client}:")
            for p in tok["pages"]:
                ig = f"Instagram @{p['ig_username']}" if p.get("ig_username") else "no Instagram linked"
                print(f"   • {p['name']} ({p['id']}) — {ig}")
            if not tok.get("default_page_id"):
                print("   Several Pages granted: re-run with --page to keep only the client's Page.")
        else:
            from tools.publishers.tiktok_publisher import connect
            tok = connect(args.client)
            print(f"\n✅ TikTok connected for {args.client}: {tok.get('display_name', '?')}")
    except sa.SocialAuthError as exc:
        print(f"\n❌ {exc}", file=sys.stderr)
        return 1
    print(f"   Saved to {sa.token_path(args.client, args.platform)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
