"""
Clash Royale Card Knowledge Base + Aliases + Arena 18x32 Tile Zone Coordinates.
Member 4 can expand CARDS with additional cards/nicknames without breaking anything.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CardInfo:
    name: str
    cost: int
    roles: tuple[str, ...]
    aliases: tuple[str, ...] = ()
    default_defense_priority: int = 50
    targets_air: bool = False


CARDS: list[CardInfo] = [
    CardInfo("Valkyrie", 4, ("splash", "mini_tank", "ground_defense"), ("valk", "valkerie", "valkyri", "valky"), 92, False),
    CardInfo("Fireball", 4, ("spell", "splash", "air_defense", "tower_damage"), ("fb", "fire ball"), 78, True),
    CardInfo("Hog Rider", 4, ("win_con", "fast_push"), ("hog", "hogrider"), 10, False),
    CardInfo("Musketeer", 4, ("air_defense", "ranged", "ground_defense"), ("musk", "musky", "musketeers"), 90, True),
    CardInfo("The Log", 2, ("spell", "ground_defense", "swarm_clear"), ("log", "thelog"), 88, False),
    CardInfo("Skeletons", 1, ("cycle", "swarm", "distract"), ("larry", "larries", "skellies", "one elixir"), 70, False),
    CardInfo("Ice Spirit", 1, ("cycle", "freeze", "air_defense"), ("ice", "spirit"), 72, True),
    CardInfo("Cannon", 3, ("building", "anti_hog", "ground_defense"), ("canon",), 95, False),
    CardInfo("Knight", 3, ("mini_tank", "ground_defense"), ("night",), 88, False),
    CardInfo("Archers", 3, ("air_defense", "ranged", "ground_defense"), ("archer",), 82, True),
    CardInfo("Arrows", 3, ("spell", "air_defense", "swarm_clear"), ("arrow",), 85, True),
    CardInfo("Zap", 2, ("spell", "reset", "air_defense", "swarm_clear"), ("stun",), 80, True),
    CardInfo("Skeleton Army", 3, ("swarm", "ground_defense"), ("skarmy", "army"), 84, False),
    CardInfo("Mini P.E.K.K.A", 4, ("tank_killer", "ground_defense", "mini_tank"), ("mini pekka", "minipekka", "pancakes"), 89, False),
    CardInfo("P.E.K.K.A", 7, ("heavy_tank", "tank_killer", "ground_defense"), ("pekka", "big pekka"), 75, False),
    CardInfo("Mega Knight", 7, ("heavy_tank", "splash", "ground_defense"), ("mk", "mega", "megaknight", "mega night", "mega nite"), 94, False),
    CardInfo("Baby Dragon", 4, ("air_defense", "splash", "flying"), ("baby d", "babyd", "dragon"), 83, True),
    CardInfo("Wizard", 5, ("air_defense", "splash", "ranged"), ("wiz",), 80, True),
    CardInfo("Electro Wizard", 4, ("air_defense", "reset", "ranged"), ("ewiz", "e wiz"), 88, True),
    CardInfo("Witch", 5, ("air_defense", "splash", "swarm"), (), 78, True),
    CardInfo("Giant", 5, ("win_con", "heavy_tank"), (), 15, False),
    CardInfo("Balloon", 5, ("win_con", "flying"), ("loon",), 15, False),
    CardInfo("Goblin Barrel", 3, ("win_con", "spell"), ("barrel", "goblin"), 10, False),
    CardInfo("Goblin Gang", 3, ("swarm", "air_defense", "ground_defense"), ("gang",), 82, True),
    CardInfo("Skeleton King", 4, ("champion", "swarm", "ground_defense"), ("king", "sk king"), 88, False),
    CardInfo("Minions", 3, ("air_defense", "swarm", "flying"), ("minion",), 80, True),
    CardInfo("Minion Horde", 5, ("air_defense", "swarm", "flying"), ("horde",), 76, True),
    CardInfo("Bats", 2, ("cycle", "air_defense", "swarm", "flying"), ("bat",), 79, True),
    CardInfo("Tesla", 4, ("building", "air_defense", "anti_hog", "ground_defense"), (), 96, True),
    CardInfo("Inferno Tower", 5, ("building", "tank_killer", "air_defense"), ("inferno", "itower"), 91, True),
    CardInfo("Tornado", 3, ("spell", "air_defense", "pull"), ("nado",), 84, True),
    CardInfo("Poison", 4, ("spell", "splash", "air_defense", "tower_damage"), (), 79, True),
    CardInfo("Rocket", 6, ("spell", "tower_damage", "air_defense"), (), 60, True),
    CardInfo("Lightning", 6, ("spell", "reset", "air_defense"), (), 62, True),
    CardInfo("Miner", 3, ("win_con", "mini_tank"), (), 40, False),
    CardInfo("Royal Giant", 6, ("win_con", "heavy_tank"), ("rg",), 10, False),
    CardInfo("Prince", 5, ("mini_tank", "tank_killer"), (), 72, False),
    CardInfo("Dark Prince", 4, ("mini_tank", "splash"), ("dp", "darkprince"), 81, False),
    CardInfo("Bowler", 5, ("splash", "ground_defense"), (), 82, False),
    CardInfo("Executioner", 5, ("air_defense", "splash"), ("exe", "exec"), 87, True),
    CardInfo("Ice Wizard", 3, ("air_defense", "splash", "slow"), ("ice wiz", "icewiz"), 86, True),
    CardInfo("Princess", 3, ("air_defense", "splash", "ranged"), (), 70, True),
    CardInfo("Dart Goblin", 3, ("air_defense", "ranged", "cycle"), ("dart", "dg"), 81, True),
    CardInfo("Bandit", 3, ("mini_tank", "dash"), (), 68, False),
    CardInfo("Royal Ghost", 3, ("mini_tank", "splash"), ("ghost",), 75, False),
    CardInfo("Lumberjack", 4, ("tank_killer", "fast_push"), ("lj", "lumber"), 76, False),
    CardInfo("Wall Breakers", 2, ("win_con", "cycle"), ("wb", "breakers"), 10, False),
    CardInfo("Firecracker", 3, ("air_defense", "splash", "ranged"), ("cracker", "fc"), 84, True),
    CardInfo("Guards", 3, ("swarm", "ground_defense"), ("guard",), 85, False),
    CardInfo("Bomb Tower", 4, ("building", "splash", "anti_hog"), ("bombtower",), 93, False),
    CardInfo("Tombstone", 3, ("building", "anti_hog", "swarm"), ("tomb",), 86, False),
]

# Auto-ingest all 120 official cards from knowledge/raw/cards.json so every card in the game is recognized!
def _load_full_catalog() -> None:
    import json
    from pathlib import Path

    raw_path = Path(__file__).resolve().parent.parent.parent / "knowledge" / "raw" / "cards.json"
    if not raw_path.exists():
        return
    existing = {c.name.lower() for c in CARDS}
    try:
        items = json.loads(raw_path.read_text(encoding="utf-8"))
    except Exception:
        return
    for item in items:
        name = item.get("name", "").strip()
        if not name or name.lower() in existing:
            continue
        ctype = item.get("type", "Troop").lower()
        roles = (ctype,)
        desc = item.get("description", "").lower()
        targets_air = "air" in desc or ctype == "spell"
        CARDS.append(
            CardInfo(
                name=name,
                cost=int(item.get("elixir", 3)),
                roles=roles,
                aliases=(item.get("key", "").replace("-", " "),),
                default_defense_priority=55 if ctype != "spell" else 65,
                targets_air=targets_air,
            )
        )
        existing.add(name.lower())


_load_full_catalog()

CARD_MAP: dict[str, CardInfo] = {c.name: c for c in CARDS}

ALIAS_TO_CARD: dict[str, str] = {}
for _card in CARDS:
    ALIAS_TO_CARD[_card.name.lower()] = _card.name
    ALIAS_TO_CARD[_card.name.lower().replace(".", "").replace(" ", "")] = _card.name
    for _alias in _card.aliases:
        ALIAS_TO_CARD[_alias.lower()] = _card.name


# Canonical 18x32 Clash Royale Arena Grid:
# x: 0 (far left) .. 9 (river/center) .. 18 (far right)
# y: 0 (top opponent back) .. 16 (river/bridge) .. 32 (bottom player king tower)
ZONES: dict[str, tuple[float, float]] = {
    "left bridge": (3.5, 16.5),
    "bridge left": (3.5, 16.5),
    "right bridge": (14.5, 16.5),
    "bridge right": (14.5, 16.5),
    "bridge": (14.5, 16.5),  # parser only; bridge-only placements require clarification
    "left side": (4.0, 21.0),
    "right side": (14.0, 21.0),
    "my left side": (4.0, 22.5),
    "our left side": (4.0, 22.5),
    "my right side": (14.0, 22.5),
    "our right side": (14.0, 22.5),
    "left flank": (4.0, 21.0),
    "right flank": (14.0, 21.0),
    "left side bridge": (3.5, 16.5),
    "right side bridge": (14.5, 16.5),
    "far left": (2.5, 22.0),
    "far right": (15.5, 22.0),
    "outer left": (2.5, 22.0),
    "outer right": (15.5, 22.0),
    "middle": (9.0, 20.5),
    "center": (9.0, 20.5),
    "mid": (9.0, 20.5),
    "anti hog": (9.0, 21.5),
    "pull center": (9.0, 21.5),
    "left": (4.0, 21.5),
    "left lane": (4.0, 21.0),
    "right": (14.0, 21.5),
    "right lane": (14.0, 21.0),
    "back left": (2.5, 29.5),
    "left back": (2.5, 29.5),
    "back left corner": (2.0, 30.0),
    "left back corner": (2.0, 30.0),
    "back right": (15.5, 29.5),
    "right back": (15.5, 29.5),
    "back right corner": (16.0, 30.0),
    "right back corner": (16.0, 30.0),
    "back": (9.0, 30.0),
    "behind king tower": (9.0, 30.0),
    "behind my king tower": (9.0, 30.0),
    "behind the king tower": (9.0, 30.0),
    "back of king tower": (9.0, 30.0),
    "in front of king tower": (9.0, 27.0),
    "in front of my king tower": (9.0, 27.0),
    "king tower": (9.0, 29.0),
    "main tower": (9.0, 29.0),
    "left tower": (3.5, 7.5),       # opponent left princess tower (for spells!)
    "their left tower": (3.5, 7.5),
    "their left princess tower": (3.5, 7.5),
    "my left tower": (4.0, 22.5),
    "our left tower": (4.0, 22.5),
    "enemy left": (3.5, 7.5),
    "right tower": (14.5, 7.5),     # opponent right princess tower (for spells!)
    "their right tower": (14.5, 7.5),
    "their right princess tower": (14.5, 7.5),
    "my right tower": (14.0, 22.5),
    "our right tower": (14.0, 22.5),
    "enemy right": (14.5, 7.5),
    "defend left": (4.0, 22.5),
    "defend right": (14.0, 22.5),
    "pocket": (9.0, 12.5),
    # Pro Clash Royale 18x32 Tile Placements
    "4 3": (9.0, 20.5),
    "4-3": (9.0, 20.5),
    "four three": (9.0, 20.5),
    "3 3": (9.0, 20.0),
    "3-3": (9.0, 20.0),
    "three three": (9.0, 20.0),
    "4 2": (9.0, 19.0),
    "4-2": (9.0, 19.0),
    "four two": (9.0, 19.0),
    "kite left": (6.5, 20.0),
    "kite right": (11.5, 20.0),
    "anti barrel left": (3.5, 26.0),
    "anti barrel right": (14.5, 26.0),
    "anti barrel": (14.5, 26.0),
    "tornado king left": (6.5, 27.0),
    "tornado king right": (11.5, 27.0),
    "tornado king": (11.5, 27.0),
    "back corner left": (2.0, 30.0),
    "back corner right": (16.0, 30.0),
}

DEFAULT_DECK: list[str] = [
    "Valkyrie",
    "Fireball",
    "Hog Rider",
    "Musketeer",
    "The Log",
    "Skeletons",
    "Ice Spirit",
    "Cannon",
]
