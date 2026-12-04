"""
Tactical Intent Resolver:
Turns natural callouts ("defend right", "counter air", "defend!") into the optimal
card from your current 4-card hand + pro arena tile using Live Threat Radar.
"""

from __future__ import annotations

from backend.core.cards import CARD_MAP, ZONES
from backend.core.models import GameState, HandSlot, ParsedClause


def resolve_clause_to_card(
    clause: ParsedClause,
    state: GameState,
) -> tuple[HandSlot | None, float, float, str]:
    """
    Returns (selected_hand_slot, tile_x, tile_y, resolution_reason).
    If card is named explicitly, locates it in state.hand.
    If tactical intent, picks best card in state.hand + resolves auto-lane via Threat Radar.
    """
    tx, ty = clause.tile_x, clause.tile_y
    zone = clause.zone

    # Auto-lane using OpenCV Threat Radar when user omits left/right ("Defend!" / "Counter air!")
    if zone == "auto":
        if state.threat.lane in ("left", "right") and state.threat.intensity >= 0.25:
            zone = f"defend {state.threat.lane}" if clause.intent != "push" else f"{state.threat.lane} bridge"
            tx, ty = ZONES.get(zone, (9.0, 21.5))
        else:
            tx, ty = ZONES["middle"]

    # Direct card placement
    if clause.kind == "deploy" and clause.card_name:
        for slot in state.hand:
            if slot.card_name.lower() == clause.card_name.lower():
                return slot, tx, ty, f"Matched {slot.card_name} in hand slot {slot.slot + 1}"
        # Card not in hand right now -> return synthetic slot info so HUD reports clearly
        info = CARD_MAP.get(clause.card_name)
        cost = info.cost if info else 4
        return HandSlot(slot=-1, card_name=clause.card_name, elixir_cost=cost, affordable=False), tx, ty, (
            f"{clause.card_name} is not in current 4-card hand"
        )

    # Tactical intent resolution from current 4 hand cards
    if clause.kind == "tactical" and clause.intent:
        candidates: list[tuple[int, HandSlot]] = []
        for slot in state.hand:
            info = CARD_MAP.get(slot.card_name)
            if not info:
                continue
            score = info.default_defense_priority
            if clause.intent == "counter_air":
                if not info.targets_air:
                    continue
                score += 40
            elif clause.intent == "counter_swarm":
                if "splash" in info.roles or "swarm_clear" in info.roles:
                    score += 40
            elif clause.intent == "defend":
                if "building" in info.roles or "ground_defense" in info.roles or "splash" in info.roles:
                    score += 25
                if "anti_hog" in info.roles and zone in ("middle", "auto"):
                    score += 20
            elif clause.intent == "push":
                if "win_con" in info.roles or "fast_push" in info.roles:
                    score += 60
                else:
                    score = 100 - info.cost * 10
            elif clause.intent == "cycle":
                score = 100 - info.cost * 20
            elif clause.intent == "spell_tower":
                if "tower_damage" in info.roles or "spell" in info.roles:
                    score += 50
                else:
                    continue

            # Game-mode adaptive weighting
            if state.game_mode == "sudden_death" and ("building" in info.roles or "spell" in info.roles):
                score += 20
            elif state.game_mode == "triple_elixir" and info.cost >= 4:
                score += 15

            # Prefer affordable cards first
            if state.elixir >= slot.elixir_cost:
                score += 100
            candidates.append((score, slot))

        if candidates:
            candidates.sort(key=lambda pair: pair[0], reverse=True)
            best = candidates[0][1]
            # Anti-hog buildings pull best in center-front (9, 21.5)
            info = CARD_MAP.get(best.card_name)
            if info and "building" in info.roles and clause.intent == "defend":
                tx, ty = ZONES["anti hog"]
            return best, tx, ty, f"Tactical '{clause.intent}' selected {best.card_name} (slot {best.slot + 1})"

    return None, tx, ty, "No matching tactical card in current hand"
