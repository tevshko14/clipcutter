"""WhisperX-Architecture Local CTC Forced Word Alignment (wav2vec2 on Apple Silicon MPS).

Refines Whisper word timestamps from ~150-500ms cross-attention DTW drift down to
~20ms phoneme-accurate boundaries using `facebook/wav2vec2-base-960h` CTC trellis
Viterbi forced alignment (the exact core algorithm behind WhisperX), running
natively on PyTorch MPS GPU with ZERO conflicting dependencies.

Designed to be 100% additive and non-destructive:
- Lazy-loads model on first alignment call (zero ClipCutter startup latency)
- Preserves original text, punctuation, capitalization, and chunk structure verbatim
- Expands finance numbers/years/tickers to spoken letters strictly during CTC alignment
- Gracefully falls back to original Whisper timestamps if model is unavailable or offline
"""

from __future__ import annotations

import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

from cc_log import log

DEFAULT_ALIGN_MODEL_ID = "facebook/wav2vec2-base-960h"
SAMPLE_RATE = 16000
MAX_CHUNK_SEC = 45.0  # Guard against gigantic uninterrupted chunks blowing GPU memory

_LOCK = threading.Lock()
_INFER_LOCK = threading.Lock()
_ALIGN_STATE: Dict[str, Any] = {
    "loaded": False,
    "model_id": DEFAULT_ALIGN_MODEL_ID,
    "device": "",
    "model": None,
    "processor": None,
    "vocab": None,
    "blank_id": 0,
    "delim_id": 4,
    "load_error": "",
    "load_sec": 0.0,
}


def get_align_status() -> Dict[str, Any]:
    """Return wav2vec2 CTC aligner readiness without triggering a model download."""
    available = False
    mps = False
    reason = ""
    try:
        import torch  # type: ignore
        from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor  # type: ignore  # noqa: F401

        available = True
        mps = bool(torch.backends.mps.is_available())
    except Exception as e:
        reason = str(e)
    return {
        "available": available,
        "loaded": bool(_ALIGN_STATE["loaded"]),
        "model_id": _ALIGN_STATE["model_id"],
        "device": _ALIGN_STATE["device"] or ("mps" if mps else "cpu"),
        "mps_available": mps,
        "load_sec": round(float(_ALIGN_STATE["load_sec"] or 0.0), 2),
        "error": _ALIGN_STATE["load_error"] or reason,
    }


def _get_aligner(model_id: str = DEFAULT_ALIGN_MODEL_ID):
    """Thread-safe lazy loader for wav2vec2-base-960h on Apple Silicon MPS (or CPU fallback)."""
    with _LOCK:
        if _ALIGN_STATE["loaded"] and _ALIGN_STATE["model"] is not None and _ALIGN_STATE["model_id"] == model_id:
            return (
                _ALIGN_STATE["model"],
                _ALIGN_STATE["processor"],
                _ALIGN_STATE["device"],
                _ALIGN_STATE["vocab"],
                _ALIGN_STATE["blank_id"],
                _ALIGN_STATE["delim_id"],
            )

        t0 = time.time()
        try:
            import torch  # type: ignore
            from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor  # type: ignore

            device = "mps" if torch.backends.mps.is_available() else "cpu"
            log.info("WhisperX-CTC: loading %s on %s...", model_id, device)
            processor = Wav2Vec2Processor.from_pretrained(model_id)
            model = Wav2Vec2ForCTC.from_pretrained(model_id).to(device).eval()
            vocab = processor.tokenizer.get_vocab()
            blank_id = int(getattr(processor.tokenizer, "pad_token_id", 0) or 0)
            delim_id = int(vocab.get("|", vocab.get(" ", 4)))
            elapsed = time.time() - t0
            _ALIGN_STATE.update({
                "loaded": True,
                "model_id": model_id,
                "device": device,
                "model": model,
                "processor": processor,
                "vocab": vocab,
                "blank_id": blank_id,
                "delim_id": delim_id,
                "load_error": "",
                "load_sec": elapsed,
            })
            log.info("WhisperX-CTC: ready on %s in %.2fs", device, elapsed)
            return model, processor, device, vocab, blank_id, delim_id
        except Exception as e:
            _ALIGN_STATE["load_error"] = str(e)
            log.warning("WhisperX-CTC load failed: %s", e)
            raise


# ---------- Spoken-Form Normalization for Finance Numbers & Symbols ----------

_ONES = (
    "ZERO", "ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE",
    "TEN", "ELEVEN", "TWELVE", "THIRTEEN", "FOURTEEN", "FIFTEEN", "SIXTEEN",
    "SEVENTEEN", "EIGHTEEN", "NINETEEN",
)
_TENS = ("", "", "TWENTY", "THIRTY", "FORTY", "FIFTY", "SIXTY", "SEVENTY", "EIGHTY", "NINETY")


def _int_to_words(n: int) -> str:
    if n < 0:
        return "MINUS " + _int_to_words(-n)
    if n < 20:
        return _ONES[n]
    if n < 100:
        t, r = divmod(n, 10)
        return _TENS[t] if r == 0 else f"{_TENS[t]} {_ONES[r]}"
    if n < 1000:
        h, r = divmod(n, 100)
        return f"{_ONES[h]} HUNDRED" if r == 0 else f"{_ONES[h]} HUNDRED {_int_to_words(r)}"
    if 1900 <= n <= 2099:
        hi, lo = divmod(n, 100)
        if lo == 0:
            return "TWO THOUSAND" if n == 2000 else f"{_int_to_words(hi)} HUNDRED"
        if 2001 <= n <= 2009:
            return f"TWO THOUSAND {_ONES[lo]}"
        if lo < 10:
            return f"{_int_to_words(hi)} OH {_ONES[lo]}"
        return f"{_int_to_words(hi)} {_int_to_words(lo)}"
    if n < 1_000_000:
        k, r = divmod(n, 1000)
        return f"{_int_to_words(k)} THOUSAND" if r == 0 else f"{_int_to_words(k)} THOUSAND {_int_to_words(r)}"
    if n < 1_000_000_000:
        m, r = divmod(n, 1_000_000)
        return f"{_int_to_words(m)} MILLION" if r == 0 else f"{_int_to_words(m)} MILLION {_int_to_words(r)}"
    return " ".join(_ONES[int(ch)] for ch in str(n))


_ORDINAL_ONES = {
    1: "FIRST", 2: "SECOND", 3: "THIRD", 4: "FOURTH", 5: "FIFTH",
    6: "SIXTH", 7: "SEVENTH", 8: "EIGHTH", 9: "NINTH", 10: "TENTH",
    11: "ELEVENTH", 12: "TWELFTH", 13: "THIRTEENTH", 14: "FOURTEENTH",
    15: "FIFTEENTH", 16: "SIXTEENTH", 17: "SEVENTEENTH", 18: "EIGHTEENTH",
    19: "NINETEENTH",
}
_ORDINAL_TENS = {
    2: "TWENTIETH", 3: "THIRTIETH", 4: "FORTIETH", 5: "FIFTIETH",
    6: "SIXTIETH", 7: "SEVENTIETH", 8: "EIGHTIETH", 9: "NINETIETH",
}


def _int_to_ordinal(n: int) -> str:
    if n in _ORDINAL_ONES:
        return _ORDINAL_ONES[n]
    if 20 <= n < 100:
        t, r = divmod(n, 10)
        if r == 0:
            return _ORDINAL_TENS[t]
        return f"{_TENS[t]} {_ORDINAL_ONES[r]}"
    return _int_to_words(n) + "TH"


def _number_token_to_spoken(tok: str) -> str:
    """Convert finance numerals like '$4.5B.', '2027,', '42%.', '9th.', 'Q4', '10-K' into spoken uppercase letters."""
    s = tok.strip()
    if not s:
        return ""

    # CRITICAL: strip outer punctuation (.,?!:;"'()[]{}) BEFORE inspecting %, $, B/M/K/T, decimals, or ordinals!
    # Otherwise sentence-final tokens like "6%.", "5%,", "4.84%.", "$6,882.", "9th." fail symbol detection
    # and wav2vec2 stops before "PERCENT" / "DOLLARS" / "BILLION", chopping the spoken word off at the cut!
    s = re.sub(r"^[\"'(\[{\u201c\u2018]+", "", s)
    s = re.sub(r"[.,?!:;\"')\]}\u201d\u2019]+$", "", s)
    if not s:
        return ""

    # Common finance symbols
    s = s.replace("&", " AND ")

    is_neg = False
    if s.startswith("-") and len(s) > 1 and (s[1].isdigit() or s[1] == "$"):
        is_neg = True
        s = s[1:]
    elif s.startswith("+") and len(s) > 1 and (s[1].isdigit() or s[1] == "$"):
        s = s[1:]

    has_pct = s.endswith("%")
    if has_pct:
        s = s[:-1]
    has_dollar = s.startswith("$")
    if has_dollar:
        s = s[1:]

    # True English ordinals (e.g. 1st, 2nd, 3rd, 5th, 9th, 20th, 21st)
    m_ord = re.match(r"^(\d{1,3})(?:st|nd|rd|th)$", s, re.I)
    if m_ord and not has_pct and not has_dollar:
        return _int_to_ordinal(int(m_ord.group(1)))

    # Expand magnitude/unit suffixes attached to digits (e.g. 4.5B -> 4.5 BILLION, 50bps -> 50 BASIS POINTS, 15x -> 15 X)
    mag_suffix = ""
    m_bps = re.match(r"^(\d[\d,]*(?:\.\d+)?)bps$", s, re.I)
    m_mag = re.match(r"^(\d[\d,]*(?:\.\d+)?)([kKmMbBtTxX])$", s)
    if m_bps:
        s = m_bps.group(1)
        mag_suffix = " BASIS POINTS"
    elif m_mag:
        s = m_mag.group(1)
        mag_suffix = {
            "K": " THOUSAND",
            "M": " MILLION",
            "B": " BILLION",
            "T": " TRILLION",
            "X": " X",
        }[m_mag.group(2).upper()]

    # Pure numeric or decimal (with optional commas)
    clean_num = s.replace(",", "")
    if re.match(r"^\d+(?:\.\d+)?$", clean_num):
        if "." in clean_num:
            ip, fp = clean_num.split(".", 1)
            spoken = _int_to_words(int(ip)) + " POINT " + " ".join(_ONES[int(d)] for d in fp[:4])
        else:
            val = int(clean_num)
            spoken = _int_to_words(val) if val < 10_000_000_000 else " ".join(_ONES[int(d)] for d in clean_num[:8])
        if is_neg:
            spoken = "MINUS " + spoken
        if mag_suffix:
            spoken += mag_suffix
        if has_pct:
            spoken += " PERCENT"
        elif has_dollar and not mag_suffix:
            spoken += " DOLLARS"
        return spoken

    # Mixed alphanumeric (e.g. Q4, 10K, S&P500)
    parts: List[str] = []
    for seg in re.findall(r"[A-Za-z']+|\d+", s):
        if seg.isdigit():
            val = int(seg)
            parts.append(_int_to_words(val) if val < 10_000 else " ".join(_ONES[int(d)] for d in seg[:6]))
        else:
            parts.append(seg.upper())
    out = " ".join(parts)
    if is_neg and out:
        out = "MINUS " + out
    if has_pct:
        out = (out + " PERCENT").strip()
    return out


def _word_to_ctc_chars(word: str, vocab: Dict[str, int]) -> List[int]:
    """Convert one transcript word into wav2vec2 vocab character IDs."""
    spoken = _number_token_to_spoken(word)
    if not spoken:
        return []
    ids: List[int] = []
    for ch in spoken.upper():
        if ch == " ":
            if ids and ids[-1] != vocab.get("|", 4):
                ids.append(vocab.get("|", 4))
        elif ch in vocab:
            ids.append(vocab[ch])
    # Trim leading/trailing delimiters inside a single word
    delim = vocab.get("|", 4)
    while ids and ids[0] == delim:
        ids.pop(0)
    while ids and ids[-1] == delim:
        ids.pop()
    return ids


# ---------- Exact WhisperX / PyTorch CTC Trellis + Viterbi Backtrack ----------

def _build_trellis(emission: np.ndarray, tokens: List[int], blank_id: int = 0) -> np.ndarray:
    """Compute exact (T+1, N+1) CTC forced-alignment trellis in log-space.

    Column 0 = leading silence/blank before token 0.
    Column j (1..N) = state right after emitting tokens[j-1].
    """
    num_frame = emission.shape[0]
    num_tokens = len(tokens)
    trellis = np.full((num_frame + 1, num_tokens + 1), -np.inf, dtype=np.float32)
    trellis[0, 0] = 0.0

    tok_arr = np.asarray(tokens, dtype=np.int64)
    blank_em = emission[:, blank_id]

    for t in range(num_frame):
        # Leading blank column (0)
        trellis[t + 1, 0] = trellis[t, 0] + blank_em[t]
        # Staying at state j emits blank_id; advancing j-1 -> j emits tokens[j-1]
        stay = trellis[t, 1:] + blank_em[t]
        change = trellis[t, :-1] + emission[t, tok_arr]
        trellis[t + 1, 1:] = np.maximum(stay, change)

    return trellis


def _backtrack_trellis(
    trellis: np.ndarray,
    emission: np.ndarray,
    tokens: List[int],
    blank_id: int = 0,
) -> Optional[List[Tuple[int, int, float]]]:
    """Viterbi backtrack returning [(token_idx, emit_frame, prob), ...] for every token 0..N-1."""
    num_frame = emission.shape[0]
    num_tokens = len(tokens)
    if num_frame == 0 or num_tokens == 0:
        return None
    if not np.isfinite(trellis[num_frame, num_tokens]):
        return None

    t = num_frame
    j = num_tokens
    emits: List[Tuple[int, int, float]] = []

    while j > 0 and t > 0:
        stayed = trellis[t - 1, j] + emission[t - 1, blank_id]
        changed = trellis[t - 1, j - 1] + emission[t - 1, tokens[j - 1]]
        t -= 1
        if changed >= stayed:
            prob = float(np.exp(emission[t, tokens[j - 1]]))
            emits.append((j - 1, t, prob))
            j -= 1

    if j != 0:
        return None
    emits.reverse()
    return emits


def _token_spans_from_emits(
    emits: List[Tuple[int, int, float]],
    emission: np.ndarray,
    tokens: List[int],
    num_frames: int,
) -> List[Tuple[int, int, float]]:
    """Convert per-token emit frames into tight (start_frame, end_frame_excl, prob) spans."""
    n = len(emits)
    spans: List[Tuple[int, int, float]] = []
    for k in range(n):
        tok_i, f0, prob = emits[k]
        next_f = emits[k + 1][1] if (k + 1) < n else num_frames
        # Extend end_frame across immediate repeated emissions of the same character (capped at next_f)
        f1 = f0 + 1
        tok_id = tokens[tok_i]
        while f1 < next_f and f1 < f0 + 6:
            if int(np.argmax(emission[f1])) == tok_id:
                f1 += 1
            else:
                break
        spans.append((f0, f1, prob))
    return spans


def hear(wave: np.ndarray, offset_sec: float = 0.0, model_id: str = DEFAULT_ALIGN_MODEL_ID) -> List[Dict[str, Any]]:
    """What the sound says letter by letter, repeats and all: [{"word", "start", "end", "sure"}]. Whisper leaves stutters out."""
    import torch  # type: ignore

    model, processor, device, vocab, blank_id, delim_id = _get_aligner(model_id)
    letters = {v: k for k, v in vocab.items()}
    out: List[Dict[str, Any]] = []
    size = int(MAX_CHUNK_SEC * SAMPLE_RATE)
    for at in range(0, len(wave), size):
        part = np.asarray(wave[at: at + size], dtype=np.float32)
        if len(part) < SAMPLE_RATE // 10:
            break
        inputs = processor(part, sampling_rate=SAMPLE_RATE, return_tensors="pt", padding=False)
        with _INFER_LOCK, torch.no_grad():
            scores = torch.softmax(model(inputs.input_values.to(device)).logits[0], dim=-1).cpu().numpy()
        best, frame = scores.argmax(1), len(part) / SAMPLE_RATE / len(scores)
        word: List[Tuple[str, int, float]] = []
        before = -1
        for i, token in enumerate([*best, delim_id]):
            if token == delim_id:
                if word:
                    base = offset_sec + at / SAMPLE_RATE
                    out.append({"word": "".join(c for c, _, _ in word).lower(), "start": round(base + word[0][1] * frame, 3),
                                "end": round(base + (word[-1][1] + 1) * frame, 3), "sure": round(float(np.mean([p for _, _, p in word])), 3)})
                word = []
            elif token != blank_id and token != before:
                word.append((letters.get(int(token), ""), i, float(scores[i, token])))
            before = token
    return out


def align_words_on_audio(
    seg_audio: np.ndarray,
    words: List[Dict[str, Any]],
    offset_sec: float = 0.0,
    sr: int = SAMPLE_RATE,
    model_id: str = DEFAULT_ALIGN_MODEL_ID,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Align a list of Whisper word dicts against a 16kHz float32 audio slice.

    Returns (aligned_words, stats). Never drops or mutates word text.
    """
    if not words or seg_audio is None or len(seg_audio) < int(0.08 * sr):
        return words, {"aligned": 0, "total": len(words), "skipped": True}

    dur_sec = len(seg_audio) / float(sr)
    if dur_sec > MAX_CHUNK_SEC:
        # Sub-slice very long chunks by midpoint word boundary so MPS memory stays tiny
        mid_i = len(words) // 2
        if 0 < mid_i < len(words):
            split_t = max(
                offset_sec + 0.5,
                min(offset_sec + dur_sec - 0.5, float(words[mid_i]["start"])),
            )
            split_samp = int(round((split_t - offset_sec) * sr))
            if int(0.2 * sr) < split_samp < len(seg_audio) - int(0.2 * sr):
                w1, s1 = align_words_on_audio(seg_audio[:split_samp], words[:mid_i], offset_sec, sr, model_id)
                w2, s2 = align_words_on_audio(seg_audio[split_samp:], words[mid_i:], split_t, sr, model_id)
                return w1 + w2, {
                    "aligned": s1.get("aligned", 0) + s2.get("aligned", 0),
                    "total": len(words),
                    "shifts_ms": (s1.get("shifts_ms") or []) + (s2.get("shifts_ms") or []),
                    "zero_dur_fixed": s1.get("zero_dur_fixed", 0) + s2.get("zero_dur_fixed", 0),
                }

    import torch  # type: ignore

    model, processor, device, vocab, blank_id, delim_id = _get_aligner(model_id)

    # Build character sequence & map each original word to its [start_idx, end_idx) in tokens
    tokens: List[int] = []
    word_char_ranges: List[Optional[Tuple[int, int]]] = []
    for w in words:
        cids = _word_to_ctc_chars(w.get("word") or "", vocab)
        if not cids:
            word_char_ranges.append(None)
            continue
        if tokens:
            tokens.append(delim_id)
        start_idx = len(tokens)
        tokens.extend(cids)
        word_char_ranges.append((start_idx, len(tokens)))

    if not tokens:
        return words, {"aligned": 0, "total": len(words), "skipped": True}
    # Trailing word delimiter anchors the final word's end boundary right before trailing silence
    tokens.append(delim_id)

    # Ensure float32 mono 1D numpy array
    wav = np.asarray(seg_audio, dtype=np.float32)
    if wav.ndim > 1:
        wav = wav.mean(axis=1)

    inputs = processor(wav, sampling_rate=sr, return_tensors="pt", padding=False)
    with _INFER_LOCK:
        input_values = inputs.input_values.to(device)
        with torch.no_grad():
            logits = model(input_values).logits  # (1, T, V)
            log_probs = torch.log_softmax(logits[0], dim=-1).cpu().numpy()

    num_frames = log_probs.shape[0]
    if num_frames < len(tokens) + 1:
        # Audio too short for the character sequence -> keep original Whisper timestamps
        return words, {"aligned": 0, "total": len(words), "skipped": True}

    frame_dur = dur_sec / float(num_frames)
    trellis = _build_trellis(log_probs, tokens, blank_id=blank_id)
    emits = _backtrack_trellis(trellis, log_probs, tokens, blank_id=blank_id)
    if not emits:
        return words, {"aligned": 0, "total": len(words), "skipped": True}

    spans = _token_spans_from_emits(emits, log_probs, tokens, num_frames)

    # Extract per-word aligned boundaries
    aligned_out: List[Dict[str, Any]] = []
    shifts_ms: List[float] = []
    aligned_count = 0
    zero_dur_fixed = 0
    seg_end_abs = offset_sec + dur_sec

    for idx, w in enumerate(words):
        new_w = dict(w)
        orig_s = float(w.get("start", offset_sec))
        orig_e = float(w.get("end", orig_s))
        rng = word_char_ranges[idx]

        got_span = False
        if rng is not None:
            c0, c1 = rng
            valid_spans = [spans[k] for k in range(c0, c1)]
            if valid_spans:
                f_start = valid_spans[0][0]
                f_end = max(f_start + 1, valid_spans[-1][1])
                # Include the immediate acoustic decay up to the trailing word delimiter (capped at +3 frames = 60ms)
                if c1 < len(spans) and tokens[c1] == delim_id:
                    f_delim = spans[c1][0]
                    if f_end < f_delim <= f_end + 3:
                        f_end = f_delim
                score = float(np.mean([sp[2] for sp in valid_spans]))
                a_start = max(offset_sec, min(seg_end_abs, offset_sec + f_start * frame_dur))
                a_end = max(a_start + frame_dur, min(seg_end_abs, offset_sec + f_end * frame_dur))
                # Sanity guard: reject wildly collapsed or absurd (>4s single-word) alignments
                if (a_end - a_start) <= 4.0 and score >= 0.02:
                    new_w["raw_start"] = round(orig_s, 3)
                    new_w["raw_end"] = round(orig_e, 3)
                    new_w["start"] = round(a_start, 3)
                    new_w["end"] = round(a_end, 3)
                    new_w["align_score"] = round(score, 3)
                    new_w["aligned"] = True
                    aligned_count += 1
                    shifts_ms.append(abs(a_start - orig_s) * 1000.0)
                    if (orig_e - orig_s) <= 0.025 and (a_end - a_start) >= 0.04:
                        zero_dur_fixed += 1
                    got_span = True

        if not got_span:
            new_w["aligned"] = False
        aligned_out.append(new_w)

    # Interpolate any unaligned words smoothly between aligned neighbors & enforce strict monotonicity
    for i, w in enumerate(aligned_out):
        if not w.get("aligned"):
            prev_end = aligned_out[i - 1]["end"] if i > 0 else offset_sec
            next_start = None
            for j in range(i + 1, len(aligned_out)):
                if aligned_out[j].get("aligned"):
                    next_start = aligned_out[j]["start"]
                    break
            if next_start is not None and next_start > prev_end:
                w["start"] = round(max(prev_end, min(float(w["start"]), next_start - 0.02)), 3)
                w["end"] = round(max(w["start"] + 0.02, min(float(w["end"]), next_start)), 3)

    # Guarantee monotonic non-overlapping order across the chunk
    for i in range(len(aligned_out)):
        if aligned_out[i]["end"] < aligned_out[i]["start"]:
            aligned_out[i]["end"] = round(aligned_out[i]["start"] + 0.02, 3)
        if i > 0 and aligned_out[i]["start"] < aligned_out[i - 1]["end"]:
            mid = round(0.5 * (aligned_out[i - 1]["end"] + aligned_out[i]["start"]), 3)
            aligned_out[i - 1]["end"] = max(aligned_out[i - 1]["start"], mid)
            aligned_out[i]["start"] = max(aligned_out[i - 1]["end"], aligned_out[i]["start"])
            if aligned_out[i]["end"] < aligned_out[i]["start"]:
                aligned_out[i]["end"] = round(aligned_out[i]["start"] + 0.02, 3)

    return aligned_out, {
        "aligned": aligned_count,
        "total": len(words),
        "shifts_ms": shifts_ms,
        "zero_dur_fixed": zero_dur_fixed,
    }


def align_chunks(
    audio_info: Dict[str, Any],
    chunks: List[Dict[str, Any]],
    progress_cb: Optional[Callable[[float, str], None]] = None,
    model_id: str = DEFAULT_ALIGN_MODEL_ID,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Run WhisperX-style wav2vec2 CTC forced alignment across all transcribed Rough Cut chunks.

    Non-destructive: if alignment fails on any chunk or model cannot load, original Whisper
    word timestamps are preserved untouched.
    """
    t0 = time.time()
    raw = audio_info["raw"]
    sr = int(audio_info.get("sr", SAMPLE_RATE))
    total_chunks = max(1, len(chunks))

    if progress_cb:
        progress_cb(2.0, "Loading WhisperX wav2vec2 aligner on MPS GPU…")

    # Pre-warm model once so progress bar stays smooth
    _, _, device, _, _, _ = _get_aligner(model_id)

    total_words = 0
    total_aligned = 0
    total_zero_fixed = 0
    all_shifts: List[float] = []
    chunks_aligned = 0

    import cc_gpu_mem as gpu_mem

    try:
        for idx, c in enumerate(chunks):
            words = c.get("words") or []
            if not words:
                continue
            a0 = max(0, int(round(float(c["audio_start"]) * sr)))
            a1 = min(len(raw), int(round(float(c["audio_end"]) * sr)))
            seg_audio = raw[a0:a1]
            try:
                new_words, st = align_words_on_audio(
                    seg_audio,
                    words,
                    offset_sec=float(c["audio_start"]),
                    sr=sr,
                    model_id=model_id,
                )
                c["words"] = new_words
                total_words += st.get("total", len(words))
                total_aligned += st.get("aligned", 0)
                total_zero_fixed += st.get("zero_dur_fixed", 0)
                all_shifts.extend(st.get("shifts_ms") or [])
                if st.get("aligned", 0) > 0:
                    chunks_aligned += 1
            except Exception as e:
                log.warning("WhisperX-CTC chunk %s skipped (%s); keeping Whisper timestamps", c.get("id"), e)
                total_words += len(words)

            if idx % 20 == 19:
                gpu_mem.clear_mps_cache()
            if progress_cb and (idx % 4 == 0 or idx == total_chunks - 1):
                pct = 5.0 + 95.0 * (idx + 1) / total_chunks
                progress_cb(pct, f"Precision-aligning words {idx + 1}/{total_chunks} (20ms CTC)…")
    finally:
        # Release wav2vec2 weights + PyTorch MPS Metal cache back to macOS unified memory
        with _LOCK:
            _ALIGN_STATE["model"] = None
            _ALIGN_STATE["processor"] = None
            _ALIGN_STATE["loaded"] = False
        gpu_mem.clear_mps_cache()

    elapsed = time.time() - t0
    shifts_arr = np.asarray(all_shifts, dtype=np.float64) if all_shifts else np.zeros(1, dtype=np.float64)
    summary = {
        "engine": "whisperx-wav2vec2-ctc",
        "model_id": model_id,
        "device": device,
        "chunks_aligned": chunks_aligned,
        "chunks_total": len(chunks),
        "words_aligned": total_aligned,
        "words_total": total_words,
        "aligned_pct": round(100.0 * total_aligned / max(1, total_words), 1),
        "zero_dur_fixed": total_zero_fixed,
        "median_shift_ms": round(float(np.median(shifts_arr)), 1) if all_shifts else 0.0,
        "p95_shift_ms": round(float(np.percentile(shifts_arr, 95)), 1) if all_shifts else 0.0,
        "elapsed_sec": round(elapsed, 2),
    }
    log.info(
        "WhisperX-CTC aligned %d/%d words (%.1f%%) in %.2fs on %s | median shift %.1fms, p95 %.1fms, %d zero-dur words fixed",
        total_aligned, total_words, summary["aligned_pct"], elapsed, device,
        summary["median_shift_ms"], summary["p95_shift_ms"], total_zero_fixed,
    )
    return chunks, summary
