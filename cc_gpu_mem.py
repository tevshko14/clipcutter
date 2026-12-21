"""Apple Silicon Metal GPU memory management for MLX and PyTorch MPS.

Prevents ClipCutter's `IOAccelerator (graphics)` footprint from snowballing to
10-22 GB during multi-chunk `mlx-whisper` transcription, `wav2vec2` CTC
alignment, and `RVM` / `SAM 2` / `Real-ESRGAN` video inference on unified RAM.
"""

from __future__ import annotations

import gc
import sys
import threading

from cc_log import log

DEFAULT_MLX_CACHE_LIMIT_BYTES = 256 * 1024 * 1024  # 256 MB cap (vs unbounded multi-GB default)


class _CheckableRLock:
    """Reentrant lock exposing `.locked()` so callers and GPU cleanup share one transcription lock safely."""

    def __init__(self) -> None:
        self._rlock = threading.RLock()
        self._depth = 0
        self._guard = threading.Lock()

    def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
        ok = self._rlock.acquire(blocking, timeout) if timeout != -1 else self._rlock.acquire(blocking)
        if ok:
            with self._guard:
                self._depth += 1
        return ok

    def release(self) -> None:
        with self._guard:
            self._depth = max(0, self._depth - 1)
        self._rlock.release()

    def locked(self) -> bool:
        with self._guard:
            return self._depth > 0

    def __enter__(self) -> "_CheckableRLock":
        self.acquire()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.release()


MLX_WHISPER_LOCK = _CheckableRLock()


def configure_mlx_limits(cache_limit_mb: int = 256) -> None:
    """Cap MLX's Metal buffer cache so variable-length audio chunks don't hoard gigabytes of IOAccelerator RAM."""
    try:
        import mlx.core as mx  # type: ignore

        limit_bytes = max(64, int(cache_limit_mb)) * 1024 * 1024
        if hasattr(mx, "set_cache_limit"):
            mx.set_cache_limit(limit_bytes)
        elif hasattr(mx, "metal") and hasattr(mx.metal, "set_cache_limit"):
            mx.metal.set_cache_limit(limit_bytes)
    except Exception as exc:
        log.debug("MLX cache limit setup skipped: %s", exc)


def clear_mlx_cache() -> None:
    """Flush unused MLX Metal buffers back to macOS unified memory."""
    try:
        import mlx.core as mx  # type: ignore

        if hasattr(mx, "clear_cache"):
            mx.clear_cache()
        elif hasattr(mx, "metal") and hasattr(mx.metal, "clear_cache"):
            mx.metal.clear_cache()
    except Exception as exc:
        log.debug("MLX cache clear skipped: %s", exc)


def release_mlx_whisper() -> None:
    """Release cached mlx-whisper model weights and flush MLX Metal buffers after transcription finishes."""
    with MLX_WHISPER_LOCK:
        try:
            mod = sys.modules.get("mlx_whisper.transcribe")
            holder = getattr(mod, "ModelHolder", None) if mod is not None else None
            if holder is not None:
                holder.model = None
                holder.model_path = None
        except Exception as exc:
            log.debug("mlx_whisper ModelHolder clear skipped: %s", exc)
        gc.collect()
        clear_mlx_cache()


def clear_mps_cache() -> None:
    """Flush unused PyTorch MPS Metal buffers back to macOS unified memory."""
    try:
        if "torch" not in sys.modules:
            return
        import torch  # type: ignore

        if hasattr(torch, "mps") and hasattr(torch.mps, "empty_cache"):
            if torch.backends.mps.is_available():
                try:
                    torch.mps.synchronize()
                except Exception:
                    pass
                torch.mps.empty_cache()
    except Exception as exc:
        log.debug("PyTorch MPS cache clear skipped: %s", exc)


def clear_all_gpu_caches(*, unload_mlx: bool = False) -> None:
    """Flush both MLX and PyTorch MPS Metal caches and run Python GC."""
    if unload_mlx:
        release_mlx_whisper()
    else:
        gc.collect()
        clear_mlx_cache()
    clear_mps_cache()
    gc.collect()
