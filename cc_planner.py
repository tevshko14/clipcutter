"""ClipCutter Planner Studio — Analytics-Driven Weekly Calendar, Daily Market Brief & Video Ideas Engine.

Combines:
  1. Live Channel Analytics (`Production/_Analytics/youtube_analytics_latest.csv` + SQLite `producer_projects`)
     to track Tevis's 5–6 videos/week operating quota, Tier-1 Core cadence floors (SOFI, BMNR, NBIS),
     Tier-2 Validation tests (MU, ONDS, RKLB, NOW, TTWO), and Cold-Ticker Wrapper-Only guardrails.
  2. Daily Market News Desk Briefing: 1-click live generation via local Antigravity CLI (`agy`, $0 extra API)
     OR drag/drop import of an existing ChatGPT briefing PDF/text — complete with Catalyst Calendar,
     interactive On-Air Livestream Checklist, and printable Screen-2 PDF export.
  3. Analytics-Scored Video Ideas Queue: cross-references the daily brief against channel tier deficits
     and lets Tevis pin ideas to Prime Tentpole days (Tue/Thu/Sat/Sun) or send straight to Producer Studio.
"""

from __future__ import annotations

import csv
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import uuid
from collections import defaultdict
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from pathlib import Path
from statistics import mean, median
from typing import Any, Dict, List, Optional

from cc_config import classify_ticker_to_tier, get_content_tiers
from cc_db import planner_brief_update, row_to_dict, rows_to_list, with_db
from cc_log import log
import cc_producer as prod

# ---------- Taxonomy (Synced with brand_engine/analyze_channel.py) ----------

VIEW_SHIFT_DATE = datetime(2026, 8, 27)
TIER1_CORE = ["SOFI", "BMNR", "NBIS"]
TIER2_VALIDATION = ["MU", "ONDS", "RKLB", "NOW", "TTWO"]
TIER3_WRAPPERS = {"5 STOCKS", "MY BUYS", "MACRO NEWS", "OTHER", "PORTFOLIO", "MACRO"}
TIER4_CONDITIONAL = {"AMZN", "MSFT", "NVDA", "SPCX", "CRWV", "TSLA"}
TIER5_COLD = ["META", "RDDT", "AEHR", "AVGO", "VST", "UBER", "APP", "ANT", "10K CHALLENGE"]

PRIME_DAYS = {"Tue", "Thu", "Sat", "Sun"}

WEEKLY_QUOTA_TARGETS = [
    {"key": "tier1", "label": "Tier 1 Core", "tickers": "SOFI · BMNR · NBIS", "min": 2, "max": 3},
    {"key": "tier2", "label": "Tier 2 Validation", "tickers": "MU · ONDS · RKLB · NOW · TTWO", "min": 1, "max": 2},
    {"key": "tier3", "label": "Tier 3 Wrapper", "tickers": "5 STOCKS · MY BUYS · MACRO", "min": 1, "max": 1},
    {"key": "exploratory", "label": "Exploratory Lab", "tickers": "Max 1/wk R&D (IREN queued)", "min": 0, "max": 1},
]

# ---------- JSON Schema for `agy` Daily Brief + Analytics-Scored Ideas ----------

BRIEF_AND_IDEAS_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "brief_title": {"type": "string"},
        "brief_subtitle": {"type": "string"},
        "sections": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "items": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "num": {"type": "string"},
                                "headline": {"type": "string"},
                                "tickers": {"type": "array", "items": {"type": "string"}},
                                "bullets": {"type": "array", "items": {"type": "string"}},
                            },
                            "required": ["num", "headline", "tickers", "bullets"],
                        },
                    },
                },
                "required": ["name", "items"],
            },
        },
        "catalysts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "date": {"type": "string"},
                    "event": {"type": "string"},
                },
                "required": ["date", "event"],
            },
        },
        "on_air_checklist": {"type": "array", "items": {"type": "string"}},
        "ideas": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "ticker": {"type": "string"},
                    "tier": {"type": "string"},
                    "tier_bucket": {"type": "string"},
                    "priority": {"type": "string"},
                    "recommended_day": {"type": "string"},
                    "title": {"type": "string"},
                    "thumbnail_hook": {"type": "string"},
                    "why_now": {"type": "string"},
                    "guardrail": {"type": "string"},
                    "pitch_seed": {"type": "string"},
                },
                "required": [
                    "id",
                    "ticker",
                    "tier",
                    "tier_bucket",
                    "priority",
                    "recommended_day",
                    "title",
                    "thumbnail_hook",
                    "why_now",
                    "guardrail",
                    "pitch_seed",
                ],
            },
        },
    },
    "required": ["brief_title", "brief_subtitle", "sections", "catalysts", "on_air_checklist", "ideas"],
}

# ---------- Analytics Parsing Helpers ----------


def _parse_num(s: Optional[str]) -> Optional[float]:
    if s is None:
        return None
    s = s.strip().replace(",", "").replace("$", "").replace("%", "")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _parse_date(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    s = s.strip()
    for fmt in ("%b %d, %Y", "%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(s[:10])
    except Exception:
        return None


def classify_ticker_bucket(ticker: str, tiers: Optional[List[Dict[str, Any]]] = None) -> str:
    return classify_ticker_to_tier(ticker, tiers=tiers)["id"]


def _load_analytics_videos() -> List[Dict[str, Any]]:
    csv_path = prod.get_neon_dir() / "Production" / "_Analytics" / "youtube_analytics_latest.csv"
    if not csv_path.exists():
        return []
    out: List[Dict[str, Any]] = []
    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            vid = (r.get("Content") or "").strip()
            title = (r.get("Video title") or "").strip()
            vtype = (r.get("Type") or "").strip()
            if not vid or vid == "Content" or not title or vtype != "Video":
                continue
            dt = _parse_date(r.get("Video publish date"))
            if not dt:
                continue
            views = _parse_num(r.get("Views")) or 0.0
            subs = _parse_num(r.get("Subscribers")) or 0.0
            ctr = _parse_num(r.get("Impressions CTR (%)"))
            ticker = (r.get("Ticker") or "OTHER").strip().upper()
            out.append(
                {
                    "id": vid,
                    "title": title,
                    "ticker": ticker,
                    "date": dt,
                    "date_iso": dt.strftime("%Y-%m-%d"),
                    "views": views,
                    "subs": subs,
                    "subs_1k": (subs / views * 1000.0) if views > 0 else 0.0,
                    "ctr": ctr,
                }
            )
    out.sort(key=lambda x: x["date"], reverse=True)
    return out


def _score_video_verdict(views: float, ctr: Optional[float], subs_1k: float) -> str:
    c = ctr if ctr is not None else 0.0
    if views >= 15000 or (views >= 12500 and c >= 6.0):
        return "STRONG PASS"
    if views >= 12500 or (views >= 10000 and subs_1k >= 2.5):
        return "PASS"
    if views >= 7500:
        return "MIXED"
    return "BELOW"


def _norm_title_cmp(t: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", (t or "").lower())).strip()


def sync_experiment_tracker_from_csv(csv_videos: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Auto-match Published Test Log rows in `Experiment_Tracker.md` against
    `youtube_analytics_latest.csv` and backfill Views, CTR, Subs & Verdict."""
    videos = csv_videos if csv_videos is not None else _load_analytics_videos()
    tracker = prod.get_neon_dir() / "Production" / "_Analytics" / "Experiment_Tracker.md"
    if not tracker.exists() or not videos:
        return {"updated": 0, "matched": 0}

    raw_lines = tracker.read_text(encoding="utf-8").splitlines()
    out_lines: List[str] = []
    in_log = False
    updated = 0
    matched = 0

    for ln in raw_lines:
        if ln.strip().startswith("## 6."):
            in_log = True
            out_lines.append(ln)
            continue
        if in_log and ln.strip().startswith("## "):
            in_log = False

        if in_log and ln.strip().startswith("|"):
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            # Header / divider / example rows
            if (
                len(cells) >= 11
                and cells[0] not in ("Date", ":---", "---")
                and not cells[0].startswith("*")
                and not set(cells[0].replace("-", "").replace(":", "").strip()) == set()
            ):
                row_date = _parse_date(cells[0])
                row_ticker = cells[1].strip().upper()
                row_title_norm = _norm_title_cmp(cells[4])

                best_vid = None
                best_score = 0.0
                for v in videos:
                    t_sim = SequenceMatcher(None, row_title_norm, _norm_title_cmp(v["title"])).ratio() if row_title_norm else 0.0
                    same_ticker = (v["ticker"] == row_ticker) and bool(row_ticker)
                    day_diff = abs((v["date"] - row_date).days) if row_date else 999
                    score = 0.0
                    if t_sim >= 0.72:
                        score = t_sim + (0.2 if day_diff <= 3 else 0.0)
                    elif same_ticker and day_diff <= 2:
                        score = 0.65 + (0.2 * t_sim)
                    if score > best_score:
                        best_score = score
                        best_vid = v

                if best_vid is not None:
                    matched += 1
                    views_str = f"{int(round(best_vid['views'])):,}"
                    ctr_str = f"{best_vid['ctr']:.2f}%" if best_vid.get("ctr") is not None else "—"
                    subs_str = f"+{int(round(best_vid['subs']))}"
                    verdict = _score_video_verdict(
                        best_vid["views"], best_vid.get("ctr"), best_vid.get("subs_1k", 0.0)
                    )
                    if (cells[7], cells[8], cells[9], cells[10]) != (views_str, ctr_str, subs_str, verdict):
                        cells[7] = views_str
                        cells[8] = ctr_str
                        cells[9] = subs_str
                        cells[10] = verdict
                        updated += 1
                        ln = "| " + " | ".join(cells) + " |"

        out_lines.append(ln)

    if updated > 0:
        tmp_t = tracker.with_name(f".{tracker.name}.{uuid.uuid4().hex[:8]}.tmp")
        try:
            tmp_t.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
            os.replace(tmp_t, tracker)
        finally:
            tmp_t.unlink(missing_ok=True)
    return {"updated": updated, "matched": matched}


def refresh_analytics_csv(source_csv_path: str) -> Dict[str, Any]:
    """Copy a fresh YouTube Studio CSV into Production/_Analytics/, re-run analyze_channel.py,
    and auto-backfill `Experiment_Tracker.md` published rows."""
    src = Path(source_csv_path).expanduser().resolve()
    if not src.exists():
        raise FileNotFoundError(f"CSV not found: {source_csv_path}")
    # Read it before it replaces anything: YouTube's own export has no Ticker or Type, and the app can't use it without them.
    with open(src, newline="", encoding="utf-8-sig", errors="replace") as f:
        rows = csv.DictReader(f)
        missing = [c for c in ("Content", "Video title", "Ticker", "Type", "Video publish date", "Views") if c not in (rows.fieldnames or [])]
        usable = not missing and any((r.get("Type") or "").strip() == "Video" and _parse_date(r.get("Video publish date")) for r in rows)
    if missing:
        raise ValueError(f"That file has no {' or '.join(missing)} column. Your numbers stay as they were.")
    if not usable:
        raise ValueError("That file has no videos in it. Your numbers stay as they were.")
    neon = prod.get_neon_dir()
    dest = neon / "Production" / "_Analytics" / "youtube_analytics_latest.csv"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if src != dest:
        if dest.exists():
            shutil.copy2(dest, dest.with_name("youtube_analytics_previous.csv"))
        shutil.copy2(src, dest)
    analyzer = neon / "brand_engine" / "analyze_channel.py"
    if analyzer.exists():
        r = subprocess.run(
            ["python3", str(analyzer), "--csv", str(dest), "--out", str(dest.with_name("Monthly_Scorecard_LATEST.md"))],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if r.returncode != 0:
            log.warning("analyze_channel.py returned %d: %s", r.returncode, r.stderr)
    sync_res = sync_experiment_tracker_from_csv()
    dash = compute_channel_dashboard()
    dash["tracker_sync"] = sync_res
    return dash


def _monday_of_week(ref: datetime) -> datetime:
    d = ref.replace(hour=0, minute=0, second=0, microsecond=0)
    return d - timedelta(days=d.weekday())


def compute_channel_dashboard(week_offset: int = 0) -> Dict[str, Any]:
    """Compute live Weekly Quota progress, Tier-1 Core & Tier-2 Validation health,
    and the 7-day Mon–Sun Production Calendar merging CSV + Producer DB + Planner slots.
    """
    now = datetime.now()
    today_iso = now.strftime("%Y-%m-%d")
    monday = _monday_of_week(now) + timedelta(days=7 * week_offset)
    sunday = monday + timedelta(days=6)
    week_start_iso = monday.strftime("%Y-%m-%d")
    week_end_iso = sunday.strftime("%Y-%m-%d")

    csv_videos = _load_analytics_videos()
    # Merge recent Producer projects (in_progress or published) so live work immediately updates quotas & calendar
    prod_projects = prod.list_projects()

    # Build combined list of long-form uploads in last 30d (CSV + published/active Producer projects not yet in CSV)
    seen_pairs = {(v["ticker"], v["date_iso"]) for v in csv_videos}
    combined_recent: List[Dict[str, Any]] = list(csv_videos)
    for p in prod_projects:
        t = (p.get("ticker") or "").strip().upper()
        if not t or t == "NEW":
            continue
        date_src = p.get("published_at") or p.get("created_at") or today_iso
        dt = _parse_date(date_src) or now
        iso = dt.strftime("%Y-%m-%d")
        if p.get("status") == "published" and (t, iso) not in seen_pairs:
            seen_pairs.add((t, iso))
            combined_recent.append(
                {
                    "id": p["id"],
                    "title": p.get("title") or t,
                    "ticker": t,
                    "date": dt,
                    "date_iso": iso,
                    "views": 0.0,
                    "subs": 0.0,
                    "subs_1k": 0.0,
                    "ctr": None,
                    "from_producer": True,
                }
            )

    cutoff_30 = now - timedelta(days=30)
    cutoff_90 = max(VIEW_SHIFT_DATE, now - timedelta(days=90))

    content_tiers = get_content_tiers()
    tier1_def = next((t for t in content_tiers if t["id"] == "tier1"), content_tiers[0] if content_tiers else None)
    tier2_def = next(
        (t for t in content_tiers if t["id"] == "tier2"),
        content_tiers[1] if len(content_tiers) > 1 else None,
    )
    active_tier1_tickers = (tier1_def.get("tickers") if tier1_def else None) or TIER1_CORE
    active_tier2_tickers = (tier2_def.get("tickers") if tier2_def else None) or TIER2_VALIDATION

    # 1. Tier-1 Core Pillar Monitor
    core_status = []
    for t in active_tier1_tickers:
        t_all = [v for v in combined_recent if v["ticker"] == t]
        t_30 = [v for v in t_all if v["date"] >= cutoff_30]
        t_90_csv = [v for v in csv_videos if v["ticker"] == t and v["date"] >= cutoff_90]
        last_dt = max((v["date"] for v in t_all), default=None)
        days_since = max(0, (now - last_dt).days) if last_dt else 999
        avg_views = round(mean([v["views"] for v in t_90_csv])) if t_90_csv else 0
        ctrs = [v["ctr"] for v in t_90_csv if v["ctr"] is not None]
        avg_ctr = round(mean(ctrs), 2) if ctrs else 0.0
        cnt = len(t_30)
        if cnt < 3:
            state = "urgent" if days_since >= 20 else "below_floor"
            note = f"Need +{3 - cnt} in 30d"
        elif cnt >= 5:
            state = "ceiling"
            note = "At 5/30d cap"
        elif days_since < 5:
            state = "cooldown"
            note = f"Space {5 - days_since}d"
        else:
            state = "healthy"
            note = "Ready to film"
        core_status.append(
            {
                "ticker": t,
                "uploads_30d": cnt,
                "floor": 3,
                "ceiling": 5,
                "days_since": days_since,
                "avg_views_90d": avg_views,
                "avg_ctr_90d": avg_ctr,
                "state": state,
                "note": note,
            }
        )

    # 2. Tier-2 Validation Cohort (+ Stage-2 Graduation Progress toward Tier 1 Core)
    val_status = []
    for t in active_tier2_tickers:
        t_90 = [v for v in csv_videos if v["ticker"] == t and v["date"] >= cutoff_90]
        t_prod = [v for v in combined_recent if v["ticker"] == t and v.get("from_producer") and v["date"] >= cutoff_90]
        tests_done = len(t_90) + len(t_prod)
        last_dt = max((v["date"] for v in (t_90 + t_prod)), default=None)
        days_since = max(0, (now - last_dt).days) if last_dt else 999
        views_list = [v["views"] for v in t_90]
        avg_views = round(mean(views_list)) if views_list else 0
        med_views = round(median(views_list)) if views_list else 0
        above_p50 = sum(1 for vw in views_list if vw >= 12500)
        avg_s1k = round(mean([v["subs_1k"] for v in t_90]), 2) if t_90 else 0.0
        ctrs = [v["ctr"] for v in t_90 if v["ctr"] is not None]
        avg_ctr = round(mean(ctrs), 2) if ctrs else 0.0
        meets_views = med_views >= 15000
        meets_ctr = avg_ctr >= 6.0
        meets_subs = avg_s1k >= 2.0
        grad_ready = tests_done >= 4 and meets_views and meets_ctr and meets_subs and above_p50 >= 3
        val_status.append(
            {
                "ticker": t,
                "tests_done": tests_done,
                "tests_needed": max(0, 4 - tests_done),
                "progress_pct": min(100, int(round((tests_done / 4.0) * 100))),
                "days_since": days_since,
                "avg_views": avg_views,
                "median_views": med_views,
                "above_p50": above_p50,
                "avg_ctr": avg_ctr,
                "subs_1k": avg_s1k,
                "meets_views": meets_views,
                "meets_ctr": meets_ctr,
                "meets_subs": meets_subs,
                "graduation_ready": grad_ready,
                "ready": days_since >= 10 and tests_done < 4,
            }
        )
    val_status.sort(key=lambda x: (-x["tests_done"], -x["subs_1k"], -x["days_since"]))

    # 3. Planner Slots for this week (+ all linked producer IDs so moved projects never duplicate)
    with with_db() as conn:
        slots = rows_to_list(
            conn.execute(
                "SELECT * FROM planner_slots WHERE day_iso >= ? AND day_iso <= ? ORDER BY day_iso, created_at",
                (week_start_iso, week_end_iso),
            ).fetchall()
        )
        linked_prod_ids = {
            r["producer_project_id"]
            for r in conn.execute(
                "SELECT producer_project_id FROM planner_slots WHERE producer_project_id != ''"
            ).fetchall()
        }

    # 4. Build 7-Day Calendar & Weekly Quota Counts
    days = []
    bucket_done = defaultdict(int)
    bucket_planned = defaultdict(int)

    for offset in range(7):
        d = monday + timedelta(days=offset)
        iso = d.strftime("%Y-%m-%d")
        dow = d.strftime("%a")
        items: List[Dict[str, Any]] = []

        # CSV videos published on this day
        for v in csv_videos:
            if v["date_iso"] == iso:
                b = classify_ticker_bucket(v["ticker"], tiers=content_tiers)
                bucket_done[b] += 1
                items.append(
                    {
                        "kind": "published_csv",
                        "id": v["id"],
                        "ticker": v["ticker"],
                        "title": v["title"],
                        "status": "done",
                        "bucket": b,
                    }
                )

        # Producer projects on this day (not already in CSV or linked via slot)
        for p in prod_projects:
            p_iso = (_parse_date(p.get("published_at") or p.get("created_at") or "") or now).strftime("%Y-%m-%d")
            if p_iso != iso or p["id"] in linked_prod_ids:
                continue
            t = (p.get("ticker") or "VIDEO").upper()
            if any(it["ticker"] == t and it["kind"] == "published_csv" for it in items):
                continue
            b = classify_ticker_bucket(t, tiers=content_tiers)
            if p.get("status") == "published":
                bucket_done[b] += 1
            else:
                bucket_planned[b] += 1
            items.append(
                {
                    "kind": "producer",
                    "id": p["id"],
                    "producer_project_id": p["id"],
                    "ticker": t,
                    "title": p.get("title") or t,
                    "status": "done" if p.get("status") == "published" else "in_progress",
                    "bucket": b,
                }
            )

        # Planned calendar checklist slots
        for s in slots:
            if s["day_iso"] != iso:
                continue
            b = classify_ticker_bucket(s.get("ticker") or s.get("tier") or "", tiers=content_tiers)
            if s.get("status") == "done":
                bucket_done[b] += 1
            else:
                bucket_planned[b] += 1
            items.append(
                {
                    "kind": "slot",
                    "id": s["id"],
                    "producer_project_id": s.get("producer_project_id") or "",
                    "ticker": (s.get("ticker") or "").upper(),
                    "tier": s.get("tier") or "",
                    "title": s.get("title") or s.get("ticker") or "Planned Video",
                    "status": s.get("status") or "planned",
                    "bucket": b,
                    "notes": s.get("notes") or "",
                }
            )

        days.append(
            {
                "date_iso": iso,
                "dow": dow,
                "label": d.strftime("%b %d").replace(" 0", " "),
                "is_today": iso == today_iso,
                "is_prime": dow in PRIME_DAYS,
                "items": items,
            }
        )

    quotas = []
    total_done = 0
    total_planned = 0
    for t_def in content_tiers:
        k = t_def["id"]
        done_c = bucket_done[k]
        plan_c = bucket_planned[k]
        total_done += done_c
        total_planned += plan_c
        wt = int(t_def.get("weekly_target") or 0)
        quotas.append(
            {
                "key": k,
                "label": t_def["name"],
                "color": t_def.get("color", "slate"),
                "tickers": " · ".join(t_def.get("tickers") or []) or ("Any unlisted ticker" if t_def.get("is_catchall") else "—"),
                "ticker_list": list(t_def.get("tickers") or []),
                "is_catchall": bool(t_def.get("is_catchall")),
                "min": max(0, wt - 1) if wt >= 2 else wt,
                "max": wt,
                "weekly_target": wt,
                "monthly_target": wt * 4,
                "done": done_c,
                "planned": plan_c,
                "total": done_c + plan_c,
                "met": done_c >= wt if wt > 0 else True,
            }
        )

    csv_path = prod.get_neon_dir() / "Production" / "_Analytics" / "youtube_analytics_latest.csv"
    csv_latest = csv_videos[0]["date_iso"] if csv_videos else ""

    # 5. Weekly Post-Mortem & Recent Scorecard (last 14 days vs 90-day baseline)
    v_90 = [v for v in csv_videos if v["date"] >= cutoff_90]
    ch_med_views = round(median([v["views"] for v in v_90])) if v_90 else 12500
    ctrs_90 = [v["ctr"] for v in v_90 if v["ctr"] is not None]
    ch_avg_ctr = round(mean(ctrs_90), 2) if ctrs_90 else 6.0

    cutoff_14 = now - timedelta(days=14)
    v_14 = [v for v in csv_videos if v["date"] >= cutoff_14]
    if not v_14:
        v_14 = csv_videos[:6]  # fallback to latest 6 if CSV is >14d old
    recent_med = round(median([v["views"] for v in v_14])) if v_14 else 0
    recent_ctrs = [v["ctr"] for v in v_14 if v["ctr"] is not None]
    recent_ctr = round(mean(recent_ctrs), 2) if recent_ctrs else 0.0

    def _pack_vid(v: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id": v["id"],
            "ticker": v["ticker"],
            "title": v["title"],
            "date_iso": v["date_iso"],
            "views": int(round(v["views"])),
            "ctr": round(v["ctr"], 2) if v.get("ctr") is not None else None,
            "subs": int(round(v["subs"])),
            "subs_1k": round(v["subs_1k"], 2),
            "verdict": _score_video_verdict(v["views"], v.get("ctr"), v.get("subs_1k", 0.0)),
        }

    top_winner = _pack_vid(max(v_14, key=lambda x: x["views"])) if v_14 else None
    low_cand = min(v_14, key=lambda x: x["views"]) if len(v_14) >= 2 else None
    biggest_miss = _pack_vid(low_cand) if (low_cand and low_cand["views"] < 10000) else None
    recent_scorecard = [_pack_vid(v) for v in csv_videos[:8]]

    post_mortem = {
        "channel_median_views": ch_med_views,
        "channel_avg_ctr": ch_avg_ctr,
        "recent_count": len(v_14),
        "recent_median_views": recent_med,
        "recent_avg_ctr": recent_ctr,
        "top_winner": top_winner,
        "biggest_miss": biggest_miss,
        "recent_videos": recent_scorecard,
    }

    return {
        "week_start": week_start_iso,
        "week_end": week_end_iso,
        "week_label": f"{monday.strftime('%b %d').replace(' 0', ' ')} – {sunday.strftime('%b %d, %Y').replace(' 0', ' ')}",
        "today_iso": today_iso,
        "csv_exists": csv_path.exists(),
        "csv_latest_date": csv_latest,
        "weekly_total_done": total_done,
        "weekly_total_planned": total_planned,
        "weekly_target_label": f"{sum(int(t.get('weekly_target') or 0) for t in content_tiers)} videos / week",
        "content_tiers": content_tiers,
        "quotas": quotas,
        "core_pillars": core_status,
        "validation_cohort": val_status,
        "cold_tickers": TIER5_COLD,
        "calendar_days": days,
        "post_mortem": post_mortem,
    }


# ---------- Brief Serialization & PDF Renderer ----------


def _serialize_brief(row: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not row:
        return None
    b = dict(row)
    for col, default in (
        ("brief_json", {}),
        ("ideas_json", []),
        ("checked_on_air_json", []),
    ):
        raw = b.pop(col, "")
        short = col[:-5]
        try:
            b[short] = json.loads(raw) if raw else default
        except Exception:
            b[short] = default
    return b


def list_briefs(limit: int = 12) -> List[Dict[str, Any]]:
    with with_db() as conn:
        rows = rows_to_list(
            conn.execute(
                "SELECT id, brief_date, source, title, status, status_message, error_text, pdf_path, created_at "
                "FROM planner_briefs ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        )
    return rows


def get_brief(brief_id: str) -> Optional[Dict[str, Any]]:
    with with_db() as conn:
        row = row_to_dict(conn.execute("SELECT * FROM planner_briefs WHERE id = ?", (brief_id,)).fetchone())
    return _serialize_brief(row)


def get_latest_brief() -> Optional[Dict[str, Any]]:
    with with_db() as conn:
        row = row_to_dict(
            conn.execute("SELECT * FROM planner_briefs ORDER BY created_at DESC LIMIT 1").fetchone()
        )
    return _serialize_brief(row)


def render_brief_pdf(brief_data: Dict[str, Any], brief_date: str) -> Path:
    """Render a clean printable Market News Desk PDF (matching Tevis's livestream brief style)."""
    out_dir = prod.get_neon_dir() / "Production" / "_Briefs"
    out_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = out_dir / f"{brief_date}_Market_Brief.pdf"

    sec_html = []
    for sec in brief_data.get("sections") or []:
        items_html = []
        for it in sec.get("items") or []:
            tickers_str = " · ".join(html.escape(t) for t in (it.get("tickers") or []))
            bullets_html = "".join(f"<li>{html.escape(b)}</li>" for b in (it.get("bullets") or []))
            items_html.append(
                f"""<div class="item">
                  <div class="item-head">{html.escape(it.get('num', ''))} / {html.escape(it.get('headline', ''))}</div>
                  {f'<div class="item-tickers">{tickers_str}</div>' if tickers_str else ''}
                  <ul>{bullets_html}</ul>
                </div>"""
            )
        sec_html.append(f'<div class="section"><h2>{html.escape(sec.get("name", ""))}</h2>{"".join(items_html)}</div>')

    cat_rows = "".join(
        f"<tr><td class='cat-date'>{html.escape(c.get('date', ''))}</td><td>{html.escape(c.get('event', ''))}</td></tr>"
        for c in (brief_data.get("catalysts") or [])
    )
    on_air_html = "".join(
        f"<li>&#9724; {html.escape(x)}</li>" for x in (brief_data.get("on_air_checklist") or [])
    )

    doc_html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<style>
  @page {{ size: letter; margin: 0.6in 0.65in; }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Helvetica Neue", Arial, sans-serif; color: #111827; font-size: 10.5pt; line-height: 1.45; }}
  h1 {{ font-size: 22pt; margin: 0 0 4px; letter-spacing: -0.02em; color: #0F172A; }}
  .sub {{ font-size: 9.5pt; font-weight: 700; color: #0E7490; letter-spacing: 0.06em; text-transform: uppercase; margin-bottom: 14px; }}
  h2 {{ font-size: 14pt; color: #0F172A; margin: 18px 0 8px; padding-bottom: 4px; border-bottom: 1.5px solid #E2E8F0; }}
  .item {{ margin-bottom: 11px; page-break-inside: avoid; }}
  .item-head {{ font-size: 11.5pt; font-weight: 700; color: #0F172A; }}
  .item-tickers {{ font-size: 8.5pt; font-weight: 700; color: #0E7490; letter-spacing: 0.05em; margin: 1px 0 4px; }}
  ul {{ margin: 4px 0 0 18px; padding: 0; }}
  li {{ margin-bottom: 3px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 9.5pt; }}
  th, td {{ text-align: left; padding: 6px 8px; border-bottom: 1px solid #E2E8F0; }}
  th {{ background: #F1F5F9; font-weight: 700; color: #334155; }}
  .cat-date {{ font-weight: 700; width: 95px; color: #0F172A; }}
  .on-air {{ list-style: none; margin: 8px 0 0; padding: 0; columns: 2; column-gap: 24px; }}
  .on-air li {{ margin-bottom: 5px; font-weight: 500; }}
</style>
</head>
<body>
  <h1>{html.escape(brief_data.get('brief_title') or 'Market close | News desk')}</h1>
  <div class="sub">{html.escape(brief_data.get('brief_subtitle') or brief_date)}</div>
  {"".join(sec_html)}
  <h2>Catalyst calendar &amp; running order</h2>
  <table><thead><tr><th>Date</th><th>Event / tickers</th></tr></thead><tbody>{cat_rows}</tbody></table>
  <h2>On-air checklist</h2>
  <ul class="on-air">{on_air_html}</ul>
</body>
</html>"""

    return html_to_pdf(doc_html, pdf_path) or Path("")


def html_to_pdf(doc_html: str, pdf_path: Path) -> Optional[Path]:
    """Print a page to a letter-size PDF. None when the printing failed."""
    py = prod.find_brand_engine_python()
    html_fd, html_path = tempfile.mkstemp(prefix="cc_brief_", suffix=".html")
    try:
        with open(html_fd, "w", encoding="utf-8") as f:
            f.write(doc_html)
        script = (
            "import sys; from playwright.sync_api import sync_playwright; "
            "p_in, p_out = sys.argv[1], sys.argv[2]; "
            "pw = sync_playwright().start(); b = pw.chromium.launch(); "
            "pg = b.new_page(); pg.goto('file://' + p_in, wait_until='load'); "
            "pg.pdf(path=p_out, format='Letter', print_background=True); "
            "b.close(); pw.stop()"
        )
        r = subprocess.run([py, "-c", script, html_path, str(pdf_path)], capture_output=True, text=True, timeout=45)
        if r.returncode != 0:
            log.warning("Brief PDF render warning: %s", r.stderr)
            return None
        return pdf_path
    finally:
        try:
            Path(html_path).unlink(missing_ok=True)
        except OSError:
            pass


# ---------- Antigravity Prompt Builders & Workers ----------


def _dashboard_context_summary(dash: Dict[str, Any]) -> str:
    core_lines = [
        f"- {c['ticker']}: {c['uploads_30d']}/30d (floor 3, cap 5), {c['days_since']}d since last, {c['avg_views_90d']:,} avg views, state={c['state']} ({c['note']})"
        for c in dash["core_pillars"]
    ]
    val_lines = [
        f"- {v['ticker']}: {v['tests_done']}/4 tests, {v['days_since']}d since last, {v['avg_views']:,} avg views, {v['subs_1k']} subs/1k"
        for v in dash["validation_cohort"]
    ]
    return (
        f"Today: {dash['today_iso']} · Week: {dash['week_label']}\n"
        f"Prime Release Days (+106.5% lift): Tue, Thu, Sat, Sun\n"
        f"TIER 1 CORE PILLARS (Target 2-3/wk):\n" + "\n".join(core_lines) + "\n"
        f"TIER 2 VALIDATION QUEUE (Target 1-2/wk):\n" + "\n".join(val_lines) + "\n"
        f"TIER 3 WRAPPERS (Target 1/wk): 5 STOCKS, MY BUYS, MACRO DEADLINE\n"
        f"TIER 4 CONDITIONAL MEGA-CAP (solo ONLY on systemic threat/deadline/personal trade): AMZN, MSFT, NVDA, SPCX, CRWV, TSLA\n"
        f"TIER 5 COLD / WRAPPER-ONLY (NEVER pitch solo — wrap inside Tier 3!): {', '.join(dash['cold_tickers'])}"
    )


def start_brief_and_ideas_worker(
    brief_id: str,
    mode: str = "live",
    imported_text: str = "",
    extra_watchlist: str = "",
) -> None:
    def _run():
        try:
            dash = compute_channel_dashboard()
            today_str = datetime.now().strftime("%A, %B %d, %Y / %I:%M %p ET").upper()
            ctx = _dashboard_context_summary(dash)

            if mode == "import" and imported_text.strip():
                planner_brief_update(
                    brief_id,
                    status="generating",
                    status_message="Parsing briefing & scoring video ideas against your 5-Tier analytics…",
                )
                prompt = (
                    "You are Tevis's Fundamentals of Investing Channel Planner & Market News Desk Editor.\n"
                    "Parse the supplied Market Briefing into structured JSON AND generate 5–6 high-ROI recorded "
                    "YouTube video ideas cross-referenced against Tevis's live 5-Tier Channel Analytics below.\n\n"
                    f"LIVE CHANNEL ANALYTICS & QUOTA GAPS:\n{ctx}\n\n"
                    "IMPORTED BRIEFING TEXT:\n"
                    f"\"\"\"\n{imported_text[:18000]}\n\"\"\"\n\n"
                    "RULES FOR IDEAS:\n"
                    "1. Prioritize overdue Tier-1 Core pillars (e.g., SOFI if below floor, NBIS/BMNR when news hits or spacing >=5d) "
                    "and ready Tier-2 Validation tests (e.g., MU, ONDS, RKLB, NOW, TTWO).\n"
                    "2. Never pitch a Tier-5 Cold ticker (META, AVGO, ANT, RDDT, UBER, APP, VST, AEHR) as a solo video — "
                    "bundle those into a Tier-3 Wrapper idea (5 STOCKS / MY BUYS / MACRO) and note the cold-list guardrail.\n"
                    "3. Only pitch a Tier-4 Mega-Cap (NVDA, AMZN, MSFT, TSLA, SPCX, CRWV) solo if there is a hard deadline or systemic threat.\n"
                    "4. Keep all titles declarative open-loop (no passive 'Should You Buy?' questions, max 2-3 ALL-CAPS words), "
                    "each with a complementary 2-4 word thumbnail_hook, recommended Prime release day (Tue/Thu/Sat/Sun), "
                    "sharp `why_now` tying brief news + analytics signal, and a ready-to-paste `pitch_seed` paragraph for Producer Studio.\n"
                    "Return ONLY valid JSON matching the required schema."
                )
            else:
                planner_brief_update(
                    brief_id,
                    status="generating",
                    status_message="Antigravity scanning today's market news, filings & scoring video ideas…",
                )
                extra_line = f"\nExtra tickers/topics requested today: {extra_watchlist.strip()}\n" if extra_watchlist.strip() else ""
                prompt = (
                    "You are Tevis's Fundamentals of Investing Market News Desk & Channel Planner.\n"
                    f"Date/Time: {today_str}\n"
                    "Use web search to build today's concise, accurate Market Briefing (for Tevis's daily 2:30 PM livestream) "
                    "AND 5–6 analytics-scored recorded video ideas.\n\n"
                    f"LIVE CHANNEL ANALYTICS & QUOTA GAPS:\n{ctx}\n"
                    f"{extra_line}\n"
                    "BRIEF STRUCTURE (3 clean sections, 10–15 numbered items total, 2 crisp bullets per item):\n"
                    "- Section 1: `Market & Macro` (SPY/QQQ/yields, Fed/Jobs/macro catalysts, major moves)\n"
                    "- Section 2: `AI Infrastructure & Big Tech` (NBIS, NVDA, MU, CRWV, AMZN, MSFT, GOOGL, TSLA/SPCX, memory/AI deals)\n"
                    "- Section 3: `Fintech, Crypto & Core Watchlist` (SOFI, BMNR, ETH/BTC, ONDS, RKLB, HOOD/COIN/fintech)\n"
                    "- `catalysts`: 5–7 upcoming dates (earnings, Fed, jobs, hearings, deadlines)\n"
                    "- `on_air_checklist`: 8–10 crisp livestream talking points\n\n"
                    "VIDEO IDEAS RULES (5–6 ideas):\n"
                    "1. Cross-reference today's news against overdue Tier-1 Core pillars (SOFI, BMNR, NBIS) and ready Tier-2 Validation tests (MU, ONDS, RKLB, NOW, TTWO).\n"
                    "2. Include at least 1 overdue Core pillar idea even if today's news is quiet on it (valuation/setup angle).\n"
                    "3. Enforce Tier-5 Cold Guardrail: wrap META/AVGO/ANT/RDDT/UBER/APP/VST into a Tier-3 Wrapper idea instead of solo.\n"
                    "4. Declarative open-loop titles (max 2-3 ALL-CAPS words, avoid '?'), complementary 2-4 word thumbnail hooks, "
                    "recommended Prime release day (Tue/Thu/Sat/Sun), sharp `why_now`, and rich `pitch_seed` ready for 1-click Producer Studio handoff.\n"
                    "Return ONLY valid JSON matching the required schema."
                )

            _, data = prod.call_agy(prompt, BRIEF_AND_IDEAS_SCHEMA, timeout_sec=360)

            brief_date = datetime.now().strftime("%Y-%m-%d")
            brief_obj = {
                "brief_title": data.get("brief_title") or "Market close | News desk",
                "brief_subtitle": data.get("brief_subtitle") or today_str,
                "sections": data.get("sections") or [],
                "catalysts": data.get("catalysts") or [],
                "on_air_checklist": data.get("on_air_checklist") or [],
            }
            ideas = data.get("ideas") or []

            planner_brief_update(
                brief_id,
                status_message="Rendering printable Market News Desk PDF…",
            )
            pdf_path = render_brief_pdf(brief_obj, brief_date)

            planner_brief_update(
                brief_id,
                title=brief_obj["brief_title"],
                status="ready",
                status_message=f"Brief ready · {len(ideas)} analytics-scored video ideas generated",
                error_text="",
                brief_json=json.dumps(brief_obj),
                ideas_json=json.dumps(ideas),
                pdf_path=str(pdf_path) if pdf_path and str(pdf_path) else "",
            )
        except Exception as e:
            log.exception("Planner brief/ideas generation failed: %s", e)
            planner_brief_update(
                brief_id,
                status="error",
                error_text=str(e)[:600],
                status_message="Brief generation failed",
            )

    threading.Thread(target=_run, daemon=True).start()


# ---------- Calendar Slot Management ----------


def create_slot(
    day_iso: str,
    ticker: str,
    tier: str,
    title: str,
    notes: str = "",
    producer_project_id: str = "",
    status: str = "planned",
) -> Dict[str, Any]:
    dt = _parse_date(day_iso) or datetime.now()
    week_start = _monday_of_week(dt).strftime("%Y-%m-%d")
    sid = uuid.uuid4().hex[:12]
    with with_db() as conn:
        conn.execute(
            "INSERT INTO planner_slots (id, week_start, day_iso, ticker, tier, title, status, producer_project_id, notes) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (sid, week_start, dt.strftime("%Y-%m-%d"), ticker.upper()[:18], tier, title, status, producer_project_id, notes),
        )
        conn.commit()
        row = row_to_dict(conn.execute("SELECT * FROM planner_slots WHERE id = ?", (sid,)).fetchone())
    return row or {}


def update_slot(slot_id: str, **fields) -> Optional[Dict[str, Any]]:
    allowed = {"day_iso", "ticker", "tier", "title", "status", "producer_project_id", "notes"}
    clean = {k: v for k, v in fields.items() if k in allowed}
    if not clean:
        return None
    if "day_iso" in clean:
        dt = _parse_date(clean["day_iso"])
        if dt:
            clean["day_iso"] = dt.strftime("%Y-%m-%d")
            clean["week_start"] = _monday_of_week(dt).strftime("%Y-%m-%d")
    with with_db() as conn:
        cols = ", ".join(f"{k} = ?" for k in clean.keys())
        conn.execute(f"UPDATE planner_slots SET {cols} WHERE id = ?", list(clean.values()) + [slot_id])
        conn.commit()
        row = row_to_dict(conn.execute("SELECT * FROM planner_slots WHERE id = ?", (slot_id,)).fetchone())
    return row


def delete_slot(slot_id: str) -> None:
    with with_db() as conn:
        conn.execute("DELETE FROM planner_slots WHERE id = ?", (slot_id,))
        conn.commit()


def move_producer_project_to_day(project_id: str, day_iso: str) -> Dict[str, Any]:
    """Move an active/published Producer project onto a specific calendar day by upserting its linked planner_slot."""
    dt = _parse_date(day_iso) or datetime.now()
    norm_day = dt.strftime("%Y-%m-%d")
    week_start = _monday_of_week(dt).strftime("%Y-%m-%d")

    with with_db() as conn:
        existing = row_to_dict(
            conn.execute(
                "SELECT * FROM planner_slots WHERE producer_project_id = ? LIMIT 1",
                (project_id,),
            ).fetchone()
        )
        if existing:
            conn.execute(
                "UPDATE planner_slots SET day_iso = ?, week_start = ? WHERE id = ?",
                (norm_day, week_start, existing["id"]),
            )
            conn.commit()
            return row_to_dict(conn.execute("SELECT * FROM planner_slots WHERE id = ?", (existing["id"],)).fetchone()) or {}

    proj = prod.get_project(project_id)
    if not proj:
        raise ValueError("Producer project not found")

    tk = (proj.get("ticker") or "VIDEO").upper()
    tier = (proj.get("continuity") or {}).get("growth_tier") or "Tier 1 Core"
    status = "done" if proj.get("status") == "published" else "in_progress"
    return create_slot(
        day_iso=norm_day,
        ticker=tk,
        tier=tier[:28],
        title=proj.get("title") or tk,
        notes=proj.get("pitch_text") or "",
        producer_project_id=project_id,
        status=status,
    )
