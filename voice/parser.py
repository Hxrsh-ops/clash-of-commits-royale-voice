"""Turn recognized speech into ordered, structured Commands.

- Aliases and nicknames from data/*.json ("valk" -> valkyrie, "mid" -> middle).
- Compound instructions split on then/and/next, order preserved.
- RapidFuzz used conservatively: long words only, and a near-tie between two
  different words is left uncorrected rather than guessed.
- Ambiguous instructions (two cards or two locations in one clause) are rejected.
- Partial speech: a clause is committed once, as soon as it cannot change meaning.
- Control words (pause / cancel / stop / resume) take priority over plays.
"""
from __future__ import annotations

import dataclasses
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
FILLERS = {"drop", "play", "put", "deploy", "cast", "use", "send", "place", "throw",
           "the", "a", "an", "in", "on", "at", "to", "into", "of", "it", "my", "go",
           "please", "now", "quickly"}
# Frequent speech-to-text slips (accents, plurals) mapped to a known word.
MISHEARS = {"walk": "valk", "volk": "valk", "hug": "hog", "hogg": "hog",
            "night": "knight", "valkyries": "valkyrie", "musketeers": "musketeer",
            "giants": "giant", "fireballs": "fireball", "skeleton": "skeletons",
            "middel": "middle"}
FUZZY_CUTOFF = 85       # minimum similarity to correct a word
FUZZY_MIN_LEN = 6       # never fuzz short words (nicknames are exact aliases instead)
FUZZY_TIE_MARGIN = 5    # two different candidates this close -> ambiguous, no correction


@dataclass
class Rejection:
    text: str
    reason: str


@dataclass
class ParseResult:
    """Output of one parse call."""
    commands: list[Command] = field(default_factory=list)   # new, in spoken order
    control: str | None = None                              # "pause" or "resume"
    rejected: list[Rejection] = field(default_factory=list)  # final clauses not understood


def _load(name: str) -> dict[str, str]:
    """Flat alias file: {"spoken phrase": "canonical_id"}."""
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def _phrase_table(aliases: dict[str, str]) -> dict[tuple[str, ...], str]:
    return {tuple(alias.lower().split()): key for alias, key in aliases.items()}


_COMMAND_FIELDS = {f.name for f in dataclasses.fields(Command)}


def make_command(card: str, location: str, timestamp: float,
                 confidence: float | None = None, **meta) -> Command:
    """Build the shared Command. Extra metadata (id, batch, order, speech_end_s)
    is filled in only for fields the shared schema defines, so this keeps working
    unchanged if Member 3 adds those fields later."""
    extra = {k: v for k, v in meta.items() if k in _COMMAND_FIELDS}
    return Command(card=card, location=location, timestamp=timestamp,
                   confidence=confidence, **extra)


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
        self._done: set[int] = set()        # clause indexes already committed/rejected
        self._control_fired = False

    def reset(self) -> None:
        self._done.clear()
        self._control_fired = False

    # ---- public -----------------------------------------------------------
    def parse(self, text: str, is_final: bool, timestamp: float | None = None,
              confidence: float | None = None) -> ParseResult:
        """Return only clauses not returned before in this utterance."""
        tokens = self.normalize(text)
        result = ParseResult()
        if not tokens:
            return result

        # Pause/cancel/stop beat any play in the same utterance.
        control = next((CONTROL_WORDS[t] for t in tokens if t in CONTROL_WORDS), None)
        if control:
            if not self._control_fired:
                self._control_fired = True
                result.control = control
            return result

        clauses = self._split(tokens)
        ts = timestamp if timestamp is not None else time.monotonic()
        last_open = not is_final and tokens[-1] not in SEPARATORS
        for i, clause in enumerate(clauses):
            if i in self._done:
                continue
            still_open = last_open and i == len(clauses) - 1
            outcome = self._interpret(clause, still_open)
            if outcome is None:                      # wait for more speech
                if not still_open and is_final:
                    self._done.add(i)
                    result.rejected.append(Rejection(" ".join(clause), "incomplete"))
                continue
            self._done.add(i)
            if isinstance(outcome, str):
                result.rejected.append(Rejection(" ".join(clause), outcome))
            else:
                card, loc = outcome
                result.commands.append(make_command(card, loc, ts, confidence))
        return result

    def normalize(self, text: str) -> list[str]:
        tokens = re.sub(r"[^a-z0-9 ]+", " ", text.lower()).split()
        return [self._correct(MISHEARS.get(t, t)) for t in tokens]

    # ---- internals --------------------------------------------------------
    def _correct(self, token: str) -> str:
        if token in self._vocab_set or len(token) < FUZZY_MIN_LEN:
            return token
        top = process.extract(token, self.vocab, scorer=fuzz.ratio, limit=2)
        if not top or top[0][1] < FUZZY_CUTOFF:
            return token
        if len(top) > 1 and top[0][1] - top[1][1] < FUZZY_TIE_MARGIN:
            return token                                     # too close to call
        return top[0][0]

    def _interpret(self, clause: list[str], still_open: bool):
        """(card, location), a rejection reason string, or None to keep waiting."""
        cards = self._all_matches(clause, self.cards)
        locs = self._all_matches(clause, self.locations,
                                 taken={i for _, span in cards for i in span})
        if len({k for k, _ in cards}) > 1:
            return None if still_open else "ambiguous card"
        if len({k for k, _ in locs}) > 1:
            return None if still_open else "ambiguous location"
        if not cards or not locs:
            return None if still_open else ("no card" if not cards else "no location")
        if still_open and (self._may_change(clause, locs[-1], self.locations)
                           or self._may_change(clause, cards[-1], self.cards)):
            return None
        return cards[0][0], locs[0][0]

    @staticmethod
    def _split(tokens: list[str]) -> list[list[str]]:
        clauses, current = [], []
        for t in tokens:
            if t in SEPARATORS:
                if current:
                    clauses.append(current)
                current = []
            else:
                current.append(t)
        if current:
            clauses.append(current)
        return clauses

    def _all_matches(self, clause: list[str], table: dict, taken: set[int] | None = None
                     ) -> list[tuple[str, range]]:
        """Non-overlapping alias matches, longest phrases first, in spoken order."""
        used = set(taken or ())
        found = []
        for n in range(min(self.max_len, len(clause)), 0, -1):
            for start in range(len(clause) - n + 1):
                span = range(start, start + n)
                if used & set(span):
                    continue
                key = table.get(tuple(clause[start:start + n]))
                if key:
                    found.append((key, span))
                    used |= set(span)
        return sorted(found, key=lambda m: m[1].start)

    @staticmethod
    def _may_change(clause: list[str], match: tuple[str, range], table: dict) -> bool:
        """True if the phrase ends the still-growing text and a longer alias that
        starts with it means something else: "left" -> "left back"."""
        key, span = match
        if span.stop != len(clause):
            return False
        phrase = tuple(clause[span.start:span.stop])
        return any(len(p) > len(phrase) and p[:len(phrase)] == phrase and k != key
                   for p, k in table.items())


def parse_commands(text: str, parser: CommandParser | None = None) -> list[Command]:
    """One-shot helper for a complete sentence: text -> list[Command] in order."""
    p = parser or CommandParser()
    p.reset()
    return p.parse(text, is_final=True).commands
