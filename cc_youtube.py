"""His own YouTube sign-in, only to read: where viewers leave, and the numbers that used to come from his exports.

Google's page opens in his browser, so ClipCutter never sees the password. What Google hands back is kept in a file only
his account on this Mac can read, never in the database, a log or the page. It allows reading, not posting or changing.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

from cc_config import APP_DIR

log = logging.getLogger("clipcutter.youtube")

AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
REVOKE = "https://oauth2.googleapis.com/revoke"
REPORTS = "https://youtubeanalytics.googleapis.com/v2/reports"
READ = "https://www.googleapis.com/auth/yt-analytics.readonly"
MONEY = "https://www.googleapis.com/auth/yt-analytics-monetary.readonly"
LIST = "https://www.googleapis.com/auth/youtube.readonly"
SCOPES = (READ, LIST, MONEY)
DATA = "https://www.googleapis.com/youtube/v3/"
BULK = "https://youtubereporting.googleapis.com/"
SERVICES = (("youtubereporting", "YouTube Reporting API"), ("youtube.googleapis.com", "YouTube Data API v3"))
WAIT = 600  # seconds he has to finish signing in
SURE = 3000  # seconds after which a second no from Google counts, tried again after an hour

_LOCK = threading.Lock()
_token: dict[str, Any] = {}    # the short-lived one, only in memory
_login: dict[str, Any] = {}    # a sign-in that is going on, or how the last one ended


class Refused(Exception):
    """Google said no. kind: 'login' he has to sign in again, 'pass' the short-lived pass wasn't taken, 'off' the service isn't switched on, 'channel' not his channel, 'later' try again."""

    def __init__(self, kind: str, words: str):
        super().__init__(words)
        self.kind = kind


# ---------- what is kept ----------

def _path():
    return APP_DIR / "youtube_login.json"


def _saved() -> dict:
    try:
        return json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    tmp = _path().with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        json.dump(d, f)
    os.replace(tmp, _path())


def connected() -> bool:
    return bool(_saved().get("refresh"))


def money() -> bool:
    """Whether he also ticked the box for revenue."""
    return bool(_saved().get("money"))


def status() -> dict:
    return {"connected": connected(), "app": bool(_saved().get("client_id")), "waiting": bool(_login.get("server")), "error": _login.get("error", "")}


# ---------- asking Google ----------

def _ask(url: str, form: dict | None = None, token: str = "", body: dict | None = None, text: bool = False) -> Any:
    data = json.dumps(body).encode() if body is not None else urllib.parse.urlencode(form).encode() if form is not None else None
    req = urllib.request.Request(url, data=data, headers={**({"Authorization": f"Bearer {token}"} if token else {}), **({"Content-Type": "application/json"} if body is not None else {})})
    try:
        with urllib.request.urlopen(req, timeout=60 if text else 30) as r:
            got = r.read().decode("utf-8-sig")
            return got if text else json.loads(got or "{}")
    except urllib.error.HTTPError as e:
        raise _why(e.code, e.read().decode("utf-8", "replace")) from None
    except (OSError, ValueError) as e:
        raise Refused("later", "Google didn't answer. Check the internet connection.") from e


ENDED = "Google ended the sign-in. Please sign in again."


def _why(code: int, body: str) -> Refused:
    more = ""
    try:
        err = json.loads(body).get("error")
        more = str(json.loads(body).get("error_description") or "")
    except (ValueError, AttributeError):
        err = body[:200]
    text = json.dumps(err)
    if err in ("invalid_grant", "unauthorized_client"):
        log.warning("Google refused the sign-in: %s %s %s", code, err, more[:200])
        return Refused("login", ENDED)
    if code == 401 and err != "invalid_client":
        log.warning("YouTube didn't take the pass: %s", text[:200])
        return Refused("pass", "YouTube didn't take the sign-in this time. ClipCutter tries again by itself.")
    if err in ("invalid_client", "invalid_request"):
        return Refused("app", "Google doesn't accept the client ID and secret. Check that both were copied completely.")
    if "accessNotConfigured" in text or "SERVICE_DISABLED" in text:
        name = next((says for has, says in SERVICES if has in text), "YouTube Analytics API")
        return Refused("off", f"The {name} isn't switched on in your Google project yet. Switch it on, wait a few minutes and try again.")
    if code == 403 and not any(w in text for w in ("quota", "rateLimit", "RATE_LIMIT")):
        return Refused("channel", "This Google account can't read your channel's numbers. Sign in with the account that owns the channel.")
    log.info("Google answered %s: %s", code, text[:200])
    return Refused("later", "YouTube can't answer right now. ClipCutter tries again by itself.")


def token(ask: Callable[..., dict] = _ask) -> str:
    """A pass that works for about an hour, renewed when needed."""
    with _LOCK:
        if _token.get("until", 0) > time.time() + 60:
            return _token["pass"]
        s = _saved()
        if not s.get("refresh"):
            raise Refused("login", "ClipCutter isn't connected to YouTube.")
        got = ask(TOKEN, {"client_id": s["client_id"], "client_secret": s.get("client_secret", ""), "refresh_token": s["refresh"], "grant_type": "refresh_token"})
        _token.update({"pass": got["access_token"], "until": time.time() + int(got.get("expires_in", 3600))})
        if s.pop("refused", None):  # it was only for a moment
            _save(s)
        return _token["pass"]


def _signed(ask: Callable[..., Any], url: str, **more: Any) -> Any:
    """Ask as him. A pass YouTube doesn't take is renewed once, which says nothing about the sign-in itself."""
    try:
        return ask(url, token=token(ask), **more)
    except Refused as e:
        if e.kind != "pass":
            raise
    with _LOCK:
        _token.clear()
    try:
        return ask(url, token=token(ask), **more)
    except Refused as e:
        raise Refused("later", str(e)) if e.kind == "pass" else e


def report(ask: Callable[..., dict] = _ask, **query: str) -> list[dict]:
    """One answer of YouTube's statistics, as rows with their names."""
    d = _signed(ask, REPORTS + "?" + urllib.parse.urlencode({"ids": "channel==MINE", **query}))
    names = [c["name"] for c in d.get("columnHeaders") or []]
    return [dict(zip(names, row)) for row in d.get("rows") or []]


def data(ask: Callable[..., Any] = _ask, what: str = "", **query: str) -> dict:
    """The channel's list of uploads, and what each one is."""
    return _signed(ask, DATA + what + "?" + urllib.parse.urlencode(query))


def bulk(ask: Callable[..., Any] = _ask, what: str = "", body: dict | None = None, **query: str) -> dict:
    """The reports YouTube makes once a day."""
    return _signed(ask, BULK + "v1/" + what + ("?" + urllib.parse.urlencode(query) if query else ""), **({"body": body} if body is not None else {}))


def fetch(ask: Callable[..., Any], url: str) -> str:
    """One of those reports. The sign-in goes to YouTube's own address and nowhere else."""
    if not url.startswith(BULK):
        raise Refused("later", "YouTube sent an address ClipCutter doesn't know, so it didn't go there.")
    return _signed(ask, url, text=True)


# ---------- signing in and out ----------

_DONE = """<!doctype html><meta charset="utf-8"><title>ClipCutter</title><body style="font:17px -apple-system,sans-serif;display:grid;place-items:center;height:90vh;text-align:center"><p>{}</p>"""


def begin(client_id: str = "", client_secret: str = "", ask: Callable[..., dict] = _ask, then: Callable[[], None] = lambda: None) -> str:
    """The Google page to open. What Google answers comes to a small door on this Mac that closes right after."""
    s = _saved()
    client_id, client_secret = client_id.strip() or s.get("client_id", ""), client_secret.strip() or s.get("client_secret", "")
    if not client_id.endswith(".apps.googleusercontent.com"):
        raise ValueError("That isn't a client ID. It ends in .apps.googleusercontent.com.")
    stop()
    _save({**({k: s[k] for k in ("refresh", "money") if k in s} if s.get("refresh") and s.get("client_id") == client_id else {}), "client_id": client_id, "client_secret": client_secret})
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(64)

    class Door(BaseHTTPRequestHandler):
        timeout = 10

        def do_GET(self):
            q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).items()}
            if not secrets.compare_digest(q.get("state", ""), state):  # not the answer to this sign-in
                self.send_error(404)
                return
            try:
                if "code" not in q:
                    raise Refused("login", "The sign-in was cancelled.")
                _finish(q["code"], verifier, back, client_id, client_secret, ask)
                words = "ClipCutter is connected. You can close this tab."
                _login.update(error="")
            except Refused as e:
                words = str(e)
                _login.update(error=words)
            except Exception as e:
                log.warning("Sign-in failed: %s", type(e).__name__)
                words = "That didn't work. Please try again from ClipCutter."
                _login.update(error=words)
            page = _DONE.format(words).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
            self.server.answered = True

        def log_message(self, *_):  # the address holds the code
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Door)  # Chrome often opens a spare connection first and says nothing on it
    server.timeout, server.answered = 1, False
    back = f"http://127.0.0.1:{server.server_port}"
    _login.clear()
    _login.update(server=server, error="")

    def wait() -> None:
        until = time.time() + WAIT
        while _login.get("server") is server and not server.answered and time.time() < until:
            server.handle_request()
        server.server_close()
        if _login.get("server") is server:
            _login.pop("server")
        if server.answered and connected() and not _login.get("error"):
            then()

    threading.Thread(target=wait, daemon=True, name="youtube-login").start()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return AUTH + "?" + urllib.parse.urlencode({"client_id": client_id, "redirect_uri": back, "response_type": "code", "scope": " ".join(SCOPES), "state": state,
                                                "code_challenge": challenge, "code_challenge_method": "S256", "access_type": "offline", "prompt": "consent"})


def _finish(code: str, verifier: str, back: str, client_id: str, client_secret: str, ask: Callable[..., dict]) -> None:
    got = ask(TOKEN, {"client_id": client_id, "client_secret": client_secret, "code": code, "code_verifier": verifier, "redirect_uri": back, "grant_type": "authorization_code"})
    if not {READ, LIST} <= set(got.get("scope", f"{READ} {LIST}").split()):
        raise Refused("login", "A box wasn't ticked on Google's page. Please sign in again and tick every box.")
    if not got.get("refresh_token"):
        raise Refused("login", "Google didn't allow ClipCutter to stay signed in. Please try again.")
    with _LOCK:
        _save({"client_id": client_id, "client_secret": client_secret, "refresh": got["refresh_token"], "money": MONEY in got.get("scope", "").split()})
        _token.clear()
        _token.update({"pass": got["access_token"], "until": time.time() + int(got.get("expires_in", 3600))})


def stop() -> None:
    """Forget a sign-in that wasn't finished."""
    _login.pop("server", None)


def forget() -> None:
    """The sign-in no longer works. The client ID stays, so signing in again is one click."""
    with _LOCK:
        s = _saved()
        s.pop("refresh", None)
        s.pop("refused", None)
        _token.clear()
        _save(s)


def ended() -> str:
    """Google said the sign-in is over. One no isn't believed yet: it is forgotten only when Google says it again an hour later. Returns what to tell him."""
    with _LOCK:
        s = _saved()
        since = s.get("refused")
        if s.get("refresh") and not since:
            _save({**s, "refused": time.time()})
    if s.get("refresh") and (not since or time.time() - since < SURE):
        return "Google refused the sign-in. ClipCutter tries once more in an hour, or you can sign in again now."
    if s.get("refresh"):
        log.warning("Signed out of YouTube: Google refused the sign-in twice")
        forget()
    return ENDED


def pause(usual: float) -> float:
    """Seconds between two rounds: sooner while it isn't sure whether the sign-in still works."""
    return min(usual, 3600) if _saved().get("refused") else usual


def leave(ask: Callable[..., dict] = _ask) -> None:
    """Sign out here and at Google. The client ID stays: Google shows its secret only once."""
    stop()
    refresh = _saved().get("refresh")
    _login.clear()
    forget()
    if refresh:
        try:
            ask(REVOKE, {"token": refresh})
        except Refused as e:
            log.info("Google didn't confirm the sign-out: %s", e)
