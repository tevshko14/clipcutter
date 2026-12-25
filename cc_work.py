"""Times every job, and asks macOS not to slow ClipCutter down while one runs.

Behind other apps for half a minute, macOS cuts ClipCutter to about a quarter of its speed. While a job runs
we ask it not to, and stop asking when the last job ends. Never during a live show: there the slowdown keeps
the Mac free for the stream. The Mac may still go to sleep on its own as before.
"""

import functools
import threading
import time
from contextlib import contextmanager
from typing import Any, Callable, Iterator, Optional

from cc_db import with_db
from cc_log import log

CHECK_SEC = 10  # how soon a show starting or ending is noticed
START_SEC = 1  # a job shorter than this isn't worth asking for
LEAST_SEC = 0.5  # quicker than this, the result was already there: not a time worth keeping
KEEP = 5000  # rows of times

_CHANGED = threading.Condition()
_running = 0
_names: list = []  # what is running right now, one name per job
_keeping = False  # set by the watcher itself, so one that never got going isn't counted on
_mine = threading.local()  # the jobs this thread is inside of


def anything_of(names) -> bool:
    """Is one of these jobs running right now?"""
    with _CHANGED:
        return any(n in names for n in _names)


def someone_live() -> bool:
    with with_db() as conn:
        return conn.execute("SELECT 1 FROM shows WHERE started_at IS NOT NULL AND ended_at IS NULL LIMIT 1").fetchone() is not None


def _ask() -> Any:
    from Foundation import NSProcessInfo

    # "The user asked for this", minus the part that would also stop the Mac from sleeping.
    return NSProcessInfo.processInfo().beginActivityWithOptions_reason_(0x00FFFFFF & ~(1 << 20), "ClipCutter is working on a job")


def _stop_asking(token: Any) -> None:
    from Foundation import NSProcessInfo

    NSProcessInfo.processInfo().endActivity_(token)


def _keep_fast() -> None:
    global _keeping
    with _CHANGED:
        if _keeping:
            return
        _keeping = True
    token = None
    try:
        with _CHANGED:
            _CHANGED.wait_for(lambda: not _running, START_SEC)
        while True:
            with _CHANGED:
                if not _running:
                    _keeping = False
                    return
            try:
                live = someone_live()
            except Exception:  # can't tell: leave the stream its room
                live = True
            if live and token is not None:
                _stop_asking(token)
                token = None
            elif not live and token is None:
                token = _ask()
            with _CHANGED:
                if _running:
                    _CHANGED.wait(CHECK_SEC)
    except Exception as e:  # no macOS call available: jobs run as they always did
        log.info("Couldn't ask macOS for full speed: %s", e)
        with _CHANGED:
            _keeping = False
    finally:
        if token is not None:
            _stop_asking(token)


def _count(change: int) -> None:
    global _running
    with _CHANGED:
        _running += change
        alone = _running and not _keeping
        _CHANGED.notify_all()
    if alone:
        try:
            threading.Thread(target=_keep_fast, daemon=True, name="full-speed").start()
        except Exception as e:  # the job goes on at whatever speed it gets
            log.info("Couldn't watch over full speed: %s", e)


def _save(name: str, item: str, started: float, seconds: float, ok: bool) -> None:
    try:
        with with_db() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS task_times (id INTEGER PRIMARY KEY, name TEXT, item TEXT, started_at REAL, seconds REAL, ok INTEGER)")
            row = conn.execute("INSERT INTO task_times (name, item, started_at, seconds, ok) VALUES (?,?,?,?,?)",
                               (name, item, started, round(seconds, 1), int(ok))).lastrowid
            conn.execute("DELETE FROM task_times WHERE id <= ?", (row - KEEP,))
            conn.commit()
    except Exception as e:  # a time that isn't kept must not cost him the job
        log.info("Couldn't keep the time of %s: %s", name, e)


@contextmanager
def work(name: str, item: Any = "") -> Iterator[None]:
    """Everything inside is one timed job (or one step of a bigger one)."""
    jobs = _mine.__dict__.setdefault("jobs", [])
    job = {"ok": True}
    jobs.append(job)
    started, t0 = time.time(), time.monotonic()
    _count(1)
    with _CHANGED:
        _names.append(name)
    try:
        yield
    except BaseException:
        job["ok"] = False
        raise
    finally:
        with _CHANGED:
            _names.remove(name)
        _count(-1)
        jobs[:] = [j for j in jobs if j is not job]  # .remove() would take out a bigger job that looks the same
        seconds = time.monotonic() - t0
        if seconds >= LEAST_SEC:
            _save(name, str(item or ""), started, seconds, job["ok"])
            log.info("Took %.1f s: %s %s%s", seconds, name, item or "", "" if job["ok"] else " (failed)")


def failed() -> None:
    """For a job that handles its own error instead of raising it."""
    for job in _mine.__dict__.get("jobs", [])[-1:]:
        job["ok"] = False


def timed(name: str, fn: Optional[Callable] = None, item: Any = None) -> Callable:
    """`@timed("Rough cut")` on a job, or `timed("Rough cut", fn, job_id)` for one handed to a thread. Without `item`, the first argument is it."""
    if fn is None:
        return lambda f: timed(name, f, item)

    @functools.wraps(fn)
    def run(*args, **kwargs):
        with work(name, item if item is not None else (args[0] if args and isinstance(args[0], str) else "")):
            return fn(*args, **kwargs)
    return run
