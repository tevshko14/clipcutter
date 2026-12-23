"""The receipt: something Tevis said in an earlier video, with its date, then what the stock did after.

Every line comes from the transcript of a past rough cut and every price from Yahoo. Nothing here uses AI, and a call
that went wrong is listed the same way as one that went right.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import logging
import os
import re
import subprocess
import time
import urllib.request
from pathlib import Path
from typing import Any, Optional

import cc_motion as mot
from cc_config import APP_DIR
from cc_db import with_db

log = logging.getLogger("clipcutter")
CLIPS = APP_DIR / "receipts"
CLIP_SEC = 14.0
_CALL = re.compile(r"\b(buy|buying|bought|sell|selling|sold|trim\w*|add(?:ed|ing)?|hold(?:ing)?|own|target|undervalued|overvalued|mispric\w*|cheap|expensive|"
                   r"bullish|bearish|upside|downside|conviction|i think|i believe|i expect|my (?:base|bull|bear) case|going to|will be|worth)\b", re.I)
_MINE = re.compile(r"\b(i|i'm|i've|i'd|my|me)\b", re.I)
_prices: dict[str, tuple[float, Optional[dict]]] = {}


def _clean(ticker: Any) -> str:
    return re.sub(r"[^A-Z0-9.\-^]", "", str(ticker or "").upper())[:10]


def names_for(ticker: str) -> list[str]:
    """The ticker and the company names he says for it."""
    return [ticker.lower(), *[name for name, t in mot._COMPANY_TO_TICKER.items() if t == ticker]]


def daily(ticker: str) -> Optional[dict]:
    """Two years of daily closes, kept for ten minutes: {"name", "currency", "days": [(date, close)]}."""
    at, kept = _prices.get(ticker, (0.0, None))
    if kept and time.time() - at < 600:
        return kept
    req = urllib.request.Request(f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range=2y&interval=1d", headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            r = json.loads(resp.read().decode("utf-8"))["chart"]["result"][0]
        days = [(datetime.datetime.fromtimestamp(t, tz=datetime.timezone.utc).date().isoformat(), round(float(v), 2))
                for t, v in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]) if v is not None]
    except Exception as e:
        log.info("No prices for %s: %s", ticker, str(e)[:100])
        return None
    meta = r.get("meta") or {}
    out = {"name": meta.get("shortName") or meta.get("longName") or ticker, "currency": str(meta.get("currency") or "USD").upper(), "days": days}
    _prices[ticker] = (time.time(), out)
    return out


def since(ticker: str, day: str) -> Optional[dict]:
    """The closes from that day on. A call made on a weekend starts at the last close before it."""
    d = daily(_clean(ticker))
    if not d:
        return None
    before = [i for i, (when, _) in enumerate(d["days"]) if when <= day]
    days = d["days"][before[-1]:] if before else []
    if len(days) < 2:
        return None
    if len(days) > 60:
        days = [days[round(i * (len(days) - 1) / 59)] for i in range(60)]
    return {"pricePoints": [v for _, v in days], "priceDates": [day, *[when for when, _ in days[1:]]], "currency": d["currency"], "priceSource": "Yahoo Finance"}


def _sentences(units: list[dict]) -> list[dict]:
    """His kept lines joined into whole sentences: [{"uid", "start", "text"}]."""
    out, cur = [], None
    for u in units:
        text = re.sub(r"\s+(?=[,.%-]\S)", "", str(u.get("text") or "").strip())  # "76 ,000" and "closed -door"
        if not u.get("keep") or not text:
            continue
        if cur is None:
            cur = {"uid": u.get("uid"), "start": float(u.get("start") or 0.0), "text": text}
        else:
            cur["text"] += " " + text
        if re.search(r"[.!?][\"”']?$", text) or len(cur["text"]) > 260:
            out.append(cur)
            cur = None
    return out + ([cur] if cur else [])


def _jobs() -> list[dict]:
    with with_db() as conn:
        rows = conn.execute("SELECT id, video_filename, video_path, cfr_path, created_at, analysis_json FROM roughcut_jobs WHERE analysis_json LIKE '%\"units\"%' ORDER BY created_at DESC LIMIT 200").fetchall()
    out = []
    for r in rows:
        r = dict(r)
        try:
            r["units"] = json.loads(r.pop("analysis_json"))["units"]
        except (ValueError, KeyError, TypeError):
            continue
        out.append(r)
    return out


def search(ticker: str, words: str = "", limit: int = 40, jobs: Optional[list[dict]] = None) -> list[dict]:
    """His past lines about a stock, the likeliest calls first, each with what the stock has done since."""
    ticker = _clean(ticker)
    if not ticker:
        return []
    names, wanted, found = names_for(ticker), [w for w in re.findall(r"[a-z0-9$%.]+", words.lower()) if len(w) > 2], []
    about = re.compile(r"\b(" + "|".join(map(re.escape, names)) + r")\b", re.I)
    for job in _jobs() if jobs is None else jobs:
        title = Path(str(job.get("video_filename") or "")).stem
        whole = bool(about.search(title.replace("_", " ")))
        day = str(job.get("created_at") or "")[:10]
        for s in _sentences(job["units"]):
            named, text = bool(about.search(s["text"])), s["text"].lower()
            if not (named or whole) or not 5 <= len(text.split()) <= 60 or (wanted and not all(w in text for w in wanted)):
                continue
            calls = len({m.lower() for m in _CALL.findall(text)})
            if not calls and not wanted:
                continue
            found.append({"job_id": job["id"], "uid": s["uid"], "quote": s["text"], "video": re.sub(r"^\d+ - ", "", title), "date": day,
                          "score": 2 * min(calls, 3) + 3 * bool(_MINE.search(text)) + 2 * named + bool(re.search(r"\d", text))})
    found.sort(key=lambda f: (-f["score"], f["date"]))
    found = found[:limit]
    moves: dict[str, Optional[float]] = {}
    for f in found:
        if f["date"] not in moves:
            p = since(ticker, f["date"])
            moves[f["date"]] = round((p["pricePoints"][-1] / p["pricePoints"][0] - 1) * 100, 1) if p and p["pricePoints"][0] else None
        f["since"] = moves[f["date"]]
    return found


def cut_clip(video: str, start: float) -> str:
    """A small silent copy of that moment. Raises OSError when the recording can't be opened."""
    src = Path(video)
    with open(src, "rb") as f:  # says no here when macOS keeps the app out of that folder
        f.read(1)
    CLIPS.mkdir(parents=True, exist_ok=True)
    st = src.stat()
    out = CLIPS / f"clip_{hashlib.sha1(f'{src}|{st.st_size}|{start:.2f}'.encode()).hexdigest()[:12]}.mp4"
    if not out.is_file():
        part = out.with_name(out.stem + ".part.mp4")
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, start - 0.25):.3f}", "-i", str(src), "-t", str(CLIP_SEC), "-an",
                            "-vf", "scale=960:540:force_original_aspect_ratio=increase,crop=960:540,fps=30", "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p",
                            "-movflags", "+faststart", str(part)], capture_output=True, text=True, timeout=120)
        if r.returncode or not part.is_file() or part.stat().st_size < 2000:
            part.unlink(missing_ok=True)
            raise OSError((r.stderr or "nothing at that time in the video").strip()[-160:])
        part.replace(out)
    return str(out)


def _guarded(path: str) -> bool:
    """Folders macOS asks permission for. The app only opens these when Tevis picks the file himself."""
    return any(str(Path.home() / d) + os.sep in path for d in ("Downloads", "Desktop", "Documents"))


def use(ticker: str, job_id: str, uid: Any, video: str = "") -> dict:
    """Everything the graphic needs for one line: {"props", "clip": "ok" | "pick" | why not}."""
    ticker, job = _clean(ticker), next((j for j in _jobs() if j["id"] == job_id), None)
    line = next((s for s in _sentences(job["units"]) if s["uid"] == uid), None) if job else None
    if not line:
        raise ValueError("That line isn't in the video any more")
    day = str(job["created_at"])[:10]
    prices = since(ticker, day)
    if not prices:
        raise ValueError(f"There aren't two days of {ticker} prices since {day} yet")
    company = next((n.title() for n in names_for(ticker)[1:] if n != "nvda"), "") or (daily(ticker) or {}).get("name") or ticker
    props = {"quote": line["text"], "saidOn": day, "saidIn": Path(str(job["video_filename"])).stem, "ticker": ticker, "companyName": company, **prices}
    path = video or next((p for p in (job["cfr_path"], job["video_path"]) if p and not _guarded(p) and os.path.isfile(p)), "")
    if not path:
        return {"props": props, "clip": "pick"}
    try:
        props["clipPath"] = cut_clip(path, line["start"])
        props["clipUrl"] = f"/api/receipts/clip/{Path(props['clipPath']).name}"
        return {"props": props, "clip": "ok"}
    except (OSError, subprocess.SubprocessError) as e:
        log.info("No clip for the receipt: %s", e)
        shut = isinstance(e, (PermissionError, FileNotFoundError))
        return {"props": props, "clip": ("That video couldn't be opened." if shut else "That moment isn't in the video you chose. Check it's the right recording.")
                + " The receipt still works with your words and the date."}
