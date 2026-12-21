"""Elgato Prompter Chat Window Manager for ClipCutter Live Show.

Replaces Elgato Camera Hub's chat mode by opening a dedicated, native macOS
pywebview window positioned automatically on the Elgato Prompter display
(1024x600 / DisplayLink) and injecting live teleprompter controls:
  - StreamYard Pop-Out Chat URL (or Studio / YouTube Live Chat / Test Pattern)
  - Horizontal Mirror (scaleX(-1)) & Vertical Flip (scaleY(-1))
  - Zoom / Font Scale (70%–260%) & Eye-Line Side Margins (0%–25%)
  - Pure Black high-contrast teleprompter theme & Clean Chat mode
  - Auto-scroll to newest comments & optional Live Show timer HUD
  - Always-on-top & 1-click Re-snap to the Elgato Prompter monitor
"""

from __future__ import annotations

import copy
import html as html_lib
import json
import re
import subprocess
import sys
import threading
import time
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from cc_config import load_config, save_config, config_transaction
from cc_log import log

LOCAL_CALIBRATION_URL = "http://127.0.0.1:5557/prompter-chat"
STREAMYARD_DASHBOARD_URL = "https://streamyard.com/dashboard"

# Clean Safari macOS user agent so StreamYard / YouTube never flag WKWebView.
SAFARI_MAC_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) "
    "Version/18.0 Safari/605.1.15"
)

DEFAULT_PROMPTER_SETTINGS: dict[str, Any] = {
    "url": "",
    "display_name": "",
    "mirror_h": False,
    "flip_v": False,
    "zoom": 135,
    "margin_x": 5,
    "pure_black": True,
    "clean_mode": True,
    "auto_scroll": True,
    "show_timer": True,
    "on_top": True,
}

_YT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def normalize_settings(raw: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return a validated, clamped copy of prompter chat settings."""
    src = raw if isinstance(raw, dict) else {}
    out = copy.deepcopy(DEFAULT_PROMPTER_SETTINGS)

    if isinstance(src.get("url"), str):
        out["url"] = src["url"].strip()[:2048]
    if isinstance(src.get("display_name"), str):
        out["display_name"] = src["display_name"].strip()[:120]

    for bkey in ("mirror_h", "flip_v", "pure_black", "clean_mode", "auto_scroll", "show_timer", "on_top"):
        if bkey in src:
            out[bkey] = bool(src[bkey])

    if "zoom" in src:
        try:
            z = int(round(float(src["zoom"])))
            out["zoom"] = max(70, min(260, z))
        except (TypeError, ValueError):
            pass

    if "margin_x" in src:
        try:
            mx = int(round(float(src["margin_x"])))
            out["margin_x"] = max(0, min(25, mx))
        except (TypeError, ValueError):
            pass

    return out


def get_saved_settings() -> dict[str, Any]:
    """Load persisted prompter chat settings from ClipCutter config."""
    try:
        cfg = load_config()
    except Exception:
        cfg = {}
    return normalize_settings(cfg.get("prompter_chat"))


@config_transaction
def save_prompter_settings(patch: dict[str, Any]) -> dict[str, Any]:
    """Merge a partial update into persisted prompter chat settings."""
    cfg = load_config()
    merged = normalize_settings(cfg.get("prompter_chat"))
    if isinstance(patch, dict):
        merged.update(patch)
    clean = normalize_settings(merged)
    cfg["prompter_chat"] = clean
    save_config(cfg)
    return clean


def extract_youtube_video_id(raw_url: str) -> str:
    """Extract an 11-char YouTube video ID from watch/live/shorts/youtu.be/live_chat URLs."""
    u = (raw_url or "").strip()
    if not u:
        return ""
    if "://" not in u and ("youtube.com" in u.lower() or "youtu.be" in u.lower()):
        u = "https://" + u
    try:
        p = urlparse(u)
    except ValueError:
        return ""
    host = (p.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    if host == "youtu.be":
        cand = p.path.strip("/").split("/")[0]
        return cand if _YT_ID_RE.match(cand) else ""
    if host in ("youtube.com", "studio.youtube.com"):
        qs = parse_qs(p.query)
        if qs.get("v"):
            cand = qs["v"][0]
            if _YT_ID_RE.match(cand):
                return cand
        parts = [seg for seg in p.path.split("/") if seg]
        if len(parts) >= 2 and parts[0] in ("live", "shorts", "embed", "v"):
            cand = parts[1]
            if _YT_ID_RE.match(cand):
                return cand
    return ""


def youtube_live_chat_url(raw_url: str) -> str:
    """Convert any YouTube video/live URL into its standalone pop-out live chat URL."""
    vid = extract_youtube_video_id(raw_url)
    if not vid:
        return ""
    return f"https://www.youtube.com/live_chat?v={vid}&is_popout=1"


def validate_chat_url(raw_url: str, *, auto_convert_youtube: bool = True) -> tuple[str, str | None]:
    """Validate and normalize a chat URL. Returns (resolved_url, error_message)."""
    u = (raw_url or "").strip()
    if not u:
        return LOCAL_CALIBRATION_URL, None

    # Allow pasting domain-only URLs like "streamyard.com/..."
    if "://" not in u:
        if re.match(r"^[A-Za-z0-9.-]+\.[A-Za-z]{2,}(/|$|\?)", u):
            u = "https://" + u
        else:
            return "", "Enter a valid http(s) URL (for example a StreamYard Pop-Out Chat link)."

    try:
        parsed = urlparse(u)
    except ValueError:
        return "", "Invalid URL format."

    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return "", "Only http:// and https:// URLs are supported."

    if auto_convert_youtube:
        host = (parsed.hostname or "").lower().removeprefix("www.").removeprefix("m.")
        if host in ("youtube.com", "youtu.be") and "/live_chat" not in parsed.path:
            yt_chat = youtube_live_chat_url(u)
            if yt_chat:
                return yt_chat, None

    return u, None


def _is_prompter_display(name: str, width: int, height: int, is_primary: bool) -> bool:
    low = (name or "").lower()
    if any(tok in low for tok in ("elgato", "prompter", "prom.")):
        return True
    if not is_primary and width == 1024 and height == 600:
        return True
    return False


def list_displays() -> list[dict[str, Any]]:
    """Enumerate connected displays with human-readable names and Cocoa coordinates."""
    displays: list[dict[str, Any]] = []

    if sys.platform == "darwin":
        try:
            from AppKit import NSScreen  # type: ignore

            screens = list(NSScreen.screens() or [])
            for idx, scr in enumerate(screens):
                frame = scr.frame()
                name = scr.localizedName() if hasattr(scr, "localizedName") else f"Display {idx + 1}"
                w = int(round(frame.size.width))
                h = int(round(frame.size.height))
                x = int(round(frame.origin.x))
                y = int(round(frame.origin.y))
                is_primary = idx == 0
                displays.append({
                    "index": idx,
                    "name": str(name),
                    "width": w,
                    "height": h,
                    "x": x,
                    "y": y,
                    "is_primary": is_primary,
                    "is_prompter": _is_prompter_display(str(name), w, h, is_primary),
                })
            if displays:
                return displays
        except Exception as exc:
            log.debug("AppKit display enumeration unavailable: %s", exc)

    try:
        import webview  # type: ignore

        for idx, s in enumerate(getattr(webview, "screens", []) or []):
            w = int(round(getattr(s, "width", 1024)))
            h = int(round(getattr(s, "height", 600)))
            x = int(round(getattr(s, "x", 0)))
            y = int(round(getattr(s, "y", 0)))
            name = f"Display {idx + 1}"
            is_primary = idx == 0
            displays.append({
                "index": idx,
                "name": name,
                "width": w,
                "height": h,
                "x": x,
                "y": y,
                "is_primary": is_primary,
                "is_prompter": _is_prompter_display(name, w, h, is_primary),
            })
    except Exception as exc:
        log.debug("pywebview screen enumeration unavailable: %s", exc)

    return displays


def pick_target_display(displays: list[dict[str, Any]], preferred_name: str = "") -> dict[str, Any] | None:
    """Pick the best target display: preferred name > Elgato Prompter > secondary > primary."""
    if not displays:
        return None
    pref = (preferred_name or "").strip().lower()
    if pref:
        for d in displays:
            if (d.get("name") or "").strip().lower() == pref:
                return d
    for d in displays:
        if d.get("is_prompter"):
            return d
    for d in displays:
        if not d.get("is_primary"):
            return d
    return displays[0]


def build_preboot_compat_js() -> str:
    """Document-start WKUserScript so StreamYard's read-only /comments pop-out never
    hits the WebRTC/WKWebView 'Your browser doesn't support StreamYard's technology' wall,
    and OneTrust cookie banners never obscure the teleprompter glass.
    """
    return """(function() {
  try {
    var host = (window.location && window.location.hostname || '').toLowerCase();
    if (host !== 'streamyard.com' && !host.endsWith('.streamyard.com')) return;

    // 1. Provide lightweight read-only WebRTC capability presence if macOS WKWebView omits it
    //    (StreamYard's global SPA gate checks these even on read-only /comments pop-outs).
    if (typeof window.RTCSessionDescription === 'undefined') {
      window.RTCSessionDescription = function RTCSessionDescription(init) {
        this.type = init && init.type || '';
        this.sdp = init && init.sdp || '';
      };
    }
    if (typeof window.RTCPeerConnection === 'undefined') {
      window.RTCPeerConnection = function RTCPeerConnection() {
        this.localDescription = null;
        this.remoteDescription = null;
        this.signalingState = 'stable';
        this.iceConnectionState = 'new';
        this.close = function() {};
        this.addEventListener = function() {};
        this.removeEventListener = function() {};
        this.getTransceivers = function() { return []; };
        this.getSenders = function() { return []; };
        this.getReceivers = function() { return []; };
      };
      window.RTCPeerConnection.prototype = {};
    }
    var hasMD = navigator.mediaDevices &&
      typeof navigator.mediaDevices.getUserMedia === 'function' &&
      typeof navigator.mediaDevices.enumerateDevices === 'function';
    if (!hasMD) {
      var shimMD = {
        enumerateDevices: function() { return Promise.resolve([]); },
        getUserMedia: function() {
          return Promise.reject(new Error('Prompter chat window is view-only'));
        },
        getSupportedConstraints: function() { return {}; },
        addEventListener: function() {},
        removeEventListener: function() {}
      };
      try {
        Object.defineProperty(navigator, 'mediaDevices', {
          configurable: true,
          enumerable: true,
          get: function() { return shimMD; }
        });
      } catch (_e) {
        try { navigator.mediaDevices = shimMD; } catch (_e2) {}
      }
    }

    // 2. Suppress OneTrust cookie popups that cover the teleprompter glass
    var hideCookies = function() {
      if (document.getElementById('cc-sy-preboot-css')) return;
      var st = document.createElement('style');
      st.id = 'cc-sy-preboot-css';
      st.textContent = '#onetrust-consent-sdk, #onetrust-banner-sdk, .onetrust-pc-dark-filter, .ot-sdk-container { display: none !important; visibility: hidden !important; pointer-events: none !important; }';
      (document.head || document.documentElement).appendChild(st);
    };
    if (document.documentElement) hideCookies();
    document.addEventListener('DOMContentLoaded', hideCookies, { once: true });
  } catch (_err) {}
})();"""


def build_injection_js(settings: dict[str, Any], timer_state: dict[str, Any] | None = None) -> str:
    """Build self-contained JS to apply teleprompter CSS, auto-scroll, and live HUD."""
    cfg = normalize_settings(settings)
    timer = timer_state if isinstance(timer_state, dict) else {"live": False, "label": "", "title": ""}
    payload = json.dumps({"cfg": cfg, "timer": timer})

    return f"""(function() {{
  var DATA = {payload};
  var cfg = DATA.cfg || {{}};
  var timer = DATA.timer || {{}};
  var path = (window.location && window.location.pathname || '').toLowerCase();
  var host = (window.location && window.location.hostname || '').toLowerCase();
  var hasAuthForm = false;
  try {{
    hasAuthForm = Boolean(document.querySelector('input[type="email"], input[name="email"], input[type="password"], input[autocomplete="one-time-code"], form[action*="login"]'));
  }} catch (_e) {{}}
  var isAuthPage = (
    hasAuthForm ||
    path.indexOf('/login') !== -1 ||
    path.indexOf('/signin') !== -1 ||
    path.indexOf('/signup') !== -1 ||
    path.indexOf('/auth') !== -1 ||
    host.indexOf('accounts.google.') !== -1 ||
    host.indexOf('appleid.apple.') !== -1
  );

  var transforms = [];
  if (cfg.mirror_h) transforms.push('scaleX(-1)');
  if (cfg.flip_v) transforms.push('scaleY(-1)');
  var tfCss = transforms.length ? transforms.join(' ') : 'none';
  var zoomPct = Math.max(70, Math.min(260, Number(cfg.zoom || 135)));
  var marginX = Math.max(0, Math.min(25, Number(cfg.margin_x || 0)));

  var css = [];
  css.push('html {{ transform: ' + tfCss + ' !important; transform-origin: center center !important; min-height: 100vh !important; }}');
  css.push('html, body {{ overflow-x: hidden !important; }}');
  if (!isAuthPage) {{
    css.push('body {{ zoom: ' + zoomPct + '% !important; padding-left: ' + marginX + '% !important; padding-right: ' + marginX + '% !important; box-sizing: border-box !important; }}');
  }}
  css.push('::-webkit-scrollbar {{ width: 0px !important; height: 0px !important; display: none !important; }}');
  css.push('#onetrust-consent-sdk, #onetrust-banner-sdk, .onetrust-pc-dark-filter {{ display: none !important; visibility: hidden !important; pointer-events: none !important; }}');

  if (cfg.pure_black && !isAuthPage) {{
    css.push('html, body, #root, #app, main, section, ytd-app, yt-live-chat-app, yt-live-chat-renderer, yt-live-chat-item-list-renderer, #item-scroller, #items, [class*="CommentList"], [class*="commentList"], [class*="Comments"], [class*="comments"], [class*="ChatContainer"], [class*="chatContainer"] {{ background: #000000 !important; background-color: #000000 !important; color: #FFFFFF !important; }}');
    css.push('yt-live-chat-text-message-renderer #message, [class*="Comment"] p, [class*="comment"] p, [class*="Comment"] span, [class*="comment"] span, [class*="Message"] p, [class*="message"] p {{ color: #FFFFFF !important; }}');
    css.push('yt-live-chat-author-chip #author-name, [class*="Author"], [class*="author"], [class*="Sender"], [class*="sender"], [class*="Username"], [class*="username"] {{ color: #F3CC7E !important; font-weight: 700 !important; }}');
    css.push('yt-live-chat-text-message-renderer, [class*="CommentItem"], [class*="commentItem"], [class*="comment-item"], [class*="MessageItem"], [class*="messageItem"] {{ background: transparent !important; border-bottom: 1px solid #18181F !important; }}');
  }}

  if (cfg.clean_mode && !isAuthPage) {{
    // Hide chat composer / top chrome bars on YouTube Live Chat & StreamYard Pop-out
    css.push('yt-live-chat-header-renderer, yt-live-chat-message-input-renderer, yt-live-chat-ticker-renderer, #action-panel, #input-panel, #chat-messages > yt-live-chat-header-renderer {{ display: none !important; }}');
    css.push('[data-testid="chat-input"], [data-testid="comment-composer"], [class*="Composer"], [class*="composer"], [class*="ChatInput"], [class*="chatInput"], [class*="PopoutHeader"], [class*="popoutHeader"] {{ display: none !important; }}');
  }}

  css.push('#cc-prompter-hud {{ position: fixed !important; top: 8px !important; right: 10px !important; z-index: 2147483647 !important; pointer-events: none !important; font-family: ui-monospace, SFMono-Regular, Menlo, monospace !important; font-size: 11px !important; font-weight: 700 !important; letter-spacing: 0.6px !important; padding: 4px 10px !important; border-radius: 999px !important; background: rgba(12, 12, 16, 0.86) !important; border: 1px solid rgba(255,255,255,0.18) !important; color: #F8FAFC !important; display: inline-flex !important; align-items: center !important; gap: 6px !important; zoom: ' + (10000 / zoomPct).toFixed(1) + '% !important; }}');
  css.push('#cc-prompter-hud .cc-hud-dot {{ width: 7px !important; height: 7px !important; border-radius: 50% !important; background: #EF4444 !important; display: inline-block !important; }}');
  css.push('#cc-prompter-hud.is-idle .cc-hud-dot {{ background: #10B981 !important; }}');

  var styleEl = document.getElementById('cc-prompter-style');
  if (!styleEl) {{
    styleEl = document.createElement('style');
    styleEl.id = 'cc-prompter-style';
    (document.head || document.documentElement).appendChild(styleEl);
  }}
  styleEl.textContent = css.join('\\n');

  // Update optional Live Show HUD pill
  var hud = document.getElementById('cc-prompter-hud');
  if (cfg.show_timer && !isAuthPage) {{
    if (!hud) {{
      hud = document.createElement('div');
      hud.id = 'cc-prompter-hud';
      (document.body || document.documentElement).appendChild(hud);
    }}
    hud.className = timer.live ? 'is-live' : 'is-idle';
    var txt = timer.live
      ? ('LIVE ' + (timer.label || '0:00'))
      : 'PROMPTER READY';
    hud.innerHTML = '<span class="cc-hud-dot"></span><span>' + txt + '</span>';
  }} else if (hud) {{
    hud.remove();
  }}

  // Lightweight auto-scroll keeper (pauses 8s on manual scroll up)
  window.__ccPrompterAutoScroll = Boolean(cfg.auto_scroll && !isAuthPage);
  if (!window.__ccPrompterScrollBound) {{
    window.__ccPrompterScrollBound = true;
    window.__ccPrompterPauseUntil = 0;
    window.addEventListener('wheel', function(ev) {{
      if (ev.deltaY < 0) window.__ccPrompterPauseUntil = Date.now() + 8000;
    }}, {{ passive: true }});
    setInterval(function() {{
      if (!window.__ccPrompterAutoScroll) return;
      if (Date.now() < (window.__ccPrompterPauseUntil || 0)) return;
      try {{
        var ytScroller = document.querySelector('#item-scroller');
        if (ytScroller && ytScroller.scrollHeight > ytScroller.clientHeight + 20) {{
          ytScroller.scrollTop = ytScroller.scrollHeight;
          return;
        }}
        var candidates = document.querySelectorAll('[class*="CommentList"], [class*="commentList"], [class*="comments"], [class*="ChatList"], [role="log"], main');
        for (var i = 0; i < candidates.length; i++) {{
          var el = candidates[i];
          if (el && el.scrollHeight > el.clientHeight + 20) {{
            el.scrollTop = el.scrollHeight;
          }}
        }}
        if (document.documentElement.scrollHeight > window.innerHeight + 20) {{
          window.scrollTo(0, document.documentElement.scrollHeight);
        }}
      }} catch (_e) {{}}
    }}, 850);
  }}
}})();"""


def build_hud_tick_js(timer_state: dict[str, Any]) -> str:
    """Tiny 1-second HUD update JS (avoids rebuilding full CSS every tick)."""
    timer = json.dumps(timer_state or {"live": False, "label": ""})
    return f"""(function() {{
  var hud = document.getElementById('cc-prompter-hud');
  if (!hud) return;
  var t = {timer};
  hud.className = t.live ? 'is-live' : 'is-idle';
  var txt = t.live ? ('LIVE ' + (t.label || '0:00')) : 'PROMPTER READY';
  hud.innerHTML = '<span class="cc-hud-dot"></span><span>' + txt + '</span>';
}})();"""


def render_calibration_html(settings: dict[str, Any] | None = None) -> str:
    """Built-in Elgato Prompter calibration & StreamYard chat ready screen."""
    cfg = normalize_settings(settings)
    sample_msgs = [
        ("YouTube", "Marcus V.", "Are you still holding NBIS into Q4 earnings or trimming any calls?"),
        ("YouTube · Member", "Sarah K.", "Audio and lighting look super crisp today — eye contact is locked in!"),
        ("LinkedIn", "David Chen", "What's your take on SOFI's deposit growth after the Fed cut?"),
        ("YouTube · $10", "ApexTrader", "Thanks for breaking down the 10-Q numbers live, best investing stream on YT."),
        ("YouTube", "Priya M.", "Can you pull up the 2-year valuation chart for MU when you get a chance?"),
        ("X / Twitter", "Jordan R.", "If text looks backwards on the Elgato glass, toggle Mirror H in ClipCutter!"),
    ]
    rows_html = "\n".join(
        f"""<div class="msg{' super' if '$' in plat else ''}">
          <div class="msg-meta"><span class="plat">{html_lib.escape(plat)}</span><span class="author">{html_lib.escape(author)}</span></div>
          <div class="msg-body">{html_lib.escape(body)}</div>
        </div>"""
        for plat, author, body in sample_msgs
    )
    zoom_note = f"{cfg['zoom']}%"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Elgato Prompter — StreamYard Chat</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    background: #000000;
    color: #FFFFFF;
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Inter", sans-serif;
    min-height: 100vh;
    -webkit-font-smoothing: antialiased;
  }}
  .wrap {{
    max-width: 980px;
    margin: 0 auto;
    padding: 18px 20px 32px;
  }}
  .banner {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 10px 14px;
    margin-bottom: 14px;
    border-radius: 10px;
    background: #0D0F16;
    border: 1px solid #262A38;
  }}
  .banner-title {{
    font-size: 13px;
    font-weight: 700;
    letter-spacing: 0.4px;
    color: #F3CC7E;
  }}
  .banner-sub {{
    font-size: 12px;
    color: #A5B4CE;
    margin-top: 2px;
  }}
  .pill {{
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 11px;
    color: #7DD3FC;
    background: #0A1929;
    border: 1px solid #1E3A5F;
    padding: 4px 9px;
    border-radius: 999px;
    white-space: nowrap;
  }}
  .feed {{
    display: flex;
    flex-direction: column;
    gap: 10px;
  }}
  .msg {{
    padding: 10px 12px;
    border-bottom: 1px solid #1A1D26;
    border-radius: 8px;
  }}
  .msg.super {{
    background: #141207;
    border: 1px solid #8A6922;
  }}
  .msg-meta {{
    display: flex;
    align-items: baseline;
    gap: 8px;
    margin-bottom: 3px;
  }}
  .plat {{
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 11px;
    font-weight: 700;
    color: #38BDF8;
    text-transform: uppercase;
  }}
  .author {{
    font-size: 15px;
    font-weight: 700;
    color: #F3CC7E;
  }}
  .msg-body {{
    font-size: 18px;
    line-height: 1.38;
    color: #FFFFFF;
  }}
  .steps {{
    margin-top: 18px;
    padding: 12px 14px;
    border-radius: 10px;
    background: #0A0C12;
    border: 1px dashed #2A3142;
    font-size: 13px;
    color: #CBD5E1;
    line-height: 1.55;
  }}
  .steps strong {{ color: #F3CC7E; }}
</style>
</head>
<body>
  <div class="wrap">
    <div class="banner">
      <div>
        <div class="banner-title">ELGATO PROMPTER &middot; CALIBRATION PREVIEW</div>
        <div class="banner-sub">Adjust Mirror H / Flip V / Zoom ({zoom_note}) / Margins in ClipCutter Live Show</div>
      </div>
      <div class="pill">STREAMYARD READY</div>
    </div>
    <div class="feed">
      {rows_html}
    </div>
    <div class="steps">
      <strong>To show live StreamYard chat here:</strong><br>
      1. In StreamYard Studio &rarr; open <strong>Comments</strong> &rarr; click the <strong>Pop-out</strong> icon &rarr; <strong>Copy link</strong>.<br>
      2. In ClipCutter's <strong>Live Show</strong> tab &rarr; click <strong>Paste &amp; Go</strong> (or paste the URL &amp; press Enter).<br>
      3. Or click <strong>Use Show's YouTube Chat</strong> if your YouTube stream link is already filled in.
    </div>
  </div>
</body>
</html>"""


class PrompterManager:
    """Manages the dedicated Elgato Prompter chat pywebview window."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._window: Any = None
        self._current_url: str = ""
        self._active_display: dict[str, Any] | None = None
        self._timer_provider: Callable[[], dict[str, Any]] | None = None
        self._ticker_stop = threading.Event()
        self._ticker_thread: threading.Thread | None = None

    def set_timer_provider(self, fn: Callable[[], dict[str, Any]]) -> None:
        self._timer_provider = fn

    def _get_timer_state(self) -> dict[str, Any]:
        if not self._timer_provider:
            return {"live": False, "label": "", "title": ""}
        try:
            return self._timer_provider() or {"live": False, "label": "", "title": ""}
        except Exception:
            return {"live": False, "label": "", "title": ""}

    def _is_open_unlocked(self) -> bool:
        if self._window is None:
            return False
        try:
            import webview  # type: ignore

            if self._window not in (getattr(webview, "windows", []) or []):
                self._window = None
                return False
        except Exception:
            pass
        return True

    def is_open(self) -> bool:
        with self._lock:
            return self._is_open_unlocked()

    def _ensure_ticker_unlocked(self) -> None:
        if self._ticker_thread and self._ticker_thread.is_alive():
            return
        self._ticker_stop.clear()

        def _loop() -> None:
            while not self._ticker_stop.wait(1.0):
                with self._lock:
                    win = self._window if self._is_open_unlocked() else None
                if win is None:
                    break
                cfg = get_saved_settings()
                if not cfg.get("show_timer"):
                    continue
                tstate = self._get_timer_state()
                js = build_hud_tick_js(tstate)
                try:
                    win.evaluate_js(js)
                except Exception:
                    pass

        self._ticker_thread = threading.Thread(target=_loop, daemon=True, name="prompter-hud-tick")
        self._ticker_thread.start()

    def _stop_ticker_unlocked(self) -> None:
        self._ticker_stop.set()

    def _find_webview_screen(self, target: dict[str, Any] | None):
        if not target:
            return None
        try:
            import webview  # type: ignore

            screens = list(getattr(webview, "screens", []) or [])
            idx = target.get("index")
            if isinstance(idx, int) and 0 <= idx < len(screens):
                return screens[idx]
            for s in screens:
                if (
                    int(round(getattr(s, "x", -99999))) == target.get("x")
                    and int(round(getattr(s, "y", -99999))) == target.get("y")
                    and int(round(getattr(s, "width", 0))) == target.get("width")
                ):
                    return s
        except Exception as exc:
            log.debug("Failed to match pywebview Screen object: %s", exc)
        return None

    def _apply_native_cocoa_opts(
        self,
        win: Any,
        target: dict[str, Any] | None = None,
        on_top: bool | None = None,
        set_ua: bool = False,
        install_preboot: bool = False,
        then_load_url: str | None = None,
    ) -> None:
        """Apply macOS Cocoa NSWindow frame, floating level, Safari User-Agent, and pre-boot WKUserScript on main thread."""
        if sys.platform != "darwin" or win is None:
            if then_load_url and win is not None:
                try:
                    win.load_url(then_load_url)
                except Exception:
                    pass
            return
        try:
            from PyObjCTools import AppHelper  # type: ignore
            import AppKit  # type: ignore
            import WebKit  # type: ignore
            from webview.platforms.cocoa import BrowserView  # type: ignore
        except Exception:
            if then_load_url and win is not None:
                try:
                    win.load_url(then_load_url)
                except Exception:
                    pass
            return

        def _do(attempt: int = 0) -> None:
            try:
                bv = BrowserView.instances.get(getattr(win, "uid", None))
                if not bv or getattr(bv, "webview", None) is None:
                    if attempt < 25:
                        AppHelper.callLater(0.06, _do, attempt + 1)
                    elif then_load_url:
                        try:
                            win.load_url(then_load_url)
                        except Exception:
                            pass
                    return
                wv = bv.webview
                if set_ua:
                    wv.setCustomUserAgent_(SAFARI_MAC_USER_AGENT)
                if install_preboot and not getattr(bv, "_cc_preboot_installed", False):
                    try:
                        ucc = wv.configuration().userContentController()
                        us = WebKit.WKUserScript.alloc().initWithSource_injectionTime_forMainFrameOnly_(
                            build_preboot_compat_js(),
                            WebKit.WKUserScriptInjectionTimeAtDocumentStart,
                            True,
                        )
                        ucc.addUserScript_(us)
                        bv._cc_preboot_installed = True
                    except Exception as exc:
                        log.debug("WKUserScript preboot install skipped: %s", exc)
                if on_top is not None and getattr(bv, "window", None) is not None:
                    level = (
                        AppKit.NSFloatingWindowLevel
                        if on_top
                        else AppKit.NSNormalWindowLevel
                    )
                    bv.window.setLevel_(level)
                if target and getattr(bv, "window", None) is not None:
                    rect = AppKit.NSMakeRect(
                        float(target["x"]),
                        float(target["y"]),
                        float(target["width"]),
                        float(target["height"]),
                    )
                    bv.screen = rect
                    bv.window.setFrame_display_animate_(rect, True, False)
                if then_load_url:
                    try:
                        bv.load_url(then_load_url)
                    except Exception as exc:
                        log.warning("Prompter deferred load_url failed: %s", exc)
            except Exception as exc:
                log.debug("Cocoa prompter window update skipped: %s", exc)

        AppHelper.callAfter(_do, 0)

    def _push_injection(self, win: Any, settings: dict[str, Any]) -> None:
        if win is None:
            return
        js = build_injection_js(settings, self._get_timer_state())

        def _run() -> None:
            try:
                win.evaluate_js(js)
            except Exception as exc:
                log.debug("Prompter CSS injection skipped: %s", exc)

        threading.Thread(target=_run, daemon=True).start()

    def _schedule_hydration_passes(self, win: Any) -> None:
        """Re-apply CSS/HUD shortly after page load so React/StreamYard hydration doesn't wipe styles."""
        def _passes() -> None:
            for delay in (0.6, 1.8, 3.5):
                time.sleep(delay)
                with self._lock:
                    if self._window is not win or not self._is_open_unlocked():
                        return
                cfg = get_saved_settings()
                self._push_injection(win, cfg)

        threading.Thread(target=_passes, daemon=True).start()

    def open_window(
        self,
        url: str | None = None,
        settings_patch: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Open (or navigate/update) the Prompter Chat native window."""
        patch = dict(settings_patch or {})
        if url is not None:
            patch["url"] = url.strip()
        cfg = save_prompter_settings(patch) if patch else get_saved_settings()

        resolved_url, err = validate_chat_url(cfg["url"])
        if err:
            return {"ok": False, "error": err}

        displays = list_displays()
        target = pick_target_display(displays, cfg.get("display_name", ""))

        with self._lock:
            self._active_display = target
            self._current_url = resolved_url

            if self._is_open_unlocked():
                win = self._window
                try:
                    self._apply_native_cocoa_opts(
                        win,
                        target=target,
                        on_top=cfg["on_top"],
                        set_ua=True,
                        install_preboot=True,
                        then_load_url=resolved_url,
                    )
                except Exception as exc:
                    log.warning("Prompter load_url failed (%s); recreating window", exc)
                    self._window = None
                else:
                    self._push_injection(win, cfg)
                    self._schedule_hydration_passes(win)
                    self._ensure_ticker_unlocked()
                    return {"ok": True, **self.status()}

            # Create a fresh pywebview window on the target display.
            # Start on a dark placeholder so Safari UA + document-start WKUserScript are
            # installed BEFORE the first HTTP request hits StreamYard.
            try:
                import webview  # type: ignore
            except Exception as exc:
                return {"ok": False, "error": f"pywebview unavailable: {exc}"}

            wv_screen = self._find_webview_screen(target)
            w = int(target["width"]) if target else 1024
            h = int(target["height"]) if target else 600

            try:
                win = webview.create_window(
                    "Elgato Prompter — Chat",
                    html="<!doctype html><html><body style='background:#000;margin:0'></body></html>",
                    width=w,
                    height=h,
                    x=0 if wv_screen is not None else None,
                    y=0 if wv_screen is not None else None,
                    screen=wv_screen,
                    resizable=True,
                    min_size=(360, 260),
                    on_top=bool(cfg["on_top"]),
                    background_color="#000000",
                    text_select=True,
                    focus=False,
                )
            except Exception as exc:
                log.warning("Failed to open prompter window: %s", exc)
                return {"ok": False, "error": f"Could not open Prompter window: {exc}"}

            if win is None:
                return {"ok": False, "error": "Prompter window could not be initialized."}

            self._window = win

            def _on_loaded() -> None:
                cur_cfg = get_saved_settings()
                self._apply_native_cocoa_opts(win, target=None, on_top=cur_cfg["on_top"], set_ua=True, install_preboot=True)
                self._push_injection(win, cur_cfg)
                self._schedule_hydration_passes(win)

            def _on_closed() -> None:
                with self._lock:
                    if self._window is win:
                        self._window = None
                        self._stop_ticker_unlocked()

            try:
                win.events.loaded += _on_loaded
                win.events.closed += _on_closed
            except Exception:
                pass

            # Install Safari UA + document-start compat script + display snap BEFORE navigating
            self._apply_native_cocoa_opts(
                win,
                target=target,
                on_top=cfg["on_top"],
                set_ua=True,
                install_preboot=True,
                then_load_url=resolved_url,
            )
            self._ensure_ticker_unlocked()

        return {"ok": True, **self.status()}

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        """Persist setting changes and push live CSS/display/on-top updates to open window."""
        prev = get_saved_settings()
        cfg = save_prompter_settings(patch)
        displays = list_displays()
        target = pick_target_display(displays, cfg.get("display_name", ""))

        with self._lock:
            self._active_display = target
            if self._is_open_unlocked():
                win = self._window
                display_changed = (cfg.get("display_name") != prev.get("display_name"))
                self._apply_native_cocoa_opts(
                    win,
                    target=target if display_changed else None,
                    on_top=cfg["on_top"],
                )
                self._push_injection(win, cfg)

        return {"ok": True, **self.status()}

    def snap_to_display(self, display_name: str | None = None) -> dict[str, Any]:
        """Snap the open Prompter window to full bounds of the selected/Elgato display."""
        if display_name is not None:
            cfg = save_prompter_settings({"display_name": display_name})
        else:
            cfg = get_saved_settings()

        displays = list_displays()
        target = pick_target_display(displays, cfg.get("display_name", ""))
        with self._lock:
            self._active_display = target
            if not self._is_open_unlocked():
                return {"ok": False, "error": "Prompter window is not open.", **self.status()}
            self._apply_native_cocoa_opts(self._window, target=target, on_top=cfg["on_top"])
        return {"ok": True, **self.status()}

    def reload_window(self) -> dict[str, Any]:
        """Reload the currently loaded chat page."""
        with self._lock:
            if not self._is_open_unlocked():
                return {"ok": False, "error": "Prompter window is not open.", **self.status()}
            win = self._window
            url = self._current_url or LOCAL_CALIBRATION_URL
        try:
            win.load_url(url)
        except Exception as exc:
            return {"ok": False, "error": f"Reload failed: {exc}", **self.status()}
        return {"ok": True, **self.status()}

    def close_window(self) -> dict[str, Any]:
        """Close the Prompter Chat window if open."""
        with self._lock:
            win = self._window
            self._window = None
            self._stop_ticker_unlocked()
        if win is not None:
            try:
                win.destroy()
            except Exception as exc:
                log.debug("Prompter destroy skipped: %s", exc)
        return {"ok": True, **self.status()}

    def status(self) -> dict[str, Any]:
        """Return current Prompter state, detected displays, and saved settings."""
        cfg = get_saved_settings()
        displays = list_displays()
        target = pick_target_display(displays, cfg.get("display_name", ""))
        with self._lock:
            opened = self._is_open_unlocked()
            cur_url = self._current_url if opened else (cfg.get("url") or "")
        return {
            "open": opened,
            "current_url": cur_url,
            "target_display": target,
            "displays": displays,
            "settings": cfg,
        }


def read_clipboard_text() -> str:
    """Read plain text from the macOS clipboard (used by 1-click Paste & Go)."""
    if sys.platform != "darwin":
        return ""
    try:
        res = subprocess.run(
            ["pbpaste"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        return (res.stdout or "").strip()
    except Exception:
        return ""


prompter = PrompterManager()
