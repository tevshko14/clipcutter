"""SQLite database layer for ClipCutter.

Schema + migrations + small row-mapping helpers + domain-specific DB helpers
(session_output_dir, snipcut_update). All callers open a connection via
get_db() and close it themselves.
"""

import re
import sqlite3
import json
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

from cc_config import APP_DIR, DB_PATH, DESKTOP_OUTPUT_DIR, OUTPUT_DIR


def get_db():
    """Open a new connection with FK enforcement and Row factory.
    Caller is responsible for closing it (or use with_db() context manager)."""
    conn = sqlite3.connect(str(DB_PATH), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def with_db():
    """Context manager that yields a connection and guarantees close()."""
    conn = get_db()
    try:
        yield conn
    finally:
        conn.close()


def row_to_dict(row):
    """Convert a sqlite3.Row (or None) to a plain dict."""
    if row is None:
        return None
    return dict(row)


def rows_to_list(rows):
    return [dict(r) for r in rows]


def safe_json(raw, fallback):
    """What a text column holds, or `fallback` when it's empty or broken."""
    if isinstance(raw, (dict, list)):
        return raw
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except Exception:
        return fallback


def init_db():
    """Create tables and set persistent PRAGMAs. Idempotent."""
    conn = get_db()
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY,
            youtube_url TEXT NOT NULL,
            video_title TEXT DEFAULT '',
            gather_phase TEXT DEFAULT '',
            stream_captions TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS clips (
            id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL REFERENCES sessions(id),
            note TEXT DEFAULT '',
            center_seconds INTEGER DEFAULT 0,
            window_seconds INTEGER DEFAULT 300,
            start_seconds INTEGER DEFAULT 0,
            end_seconds INTEGER DEFAULT 0,
            status TEXT DEFAULT 'queued',
            error_text TEXT DEFAULT '',
            raw_file TEXT DEFAULT '',
            transcript_json TEXT DEFAULT '',
            ai_suggestion_start REAL,
            ai_suggestion_end REAL,
            ai_reasoning TEXT DEFAULT '',
            final_start REAL,
            final_end REAL,
            export_file TEXT DEFAULT '',
            suggestion_id TEXT DEFAULT '',
            trimmed_transcript TEXT DEFAULT '',
            generated_title TEXT DEFAULT '',
            generated_description TEXT DEFAULT '',
            posted INTEGER DEFAULT 0,
            rejected INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS suggestions (
            id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL REFERENCES sessions(id),
            sort_order INTEGER DEFAULT 0,
            timestamp_seconds INTEGER DEFAULT 0,
            suggested_title TEXT DEFAULT '',
            reasoning TEXT DEFAULT '',
            confidence TEXT DEFAULT 'high',
            selected INTEGER DEFAULT 1,
            source TEXT DEFAULT 'ai',
            note TEXT DEFAULT '',
            window_seconds INTEGER DEFAULT 300,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    """)
    conn.commit()

    # SnipCut jobs table
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS snipcut_jobs (
            id TEXT PRIMARY KEY,
            input_path TEXT NOT NULL,
            input_filename TEXT DEFAULT '',
            status TEXT DEFAULT 'queued',
            error_text TEXT DEFAULT '',
            duration_seconds REAL DEFAULT 0,
            is_vfr INTEGER DEFAULT 0,
            width INTEGER DEFAULT 0,
            height INTEGER DEFAULT 0,
            cfr_output_path TEXT DEFAULT '',
            cfr_progress REAL DEFAULT 0,
            transcribe_progress REAL DEFAULT 0,
            transcript_json TEXT DEFAULT '',
            silence_gaps_json TEXT DEFAULT '',
            cuts_json TEXT DEFAULT '',
            analysis_reasoning TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    """)
    conn.commit()

    # Migrations — run AFTER all CREATEs so a brand-new DB doesn't hit
    # 'no such table'. Each is wrapped so re-running is a no-op.
    # Columns from deleted features (edl_path, markers_path, refined_*, mode,
    # resolve_status) are intentionally NOT dropped: SQLite can't drop columns
    # cleanly, and leaving them harmless avoids a destructive migration.
    for migration in [
        "ALTER TABLE clips ADD COLUMN generated_title TEXT DEFAULT ''",
        "ALTER TABLE clips ADD COLUMN generated_description TEXT DEFAULT ''",
        "ALTER TABLE clips ADD COLUMN posted INTEGER DEFAULT 0",
        "ALTER TABLE clips ADD COLUMN rejected INTEGER DEFAULT 0",
        "ALTER TABLE clips ADD COLUMN suggestion_id TEXT DEFAULT ''",
        "ALTER TABLE clips ADD COLUMN trimmed_transcript TEXT DEFAULT ''",
        "ALTER TABLE sessions ADD COLUMN gather_phase TEXT DEFAULT ''",
        "ALTER TABLE sessions ADD COLUMN stream_captions TEXT DEFAULT ''",
        "ALTER TABLE snipcut_jobs ADD COLUMN transcript_path TEXT DEFAULT ''",
        "ALTER TABLE snipcut_jobs ADD COLUMN output_fps INTEGER DEFAULT 30",
        "ALTER TABLE snipcut_jobs ADD COLUMN metadata_json TEXT DEFAULT ''",
        "ALTER TABLE snipcut_jobs ADD COLUMN srt_path TEXT DEFAULT ''",
        "ALTER TABLE snipcut_jobs ADD COLUMN resolve_script TEXT DEFAULT ''",
    ]:
        try:
            conn.execute(migration)
        except sqlite3.OperationalError as e:
            if "duplicate column name" not in str(e):
                raise
    conn.commit()

    # Live Show tables (v3) — solo timestamp capture during a stream.
    # State is derived: pre (no started_at) -> live (started_at) -> ended (ended_at).
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS shows (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            youtube_url TEXT DEFAULT '',
            started_at TEXT,
            ended_at TEXT,
            generated_session_id TEXT DEFAULT '',
            timestamps_added INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS show_entries (
            id TEXT PRIMARY KEY,
            show_id TEXT NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
            type TEXT NOT NULL CHECK (type IN ('timestamp','clip')),
            note TEXT DEFAULT '',
            elapsed_seconds INTEGER NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_show_entries_show
            ON show_entries(show_id, elapsed_seconds);
    """)
    conn.commit()

    # Rough Cut Studio tables (script-guided non-destructive DaVinci Resolve rough cuts)
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS roughcut_jobs (
            id TEXT PRIMARY KEY,
            video_path TEXT NOT NULL,
            video_filename TEXT DEFAULT '',
            cfr_path TEXT DEFAULT '',
            script_path TEXT DEFAULT '',
            script_text TEXT DEFAULT '',
            status TEXT DEFAULT 'queued',
            progress REAL DEFAULT 0,
            status_message TEXT DEFAULT '',
            error_text TEXT DEFAULT '',
            video_info_json TEXT DEFAULT '{}',
            settings_json TEXT DEFAULT '{}',
            analysis_json TEXT DEFAULT '',
            timeline_json TEXT DEFAULT '',
            wav_path TEXT DEFAULT '',
            fcpxml_path TEXT DEFAULT '',
            srt_path TEXT DEFAULT '',
            backend_used TEXT DEFAULT '',
            package_dir TEXT DEFAULT '',
            visuals_json TEXT DEFAULT '',
            prevet_json TEXT DEFAULT '',
            motion_json TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    """)
    conn.commit()
    for rc_mig in [
        "ALTER TABLE roughcut_jobs ADD COLUMN package_dir TEXT DEFAULT ''",
        "ALTER TABLE roughcut_jobs ADD COLUMN visuals_json TEXT DEFAULT ''",
        "ALTER TABLE roughcut_jobs ADD COLUMN prevet_json TEXT DEFAULT ''",
        "ALTER TABLE roughcut_jobs ADD COLUMN motion_json TEXT DEFAULT ''",
        "ALTER TABLE roughcut_jobs ADD COLUMN stage TEXT DEFAULT ''",
        "ALTER TABLE roughcut_jobs ADD COLUMN tags_json TEXT DEFAULT '[]'",
    ]:
        try:
            conn.execute(rc_mig)
        except sqlite3.OperationalError as e:
            if "duplicate column name" not in str(e):
                raise
    conn.commit()

    # Migration for existing shows tables (the CREATE above only adds the column
    # to brand-new databases). Idempotent.
    try:
        conn.execute("ALTER TABLE shows ADD COLUMN timestamps_added INTEGER DEFAULT 0")
    except sqlite3.OperationalError as e:
        if "duplicate column name" not in str(e):
            raise
    conn.commit()

    # Producer Studio projects (1-prompt voice idea -> angles -> script/PDF -> auto visuals -> Rough Cut -> Publish)
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS producer_projects (
            id TEXT PRIMARY KEY,
            ticker TEXT DEFAULT '',
            title TEXT DEFAULT '',
            folder_path TEXT DEFAULT '',
            status TEXT DEFAULT 'idle',
            busy INTEGER DEFAULT 0,
            status_message TEXT DEFAULT '',
            error_text TEXT DEFAULT '',
            agy_conversation_id TEXT DEFAULT '',
            pitch_text TEXT DEFAULT '',
            runtime_tier TEXT DEFAULT 'tight',
            pdf_dark INTEGER DEFAULT 0,
            continuity_json TEXT DEFAULT '{}',
            angles_json TEXT DEFAULT '[]',
            selected_angle_idx INTEGER DEFAULT -1,
            script_text TEXT DEFAULT '',
            script_stats_json TEXT DEFAULT '{}',
            script_path TEXT DEFAULT '',
            pdf_path TEXT DEFAULT '',
            visual_map_path TEXT DEFAULT '',
            visuals_status TEXT DEFAULT 'pending',
            visuals_summary_json TEXT DEFAULT '{}',
            roughcut_job_id TEXT DEFAULT '',
            packaging_json TEXT DEFAULT '{}',
            sponsors_json TEXT DEFAULT '{"fiscal":true,"kalshi":true,"custom":""}',
            kalshi_ad INTEGER DEFAULT 0,
            published_at TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS planner_briefs (
            id TEXT PRIMARY KEY,
            brief_date TEXT NOT NULL,
            source TEXT DEFAULT 'agy',
            title TEXT DEFAULT '',
            status TEXT DEFAULT 'ready',
            status_message TEXT DEFAULT '',
            error_text TEXT DEFAULT '',
            raw_text TEXT DEFAULT '',
            brief_json TEXT DEFAULT '{}',
            ideas_json TEXT DEFAULT '[]',
            checked_on_air_json TEXT DEFAULT '[]',
            pdf_path TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS planner_slots (
            id TEXT PRIMARY KEY,
            week_start TEXT NOT NULL,
            day_iso TEXT NOT NULL,
            ticker TEXT DEFAULT '',
            tier TEXT DEFAULT 'Tier 1 Core',
            title TEXT DEFAULT '',
            status TEXT DEFAULT 'planned',
            producer_project_id TEXT DEFAULT '',
            notes TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS title_races (
            id TEXT PRIMARY KEY,
            project_id TEXT DEFAULT '',
            ticker TEXT DEFAULT '',
            topic TEXT DEFAULT '',
            result_json TEXT DEFAULT '{}',
            synthesis_json TEXT DEFAULT '{}',
            winner_contender TEXT DEFAULT '',
            winner_title TEXT DEFAULT '',
            winner_hook TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS thumb_library (
            id TEXT PRIMARY KEY,
            kind TEXT NOT NULL CHECK (kind IN ('mine','competitor')),
            title TEXT DEFAULT '',
            ticker TEXT DEFAULT '',
            video_id TEXT DEFAULT '',
            youtube_url TEXT DEFAULT '',
            image_path TEXT DEFAULT '',
            ctr REAL DEFAULT 0,
            views INTEGER DEFAULT 0,
            impressions INTEGER DEFAULT 0,
            publish_date TEXT DEFAULT '',
            archetype TEXT DEFAULT '',
            note TEXT DEFAULT '',
            recipe_json TEXT DEFAULT '{}',
            pinned INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_thumb_library_kind
            ON thumb_library(kind, pinned DESC, ctr DESC);

        CREATE TABLE IF NOT EXISTS thumb_assets (
            id TEXT PRIMARY KEY,
            kind TEXT NOT NULL CHECK (kind IN ('headshot','background','foreground','ceo')),
            label TEXT NOT NULL,
            emotion TEXT DEFAULT '',
            direction TEXT DEFAULT 'right',
            image_path TEXT DEFAULT '',
            meta_json TEXT DEFAULT '{}',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS thumb_races (
            id TEXT PRIMARY KEY,
            project_id TEXT DEFAULT '',
            ticker TEXT DEFAULT '',
            title TEXT DEFAULT '',
            hook TEXT DEFAULT '',
            script_summary TEXT DEFAULT '',
            status TEXT DEFAULT 'running',
            concepts_json TEXT DEFAULT '{}',
            providers_json TEXT DEFAULT '{}',
            error_text TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS thumb_generations (
            id TEXT PRIMARY KEY,
            project_id TEXT DEFAULT '',
            parent_id TEXT DEFAULT '',
            version INTEGER DEFAULT 1,
            source_mode TEXT DEFAULT 'composer',
            engine TEXT DEFAULT 'gemini',
            face_mode TEXT DEFAULT 'clean_plate_lock',
            prompt TEXT DEFAULT '',
            tweak_note TEXT DEFAULT '',
            overlay_text TEXT DEFAULT '',
            archetype TEXT DEFAULT '',
            palette_id TEXT DEFAULT 'royal_navy_gold',
            image_path TEXT DEFAULT '',
            clean_plate_path TEXT DEFAULT '',
            rough_comp_path TEXT DEFAULT '',
            headshot_id TEXT DEFAULT '',
            starred INTEGER DEFAULT 0,
            audit_json TEXT DEFAULT '{}',
            status TEXT DEFAULT 'queued',
            error_text TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_thumb_gen_proj
            ON thumb_generations(project_id, created_at DESC);

        CREATE TABLE IF NOT EXISTS short_jobs (
            id TEXT PRIMARY KEY,
            source_kind TEXT DEFAULT 'roughcut',
            source_id TEXT DEFAULT '',
            project_id TEXT DEFAULT '',
            ticker TEXT DEFAULT '',
            title TEXT DEFAULT '',
            layout TEXT DEFAULT 'presenter_cutout',
            matting_mode TEXT DEFAULT 'rvm',
            status TEXT DEFAULT 'draft',
            progress REAL DEFAULT 0,
            status_message TEXT DEFAULT '',
            error_text TEXT DEFAULT '',
            spec_json TEXT DEFAULT '{}',
            packaging_json TEXT DEFAULT '{}',
            render_meta_json TEXT DEFAULT '{}',
            output_mp4_path TEXT DEFAULT '',
            fcpxml_path TEXT DEFAULT '',
            srt_path TEXT DEFAULT '',
            posted_yt INTEGER DEFAULT 0,
            posted_ig INTEGER DEFAULT 0,
            posted_tt INTEGER DEFAULT 0,
            posted_x INTEGER DEFAULT 0,
            lifecycle_stage TEXT DEFAULT 'active',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_short_jobs_source
            ON short_jobs(source_kind, source_id, created_at DESC);

        CREATE TABLE IF NOT EXISTS short_answers (
            short_id TEXT PRIMARY KEY,
            yes INTEGER NOT NULL,
            reason TEXT DEFAULT '',
            note TEXT DEFAULT '',
            title TEXT DEFAULT '',
            take TEXT DEFAULT '',
            ticker TEXT DEFAULT '',
            answered_at REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS short_reference_blueprints (
            id TEXT PRIMARY KEY,
            title TEXT DEFAULT '',
            source_url TEXT DEFAULT '',
            source_path TEXT DEFAULT '',
            duration_sec REAL DEFAULT 0,
            contact_sheet_path TEXT DEFAULT '',
            blueprint_json TEXT DEFAULT '{}',
            active INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS x_threads (
            id TEXT PRIMARY KEY,
            project_id TEXT UNIQUE NOT NULL,
            status TEXT DEFAULT 'idle',
            status_message TEXT DEFAULT '',
            error_text TEXT DEFAULT '',
            x_status TEXT DEFAULT 'not_started',
            scheduled_for TEXT DEFAULT '',
            posted_url TEXT DEFAULT '',
            recommended_format TEXT DEFAULT '',
            strategy_json TEXT DEFAULT '{}',
            user_notes TEXT DEFAULT '',
            agy_conversation_id TEXT DEFAULT '',
            generated_at TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_x_threads_project
            ON x_threads(project_id);
    """)
    conn.commit()

    # Migrations for Producer Studio (Thumbnail Lab, Voice Calibration & Unified Kanban Pipeline)
    for prod_mig in [
        "ALTER TABLE producer_projects ADD COLUMN thumbnail_path TEXT DEFAULT ''",
        "ALTER TABLE producer_projects ADD COLUMN thumbnail_audit_json TEXT DEFAULT '{}'",
        "ALTER TABLE producer_projects ADD COLUMN voice_calibration_json TEXT DEFAULT '{}'",
        "ALTER TABLE producer_projects ADD COLUMN stage TEXT DEFAULT ''",
        "ALTER TABLE producer_projects ADD COLUMN tags_json TEXT DEFAULT '[]'",
        "ALTER TABLE producer_projects ADD COLUMN checklist_json TEXT DEFAULT '{}'",
        "ALTER TABLE producer_projects ADD COLUMN target_date TEXT DEFAULT ''",
        "ALTER TABLE producer_projects ADD COLUMN auto_publish_paused_on TEXT DEFAULT ''",
        "ALTER TABLE producer_projects ADD COLUMN kalshi_ad INTEGER DEFAULT 0",
        "ALTER TABLE thumb_library ADD COLUMN recipe_json TEXT DEFAULT '{}'",
        "ALTER TABLE thumb_generations ADD COLUMN components_json TEXT DEFAULT '{}'",
        "ALTER TABLE thumb_generations ADD COLUMN model_used TEXT DEFAULT ''",
        "ALTER TABLE short_jobs ADD COLUMN lifecycle_stage TEXT DEFAULT 'active'",
        "ALTER TABLE short_jobs ADD COLUMN posted_x INTEGER DEFAULT 0",
        "ALTER TABLE short_jobs ADD COLUMN posted_at TEXT DEFAULT ''",
    ]:
        try:
            conn.execute(prod_mig)
        except sqlite3.OperationalError as e:
            if "duplicate column name" not in str(e):
                raise
    # Posted before the day was kept: the last change is the closest there is.
    conn.execute("UPDATE short_jobs SET posted_at = COALESCE(updated_at, created_at) WHERE lifecycle_stage = 'posted' AND COALESCE(posted_at, '') = ''")
    conn.commit()

    # Called during single-instance startup, before launching any new workers.
    for table, active in (
        ("snipcut_jobs", ("queued", "probing", "processing")),
        ("roughcut_jobs", ("queued", "probing", "cfr", "transcribing", "analyzing")),
        ("clips", ("queued", "downloading", "exporting")),
    ):
        markers = ",".join("?" for _ in active)
        detail = ", status_message='Interrupted on last close'" if table == "roughcut_jobs" else ""
        conn.execute(
            f"UPDATE {table} SET status='error', error_text=COALESCE(NULLIF(error_text,''), ?){detail} "
            f"WHERE status IN ({markers})",
            ("Interrupted when ClipCutter closed. Check source and retry.", *active),
        )
    for race in conn.execute("SELECT id, result_json FROM title_races WHERE result_json LIKE '%running%'").fetchall():
        try:
            snapshot = json.loads(race["result_json"])
        except (ValueError, TypeError):
            continue
        if not isinstance(snapshot, dict) or snapshot.get("running") is not True:
            continue
        reason = "Title generation interrupted. Start a new race to retry."
        snapshot.update(running=False, error=reason)
        contenders = snapshot.get("contenders")
        if isinstance(contenders, list):
            for result in contenders:
                if isinstance(result, dict) and result.get("status") == "running":
                    result.update(status="error", error=reason)
        conn.execute("UPDATE title_races SET result_json=? WHERE id=?", (json.dumps(snapshot), race["id"]))

    # Recover any Producer projects or Planner briefs left busy/generating from a prior quit/crash
    conn.execute(
        "UPDATE producer_projects SET busy = 0, "
        "visuals_status = CASE WHEN visuals_status = 'building' THEN 'error' ELSE visuals_status END, "
        "status = CASE WHEN script_text != '' AND status IN ('scripting', 'visuals_building') THEN 'ready_to_record' "
        "WHEN status IN ('pitching', 'scripting', 'visuals_building') THEN 'error' ELSE status END, "
        "error_text = CASE WHEN error_text = '' THEN 'Task interrupted when ClipCutter closed — click Retry to run again.' ELSE error_text END, "
        "status_message = 'Interrupted on last close — ready to retry' "
        "WHERE busy = 1"
    )
    conn.execute(
        "UPDATE planner_briefs SET status = 'error', "
        "error_text = CASE WHEN error_text = '' THEN 'Brief generation interrupted when ClipCutter closed — click Generate or Import to retry.' ELSE error_text END, "
        "status_message = 'Interrupted on last close' "
        "WHERE status = 'generating'"
    )
    conn.execute(
        "UPDATE thumb_races SET status = 'error', "
        "error_text = CASE WHEN error_text = '' THEN 'Concept race interrupted on close — retry.' ELSE error_text END "
        "WHERE status = 'running'"
    )
    conn.execute(
        "UPDATE thumb_generations SET status = 'error', "
        "error_text = CASE WHEN error_text = '' THEN 'Image render interrupted on close — retry.' ELSE error_text END "
        "WHERE status IN ('queued', 'rendering')"
    )
    conn.execute(
        "UPDATE short_jobs SET status = 'error', "
        "error_text = CASE WHEN error_text = '' THEN 'Short render interrupted on close — click Render to retry.' ELSE error_text END, "
        "status_message = 'Interrupted on last close — ready to retry' "
        "WHERE status = 'rendering'"
    )
    conn.execute(
        "UPDATE x_threads SET status = 'error', "
        "error_text = CASE WHEN error_text = '' THEN 'X synthesis interrupted when ClipCutter closed — click Synthesize to retry.' ELSE error_text END, "
        "status_message = 'Interrupted on last close — ready to retry' "
        "WHERE status = 'generating'"
    )
    conn.commit()
    conn.close()
    try:
        backup_db_if_needed(keep_days=7)
    except Exception:
        pass


def backup_db_if_needed(keep_days: int = 7, force: bool = False) -> Optional[Path]:
    """Create a safe online SQLite snapshot (`~/.clipcutter/backups/clipcutter_YYYY-MM-DD.db`)
    once per day and prune snapshots older than `keep_days`."""
    db_p = Path(DB_PATH)
    if not db_p.is_file() or db_p.stat().st_size < 4096:
        return None
    # Skip ephemeral /tmp or test databases so CI runs never pollute user backups
    db_str = str(db_p.resolve())
    if "/tmp/" in db_str or "/var/folders/" in db_str:
        return None

    bdir = Path(APP_DIR) / "backups"
    bdir.mkdir(parents=True, exist_ok=True)
    today = time.strftime("%Y-%m-%d")
    target = bdir / f"clipcutter_{today}.db"
    if not force and target.is_file() and target.stat().st_size > 4096:
        return target

    tmp_p = bdir / f".clipcutter_{today}_{int(time.time())}.tmp"
    src = sqlite3.connect(str(db_p), timeout=10)
    dst = sqlite3.connect(str(tmp_p), timeout=10)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    tmp_p.replace(target)

    # Prune backups beyond `keep_days` newest daily snapshots
    snaps = sorted(bdir.glob("clipcutter_*.db"), key=lambda p: p.name, reverse=True)
    for old in snaps[max(1, int(keep_days)):]:
        try:
            old.unlink(missing_ok=True)
        except OSError:
            pass
    return target


def list_db_backups() -> list[dict]:
    """Return metadata for existing rolling SQLite backups, newest first."""
    bdir = Path(APP_DIR) / "backups"
    if not bdir.is_dir():
        return []
    out = []
    for p in sorted(bdir.glob("clipcutter_*.db"), key=lambda x: x.name, reverse=True):
        try:
            st = p.stat()
            out.append({
                "filename": p.name,
                "path": str(p),
                "size_mb": round(st.st_size / (1024 * 1024), 2),
                "modified_at": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime)),
            })
        except OSError:
            continue
    return out


# ---------- Domain-specific DB helpers ----------

_FS_UNSAFE = re.compile(r'[^\w\s-]')
_FS_WHITESPACE = re.compile(r'\s+')


def _sanitize_folder_name(raw: str) -> str:
    """Inline version of sanitize_note — avoids importing from cc_helpers
    to keep the cc_helpers -> cc_db dependency one-way."""
    safe = _FS_UNSAFE.sub('', raw).strip()
    safe = _FS_WHITESPACE.sub('_', safe)
    return safe or "clip"


def _local_date(stored: str) -> str:
    """Convert a stored UTC timestamp (ISO 'started_at' or SQLite
    'YYYY-MM-DD HH:MM:SS' CURRENT_TIMESTAMP) to a local YYYY-MM-DD.
    Desktop app -> local tz is the user's tz, matching what the UI shows.
    Without this, an evening stream rolls into the next UTC day."""
    from datetime import datetime, timezone
    s = (stored or "").strip()
    if not s:
        return datetime.now().strftime("%Y-%m-%d")
    try:
        if "T" in s:
            dt = datetime.fromisoformat(s)          # ISO, usually +00:00
        else:
            dt = datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S")  # SQLite UTC
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone().strftime("%Y-%m-%d")
    except (ValueError, TypeError):
        return s[:10]


def get_session_output_dir(session_id: str):
    """Return the per-session output folder inside ClipCutter_Clips, creating
    it if needed. Format: ~/ClipCutter_Clips/YYYY-MM-DD_Show_Title/
    (a show that already has a folder on the Desktop keeps using it).
    The date is the show's go-live day (when the stream happened) in local
    time; falls back to the session's own creation date for orphan sessions."""
    with with_db() as conn:
        sess = conn.execute(
            "SELECT video_title, created_at FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
        show = conn.execute(
            "SELECT started_at, created_at FROM shows WHERE generated_session_id = ?",
            (session_id,)
        ).fetchone()

    title = sess["video_title"] if (sess and sess["video_title"]) else ""
    if show and show["started_at"]:
        date_src = show["started_at"]
    elif show and show["created_at"]:
        date_src = show["created_at"]
    elif sess:
        date_src = sess["created_at"]
    else:
        date_src = ""

    if title:
        folder_name = f"{_local_date(date_src)}_{_sanitize_folder_name(title)[:50]}"
    else:
        folder_name = session_id

    out = OUTPUT_DIR / folder_name
    try:
        if not out.is_dir() and (DESKTOP_OUTPUT_DIR / folder_name).is_dir():
            out = DESKTOP_OUTPUT_DIR / folder_name  # keep an older show's clips together
    except OSError:
        pass
    out.mkdir(parents=True, exist_ok=True)
    # A ready-made "posted" subfolder to drag worked clips into, keeping the
    # main folder to un-worked clips. Empty and idempotent; harmless if unused.
    (out / "posted").mkdir(exist_ok=True)
    return out


def snipcut_update(job_id: str, **fields):
    """Update a snipcut job's fields in DB. No-op if fields is empty."""
    if not fields:
        return
    with with_db() as conn:
        cols = ", ".join(f"{k} = ?" for k in fields.keys())
        values = list(fields.values()) + [job_id]
        conn.execute(f"UPDATE snipcut_jobs SET {cols} WHERE id = ?", values)
        conn.commit()


def roughcut_update(job_id: str, **fields):
    """Update a roughcut job's fields in DB. No-op if fields is empty."""
    if not fields:
        return
    with with_db() as conn:
        cols = ", ".join(f"{k} = ?" for k in fields.keys())
        values = list(fields.values()) + [job_id]
        conn.execute(
            f"UPDATE roughcut_jobs SET {cols}, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            values,
        )
        conn.commit()


def producer_update(project_id: str, **fields):
    """Update a producer_projects row in DB. No-op if fields is empty."""
    if not fields:
        return
    with with_db() as conn:
        cols = ", ".join(f"{k} = ?" for k in fields.keys())
        values = list(fields.values()) + [project_id]
        conn.execute(
            f"UPDATE producer_projects SET {cols}, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            values,
        )
        conn.commit()


def planner_brief_update(brief_id: str, **fields):
    """Update a planner_briefs row in DB. No-op if fields is empty."""
    if not fields:
        return
    with with_db() as conn:
        cols = ", ".join(f"{k} = ?" for k in fields.keys())
        values = list(fields.values()) + [brief_id]
        conn.execute(
            f"UPDATE planner_briefs SET {cols}, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            values,
        )
        conn.commit()


def x_thread_update(project_id: str, **fields):
    """Update an x_threads row by project_id in DB. No-op if fields is empty."""
    if not fields:
        return
    with with_db() as conn:
        cols = ", ".join(f"{k} = ?" for k in fields.keys())
        values = list(fields.values()) + [project_id]
        conn.execute(
            f"UPDATE x_threads SET {cols}, updated_at = CURRENT_TIMESTAMP WHERE project_id = ?",
            values,
        )
        conn.commit()
