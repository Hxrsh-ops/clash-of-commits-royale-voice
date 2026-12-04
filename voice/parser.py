"""Turn recognized speech into structured Commands.

Cards must be said by their full name ("hog rider", not "hog"). Also handles
strict fuzzy matching of near-misses, several
commands in one sentence ("... then ..."), control words (cancel/stop/resume)
and partial speech results without firing the same command twice.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from rapidfuzz import fuzz, process

from core.schemas import Command

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

SEPARATORS = {"then", "and", "next", "also", "after"}
CONTROL_WORDS = {"cancel": "pause", "stop": "pause", "pause": "pause", "resume": "resume"}
FILLERS = {"drop", "play", "put", "deploy", "cast", "use", "send", "place",
           "the", "a", "in", "on", "at", "to", "into", "of", "it", "my", "go"}
# Common speech-to-text slips that map onto words of a full card name.
MISHEARS = {"night": "knight", "valkyries": "valkyrie", "musketeers": "musketeer",
            "giants": "giant", "fireballs": "fireball"}
FUZZY_CUTOFF = 85      # strict: near-misses of full names only
FUZZY_MIN_LEN = 6      # short words (nicknames like 'arrow') are never fuzzed


@dataclass
class ParseResult:
    """Output of one parse call: new commands and/or a control action."""
    commands: list[Command] = field(default_factory=list)
    control: str | None = None          # "pause" (clear queue) or "resume"


def _load(name: str) -> dict[str, str]:
    """Flat alias file: {"spoken phrase": "canonical_id"}."""
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def _phrase_table(aliases: dict[str, str]) -> dict[tuple[str, ...], str]:
    return {tuple(alias.lower().split()): key for alias, key in aliases.items()}


class CommandParser:
    """Stateful parser for one utterance; call reset() after each final result."""

    def __init__(self, card_aliases: dict | None = None,
                 location_aliases: dict | None = None) -> None:
        self.cards = _phrase_table(card_aliases or _load("card_aliases.json"))
        self.locations = _phrase_table(location_aliases or _load("location_aliases.json"))
        self.max_len = max(len(p) for p in (*self.cards, *self.locations))
        self.vocab = sorted({w for p in (*self.cards, *self.locations) for w in p}
                            | SEPARATORS | set(CONTROL_WORDS) | FILLERS)
        self._vocab_set = set(self.vocab)
        self._fired: set[int] = set()
        self._control_fired = False

    def reset(self) -> None:
        self._fired.clear()
        self._control_fired = False

    # ---- public -----------------------------------------------------------
    def parse(self, text: str, is_final: bool, timestamp: float | None = None,
              confidence: float | None = None) -> ParseResult:
        """Return only commands that have not been returned yet for this utterance."""
        tokens = self.normalize(text)
        result = ParseResult()
        if not tokens:
            return result

        control = next((CONTROL_WORDS[t] for t in tokens if t in CONTROL_WORDS), None)
        if control:
            if not self._control_fired:
                self._control_fired = True
                result.control = control
            return result

        segments = self._split(tokens)
        ts = timestamp if timestamp is not None else time.monotonic()
        last_open = not is_final and tokens[-1] not in SEPARATORS
        for i, seg in enumerate(segments):
            if i in self._fired:
                continue
            card = self._match(seg, self.cards)
            loc = self._match(seg, self.locations, exclude=card[1] if card else None)
            if not card or not loc:
                continue
            still_open = last_open and i == len(segments) - 1
            if still_open and self._may_change(seg, loc, self.locations):
                continue
            self._fired.add(i)
            result.commands.append(Command(card=card[0], location=loc[0],
                                           timestamp=ts, confidence=confidence))
        return result

    def normalize(self, text: str) -> list[str]:
        tokens = re.sub(r"[^a-z0-9 ]+", " ", text.lower()).split()
        out = []
        for t in tokens:
            t = MISHEARS.get(t, t)
            if t not in self._vocab_set and len(t) >= FUZZY_MIN_LEN:
                hit = process.extractOne(t, self.vocab, scorer=fuzz.ratio,
                                         score_cutoff=FUZZY_CUTOFF)
                if hit:
                    t = hit[0]
            out.append(t)
        return out

    # ---- internals --------------------------------------------------------
    @staticmethod
    def _split(tokens: list[str]) -> list[list[str]]:
        segments, current = [], []
        for t in tokens:
            if t in SEPARATORS:
                if current:
                    segments.append(current)
                current = []
            else:
                current.append(t)
        if current:
            segments.append(current)
        return segments

    def _match(self, seg: list[str], table: dict, exclude: range | None = None
               ) -> tuple[str, range] | None:
        """Longest alias phrase in seg -> (key, token span). Earliest wins ties."""
        best = None
        for n in range(min(self.max_len, len(seg)), 0, -1):
            for start in range(len(seg) - n + 1):
                span = range(start, start + n)
                if exclude and set(span) & set(exclude):
                    continue
                key = table.get(tuple(seg[start:start + n]))
                if key:
                    best = (key, span)
                    break
            if best:
                break
        return best

    @staticmethod
    def _may_change(seg: list[str], loc: tuple[str, range], table: dict) -> bool:
        """True if the location phrase ends the (still growing) text and a longer
        alias starting with it would mean a different place: "left" -> "left back"."""
        key, span = loc
        if span.stop != len(seg):
            return False
        phrase = tuple(seg[span.start:span.stop])
        return any(len(p) > len(phrase) and p[:len(phrase)] == phrase and k != key
                   for p, k in table.items())


def parse_commands(text: str, parser: CommandParser | None = None) -> list[Command]:
    """One-shot helper for a complete sentence: text -> list[Command]."""
    p = parser or CommandParser()
    p.reset()
    return p.parse(text, is_final=True).commands
