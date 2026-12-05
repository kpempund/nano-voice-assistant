"""Thai-aware sentence splitting for TTS chunking (design §5.4).

Thai has few full stops; clauses are separated by spaces. We split at
whitespace that follows a Thai character or sentence punctuation, never at
whitespace between Latin/digit tokens (so "Design review", "14.00" and email
addresses stay whole). Short pieces merge forward; long pieces are cut at the
last PyThaiNLP word boundary within the cap.
"""

from __future__ import annotations

import functools
import re

from livekit.agents.tokenize import token_stream, tokenizer
from pythainlp.tokenize import word_tokenize

_WS_RE = re.compile(r"\s+")
_PUNCT = set(".!?ฯ…")


def _is_thai(ch: str) -> bool:
    return "฀" <= ch <= "๿"


def _raw_boundaries(text: str) -> list[int]:
    """Start offsets of every segment after the first (end of a whitespace run)."""
    cuts = []
    for m in _WS_RE.finditer(text):
        start, end = m.span()
        if start == 0 or end == len(text):
            continue
        prev = text[start - 1]
        if _is_thai(prev) or prev in _PUNCT or "\n" in m.group():
            cuts.append(end)
    return cuts


def _word_cuts(segment: str, max_len: int) -> list[int]:
    """Relative cut offsets so every sub-piece of `segment` is <= max_len chars."""
    bounds, pos = [], 0
    for w in word_tokenize(segment, engine="newmm", keep_whitespace=True):
        pos += len(w)
        bounds.append(pos)
    cuts, start = [], 0
    while len(segment) - start > max_len:
        limit = start + max_len
        candidates = [b for b in bounds if start < b <= limit]
        cut = candidates[-1] if candidates else limit
        cuts.append(cut)
        start = cut
    return cuts


def split_thai_sentences(
    text: str, *, min_sentence_len: int = 12, max_sentence_len: int = 80
) -> list[tuple[str, int, int]]:
    if not text or not text.strip():
        return []

    starts = [0, *_raw_boundaries(text)]
    segments = [(a, b) for a, b in zip(starts, [*starts[1:], len(text)], strict=True)]

    # merge short pieces forward
    merged: list[tuple[int, int]] = []
    pending: int | None = None
    for a, b in segments:
        a = pending if pending is not None else a
        if len(text[a:b].strip()) < min_sentence_len and b != len(text):
            pending = a
            continue
        pending = None
        merged.append((a, b))

    # hard cap long pieces on word boundaries
    out: list[tuple[str, int, int]] = []
    for a, b in merged:
        piece_start = a
        for rel in _word_cuts(text[a:b], max_sentence_len):
            out.append((text[piece_start : a + rel].strip(), piece_start, a + rel))
            piece_start = a + rel
        out.append((text[piece_start:b].strip(), piece_start, b))
    return [t for t in out if t[0]]


class ThaiSentenceTokenizer(tokenizer.SentenceTokenizer):
    def __init__(
        self, *, min_sentence_len: int = 12, max_sentence_len: int = 80, stream_context_len: int = 8
    ) -> None:
        self._min = min_sentence_len
        self._max = max_sentence_len
        self._ctx = stream_context_len

    def _split(self):
        return functools.partial(
            split_thai_sentences, min_sentence_len=self._min, max_sentence_len=self._max
        )

    def tokenize(self, text: str, *, language: str | None = None) -> list[str]:
        return [t for t, _, _ in self._split()(text)]

    def stream(self, *, language: str | None = None) -> tokenizer.SentenceStream:
        return token_stream.BufferedSentenceStream(
            tokenizer=self._split(),
            min_token_len=self._min,
            min_ctx_len=self._ctx,
            max_token_len=self._max,
        )
