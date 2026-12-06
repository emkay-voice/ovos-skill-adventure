"""The engine: the verbs, the rules, light and dark, hints and the picture."""
from ovos_skill_adventure.engine import Engine
from ovos_skill_adventure.picture import compose, inner


def play(engine, *lines):
    return [engine.handle(line) for line in lines]


def test_the_little_house_from_start_to_end(mini, words):
    e = Engine(mini, mini.new_game(), words)
    assert e.describe() == "A hall. A lamp stands here. The front door leads out."
    assert e.handle("go down to the cellar") == "It's pitch dark that way. You'd need some light."
    assert e.handle("take the lamp") == "You take the lamp."
    assert e.handle("go to the cellar") == "A cellar. A picture hangs on the wall."
    assert e.handle("take the key") == "You don't see that here."           # hidden until seen
    assert e.handle("look at the picture") == "Behind the picture is a key!"
    assert e.handle("look at the picture") == "A picture."                   # the rule is done
    assert e.handle("take the key") == "You take the key."
    assert e.handle("go to the hall").startswith("A hall.")
    assert e.handle("go out") == "The door is locked."
    assert e.handle("what am i carrying") == "You're carrying the lamp and the key."
    assert e.handle("use the key on the front door") == "The door is unlocked."
    assert e.handle("go out") == "You are out in the sunny garden!"
    assert e.g["won"] and e.g["room"] == "garden" and e.g["visited"] == ["hall", "cellar", "garden"]


def test_use_the_other_way_round(mini, words):
    e = Engine(mini, mini.new_game(), words)
    e.g["inventory"].append("key")
    assert e.handle("use the door with the key") == "The door is unlocked."


def test_a_rule_whose_needs_are_not_met_says_else(mini, words):
    mini.actions.insert(0, {"use": "lamp", "on": "door", "needs": "oiled", "else": "door_locked", "say": "door_unlocked"})
    e = Engine(mini, mini.new_game(), words)
    e.handle("take the lamp")
    assert e.handle("use the lamp on the door") == "The door is locked."
    e.g["flags"].append("oiled")
    assert e.handle("use the lamp on the door") == "The door is unlocked."


def test_take_needing_a_flag(mini, words):
    mini.items["door"]["take"] = "unhinged"
    mini.items["door"]["stuck"] = "door_locked"
    e = Engine(mini, mini.new_game(), words)
    assert e.handle("take the door") == "The door is locked."
    e.g["flags"].append("unhinged")
    assert e.handle("take the door") == "You take the door."


def test_unknown_and_plain_exits(mini, words):
    e = Engine(mini, mini.new_game(), words)
    assert e.handle("sing a song") == "I don't know how to do that here. Say help if you're stuck."
    e.handle("take the lamp")
    assert e.handle("cellar") == "A cellar. A picture hangs on the wall."   # a place alone: go there
    assert e.handle("where am i") == "A cellar. A picture hangs on the wall."


def test_hints_a_little_more_each_time(mini, words):
    e = Engine(mini, mini.new_game(), words)
    assert e.handle("help") == "It's dark down there."
    assert e.handle("help") == "Take the lamp."
    assert e.handle("help") == "Take the lamp."
    e.handle("take the lamp")
    assert e.handle("help") == "Look at the picture."                       # a new problem: from the start




def test_the_picture(mini, words):
    e = Engine(mini, mini.new_game(), words)
    svg = compose(mini, e, mini.title)
    assert svg.startswith('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 500"')
    assert 'fill="#123"' in svg and "translate(10 10) scale(0.500)" in svg
    assert 'id="lamp-g"' in svg and "url(#lamp-g)" in svg                    # its own ids
    e.handle("take the lamp")
    svg = compose(mini, e, mini.title)
    assert "inv-lamp-g" in svg and "translate(10 10)" not in svg            # carried, not in the room
    e.handle("go to the cellar")
    svg = compose(mini, e, mini.title)
    assert 'url(#torch)' in svg and "The little house" in svg               # dark, and no picture: the title
    assert "<script" not in svg and "<image" not in svg and "<animate" not in svg


def test_inner():
    assert inner('<svg viewBox="0 0 1 1"><g/></svg>') == "<g/>"
    assert inner("nothing") == ""


def test_a_voice_speaks_with_its_lamp_lit(mini, words):
    from ovos_skill_adventure.picture import compose
    mini.data["voices"] = {"ai": {"picture": "on", "off": "off", "at": [700, 20, 60], "rooms": ["hall"],
                                  "chatter": ["taunt"], "every": 3}}
    mini.data["actions"].append({"go": "cellar", "voice": "ai", "say": "taunt"})
    mini.texts["say"]["taunt"] = "I see you."
    mini.pictures.update(on='<svg viewBox="0 0 100 100"><circle id="on" r="9" fill="red"/></svg>',
                         off='<svg viewBox="0 0 100 100"><circle id="off" r="9" fill="#300"/></svg>')
    g = mini.new_game()
    e = Engine(mini, g, words)
    assert 'id="voice-ai-off"' in compose(mini, e)          # in the hall the lamp is there, dark
    e.handle("take the lamp")
    assert e.voice is None
    said = e.handle("go to the cellar")                      # a go rule: the room, then the voice
    assert g["room"] == "cellar" and said.startswith("A cellar.") and said.endswith("I see you.")
    assert e.voice == "ai"
    assert "voice-ai" not in compose(mini, e)                # the lamp is in the hall only
    e.handle("go to the hall")                               # move 3: it speaks up by itself
    assert e.voice == "ai" and 'id="voice-ai-on"' in compose(mini, e)
    e.handle("look")
    assert e.voice is None


def test_dark_while_and_locked_by_more(mini, words):
    mini.data["rooms"]["cellar"]["dark"] = "has:key"          # dark while you carry the key
    mini.data["rooms"]["hall"]["exits"]["garden"]["locked"] = ["has:lamp", "door_open"]
    g = mini.new_game()
    e = Engine(mini, g, words)
    e.handle("go to the cellar")
    assert g["room"] == "cellar"                              # no key yet: light enough
    g["room"], g["flags"] = "hall", ["door_open"]
    e.handle("go out")
    assert g["room"] == "hall"                                # the door is open, but no lamp
    e.handle("take the lamp")
    e.handle("go out")
    assert g["won"]


def test_nest_flat_texts():
    from ovos_skill_adventure.engine import nest
    flat = {"title": "T", "room.hall.name": "the hall", "exit.hall.garden.names": ["out"], "item.lamp.here": "A lamp.",
            "flag.hall:lit": "It is light.", "say.hint": "Look.", "verbs.look": ["look"]}
    assert nest(flat) == {"title": "T", "rooms": {"hall": {"name": "the hall"}}, "exits": {"hall.garden": {"names": ["out"]}},
                          "items": {"lamp": {"here": "A lamp."}}, "flags": {"hall:lit": "It is light."},
                          "say": {"hint": "Look."}, "verbs": {"look": ["look"]}}


def test_points_once_and_said_at_the_end(mini, words):
    assert mini.max_points() == 0
    e = Engine(mini, mini.new_game(), words)
    assert e.handle("score") == "This adventure doesn't count points."
    next(r for r in mini.actions if r.get("look") == "picture")["points"] = 5
    next(r for r in mini.actions if r.get("use") == "key")["points"] = 3
    assert mini.max_points() == 8
    play(e, "take the lamp", "go to the cellar", "look at the picture", "look at the picture")
    assert e.handle("what is my score") == "You have 5 of 8 points."
    play(e, "take the key", "go to the hall", "use the key on the front door")
    assert e.handle("go out").endswith("You have 8 of 8 points.")
    mini.data["max_points"] = 10
    assert mini.max_points() == 10


def test_it_can_go_wrong(mini, words):
    """"fail": a chance less, the thing used is gone ("remove": "*") and back to the hall;
    with no chances left ("lives") the game is lost."""
    mini.data["lives"] = 2
    mini.texts["lose"] = ["The door slams for good."]
    mini.texts["say"]["wrong"] = "The door bites it!"
    mini.actions.append({"use": "*", "on": "door", "remove": "*", "fail": True, "say": "wrong", "move": "hall"})
    e = Engine(mini, mini.new_game(), words)
    play(e, "take the lamp")
    said = e.handle("use the lamp on the door")
    assert said.startswith("The door bites it! You have 1 chances left. A hall.")
    assert "lamp" not in e.g["inventory"] and e.g["fails"] == 1 and not e.g.get("lost")
    e.g["inventory"].append("picture")
    assert e.handle("use the picture on the door") == "The door bites it! The door slams for good."
    assert e.g["lost"] and not e.g["won"]
