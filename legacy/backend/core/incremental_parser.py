"""
Incremental Streaming Voice Command Parser (Zero End-of-Sentence Wait!).

As ASR streams partial transcripts (e.g. "deploy valkyrie in the middle and then defend right"):
  1. Immediately emits Valkyrie -> middle the moment "middle" arrives (no waiting for "and then defend right"!).
  2. Advances consumed cursor so the second half ("and then defend right") streams cleanly next.
  3. Rejects ambient hall chatter ("bro pass the charger") with zero false drops.
  4. Deduplicates ASR partial jitter within a 1.2s cooldown window.
"""

from __future__ import annotations

import difflib
import re
import time
import uuid

from backend.core.cards import ALIAS_TO_CARD, CARD_MAP, ZONES
from backend.core.models import ParsedClause

CONNECTOR_RE = re.compile(r"\b(and then|then|and|also|next)\b|,")
CONTROL_STOP_WORDS = {"stop", "cancel", "abort", "clear queue", "cancel queue"}
ABILITY_TRIGGERS = {"use ability", "activate ability", "champion ability", "ability"}
WAKE_TRIGGERS = {"hey lexi", "wake up lexi", "lexi", "lexie", "alexi", "alexis", "hey alexis", "legacy", "lex", "alex"}
AMBIGUOUS_ZONE_PREFIXES = {
    "left", "right", "bridge", "back", "enemy", "defend left", "defend right",
    # These are complete locations in some utterances and prefixes in others.
    # Wait for the next word/short pause so “left side bridge” isn't sent as “left side”.
    "left side", "right side", "far left", "far right", "outer left", "outer right",
    "back left", "back right", "left back", "right back", "their left", "their right",
    "my left", "my right", "our left", "our right", "behind king", "in front of king",
}
CHANGE_DECK_RE = re.compile(r"\b(?:change|switch|select|choose)\s+(?:(?:my|the)\s+)?decks?\b")
DECK_SLOT_RE = re.compile(r"\bdeck\s+(?:[1-5]|one|two|three|four|five)\b")
HAND_SLOT_RE = re.compile(
    r"^(?:(?:play|use|deploy|drop|place)\s+)?(?:(?:card|slot)\s+(?P<number>[1-4]|one|two|three|four|first|second|third|fourth)|(?P<ordinal>first|second|third|fourth)\s+(?:card|slot))\b"
)
BARE_PLAY_SLOT_RE = re.compile(r"^(?:play|use)\s+(?P<number>[1-4]|one|two|three|four|for|first|second|third|fourth)\b")
HAND_SLOT_NUMBERS = {"1": 0, "one": 0, "first": 0, "2": 1, "two": 1, "second": 1,
                     "3": 2, "three": 2, "third": 2, "4": 3, "four": 3, "for": 3, "fourth": 3}
SLEEP_TRIGGERS = {"sleep lexi", "go to sleep", "minimize lexi", "hide lexi", "sleep", "minimize"}

NAV_TRIGGERS: dict[str, str] = {
    # Dialog / Popups (checked before generic cancel so "click cancel" taps the red button!)
    "click cancel": "nav_dialog_cancel",
    "tap cancel": "nav_dialog_cancel",
    "press cancel": "nav_dialog_cancel",
    "hit cancel": "nav_dialog_cancel",
    "cancel button": "nav_dialog_cancel",
    "dont exit": "nav_dialog_cancel",
    "dismiss": "nav_dialog_cancel",
    "click ok": "nav_ok",
    "tap ok": "nav_ok",
    "press ok": "nav_ok",
    "hit ok": "nav_ok",
    "confirm": "nav_ok",
    "play again": "nav_play_again",
    "continue": "nav_play_again",
    "go back": "nav_back",
    "close popup": "nav_back",
    "close menu": "nav_back",
    # Battle & Mode Selector
    "start battle": "nav_battle",
    "start a battle": "nav_battle",
    "start match": "nav_battle",
    "start game": "nav_battle",
    "battle now": "nav_battle",
    "play battle": "nav_battle",
    "play match": "nav_battle",
    "find match": "nav_battle",
    "change mode": "nav_mode_select",
    "switch mode": "nav_mode_select",
    "game mode": "nav_mode_select",
    "trophy road": "nav_mode_select",
    "merge tactics": "nav_mode_select",
    "open pass": "nav_pass_royale",
    "pass royale": "nav_pass_royale",
    "open settings": "nav_top_menu",
    "open menu": "nav_top_menu",
    # Bottom 5 Tabs (all natural phrasings)
    "open shop": "nav_tab_shop",
    "go to shop": "nav_tab_shop",
    "go shop": "nav_tab_shop",
    "show shop": "nav_tab_shop",
    "shop tab": "nav_tab_shop",
    "open store": "nav_tab_shop",
    "shop": "nav_tab_shop",
    "open decks": "nav_tab_decks",
    "open deck": "nav_tab_decks",
    "go to decks": "nav_tab_decks",
    "go to deck": "nav_tab_decks",
    "show decks": "nav_tab_decks",
    "my decks": "nav_tab_decks",
    "my deck": "nav_tab_decks",
    "decks tab": "nav_tab_decks",
    "open cards": "nav_tab_decks",
    "collection": "nav_tab_decks",
    "decks": "nav_tab_decks",
    "go home": "nav_tab_home",
    "go to home": "nav_tab_home",
    "back to home": "nav_tab_home",
    "return home": "nav_tab_home",
    "home screen": "nav_tab_home",
    "home tab": "nav_tab_home",
    "main menu": "nav_tab_home",
    "battle tab": "nav_tab_home",
    "home": "nav_tab_home",
    "open clan": "nav_tab_clan",
    "go to clan": "nav_tab_clan",
    "show clan": "nav_tab_clan",
    "open social": "nav_tab_clan",
    "go to social": "nav_tab_clan",
    "show social": "nav_tab_clan",
    "social tab": "nav_tab_clan",
    "friends": "nav_tab_clan",
    "leaderboard": "nav_tab_clan",
    "social": "nav_tab_clan",
    "clan": "nav_tab_clan",
    "open events": "nav_tab_events",
    "go to events": "nav_tab_events",
    "show events": "nav_tab_events",
    "events tab": "nav_tab_events",
    "tournaments": "nav_tab_events",
    "events": "nav_tab_events",
    # Emotes & Deck slots
    "good game": "nav_emote_gg",
    "well played": "nav_emote_wp",
    "emote": "nav_emote_gg",
    "deck 1": "nav_deck_1",
    "deck one": "nav_deck_1",
    "first deck": "nav_deck_1",
    "deck 2": "nav_deck_2",
    "deck two": "nav_deck_2",
    "second deck": "nav_deck_2",
    "deck 3": "nav_deck_3",
    "deck three": "nav_deck_3",
    "third deck": "nav_deck_3",
    "deck 4": "nav_deck_4",
    "deck four": "nav_deck_4",
    "fourth deck": "nav_deck_4",
    "deck 5": "nav_deck_5",
    "deck five": "nav_deck_5",
    "fifth deck": "nav_deck_5",
}

TACTICAL_TRIGGERS: dict[str, str] = {
    "counter air": "counter_air",
    "anti air": "counter_air",
    "stop balloon": "counter_air",
    "counter swarm": "counter_swarm",
    "clear swarm": "counter_swarm",
    "defend": "defend",
    "guard": "defend",
    "hold": "defend",
    "cover": "defend",
    "protect tower": "defend",
    "guard tower": "defend",
    "hold tower": "defend",
    "cover tower": "defend",
    "defend tower": "defend",
    "counter": "defend",
    "protect": "defend",
    "push": "push",
    "attack": "push",
    "cycle": "cycle",
    "spell": "spell_tower",
}

FILLER_WORDS = {
    "deploy", "drop", "place", "put", "play", "use", "throw", "cast", "send",
    "the", "in", "on", "at", "to", "into", "my", "please", "bro", "quickly", "now",
    "and", "then", "also", "next", "a", "an",
}

# Build sorted alias keys longest-first for greedy phrase matching
_SORTED_ALIASES = sorted(ALIAS_TO_CARD.keys(), key=len, reverse=True)
_SORTED_ZONES = sorted(ZONES.keys(), key=len, reverse=True)
_SORTED_TACTICAL = sorted(TACTICAL_TRIGGERS.keys(), key=len, reverse=True)
_ALL_CARD_TOKENS = list(ALIAS_TO_CARD.keys())


def _normalize(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\s]", " ", text.lower())
    # Repair recurring, domain-specific ASR substitutions seen in the supplied
    # transcripts. Keep these narrow so unrelated speech is not turned into taps.
    cleaned = re.sub(r"\bjay\s+ant\b", "giant", cleaned)
    cleaned = re.sub(r"\bvalkyries\b", "valkyrie", cleaned)
    cleaned = re.sub(r"\bfruitless\s+battery\b", "fireball", cleaned)
    cleaned = re.sub(r"\bfireball\s+(on|at|to)\s+(?:the\s+)?laptop\b", r"fireball \1 the left tower", cleaned)
    cleaned = re.sub(r"\b(?:define|defines|defined|defining)\s+(?:the\s+)?(left|right)\s+tower\b", r"defend \1 tower", cleaned)
    cleaned = re.sub(r"\bdiffering\s+(?:the\s+)?main\s+towel\b", "defend the main tower", cleaned)
    cleaned = re.sub(r"\bmain\s+towel\b", "main tower", cleaned)
    cleaned = re.sub(r"\bthe\s+(left|right)\s+of\s+way\b", r"\1 lane", cleaned)
    # Windows dictation commonly hears the short word "slot" as "slow".
    # Correct only in a clear hand-slot command context; leave ordinary prose alone.
    cleaned = re.sub(r"\b(play|use|deploy|drop|place)\s+(?:slow|sloat)\s+(?=(?:[1-4]|one|two|to|too|three|tree|four|for)\b)", r"\1 slot ", cleaned)
    cleaned = re.sub(r"\bslot\s+too\b", "slot two", cleaned)
    cleaned = re.sub(r"\bslot\s+to\b", "slot two", cleaned)
    cleaned = re.sub(r"\bslot\s+tree\b", "slot three", cleaned)
    cleaned = re.sub(r"\bslot\s+for\b", "slot four", cleaned)
    cleaned = re.sub(r"\b(play|use)\s+for\s+(?=(?:on|at|in|left|right|middle)\b)", r"\1 four ", cleaned)
    cleaned = re.sub(r"\b(play|use)\s+(?:to|too)\s+(?=(?:on|at|in|left|right|middle)\b)", r"\1 two ", cleaned)
    cleaned = re.sub(r"\bmega\s+(?:night|nite)\b", "mega knight", cleaned)
    cleaned = re.sub(r"\bvalk(?:er|ir|yr)ie\b", "valkyrie", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _fuzzy_find_card(norm_text: str) -> tuple[str | None, int]:
    """Return (canonical_card_name, end_char_index) if confident match exists."""
    for alias in _SORTED_ALIASES:
        m = re.search(rf"\b{re.escape(alias)}\b", norm_text)
        if m:
            return ALIAS_TO_CARD[alias], m.end()

    # Token-level fuzzy check for phonetic Whisper slips ("valkerie" -> "valkyrie")
    for m in re.finditer(r"\b[a-z]{4,}\b", norm_text):
        tok = m.group(0)
        if tok in FILLER_WORDS or tok in ZONES or tok in TACTICAL_TRIGGERS:
            continue
        matches = difflib.get_close_matches(tok, _ALL_CARD_TOKENS, n=1, cutoff=0.80)
        if matches:
            return ALIAS_TO_CARD[matches[0]], m.end()
    return None, -1


def _find_zone(norm_text: str) -> tuple[str | None, int]:
    for z in _SORTED_ZONES:
        m = re.search(rf"\b{re.escape(z)}\b", norm_text)
        if m:
            return z, m.end()
    return None, -1


def _find_tactical(norm_text: str) -> tuple[str | None, int]:
    for t in _SORTED_TACTICAL:
        m = re.search(rf"\b{re.escape(t)}\b", norm_text)
        if m:
            return TACTICAL_TRIGGERS[t], m.end()
    return None, -1


class IncrementalCommandParser:
    """
    Stateful streaming parser.
    Call feed_partial(full_utterance_text) on every ASR partial update,
    and finalize_utterance() when VAD detects utterance end.
    """

    def __init__(self, dedupe_window_sec: float = 1.2) -> None:
        self.dedupe_window_sec = dedupe_window_sec
        self.consumed_len: int = 0
        self._last_norm: str = ""
        self._last_fired: dict[str, float] = {}
        self.require_wake_word: bool = False
        self.awake: bool = True

    def reset_utterance(self) -> None:
        self.consumed_len = 0
        self._last_norm = ""
        # Dedupe protects against ASR partial revisions inside one utterance only.
        # A new utterance may legitimately repeat the same command immediately.
        self._last_fired.clear()

    def _is_duplicate(self, key: str) -> bool:
        now = time.monotonic()
        # prune stale entries
        self._last_fired = {
            k: ts for k, ts in self._last_fired.items() if now - ts < self.dedupe_window_sec
        }
        if key in self._last_fired:
            return True
        self._last_fired[key] = now
        return False

    def feed_partial(
        self,
        raw_transcript: str,
        is_final: bool = False,
        bypass_wake: bool = False,
        flush: bool = False,
    ) -> list[ParsedClause]:
        """
        Inspect only the unconsumed tail of the streaming transcript.
        Emits any complete clause IMMEDIATELY without waiting for is_final=True.
        """
        norm = _normalize(raw_transcript)
        if not norm:
            return []

        if self.consumed_len > len(norm) or (
            self.consumed_len > 0 and not norm.startswith(self._last_norm[: self.consumed_len])
        ):
            self.consumed_len = 0
        self._last_norm = norm

        clauses: list[ParsedClause] = []

        while self.consumed_len < len(norm):
            tail = norm[self.consumed_len :].lstrip()
            lead_trim = len(norm[self.consumed_len :]) - len(tail)
            if not tail:
                break

            t0 = time.perf_counter()

            # -1. Wake word ("lexi" / "hey lexi") and Sleep triggers
            matched_wake = False
            for w in sorted(WAKE_TRIGGERS, key=len, reverse=True):
                m_w = re.search(rf"\b{re.escape(w)}\b", tail)
                if m_w and m_w.start() <= 16:
                    self.awake = True
                    self.consumed_len += lead_trim + m_w.end()
                    if not self._is_duplicate("wake:lexi"):
                        clauses.append(
                            ParsedClause(
                                clause_id=uuid.uuid4().hex[:8],
                                raw_text=tail[: m_w.end()],
                                kind="wake",
                                intent="wake",
                                zone="ui",
                                parse_ms=round((time.perf_counter() - t0) * 1000, 2),
                            )
                        )
                    matched_wake = True
                    break
            if matched_wake:
                continue

            matched_sleep = False
            for s_w in sorted(SLEEP_TRIGGERS, key=len, reverse=True):
                m_s = re.search(rf"\b{re.escape(s_w)}\b", tail)
                if m_s and m_s.start() <= 14:
                    self.awake = False
                    self.consumed_len += lead_trim + m_s.end()
                    if not self._is_duplicate("wake:sleep"):
                        clauses.append(
                            ParsedClause(
                                clause_id=uuid.uuid4().hex[:8],
                                raw_text=tail[: m_s.end()],
                                kind="wake",
                                intent="sleep",
                                zone="ui",
                                parse_ms=round((time.perf_counter() - t0) * 1000, 2),
                            )
                        )
                    matched_sleep = True
                    break
            if matched_sleep:
                continue

            if self.require_wake_word and not self.awake and not bypass_wake:
                # Ignore voice commands until "Lexi" wakes the assistant
                break

            # -0.5 Hands-Free Full Clash Royale UI Navigation & Emotes
            specific_deck = re.search(
                r"\b(?:change|switch|select|choose)\s+(?:(?:my|the)\s+)?decks?\s+(?:to\s+)?deck\s+(1|2|3|4|5|one|two|three|four|five)\b",
                tail,
            )
            if specific_deck and specific_deck.start() <= 5:
                deck_word = specific_deck.group(1)
                deck_number = HAND_SLOT_NUMBERS.get(deck_word, {"5": 4, "five": 4}.get(deck_word, 0)) + 1
                self.consumed_len += lead_trim + specific_deck.end()
                clauses.append(ParsedClause(
                    clause_id=uuid.uuid4().hex[:8], raw_text=tail[:specific_deck.end()],
                    kind="nav", intent=f"nav_deck_{deck_number}", zone="menu",
                    parse_ms=round((time.perf_counter() - t0) * 1000, 2),
                ))
                continue
            change_deck = CHANGE_DECK_RE.search(tail)
            if change_deck and change_deck.start() <= 5 and not DECK_SLOT_RE.search(tail):
                if change_deck.end() == len(tail) and not is_final and not flush:
                    break
                self.consumed_len += lead_trim + change_deck.end()
                clauses.append(
                    ParsedClause(
                        clause_id=uuid.uuid4().hex[:8],
                        raw_text=tail[: change_deck.end()],
                        kind="clarify",
                        intent="deck_slot",
                        zone="menu",
                        parse_ms=round((time.perf_counter() - t0) * 1000, 2),
                    )
                )
                continue

            matched_nav = False
            for nav_phrase in sorted(NAV_TRIGGERS.keys(), key=len, reverse=True):
                m_nav = re.search(rf"\b{re.escape(nav_phrase)}\b", tail)
                # Navigation phrases must begin the current clause. Searching
                # later in recognized speech made "play slot two again" tap
                # the menu's unrelated Play Again control.
                if m_nav and m_nav.start() <= 5:
                    nav_intent = NAV_TRIGGERS[nav_phrase]
                    self.consumed_len += lead_trim + m_nav.end()
                    if not self._is_duplicate(f"nav:{nav_intent}"):
                        clauses.append(
                            ParsedClause(
                                clause_id=uuid.uuid4().hex[:8],
                                raw_text=tail[: m_nav.end()],
                                kind="nav",
                                intent=nav_intent,
                                zone="menu",
                                parse_ms=round((time.perf_counter() - t0) * 1000, 2),
                            )
                        )
                    matched_nav = True
                    break
            if not matched_nav:
                # Bare "battle" (not "battle ram" / "battle healer") -> tap Battle button!
                m_bat = re.search(r"\bbattle\b(?!\s+(?:ram|healer))", tail)
                if m_bat and m_bat.start() <= 12:
                    self.consumed_len += lead_trim + m_bat.end()
                    if not self._is_duplicate("nav:nav_battle"):
                        clauses.append(
                            ParsedClause(
                                clause_id=uuid.uuid4().hex[:8],
                                raw_text=tail[: m_bat.end()],
                                kind="nav",
                                intent="nav_battle",
                                zone="menu",
                                parse_ms=round((time.perf_counter() - t0) * 1000, 2),
                            )
                        )
                    matched_nav = True
            if matched_nav:
                continue

            # 0. Instant stop / cancel control check
            matched_ctrl = False
            for ctrl in CONTROL_STOP_WORDS:
                m_ctrl = re.search(rf"\b{re.escape(ctrl)}\b", tail)
                if m_ctrl and m_ctrl.start() <= 12:
                    key = f"control:{ctrl}"
                    self.consumed_len += lead_trim + m_ctrl.end()
                    if not self._is_duplicate(key):
                        clauses.append(
                            ParsedClause(
                                clause_id=uuid.uuid4().hex[:8],
                                raw_text=tail[: m_ctrl.end()],
                                kind="control",
                                intent="cancel",
                                zone="none",
                                parse_ms=round((time.perf_counter() - t0) * 1000, 2),
                            )
                        )
                    matched_ctrl = True
                    break
            if matched_ctrl:
                continue

            # 0b. Instant Champion Ability activation
            matched_ab = False
            for ab in sorted(ABILITY_TRIGGERS, key=len, reverse=True):
                m_ab = re.search(rf"\b{re.escape(ab)}\b", tail)
                if m_ab and m_ab.start() <= 15:
                    key = "ability:champion"
                    self.consumed_len += lead_trim + m_ab.end()
                    if not self._is_duplicate(key):
                        clauses.append(
                            ParsedClause(
                                clause_id=uuid.uuid4().hex[:8],
                                raw_text=tail[: m_ab.end()],
                                kind="ability",
                                intent="ability",
                                zone="champion",
                                parse_ms=round((time.perf_counter() - t0) * 1000, 2),
                            )
                        )
                    matched_ab = True
                    break
            if matched_ab:
                continue

            # Split on first connector ONLY IF a complete clause already sits before it,
            # OR inspect the current leading segment before any connector.
            conn = CONNECTOR_RE.search(tail)
            segment = tail[: conn.start()].strip() if conn else tail
            if not segment:
                # Leading connector ("and then ...") -> skip connector and continue
                if conn:
                    self.consumed_len += lead_trim + conn.end()
                    continue
                break

            # A negated deployment is never a deployment. Consume only that clause,
            # so a following positive order after "but/then" can still be handled.
            if re.match(r"^(?:do not|don t|dont|never|no)\b", segment):
                end_pos = conn.end() if conn else len(segment)
                self.consumed_len += lead_trim + end_pos
                if not conn:
                    break
                continue

            # Explicit hand-slot commands remain usable when card art is
            # ambiguous: "play slot two at left bridge" / "third card middle".
            slot_match = HAND_SLOT_RE.match(segment) or BARE_PLAY_SLOT_RE.match(segment)
            if slot_match:
                groups = slot_match.groupdict()
                slot_word = groups.get("number") or groups.get("ordinal")
                slot_idx = HAND_SLOT_NUMBERS[slot_word]
                zone, zone_end = _find_zone(segment[slot_match.end():])
                if zone:
                    zone_end += slot_match.end()
                if zone == "bridge":
                    end_pos = max(slot_match.end(), zone_end)
                    self.consumed_len += lead_trim + end_pos
                    clauses.append(ParsedClause(
                        clause_id=uuid.uuid4().hex[:8], raw_text=segment[:end_pos].strip(),
                        kind="clarify", slot=slot_idx, intent="bridge_side", zone="bridge",
                        parse_ms=round((time.perf_counter() - t0) * 1000, 2),
                    ))
                    continue
                if (zone in AMBIGUOUS_ZONE_PREFIXES and zone_end >= len(segment)
                        and not conn and not is_final and not flush):
                    break
                if not zone and not conn and not is_final and not flush:
                    break
                if not zone:
                    end_pos = conn.start() if conn else slot_match.end()
                    self.consumed_len += lead_trim + end_pos
                    clauses.append(ParsedClause(
                        clause_id=uuid.uuid4().hex[:8], raw_text=segment[:end_pos].strip(),
                        kind="clarify", slot=slot_idx, intent="slot_position", zone="none",
                        parse_ms=round((time.perf_counter() - t0) * 1000, 2),
                    ))
                    if conn:
                        self.consumed_len = max(self.consumed_len, len(norm) - len(tail) + conn.end())
                    continue
                target_zone = zone or "middle"
                tx, ty = ZONES.get(target_zone, ZONES["middle"])
                end_pos = max(slot_match.end(), zone_end)
                if conn and conn.start() <= end_pos + 2:
                    end_pos = conn.end()
                key = f"deploy_slot:{slot_idx}:{target_zone}"
                self.consumed_len += lead_trim + end_pos
                if not self._is_duplicate(key):
                    clauses.append(ParsedClause(
                        clause_id=uuid.uuid4().hex[:8], raw_text=segment[:end_pos].strip(),
                        kind="deploy_slot", slot=slot_idx, zone=target_zone, tile_x=tx, tile_y=ty,
                        parse_ms=round((time.perf_counter() - t0) * 1000, 2),
                    ))
                continue

            zone, zone_end = _find_zone(segment)
            tactical, tac_end = _find_tactical(segment)

            # "defend right tower" -> swallow the trailing "tower" so it is not parsed as a card
            tower_swallowed = False
            if zone in ("defend left", "defend right"):
                m_tw = re.match(r"\s+tower\b", segment[zone_end:])
                if m_tw:
                    zone_end += m_tw.end()
                    tower_swallowed = True

            # Never read a zone word ("... right tower") as a card ("Inferno Tower").
            card_segment = segment
            if zone:
                z0 = max(0, segment.find(zone))
                card_segment = segment[:z0] + " " * (zone_end - z0) + segment[zone_end:]
            # Defensive verbs such as "guard" are also card aliases (Guards).
            # Remove the matched intent token before looking for a card name.
            if tactical:
                for phrase in _SORTED_TACTICAL:
                    if TACTICAL_TRIGGERS[phrase] != tactical:
                        continue
                    match = re.search(rf"\b{re.escape(phrase)}\b", segment)
                    if match:
                        card_segment = card_segment[:match.start()] + " " * len(phrase) + card_segment[match.end():]
                        break
            card, card_end = _fuzzy_find_card(card_segment)

            # A trailing bare `left` / `right` / `bridge` may still become `left bridge`,
            # `right tower`, `bridge left`... Hold it for the next word (or a ~200 ms flush).
            if (
                zone in AMBIGUOUS_ZONE_PREFIXES
                and not tower_swallowed
                and zone_end >= len(segment)
                and conn is None
                and not is_final
                and not flush
            ):
                break

            # Case 1: Card + Zone complete -> FIRE IMMEDIATELY (even mid-sentence!)
            if card and zone:
                end_pos = max(card_end, zone_end)
                if zone == "bridge":
                    self.consumed_len += lead_trim + end_pos
                    clauses.append(
                        ParsedClause(
                            clause_id=uuid.uuid4().hex[:8],
                            raw_text=segment[:end_pos].strip(),
                            kind="clarify",
                            card_name=card,
                            intent="bridge_side",
                            zone=zone,
                            parse_ms=round((time.perf_counter() - t0) * 1000, 2),
                        )
                    )
                    continue
                tx, ty = ZONES[zone]
                # Spells targeting "left"/"right" without "bridge" default toward enemy tower unless "defend"
                if "spell" in CARD_MAP[card].roles and zone in ("left", "right"):
                    tx, ty = ZONES[f"{zone} bridge"]
                key = f"deploy:{card}:{zone}"
                self.consumed_len += lead_trim + end_pos
                if conn and conn.start() <= end_pos + 2:
                    self.consumed_len = max(self.consumed_len, len(norm) - len(tail) + conn.end())
                if not self._is_duplicate(key):
                    clauses.append(
                        ParsedClause(
                            clause_id=uuid.uuid4().hex[:8],
                            raw_text=segment[:end_pos].strip(),
                            kind="deploy",
                            card_name=card,
                            zone=zone,
                            tile_x=tx,
                            tile_y=ty,
                            parse_ms=round((time.perf_counter() - t0) * 1000, 2),
                        )
                    )
                continue

            # A card name without a destination must never silently deploy at a
            # guessed location. Ask for the lane/target instead.
            if card and (conn is not None or is_final):
                end_pos = conn.start() if conn else card_end
                self.consumed_len += lead_trim + end_pos
                clauses.append(ParsedClause(
                    clause_id=uuid.uuid4().hex[:8], raw_text=segment,
                    kind="clarify", card_name=card, intent="card_position", zone="none",
                    parse_ms=round((time.perf_counter() - t0) * 1000, 2),
                ))
                if conn:
                    self.consumed_len = max(self.consumed_len, len(norm) - len(tail) + conn.end())
                continue

            # Case 3: Tactical Intent + Zone (e.g., "defend right", "counter air left", "push left bridge")
            if tactical and zone:
                end_pos = max(tac_end, zone_end)
                tx, ty = ZONES[zone]
                clean_zone = zone
                if tactical in ("defend", "counter_air", "counter_swarm") and zone in ("left tower", "right tower"):
                    zone = zone.split()[0]
                    clean_zone = zone
                    tx, ty = ZONES[f"defend {zone}"]
                elif tactical == "defend" and zone.startswith("defend "):
                    clean_zone = zone.removeprefix("defend ")
                elif tactical == "defend" and zone in ("left", "right"):
                    tx, ty = ZONES[f"defend {zone}"]
                elif tactical == "push" and zone in ("left", "right"):
                    tx, ty = ZONES[f"{zone} bridge"]
                key = f"tactical:{tactical}:{clean_zone}"
                self.consumed_len += lead_trim + end_pos
                if conn and conn.start() <= end_pos + 2:
                    self.consumed_len = max(self.consumed_len, len(norm) - len(tail) + conn.end())
                if not self._is_duplicate(key):
                    clauses.append(
                        ParsedClause(
                            clause_id=uuid.uuid4().hex[:8],
                            raw_text=segment[:end_pos].strip(),
                            kind="tactical",
                            intent=tactical,
                            zone=clean_zone,
                            tile_x=tx,
                            tile_y=ty,
                            parse_ms=round((time.perf_counter() - t0) * 1000, 2),
                        )
                    )
                continue

            # Case 4: Bare tactical intent ("defend!" / "counter air!" / "cycle!") when utterance ends or connector appears
            if tactical and (conn is not None or is_final):
                end_pos = conn.end() if conn else tac_end
                key = f"tactical:{tactical}:auto"
                self.consumed_len += lead_trim + end_pos
                if not self._is_duplicate(key):
                    clauses.append(
                        ParsedClause(
                            clause_id=uuid.uuid4().hex[:8],
                            raw_text=segment,
                            kind="tactical",
                            intent=tactical,
                            zone="auto",
                            tile_x=9.0,
                            tile_y=21.5,
                            parse_ms=round((time.perf_counter() - t0) * 1000, 2),
                        )
                    )
                continue

            # Incomplete clause still being spoken -> wait for more tokens unless final/connector
            if conn is not None:
                # Non-command chatter before connector -> skip safely!
                self.consumed_len += lead_trim + conn.end()
                continue
            break

        if is_final:
            self.reset_utterance()

        return clauses
