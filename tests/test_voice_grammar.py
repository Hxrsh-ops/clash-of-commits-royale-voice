"""Strict command dictionary + full-game UI commands (voice/parser.py, data/*.json)."""
import pytest

from voice.parser import CommandParser, UiCommand, parse_actions


@pytest.fixture
def parser():
    return CommandParser()


def ui(parser, text):
    parser.reset()
    return [(u.action, u.number) for u in parser.parse(text, is_final=True).ui_commands]


def reasons(parser, text):
    parser.reset()
    return [r.reason for r in parser.parse(text, is_final=True).rejected]


# ---- strict sentence dictionary -------------------------------------------

@pytest.mark.parametrize("text", [
    "valk middle", "drop valkyrie in the middle", "please put the hog rider on the left bridge",
    "ice spirit right bridge", "cannon middle", "the log left lane",
])
def test_card_then_area_is_accepted(parser, text):
    parser.reset()
    assert len(parser.parse(text, is_final=True).commands) == 1


@pytest.mark.parametrize("text", [
    "valk", "middle", "middle valk", "valk hog middle", "valk middle left",
    "valk middle banana", "what is the weather", "bro pass the charger",
    "deck", "emote", "valk deck two",
])
def test_sentences_that_do_not_match_a_pattern_are_ignored(parser, text):
    parser.reset()
    r = parser.parse(text, is_final=True)
    assert r.actions == [] and r.control is None


def test_unclear_word_inside_a_command_is_ignored(parser):
    parser.reset()
    r = parser.parse("valk [unk] middle", is_final=True)
    assert r.commands == [] and r.rejected[0].reason == "unknown words: (unclear)"


def test_unclear_noise_around_a_command_is_tolerated(parser):
    parser.reset()
    r = parser.parse("[unk] valk middle [unk] then [unk] hog left", is_final=True)
    assert [(c.card, c.location) for c in r.commands] == [("valkyrie", "middle"),
                                                          ("hog_rider", "left_bridge")]


def test_only_unclear_speech_produces_nothing(parser):
    r = parser.parse("[unk] [unk]", is_final=True)
    assert r.actions == [] and r.rejected == []


def test_command_waits_until_complete_on_partial_speech(parser):
    assert parser.parse("valk", is_final=False).actions == []          # no area yet
    assert parser.parse("valk left", is_final=False).actions == []     # could be "left back"
    r = parser.parse("valk left back", is_final=False)
    assert [(c.card, c.location) for c in r.commands] == [("valkyrie", "left_back")]


def test_invalid_clause_on_partial_is_not_rejected_early(parser):
    r = parser.parse("valk hog", is_final=False)
    assert r.actions == [] and r.rejected == []


def test_invalid_clause_closed_by_then_is_ignored_and_next_still_works(parser):
    r = parser.parse("banana middle then valk middle", is_final=False)
    assert [x.reason for x in r.rejected] == ["unknown words: banana"]
    assert [(c.card, c.location) for c in r.commands] == [("valkyrie", "middle")]


# ---- whole-game UI commands ------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("battle", [("start_battle", None)]),
    ("start battle", [("start_battle", None)]),
    ("training camp", [("training_camp", None)]),
    ("two versus two", [("mode_2v2", None)]),
    ("open shop", [("tab_shop", None)]),
    ("go to cards", [("tab_cards", None)]),
    ("clan", [("tab_clan", None)]),
    ("events", [("tab_events", None)]),
    ("home", [("tab_home", None)]),
    ("deck two", [("select_deck", 2)]),
    ("switch deck three", [("select_deck", 3)]),
    ("chest four", [("select_chest", 4)]),
    ("open chest", [("open_chest", None)]),
    ("open chest two", [("open_chest", 2)]),
    ("collect", [("collect_reward", None)]),
    ("upgrade card", [("upgrade_card", None)]),
    ("okay", [("ok", None)]),
    ("play again", [("play_again", None)]),
    ("go back", [("back", None)]),
    ("close", [("close", None)]),
    ("yes", [("confirm", None)]),
    ("emote one", [("emote", 1)]),
    ("scroll down", [("scroll_down", None)]),
    ("settings", [("open_settings", None)]),
    ("battle log", [("open_battle_log", None)]),
    ("trophy road", [("open_trophy_road", None)]),
])
def test_ui_commands(parser, text, expected):
    assert ui(parser, text) == expected


@pytest.mark.parametrize("text, reason", [
    ("deck", "select_deck needs a number"),
    ("emote", "emote needs a number"),
    ("settings two", "open_settings takes no number"),
])
def test_ui_number_rules(parser, text, reason):
    assert reasons(parser, text) == [reason]


@pytest.mark.parametrize("partial", ["deck", "battle", "open chest", "play", "scroll"])
def test_ui_waits_while_the_phrase_could_still_grow(parser, partial):
    parser.reset()
    assert parser.parse(partial, is_final=False).actions == []


def test_ui_fires_on_partial_when_certain(parser):
    r = parser.parse("deck two", is_final=False)
    assert [(u.action, u.number) for u in r.ui_commands] == [("select_deck", 2)]


def test_mixed_deploy_and_ui_keep_spoken_order():
    actions = parse_actions("valk middle then emote two then hog left")
    assert [type(a).__name__ for a in actions] == ["Command", "UiCommand", "Command"]
    assert actions[1].action == "emote" and actions[1].number == 2


def test_location_words_and_back_button_do_not_clash(parser):
    assert ui(parser, "back") == [("back", None)]
    parser.reset()
    r = parser.parse("valk back left", is_final=True)
    assert [(c.card, c.location) for c in r.commands] == [("valkyrie", "left_back")]


def test_cancel_still_means_pause_not_dialog_cancel(parser):
    parser.reset()
    r = parser.parse("cancel", is_final=True)
    assert r.control == "pause" and r.actions == []


def test_no_purchase_actions_exist():
    import json
    from voice.parser import DATA_DIR
    phrases = json.loads((DATA_DIR / "ui_actions.json").read_text())["phrases"]
    assert not {"buy", "purchase", "pay", "spend"} & set(phrases)


def test_duplicate_phrase_definitions_are_refused():
    with pytest.raises(ValueError, match="defined twice"):
        CommandParser({"middle": "valkyrie"}, {"middle": "middle"})


def test_grammar_includes_ui_words():
    from voice.parser import _load
    from voice.recognizer import build_grammar
    g = build_grammar(_load("card_aliases.json"), _load("location_aliases.json"))
    assert {"shop", "deck", "emote", "two", "versus", "cannon", "spirit", "[unk]"} <= set(g)


def test_ui_command_type():
    a = parse_actions("deck one")[0]
    assert isinstance(a, UiCommand) and a.id and a.timestamp > 0
