"""
Deep Clash Royale Knowledge Engine (RoyaleVoice PS-AI-01).
Indexes all 120 cards, troop/spell/building combat stats, evolutions,
game modes, and 182 predefined meta decks from knowledge/raw/.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

RAW_DIR = Path(__file__).resolve().parent.parent.parent / "knowledge" / "raw"


def _load_json(filename: str) -> list[dict[str, Any]]:
    path = RAW_DIR / filename
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


class ClashRoyaleKnowledge:
    def __init__(self) -> None:
        self.cards = _load_json("cards.json")
        self.evos = _load_json("cards_evo.json")
        self.troop_stats = _load_json("cards_stats_troop.json")
        self.spell_stats = _load_json("cards_stats_spell.json")
        self.building_stats = _load_json("cards_stats_building.json")
        self.game_modes = _load_json("game_modes.json")
        self.arenas = _load_json("arenas.json")
        self.decks = _load_json("predefined_decks.json")

        self._by_name: dict[str, dict[str, Any]] = {}
        self._troop_by_key: dict[str, dict[str, Any]] = {
            str(x.get("name", "")).lower(): x for x in self.troop_stats
        }
        self._spell_by_key: dict[str, dict[str, Any]] = {
            str(x.get("name", "")).lower(): x for x in self.spell_stats
        }
        self._building_by_key: dict[str, dict[str, Any]] = {
            str(x.get("name", "")).lower(): x for x in self.building_stats
        }

        for c in self.cards:
            name = str(c.get("name", "")).strip()
            if not name:
                continue
            sc_key = str(c.get("sc_key", "")).lower()
            key = str(c.get("key", "")).lower()
            stats = (
                self._troop_by_key.get(sc_key)
                or self._troop_by_key.get(key)
                or self._spell_by_key.get(sc_key)
                or self._spell_by_key.get(key)
                or self._building_by_key.get(sc_key)
                or self._building_by_key.get(key)
                or {}
            )
            self._by_name[name.lower()] = {**c, "combat_stats": stats}

    def get_card(self, name: str) -> dict[str, Any] | None:
        return self._by_name.get(name.strip().lower())

    def summary(self) -> dict[str, int]:
        return {
            "cards": len(self.cards),
            "evolutions": len(self.evos),
            "troop_stats": len(self.troop_stats),
            "spell_stats": len(self.spell_stats),
            "building_stats": len(self.building_stats),
            "game_modes": len(self.game_modes),
            "arenas": len(self.arenas),
            "predefined_decks": len(self.decks),
        }


knowledge = ClashRoyaleKnowledge()
