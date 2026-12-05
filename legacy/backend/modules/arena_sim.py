"""
Direct-Engine Playable 18x32 Clash Royale Arena Sandbox + Autonomous LEXI AI Copilot.
- Zero screen heuristics: LEXI has direct internal state access to every unit, tower HP,
  elixir tick, and 4-card hand.
- Supports BOTH instant (<1ms) human voice/click deployments AND Autonomous AI Play
  that reads incoming enemy pushes and counters them using RoyaleAPI card roles.
"""

from __future__ import annotations

import math
import random
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from backend.core.cards import CARD_MAP


@dataclass
class ArenaUnit:
    unit_id: str
    owner: str  # "player" | "enemy"
    name: str
    x: float
    y: float
    hp: float
    max_hp: float
    dps: float
    speed: float  # tiles / sec
    attack_range: float
    is_air: bool = False
    targets_air: bool = False
    splash: bool = False
    building: bool = False


@dataclass
class Tower:
    tower_id: str
    owner: str
    lane: str  # "left" | "right" | "king"
    x: float
    y: float
    hp: float
    max_hp: float


def _unit_stats(card_name: str) -> dict[str, Any]:
    info = CARD_MAP.get(card_name)
    roles = info.roles if info else ()
    cost = info.cost if info else 3
    is_air = "flying" in roles
    building = "building" in roles
    splash = "splash" in roles or "swarm_clear" in roles
    targets_air = bool(info.targets_air) if info else False
    if "heavy_tank" in roles:
        return dict(hp=1800, dps=135, speed=1.1, attack_range=1.4, is_air=is_air, targets_air=targets_air, splash=splash, building=building)
    if "mini_tank" in roles or "tank_killer" in roles:
        return dict(hp=1150, dps=170, speed=1.6, attack_range=1.3, is_air=is_air, targets_air=targets_air, splash=splash, building=building)
    if "win_con" in roles:
        return dict(hp=1200, dps=180, speed=2.2, attack_range=1.4, is_air=is_air, targets_air=targets_air, splash=splash, building=building)
    if building:
        return dict(hp=850, dps=145, speed=0.0, attack_range=5.5, is_air=False, targets_air=targets_air, splash=splash, building=True)
    if "ranged" in roles or "air_defense" in roles:
        return dict(hp=580, dps=155, speed=1.7, attack_range=5.2, is_air=is_air, targets_air=True, splash=splash, building=False)
    return dict(hp=380 + cost * 90, dps=110 + cost * 15, speed=1.9, attack_range=1.3, is_air=is_air, targets_air=targets_air, splash=splash, building=False)


class DirectArenaSandbox:
    def __init__(self) -> None:
        self.active: bool = False
        self.auto_play: bool = False
        self.units: list[ArenaUnit] = []
        self.towers: list[Tower] = []
        self.last_ai_thought: str = "Toggle Autonomous AI ON or speak commands to play."
        self._last_enemy_spawn: float = 0.0
        self._last_ai_decision: float = 0.0
        self._last_tick: float = time.monotonic()
        self.reset()

    def reset(self) -> None:
        self.units = []
        self.towers = [
            Tower("e_king", "enemy", "king", 9.0, 3.0, 4000.0, 4000.0),
            Tower("e_left", "enemy", "left", 3.5, 6.5, 2500.0, 2500.0),
            Tower("e_right", "enemy", "right", 14.5, 6.5, 2500.0, 2500.0),
            Tower("p_king", "player", "king", 9.0, 29.0, 4000.0, 4000.0),
            Tower("p_left", "player", "left", 3.5, 25.5, 2500.0, 2500.0),
            Tower("p_right", "player", "right", 14.5, 25.5, 2500.0, 2500.0),
        ]
        self._last_enemy_spawn = time.monotonic() - 3.5
        self._last_ai_decision = time.monotonic()
        self._last_tick = time.monotonic()
        self.last_ai_thought = "Arena ready. Enemy waves incoming!"

    def spawn_unit(self, owner: str, card_name: str, x: float, y: float) -> ArenaUnit | None:
        info = CARD_MAP.get(card_name)
        roles = info.roles if info else ()
        # Spells deal instant AoE damage around (x, y)
        if "spell" in roles and "win_con" not in roles:
            dmg = 420.0 if (info and info.cost >= 4) else 240.0
            radius = 3.8
            for u in self.units:
                if u.owner != owner and math.hypot(u.x - x, u.y - y) <= radius:
                    u.hp -= dmg
            for t in self.towers:
                if t.owner != owner and t.hp > 0 and math.hypot(t.x - x, t.y - y) <= radius:
                    t.hp = max(0.0, t.hp - dmg * 0.35)
            return None

        st = _unit_stats(card_name)
        unit = ArenaUnit(
            unit_id=uuid.uuid4().hex[:8],
            owner=owner,
            name=card_name,
            x=max(1.0, min(17.0, float(x))),
            y=max(2.0, min(30.0, float(y))),
            hp=float(st["hp"]),
            max_hp=float(st["hp"]),
            dps=float(st["dps"]),
            speed=float(st["speed"]),
            attack_range=float(st["attack_range"]),
            is_air=bool(st["is_air"]),
            targets_air=bool(st["targets_air"]),
            splash=bool(st["splash"]),
            building=bool(st["building"]),
        )
        self.units.append(unit)
        return unit

    def spawn_enemy_wave(self, lane: str | None = None) -> ArenaUnit:
        lane = lane or random.choice(["left", "right"])
        card = random.choice(["Hog Rider", "Giant", "Balloon", "Valkyrie", "Minion Horde", "Musketeer"])
        x = 3.5 if lane == "left" else 14.5
        y = 12.5 if card in ("Hog Rider", "Balloon") else 9.0
        return self.spawn_unit("enemy", card, x, y)  # type: ignore[return-value]

    def step(self, vision_engine: Any) -> dict[str, Any] | None:
        """Advance physics, combat, enemy spawns, and optional Autonomous LEXI AI."""
        now = time.monotonic()
        dt = min(0.25, max(0.01, now - self._last_tick))
        self._last_tick = now

        if not self.active:
            return None

        # Spawn enemy pushes every 5.5s so the arena stays lively
        if now - self._last_enemy_spawn >= 5.5 and len([u for u in self.units if u.owner == "enemy"]) < 5:
            self._last_enemy_spawn = now
            self.spawn_enemy_wave()

        # Move & fight
        for u in list(self.units):
            if u.hp <= 0:
                continue
            if u.building:
                u.hp -= 22.0 * dt  # Building lifetime decay

            # Find nearest attackable enemy unit
            best_target: ArenaUnit | None = None
            best_dist = 999.0
            for other in self.units:
                if other.owner == u.owner or other.hp <= 0:
                    continue
                if other.is_air and not u.targets_air:
                    continue
                d = math.hypot(other.x - u.x, other.y - u.y)
                if d < best_dist and d <= max(u.attack_range, 5.5):
                    best_dist = d
                    best_target = other

            if best_target and best_dist <= u.attack_range:
                dmg = u.dps * dt
                if u.splash:
                    for o2 in self.units:
                        if o2.owner != u.owner and o2.hp > 0 and math.hypot(o2.x - best_target.x, o2.y - best_target.y) <= 2.2:
                            o2.hp -= dmg
                else:
                    best_target.hp -= dmg
                continue

            # Check enemy towers
            best_tower: Tower | None = None
            best_tdist = 999.0
            for t in self.towers:
                if t.owner == u.owner or t.hp <= 0:
                    continue
                d = math.hypot(t.x - u.x, t.y - u.y)
                if d < best_tdist:
                    best_tdist = d
                    best_tower = t

            if best_tower and best_tdist <= u.attack_range + 1.1:
                best_tower.hp = max(0.0, best_tower.hp - u.dps * dt)
                continue

            if u.speed <= 0:
                continue

            # March toward target unit or bridge -> tower
            if best_target:
                tx, ty = best_target.x, best_target.y
            elif best_tower:
                # Cross nearest bridge if on opposite side of river (y=16)
                need_bridge = (u.owner == "player" and u.y > 16.5) or (u.owner == "enemy" and u.y < 15.5)
                if need_bridge and not u.is_air:
                    tx = 3.5 if u.x < 9.0 else 14.5
                    ty = 16.0
                else:
                    tx, ty = best_tower.x, best_tower.y
            else:
                continue

            dx, dy = tx - u.x, ty - u.y
            dist = math.hypot(dx, dy) + 1e-6
            step_len = min(dist, u.speed * dt)
            u.x += (dx / dist) * step_len
            u.y += (dy / dist) * step_len

        # Tower defense shots
        for t in self.towers:
            if t.hp <= 0:
                continue
            for u in self.units:
                if u.owner != t.owner and u.hp > 0 and math.hypot(u.x - t.x, u.y - t.y) <= 7.5:
                    u.hp -= 105.0 * dt
                    break

        self.units = [u for u in self.units if u.hp > 0]

        # Autonomous LEXI Tactical AI Decision Loop
        ai_action: dict[str, Any] | None = None
        if self.auto_play and now - self._last_ai_decision >= 1.1:
            ai_action = self._autonomous_decide(vision_engine)
            if ai_action:
                self._last_ai_decision = now

        return ai_action

    def _autonomous_decide(self, vision_engine: Any) -> dict[str, Any] | None:
        hand = list(vision_engine.hand_names[:4])
        elixir = float(vision_engine.elixir)
        enemies = [u for u in self.units if u.owner == "enemy" and u.y >= 11.0]

        def affordable_slot(predicate) -> tuple[int, str, int] | None:
            for idx, name in enumerate(hand):
                info = CARD_MAP.get(name)
                cost = info.cost if info else 4
                if elixir >= cost and predicate(info):
                    return idx, name, cost
            return None

        # 1. Counter urgent enemy threats on our half
        if enemies:
            urgent = max(enemies, key=lambda u: u.y)
            lane = "left" if urgent.x < 9.0 else "right"
            if urgent.is_air:
                pick = affordable_slot(lambda i: i and i.targets_air and "spell" not in i.roles) or affordable_slot(lambda i: i and i.targets_air)
                if pick:
                    idx, name, _ = pick
                    tx, ty = (4.0 if lane == "left" else 14.0), 22.5
                    self.spawn_unit("player", name, tx, ty)
                    vision_engine.cycle_card(idx)
                    self.last_ai_thought = f"Countered enemy {urgent.name} ({lane}) with {name}"
                    return {"card": name, "zone": f"defend {lane}", "tx": tx, "ty": ty, "reason": self.last_ai_thought}
            else:
                pick = affordable_slot(lambda i: i and ("building" in i.roles or "ground_defense" in i.roles or "splash" in i.roles))
                if not pick:
                    pick = affordable_slot(lambda i: i is not None)
                if pick:
                    idx, name, _ = pick
                    info = CARD_MAP.get(name)
                    if info and "building" in info.roles:
                        tx, ty = 9.0, 20.5
                    else:
                        tx, ty = (4.0 if lane == "left" else 14.0), min(24.0, urgent.y + 2.0)
                    self.spawn_unit("player", name, tx, ty)
                    vision_engine.cycle_card(idx)
                    self.last_ai_thought = f"Defended {urgent.name} ({lane}) with {name}"
                    return {"card": name, "zone": f"defend {lane}", "tx": tx, "ty": ty, "reason": self.last_ai_thought}

        # 2. Proactive win-con push when elixir >= 8.2
        if elixir >= 8.2:
            pick = affordable_slot(lambda i: i and ("win_con" in i.roles or "fast_push" in i.roles or "heavy_tank" in i.roles))
            if pick:
                idx, name, _ = pick
                lane = random.choice(["left", "right"])
                tx, ty = (3.5 if lane == "left" else 14.5), 17.0
                self.spawn_unit("player", name, tx, ty)
                vision_engine.cycle_card(idx)
                self.last_ai_thought = f"Full elixir ({elixir:.1f}) — launching {name} push on {lane} bridge"
                return {"card": name, "zone": f"{lane} bridge", "tx": tx, "ty": ty, "reason": self.last_ai_thought}

        return None

    def snapshot(self) -> dict[str, Any]:
        return {
            "active": self.active,
            "auto_play": self.auto_play,
            "ai_thought": self.last_ai_thought,
            "towers": [
                {
                    "id": t.tower_id,
                    "owner": t.owner,
                    "lane": t.lane,
                    "x": t.x,
                    "y": t.y,
                    "hp": round(t.hp),
                    "max_hp": round(t.max_hp),
                }
                for t in self.towers
            ],
            "units": [
                {
                    "id": u.unit_id,
                    "owner": u.owner,
                    "name": u.name,
                    "x": round(u.x, 2),
                    "y": round(u.y, 2),
                    "hp": round(u.hp),
                    "max_hp": round(u.max_hp),
                    "is_air": u.is_air,
                }
                for u in self.units
            ],
        }
