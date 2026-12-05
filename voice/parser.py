"""Turn recognized speech into ordered, validated commands.

Every clause (text between "then" / "and" / ...) is checked against the
dictionary in data/command_grammar.json. Words are classified as
CARD, LOCATION, UI, NUMBER, FILLER or unknown; fillers are dropped and the
remaining class sequence must exactly match a pattern, e.g.

    "drop valk in the middle"  -> CARD LOCATION  -> deploy valkyrie @ middle
    "deck two"                 -> UI NUMBER      -> select_deck(2)
    "valk hog middle"          -> CARD CARD LOCATION -> ignored
    "bro pass the charger"     -> unknown words  -> ignored

A clause is passed only once it is complete: its pattern matches and no
further word could change its meaning ("valk left" waits, since it could
still become "left back"; "deck" waits for its number). Each clause is
passed once per utterance. Control words (pause / cancel / stop / resume)
take priority over everything else in the utterance.
"""
from __future__ import annotations

import dataclasses
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from rapidfuzz import fuzz, process

from core.schemas import Command

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _load(name: str) -> dict:
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


GRAMMAR = _load("command_grammar.json")
SEPARATORS: set[str] = set(GRAMMAR["separators"])
CONTROL_WORDS: dict[str, str] = GRAMMAR["controls"]
FILLERS: set[str] = set(GRAMMAR["fillers"])
NUMBERS: dict[str, int] = GRAMMAR["numbers"]
PATTERNS: dict[str, list[str]] = GRAMMAR["patterns"]

UNK = "zzunk"            # marker for words the recognizer could not place ([unk])

# Frequent speech-to-text slips (accents, plurals) mapped to a known word.
MISHEARS = {"walk": "valk", "volk": "valk", "hug": "hog", "hogg": "hog",
            "night": "knight", "valkyries": "valkyrie", "musketeers": "musketeer",
            "giants": "giant", "fireballs": "fireball", "middel": "middle",
            "cannons": "cannon"}
FUZZY_CUTOFF = 85       # minimum similarity to correct a word (typed text)
FUZZY_MIN_LEN = 6       # never fuzz short words
FUZZY_TIE_MARGIN = 5    # two different candidates this close -> ambiguous, no correction


@dataclass(frozen=True)
class UiCommand:
    """A menu / button action, e.g. UiCommand("select_deck", 2).
    The controller maps action ids to on-screen buttons (see data/ui_actions.json)."""
    action: str
    number: int | None
    timestamp: float
    confidence: float | None = None
    id: str = field(default_factory=lambda: uuid4().hex)


@dataclass
class Rejection:
    text: str
    reason: str


@dataclass
class ParseResult:
    """Output of one parse call. All lists hold only NEW items, in spoken order."""
    commands: list[Command] = field(default_factory=list)       # card deployments
    ui_commands: list[UiCommand] = field(default_factory=list)  # menu actions
    actions: list[Command | UiCommand] = field(default_factory=list)  # both, in order
    control: str | None = None                                   # "pause" | "resume"
    rejected: list[Rejection] = field(default_factory=list)      # ignored clauses


_COMMAND_FIELDS = {f.name for f in dataclasses.fields(Command)}


def make_command(card: str, location: str, timestamp: float,
                 confidence: float | None = None, **meta) -> Command:
    """Build the shared Command; extra metadata is used only for fields the schema has."""
    extra = {k: v for k, v in meta.items() if k in _COMMAND_FIELDS}
    return Command(card=card, location=location, timestamp=timestamp,
                   confidence=confidence, **extra)


@dataclass(frozen=True)
class _Element:
    cls: str            # CARD | LOCATION | UI | NUMBER | FILLER | UNK
    value: object
    words: tuple[str, ...]


class CommandParser:
    """Stateful parser for one utterance; call reset() after each final result."""

    def __init__(self, card_aliases: dict | None = None,
                 location_aliases: dict | None = None,
                 ui_actions: dict | None = None) -> None:
        ui = ui_actions or _load("ui_actions.json")
        self.ui_number_rule = {a: spec["number"] for a, spec in ui["actions"].items()}
        tables = {
            "CARD": card_aliases or _load("card_aliases.json"),
            "LOCATION": location_aliases or _load("location_aliases.json"),
            "UI": ui["phrases"],
            "NUMBER": NUMBERS,
            "FILLER": {w: w for w in FILLERS},
        }
        self.phrases: dict[tuple[str, ...], tuple[str, object]] = {}
        for cls, table in tables.items():
            for phrase, value in table.items():
                if phrase.startswith("_"):
                    continue
                key = tuple(phrase.lower().split())
                if key in self.phrases and self.phrases[key][0] != "FILLER":
                    raise ValueError(f"phrase {phrase!r} defined twice "
                                     f"({self.phrases[key][0]} and {cls})")
                if key not in self.phrases or cls != "FILLER":
                    self.phrases[key] = (cls, value)
        self.max_len = max(len(p) for p in self.phrases)
        self.vocab = sorted({w for p in self.phrases for w in p}
                            | SEPARATORS | set(CONTROL_WORDS))
        self._vocab_set = set(self.vocab)
        self._done: set[int] = set()
        self._control_fired = False

    def reset(self) -> None:
        self._done.clear()
        self._control_fired = False

    # ---- public -----------------------------------------------------------
    def parse(self, text: str, is_final: bool, timestamp: float | None = None,
              confidence: float | None = None) -> ParseResult:
        tokens = self.normalize(text)
        result = ParseResult()
        if not [t for t in tokens if t != UNK]:
            return result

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
            outcome = self._interpret(clause)
            if isinstance(outcome, str):                       # invalid clause
                if not still_open:                             # final or closed by "then"
                    self._done.add(i)
                    result.rejected.append(Rejection(self._show(clause), outcome))
                continue                                       # partial: may still become valid
            if still_open and self._may_change(clause, outcome):
                continue                                       # complete only when certain
            self._done.add(i)
            action = self._build(outcome, ts, confidence)
            result.actions.append(action)
            (result.commands if isinstance(action, Command) else result.ui_commands).append(action)
        return result

    def normalize(self, text: str) -> list[str]:
        text = text.lower().replace("[unk]", f" {UNK} ")
        tokens = re.sub(r"[^a-z0-9 ]+", " ", text).split()
        return [self._correct(MISHEARS.get(t, t)) for t in tokens]

    # ---- internals --------------------------------------------------------
    def _correct(self, token: str) -> str:
        if token == UNK or token in self._vocab_set or len(token) < FUZZY_MIN_LEN:
            return token
        top = process.extract(token, self.vocab, scorer=fuzz.ratio, limit=2)
        if not top or top[0][1] < FUZZY_CUTOFF:
            return token
        if len(top) > 1 and top[0][1] - top[1][1] < FUZZY_TIE_MARGIN:
            return token
        return top[0][0]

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

    def _elements(self, clause: list[str]) -> list[_Element]:
        """Left-to-right, longest phrase first; words not in any table become UNK."""
        out, i = [], 0
        while i < len(clause):
            for n in range(min(self.max_len, len(clause) - i), 0, -1):
                words = tuple(clause[i:i + n])
                hit = self.phrases.get(words)
                if hit:
                    out.append(_Element(hit[0], hit[1], words))
                    i += n
                    break
            else:
                out.append(_Element("UNK", clause[i], (clause[i],)))
                i += 1
        return out

    def _interpret(self, clause: list[str]):
        """Matched elements (list) or a rejection reason (str)."""
        elems = [e for e in self._elements(clause) if e.cls != "FILLER"]
        while elems and elems[0].cls == "UNK" and elems[0].value == UNK:   # edge noise
            elems.pop(0)
        while elems and elems[-1].cls == "UNK" and elems[-1].value == UNK:
            elems.pop()
        collapsed: list[_Element] = []             # stutter: "valk valk middle"
        for e in elems:
            if not (collapsed and (collapsed[-1].cls, collapsed[-1].value) == (e.cls, e.value)):
                collapsed.append(e)
        elems = collapsed
        unknown = [e.value for e in elems if e.cls == "UNK"]
        if unknown:
            shown = ["(unclear)" if u == UNK else u for u in unknown]
            return "unknown words: " + " ".join(shown)
        signature = " ".join(e.cls for e in elems)
        if not signature:
            return "no command words"
        if signature in PATTERNS.get("deploy", []):
            return elems
        if signature in PATTERNS.get("ui", []):
            ui = next(e for e in elems if e.cls == "UI")
            rule = self.ui_number_rule.get(ui.value, "none")
            has_number = "NUMBER" in signature
            if (has_number and rule in ("required", "optional")) or \
               (not has_number and rule in ("none", "optional")):
                return elems
            return f"{ui.value} {'needs a number' if rule == 'required' else 'takes no number'}"
        return f"not a command pattern: {signature}"

    def _may_change(self, clause: list[str], elems: list[_Element]) -> bool:
        """While speech is still arriving: could the next word change this clause?"""
        all_elems = self._elements(clause)
        if not all_elems:
            return True
        last = all_elems[-1]                     # fillers count: "play" -> "play again"
        n = len(last.words)
        head = [e.cls for e in all_elems[:-1] if e.cls != "FILLER"]
        for p, (cls, value) in self.phrases.items():
            if len(p) > n and p[:n] == last.words and (cls, value) != (last.cls, last.value):
                grown = " ".join(head + ([cls] if cls != "FILLER" else []))
                if any(grown in pats for pats in PATTERNS.values()):
                    return True                  # "left" -> "left back", "battle" -> "battle log"
        if last.cls == "UI" and self.ui_number_rule.get(last.value) == "optional":
            return True                          # "open chest" may get a number
        return False

    @staticmethod
    def _build(elems: list[_Element], ts: float, conf: float | None):
        by = {e.cls: e.value for e in elems}
        if "CARD" in by:
            return make_command(by["CARD"], by["LOCATION"], ts, conf)
        return UiCommand(by["UI"], by.get("NUMBER"), ts, conf)

    @staticmethod
    def _show(clause: list[str]) -> str:
        return " ".join("(unclear)" if t == UNK else t for t in clause)


def parse_commands(text: str, parser: CommandParser | None = None) -> list[Command]:
    """One-shot helper for a complete sentence: text -> card Commands in order."""
    p = parser or CommandParser()
    p.reset()
    return p.parse(text, is_final=True).commands


def parse_actions(text: str, parser: CommandParser | None = None) -> list[Command | UiCommand]:
    """One-shot helper: text -> all actions (deploys and UI) in spoken order."""
    p = parser or CommandParser()
    p.reset()
    return p.parse(text, is_final=True).actions
