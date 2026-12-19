"""Stage 1: detect spoken phrases and map them onto the poem's line/stanza structure."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path

import librosa
import numpy as np

# Boundary that follows a phrase.
INTRA, LINE, STANZA, END = "intra", "line", "stanza", "end"


@dataclass
class Phrase:
    start: int                    # source sample index (inclusive)
    end: int                      # source sample index (exclusive)
    boundary_after: str = LINE    # intra | line | stanza | end
    gap_after: float = 0.0        # original pause after this phrase (seconds)
    line_index: int | None = None
    stanza_index: int = 0
    text: str | None = None

    @property
    def role(self) -> str:
        """mid_line | line_end | stanza_end | final"""
        return {INTRA: "mid_line", LINE: "line_end", STANZA: "stanza_end", END: "final"}[self.boundary_after]

    def to_dict(self, sr: int) -> dict:
        d = asdict(self)
        d.update(role=self.role, start_s=round(self.start / sr, 3), end_s=round(self.end / sr, 3))
        return d


@dataclass
class PoemLine:
    text: str
    stanza_index: int
    stanza_end: bool = False
    weight: float = field(default=0.0)


def parse_poem(text: str) -> list[PoemLine]:
    """Single newlines separate lines; blank lines separate stanzas."""
    text = text.replace("\r\n", "\n").replace("\ufeff", "")
    stanzas = [s for s in re.split(r"\n\s*\n", text.strip()) if s.strip()]
    lines: list[PoemLine] = []
    for si, stanza in enumerate(stanzas):
        rows = [r.strip() for r in stanza.split("\n") if r.strip()]
        for ri, row in enumerate(rows):
            # Spoken length is roughly proportional to letters + combining marks.
            weight = sum(1 for ch in row if unicodedata.category(ch)[0] in "LMN")
            lines.append(PoemLine(row, si, ri == len(rows) - 1, float(max(weight, 1))))
    return lines


def detect_phrases(y: np.ndarray, sr: int, top_db: float = 35.0, min_gap: float = 0.18,
                   min_phrase: float = 0.12, pad_pre: float = 0.06, pad_post: float = 0.12) -> list[Phrase]:
    """Energy-based phrase detection; short gaps (inside words/breaths) are merged."""
    hop = 256
    intervals = librosa.effects.split(y, top_db=top_db, frame_length=2048, hop_length=hop)
    if len(intervals) == 0:
        return [Phrase(0, len(y), END)]
    merged: list[list[int]] = [list(intervals[0])]
    for s, e in intervals[1:]:
        if (s - merged[-1][1]) / sr < min_gap:
            merged[-1][1] = e
        else:
            merged.append([s, e])
    # Fold tiny blips into the nearest neighbour instead of treating them as phrases.
    cleaned: list[list[int]] = []
    for seg in merged:
        if (seg[1] - seg[0]) / sr < min_phrase and cleaned:
            cleaned[-1][1] = seg[1]
        else:
            cleaned.append(seg)
    if len(cleaned) > 1 and (cleaned[0][1] - cleaned[0][0]) / sr < min_phrase:
        cleaned[1][0] = cleaned[0][0]
        cleaned.pop(0)

    phrases = []
    for i, (s, e) in enumerate(cleaned):
        prev_end = cleaned[i - 1][1] if i else 0
        next_start = cleaned[i + 1][0] if i + 1 < len(cleaned) else len(y)
        # Padding keeps soft onsets/releases but never crosses the midpoint of a pause.
        s2 = max(s - int(pad_pre * sr), (prev_end + s) // 2 if i else 0)
        e2 = min(e + int(pad_post * sr), (e + next_start) // 2 if i + 1 < len(cleaned) else len(y))
        phrases.append(Phrase(int(s2), int(e2)))
    for i, p in enumerate(phrases):
        # Raw (unpadded) pause length is what the reader/TTS actually left.
        p.gap_after = (cleaned[i + 1][0] - cleaned[i][1]) / sr if i + 1 < len(phrases) else 0.0
        p.boundary_after = END if i + 1 == len(phrases) else LINE
    return phrases


def _align_with_text(phrases: list[Phrase], lines: list[PoemLine], sr: int) -> None:
    """Monotone DP matching poem line boundaries to pauses, by proportional position.

    Each line boundary is matched to one pause (or skipped if the reader ran lines
    together); unmatched pauses become intra-line pauses. Positions are compared as
    fractions of total speech time vs. fractions of total text weight.
    """
    durs = np.array([(p.end - p.start) / sr for p in phrases])
    gaps = np.array([p.gap_after for p in phrases[:-1]])
    f = np.cumsum(durs)[:-1] / durs.sum()               # speech fraction at each pause
    w = np.array([ln.weight for ln in lines])
    t = np.cumsum(w)[:-1] / w.sum()                      # text fraction at each line boundary
    is_stanza = np.array([ln.stanza_end for ln in lines[:-1]])

    B, G = len(t), len(f)
    sigma, gap_bonus, intra_pen = 0.025, 1.5, 3.0
    skip_pen = np.where(is_stanza, 6.0, 3.0)
    match = ((f[None, :] - t[:, None]) / sigma) ** 2 - gap_bonus * np.minimum(gaps[None, :], 1.5)
    match += np.where(is_stanza[:, None], -0.8 * np.minimum(gaps[None, :], 1.5), 0.0)
    intra = intra_pen * np.maximum(gaps - 0.2, 0.0)

    INF = 1e18
    D = np.full((B + 1, G + 1), INF)
    P = np.zeros((B + 1, G + 1), dtype=np.int8)  # 1=match 2=skip gap 3=skip boundary
    D[0, 0] = 0.0
    for k in range(1, G + 1):
        D[0, k] = D[0, k - 1] + intra[k - 1]
        P[0, k] = 2
    for i in range(1, B + 1):
        D[i, 0] = D[i - 1, 0] + skip_pen[i - 1]
        P[i, 0] = 3
        for k in range(1, G + 1):
            a = D[i - 1, k - 1] + match[i - 1, k - 1]
            b = D[i, k - 1] + intra[k - 1]
            c = D[i - 1, k] + skip_pen[i - 1]
            if a <= b and a <= c:
                D[i, k], P[i, k] = a, 1
            elif b <= c:
                D[i, k], P[i, k] = b, 2
            else:
                D[i, k], P[i, k] = c, 3

    gap_to_boundary: dict[int, int] = {}
    i, k = B, G
    while i > 0 or k > 0:
        move = P[i, k]
        if move == 1:
            gap_to_boundary[k - 1] = i - 1
            i, k = i - 1, k - 1
        elif move == 2:
            k -= 1
        else:
            i -= 1

    line = 0
    for gi, p in enumerate(phrases):
        p.line_index = line
        p.stanza_index = lines[line].stanza_index
        p.text = lines[line].text
        if gi == len(phrases) - 1:
            p.boundary_after = END
        elif gi in gap_to_boundary:
            b = gap_to_boundary[gi]
            p.boundary_after = STANZA if is_stanza[b] else LINE
            line = b + 1
        else:
            p.boundary_after = INTRA


def _infer_structure(phrases: list[Phrase]) -> None:
    """Without text: every real pause is a line break; a clearly longer cluster marks stanzas."""
    gaps = np.array([p.gap_after for p in phrases[:-1]])
    intra_thr = 0.22
    stanza_thr = np.inf
    cand = gaps[gaps >= intra_thr]
    if cand.size >= 2:
        # Two-means on log durations; accept a stanza cluster only if clearly longer.
        lg = np.log(cand)
        lo, hi = lg.min(), lg.max()
        for _ in range(30):
            mid = (lo + hi) / 2
            a, b = lg[lg <= mid], lg[lg > mid]
            if not a.size or not b.size:
                break
            lo, hi = a.mean(), b.mean()
        if hi - lo >= np.log(1.6) and np.exp(hi) >= 0.45:
            stanza_thr = float(np.exp((lo + hi) / 2))
    stanza = 0
    for i, p in enumerate(phrases):
        p.stanza_index = stanza
        if i == len(phrases) - 1:
            p.boundary_after = END
        elif p.gap_after >= stanza_thr:
            p.boundary_after = STANZA
            stanza += 1
        elif p.gap_after >= intra_thr:
            p.boundary_after = LINE
        else:
            p.boundary_after = INTRA


def analyse(y: np.ndarray, sr: int, poem_text: str | None = None, top_db: float = 35.0) -> list[Phrase]:
    phrases = detect_phrases(y, sr, top_db=top_db)
    lines = parse_poem(poem_text) if poem_text else []
    if len(lines) >= 2 and len(phrases) >= 2:
        _align_with_text(phrases, lines, sr)
    elif len(phrases) >= 2:
        _infer_structure(phrases)
    else:
        phrases[-1].boundary_after = END
    return phrases


def read_poem(path: str | Path | None) -> str | None:
    if not path:
        return None
    return Path(path).read_text(encoding="utf-8-sig")
