"""Everything Tevis needs to post a Short, made by itself the moment he approves it: a copy of the file
in Downloads, the titles and captions, and the words for X.

He posts the same Short on YouTube, Instagram and TikTok. X is different: it's where he shares his own
thinking, so the post there has to be worth reading without the video. It's written twice, from two sides,
and he picks. Only his Claude plan is used here, never a paid key.
"""

from __future__ import annotations

import re
import shutil
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import cc_factlock as factlock
import cc_live_shorts as live
import cc_names as names
import cc_producer as producer
import cc_short_rejects as rejects
import cc_shorts as sh
from cc_log import log
import cc_work

SIDES = {"take": "Your take", "question": "Open question"}
_two_at_once = threading.Semaphore(2)  # he may approve several in a row
_lock = threading.Lock()


# ---------- The file ----------

def save_copy(job: dict[str, Any]) -> Optional[Path]:
    """A copy in Downloads, where every upload window opens. None when macOS doesn't allow it."""
    src = Path(job["output_mp4_path"])
    dest = Path.home() / "Downloads" / src.name
    try:
        if dest.parent.is_dir():
            if dest.resolve() != src.resolve():
                shutil.copy2(src, dest)
            sh.POSTING.setdefault(job["id"], {})["copy"] = {"name": dest.name, "path": str(dest)}
            return dest
    except OSError as e:
        log.info("Short not copied to Downloads: %s", e)
    sh.POSTING.setdefault(job["id"], {})["copy"] = {"name": "", "path": ""}
    return None


# ---------- The words for X ----------

RULES = """HOW HE WRITES ON X
- He thinks carefully and sizes on purpose. Certain about what is true, open about when it plays out and how much. An educated friend thinking out loud, never a news anchor, a guru or a hype account.
- Vary the rhythm: a very short sentence next to a longer one that carries the argument. It should read like he typed it on his phone between meetings.
- Say cashtags for companies with a ticker ($NVDA). No hashtags. No links. No emojis. No disclaimers.
- Never use an em dash. Use a period or a comma.
- Never write: "Here's the thing", "Here's what", "The setup", "Meanwhile", "Translation:", "Let that sink in", "Nobody is talking about", "Calling it now", "Mark my words", "game changer", "It's not X, it's Y" more than once, lists of three for effect, or a punchy one-liner that only sounds clever.
- Never ask for anything: no "what do you think", "thoughts?", "agree?", "let me know", "follow", "subscribe", "watch".
- Never mention the video, the clip, the stream or the Short. The post stands on its own; the video just sits under it."""

CRAFT = """WHAT MAKES IT WORTH READING
- The first line is the strongest specific thing in it: a number, a contradiction or a clear claim, under 110 characters. It shows alone in the feed.
- One idea only. Don't summarize everything he said. Pick the part another investor would argue about.
- Go one step past the headline: how it works, what has to be true, what people keep tracking that stops mattering.
- Leave room for someone who knows the company well to add something real.
- 60 to 120 words, in short paragraphs with an empty line between them."""

FACTS = """FACTS
- Use only facts, numbers, names and dates that are in what he says. Never add your own, not even well-known ones.
- His verdict stays exactly as strong as he puts it. If he only raises a doubt, the post raises a doubt. Never turn it into buy, sell, "the better buy", a price direction or a prediction he doesn't make.
- Keep his caution: "in talks", "reportedly" and "I haven't seen evidence" stay that way.
- Never say or hint that he owns, bought, sold or plans to trade something unless he says so in his own words here."""

ASKS = {
    "take": "take: his view and the reasoning that gets him there, and the strongest point against it, worked into the reasoning in fresh words (never announced as 'the best argument against me', 'the counterargument' or 'the bear case'). It ends on a plain statement.",
    "question": "question: the thing he honestly can't answer yet, why it decides the case, what would settle it, and which way he leans if he says so. It ends on that question itself, specific enough that only someone who knows the company can answer it.",
}


def _voice_guide() -> str:
    try:
        return (producer.get_neon_dir() / "brand_engine" / "Tevis_Voice_Style.md").read_text(encoding="utf-8")[:5000]
    except OSError:
        return ""


def _prompt(job: dict[str, Any], sides: list[str], now: str = "", note: str = "") -> str:
    spec = job.get("spec") or {}
    guide = _voice_guide()
    change = ""
    if now:
        change = f"\nTHE POST AS IT IS NOW\n{now}\n\n" + (
            f"WHAT HE WANTS CHANGED (this comes before every rule about length or style; the facts rule still holds)\n{note}\n" if note
            else "He wants a clearly different one: another way in, not the same post in other words.\n")
    shape = "{" + ", ".join(f'"{s}": "the post"' for s in sides) + "}"
    return f"""You write for Tevis, an investor who runs Fundamentals of Investing (@FunOfInvesting). X is his main platform. It's where he shares his own thinking with other investors, and good posts there start a conversation. This post goes above a short video of him. Someone who never presses play should still get a thought worth arguing with.

Write {"it twice, as two different posts" if len(sides) > 1 else "one post"}:
{chr(10).join("- " + ASKS[s] for s in sides)}

{CRAFT}

{RULES}

{FACTS}
{change}
{f"HOW HE TALKS (his own guide, written for his videos){chr(10)}{guide}{chr(10)}" if guide else ""}
WHAT HE SAYS IN THE VIDEO
Title: {job.get("title") or ""}
Ticker: {job.get("ticker") or "none"}
His point: {spec.get("take_summary") or "(see below)"}
In his words:
{sh.short_spoken(job)[:6000]}

Answer with JSON only, in this shape: {shape}"""


def _tidy(text: str) -> str:
    text = re.sub(r"\s*\u2014\s*", ", ", str(text or "").strip())
    text = re.sub(r"(?<=\d)\u2013(?=\d)", "-", text)
    text = re.sub(r"(?:^|\s)#[A-Za-z]\w*", "", text)
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+\n", "\n", text)).strip()


def not_said(text: str, job: dict[str, Any]) -> list[str]:
    """Numbers in the post he doesn't say in the video. Shown to him as a hint; it never blocks anything."""
    evidence = factlock.read_evidence(sh.short_spoken(job))
    found = [str(n[3]) for n in factlock.read_numbers(text) if factlock.match_number(n, evidence) == "blocked"]
    # "those two uses" is read as a number too; only what's written in digits is worth pointing out
    return [f for f in dict.fromkeys(found) if re.search(rf"(?<![\d.,]){re.escape(f)}(?!\d)", text)]


def _ask_x(job: dict[str, Any], sides: list[str], now: str = "", note: str = "") -> dict[str, dict[str, Any]]:
    data, _model = live.plan_json(_prompt(job, sides, now, note), {"type": "object"}, timeout_sec=180)
    posts = {}
    for side in sides:
        text = names.fix_text(_tidy(data.get(side)), job.get("spec") or {}, job.get("title") or "", "")
        if text:
            posts[side] = {"text": text, "check": [n for n in not_said(text, job) if n not in note]}
    if not posts:
        raise RuntimeError("The AI's answer had no post in it.")
    return posts


def write_x(short_id: str, side: str = "", note: str = "") -> dict[str, Any]:
    """Both sides, or one of them again, with what he wants changed."""
    job = sh.get_short_job(short_id)
    if not job:
        raise FileNotFoundError("This Short is gone.")
    old = (job.get("packaging") or {}).get("x_post") or {}
    now = str((old.get(side) or {}).get("text") or "") if side else ""
    posts = _ask_x(job, [side] if side else list(SIDES), now, note.strip())
    changed = {**posts, "words": sh.said_key(job), "at": datetime.now().isoformat(timespec="seconds")}
    changed["edited"] = bool(side)  # one he had changed to his liking is kept, also when the Short is cut again
    return sh.merge_packaging(short_id, lambda p: {"x_post": {**(p.get("x_post") or {}), **changed}})


def edit_x(short_id: str, side: str, text: str) -> Optional[dict[str, Any]]:
    """His own words are never checked."""
    if side not in SIDES:
        raise ValueError("Unknown post.")
    return sh.merge_packaging(short_id, lambda p: {"x_post": {**(p.get("x_post") or {}), side: {"text": text.strip(), "check": []}, "edited": True}})


# ---------- All of it, by itself ----------

def _missing(job: dict[str, Any]) -> list[str]:
    """What still has to be written. Texts from before the Short was cut differently count as missing, unless he changed them himself."""
    p, key = job.get("packaging") or {}, sh.said_key(job)
    x = p.get("x_post") or {}
    old = {"texts": p.get("texts_for") not in (None, key) and not p.get("texts_edited"), "x": x.get("words") not in (None, key) and not x.get("edited")}
    return [part for part, there in (("texts", p.get("youtube_shorts")), ("x", any((x.get(s) or {}).get("text") for s in SIDES))) if not there or old[part]]


def start(short_id: str) -> bool:
    """Write whatever is missing, in the background. False when there is nothing to do."""
    job = sh.get_short_job(short_id)
    parts = _missing(job) if job else []
    if not parts:
        return False
    with _lock:
        mine = sh.POSTING.setdefault(short_id, {})
        if (mine.get("texts") or {}).get("state") == "writing":
            return True
        mine["texts"] = {"state": "writing", "why": ""}
    problems: list[str] = []

    def one(part: str) -> None:
        try:
            with cc_work.work("X post" if part == "x" else "Short texts", short_id):
                if part == "x":
                    write_x(short_id)
                else:
                    sh.generate_short_packaging(short_id, plan_only=True)
        except live.PlanAway as e:
            log.info("Short texts: plan away: %s", e)
            problems.append("Your Claude plan can't be used right now.")
        except Exception as e:  # whatever went wrong, he gets a button to try again
            log.warning("Short texts (%s) failed for %s: %s", part, short_id, e)
            problems.append("That didn't work.")

    def work() -> None:
        try:
            with _two_at_once:
                threads = [threading.Thread(target=one, args=(p,), daemon=True) for p in parts]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join()
        finally:
            sh.POSTING[short_id]["texts"] = {"state": "failed", "why": problems[0]} if problems else None

    threading.Thread(target=work, daemon=True, name=f"short-texts-{short_id[-4:]}").start()
    return True


def approve(short_id: str) -> Optional[dict[str, Any]]:
    """He said yes to the finished video."""
    job = sh.get_short_job(short_id)
    if not job:
        return None
    if job.get("status") != "ready" or not Path(job.get("output_mp4_path") or "/nothing").is_file():
        raise ValueError("The finished video can't be found. Make it again first.")
    sh.update_short_job(short_id, lifecycle_stage="scheduled")
    rejects.forget(short_id)
    save_copy(job)
    start(short_id)
    return sh.get_short_job(short_id)
