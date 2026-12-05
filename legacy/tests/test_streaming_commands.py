from backend.core.incremental_parser import IncrementalCommandParser


def _stream(text: str):
    p = IncrementalCommandParser()
    words = text.split()
    fired = []
    for i in range(1, len(words) + 1):
        for c in p.feed_partial(" ".join(words[:i]), is_final=(i == len(words))):
            fired.append((i, c))
    return words, fired


def test_clause_fires_the_moment_it_is_complete():
    words, fired = _stream("deploy giant in the left bridge and then defend right tower")
    (i1, giant), (i2, defend) = fired
    assert words[i1 - 1] == "bridge" and giant.card_name == "Giant" and giant.zone == "left bridge"
    assert words[i2 - 1] == "tower" and defend.intent == "defend" and defend.zone == "right"


def test_trailing_left_is_held_until_flush():
    p = IncrementalCommandParser()
    assert p.feed_partial("deploy giant left") == []
    assert [c.zone for c in p.feed_partial("deploy giant left", flush=True)] == ["left"]


def test_tower_in_zone_is_not_read_as_a_card():
    _, fired = _stream("fireball right tower")
    assert [(c.card_name, c.zone) for _, c in fired] == [("Fireball", "right tower")]


def test_hand_slot_phrase_executes_without_needing_card_vision():
    _, fired = _stream("play slot two at left bridge")
    assert len(fired) == 1
    clause = fired[0][1]
    assert clause.kind == "deploy_slot"
    assert clause.slot == 1
    assert clause.zone == "left bridge"


def test_slot_combo_then_guard_tower_parses_incrementally():
    words, fired = _stream("play third card at right bridge and then guard left tower")
    assert len(fired) == 2
    assert words[fired[0][0] - 1] == "bridge"
    assert fired[0][1].kind == "deploy_slot" and fired[0][1].slot == 2
    assert words[fired[1][0] - 1] == "tower"
    assert fired[1][1].kind == "tactical" and fired[1][1].intent == "defend"
    assert fired[1][1].zone == "left"


def test_guard_right_tower_is_not_misread_as_guards_card():
    _, fired = _stream("guard right tower")
    assert len(fired) == 1
    assert fired[0][1].kind == "tactical"
    assert fired[0][1].intent == "defend"
    assert fired[0][1].zone == "right"


def test_slot_without_position_does_not_guess_middle_or_trigger_play_again():
    _, fired = _stream("play slot two again")
    assert len(fired) == 1
    assert fired[0][1].kind == "clarify"
    assert fired[0][1].intent == "slot_position"


def test_bare_bridge_requires_lane_clarification_for_slot_command():
    _, fired = _stream("play slot two at the bridge")
    assert len(fired) == 1
    assert fired[0][1].kind == "clarify"
    assert fired[0][1].intent == "bridge_side"


def test_windows_dictation_slot_confusion_is_normalized_only_as_a_command():
    _, fired = _stream("play slow 2 at the left bridge")
    assert len(fired) == 1
    assert fired[0][1].kind == "deploy_slot"
    assert fired[0][1].slot == 1
    assert fired[0][1].zone == "left bridge"


def test_short_spoken_slot_number_and_lane_are_understood():
    cases = [
        ("play 4 on right", 3, "right"),
        ("play four on the right lane", 3, "right lane"),
        ("play for at right bridge", 3, "right bridge"),
        ("play to on left", 1, "left"),
    ]
    for phrase, slot, zone in cases:
        _, fired = _stream(phrase)
        assert len(fired) == 1, phrase
        clause = fired[0][1]
        assert clause.kind == "deploy_slot", phrase
        assert clause.slot == slot, phrase
        assert clause.zone == zone, phrase


def test_common_card_name_asr_variants_and_natural_place_words():
    cases = [
        ("put mega night down behind my king tower", "Mega Knight", "behind my king tower"),
        ("drop valkerie on left side", "Valkyrie", "left side"),
        ("send barrel to their right tower", "Goblin Barrel", "their right tower"),
        ("place gang at the left side bridge", "Goblin Gang", "left side bridge"),
    ]
    for phrase, card, zone in cases:
        _, fired = _stream(phrase)
        assert len(fired) == 1, phrase
        clause = fired[0][1]
        assert clause.kind == "deploy", phrase
        assert clause.card_name == card, phrase
        assert clause.zone == zone, phrase


def test_multi_action_voice_command_executes_each_clause_at_its_endpoint():
    words, fired = _stream("barrel right tower and then defend left")
    assert len(fired) == 2
    assert words[fired[0][0] - 1] == "tower"
    assert (fired[0][1].card_name, fired[0][1].zone) == ("Goblin Barrel", "right tower")
    assert words[fired[1][0] - 1] == "left"
    assert (fired[1][1].intent, fired[1][1].zone) == ("defend", "left")


def test_recurring_clash_asr_mishears_are_repaired_from_supplied_transcript():
    cases = [
        ("jay ant to the left", "Giant", "left"),
        ("fruitless battery on the laptop", "Fireball", "left tower"),
        ("barrel to the right tower", "Goblin Barrel", "right tower"),
    ]
    for phrase, card, zone in cases:
        _, fired = _stream(phrase)
        assert len(fired) == 1, phrase
        assert (fired[0][1].kind, fired[0][1].card_name, fired[0][1].zone) == ("deploy", card, zone)


def test_asr_defend_variants_route_to_tactical_hand_selection():
    cases = [
        ("define the right tower", "right"),
        ("defend the right of way", "right"),
        ("differing the main towel", "main tower"),
    ]
    for phrase, zone in cases:
        _, fired = _stream(phrase)
        assert len(fired) == 1, phrase
        assert fired[0][1].kind == "tactical", phrase
        assert fired[0][1].intent == "defend", phrase
        assert fired[0][1].zone == zone, phrase


def test_recognized_lexi_wake_variant_does_not_hide_following_order():
    parser = IncrementalCommandParser()
    parser.require_wake_word = True
    clauses = parser.feed_partial("Alexi Valkyries in the middle", is_final=True)
    assert [clause.kind for clause in clauses] == ["wake", "deploy"]
    assert clauses[1].card_name == "Valkyrie"
    assert clauses[1].zone == "middle"


def test_requested_card_nicknames_resolve_to_canonical_cards_and_position():
    cases = [
        ("barrel right tower", "Goblin Barrel", "right tower"),
        ("gang left bridge", "Goblin Gang", "left bridge"),
        ("king defend right", "Skeleton King", "defend right"),
    ]
    for phrase, card, zone in cases:
        _, fired = _stream(phrase)
        assert len(fired) == 1
        assert fired[0][1].kind == "deploy"
        assert fired[0][1].card_name == card
        assert fired[0][1].zone == zone


def test_card_name_without_position_asks_instead_of_deploying_at_default():
    _, fired = _stream("deploy giant")
    assert len(fired) == 1
    assert fired[0][1].kind == "clarify"
    assert fired[0][1].intent == "card_position"
