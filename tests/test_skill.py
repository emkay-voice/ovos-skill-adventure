"""The skill on a fake bus: choosing, playing, saving, music, the bus and the panel."""
from ovos_bus_client.message import Message

from conftest import MINI, MINI_TEXTS, PICTURES, sent


def say(text, **data):
    return Message("test", dict(data, utterance=text, lang="en-US"))


def turn(skill, text):
    return skill.converse(Message("test", {"utterances": [text], "lang": "en-US"}))


def test_play_the_only_adventure(skill):
    skill.handle_play(say("let's play an adventure"))
    assert skill.playing and skill.said[-1].startswith("You are in a little house. A hall.")
    assert skill.pages == ["SYSTEM_ImageFrame"] and skill.gui["image"].startswith("data:image/svg+xml;base64,")
    assert skill.gui["caption"] == "The hall"
    assert skill.can_converse()


def test_which_when_there_are_more(skill):
    skill.library.register({"id": "other", "adventure": MINI, "texts": {"en-US": dict(MINI_TEXTS["en-US"], title="The other house", names=[])}})
    asked = []
    skill.get_response = lambda text, **k: asked.append(text) or "the little house"
    skill.handle_play(say("let's play an adventure"))
    assert asked == ["Which adventure? I have The little house and The other house."]
    assert skill.playing[0].id == "mini"                                      # the answer picked it
    skill.end()
    skill.handle_play(say("play the other house", adventure="the other house"))
    assert skill.playing[0].id == "other"


def test_ocp_finds_the_adventure(skill):
    """OCP takes every "play ...": the skill answers its search as a game."""
    from ovos_utils.ocp import MediaType, PlaybackType
    found = skill.search_adventures("the little house", MediaType.GAME)
    assert len(found) == 1 and found[0].uri == "adventure:mini" and found[0].match_confidence == 100
    assert found[0].playback == PlaybackType.SKILL and found[0].media_type == MediaType.GAME
    assert skill.search_adventures("little house", MediaType.MUSIC)[0].match_confidence == 80
    assert skill.search_adventures("an adventure", MediaType.GAME)[0].uri == "adventure:mini"   # the only one
    assert skill.search_adventures("an adventure", MediaType.MUSIC) == []
    assert skill.search_adventures("bohemian rhapsody", MediaType.GAME) == []
    assert [e.uri for e in skill.featured_adventures()] == ["adventure:mini"]


def test_ocp_starts_and_is_told_when_it_is_over(skill):
    skill.bus.emit(Message(f"ovos.common_play.{skill.skill_id}.play", {"uri": "adventure:mini"}))
    assert skill.playing and skill.playing[0].id == "mini"
    turn(skill, "stop playing")
    assert skill.playing is None
    assert sent(skill, "ovos.common_play.player.state")[-1].data["state"] == 0     # PlayerState.STOPPED


def test_a_whole_game_by_voice(skill):
    skill.handle_play(say("play the little house"))
    for line in ("take the lamp", "go to the cellar", "look at the picture", "take the key", "go to the hall",
                 "use the key on the door"):
        assert turn(skill, line)
    turn(skill, "go out")
    assert skill.said[-1] == "You are out in the sunny garden! You did it, in 7 moves. Well done!"
    assert skill.playing is None and not skill.can_converse()
    assert skill._load_game("mini") is None                                   # nothing to continue


def test_quit_saves_and_continue_comes_back(skill):
    skill.handle_play(say("play the little house"))
    turn(skill, "take the lamp")
    turn(skill, "go to the cellar")
    turn(skill, "stop playing")
    assert skill.playing is None and skill.said[-1] == "Your game is saved. Say continue The little house to carry on."
    assert skill._load_game("mini")["room"] == "cellar"
    shared = [m for m in sent(skill, "ovos.sync.set") if m.data["key"] == "save:mini"][-1]
    assert shared.data["value"]["room"] == "cellar"                           # for your other devices
    skill.handle_play(say("continue the little house"))
    assert skill.said[-1].startswith("Welcome back to The little house.") and skill.playing[1].g["room"] == "cellar"
    turn(skill, "start over")
    assert skill.playing[1].g["room"] == "hall"


def test_a_game_from_another_device(skill):
    other = dict(skill.library.get("mini", "en-US").new_game(), room="cellar", inventory=["lamp"])
    skill.bus.on("ovos.sync.get", lambda m: skill.bus.emit(m.response({"value": other})))
    skill.handle_play(say("play the little house"))
    assert skill.playing[1].g["room"] == "cellar"


def test_music(skill):
    started = []
    skill._band = lambda data: started.append(data)
    skill.handle_play(say("play the little house"))
    assert started[0]["style"] == "bossa" and started[0]["steady"] is True
    skill.stop()
    assert sent(skill, "ovos.jamband.background.stop")
    skill.settings["music"] = False
    skill.handle_play(say("play the little house"))
    assert len(started) == 1


def test_register_over_the_bus(skill):
    answers = []
    skill.bus.on("ovos.adventure.register.response", lambda m: answers.append(m.data))
    skill.bus.emit(Message("ovos.adventure.register", {"id": "bad", "adventure": {"start": "nowhere", "rooms": {}}}))
    assert "error" in answers[-1]
    skill.bus.emit(Message("ovos.adventure.register",
                           {"id": "blocks-house", "adventure": MINI, "texts": MINI_TEXTS, "pictures": PICTURES}))
    assert answers[-1] == {"id": "blocks-house"} and "blocks-house" in skill.library.found
    skill.bus.emit(Message("ovos.adventure.unregister", {"id": "blocks-house"}))
    assert "blocks-house" not in skill.library.found


def test_nothing_to_play(skill):
    skill.library.found.clear()
    skill.handle_play(say("let's play an adventure"))
    assert skill.said[-1].startswith("I don't have any adventures yet")


def test_the_control_panel(skill):
    answers = []
    skill.bus.on("ovos.adventure.list.response", lambda m: answers.append(m.data))
    skill.bus.emit(Message("ovos.adventure.list"))
    item = answers[-1]["items"][0]
    assert item["id"] == "mini" and item["title"] == "The little house" and item["rooms"] == 3
    skill.bus.emit(Message("ovos.adventure.start", {"id": "mini"}))
    assert skill.playing
    skill.bus.emit(Message("ovos.adventure.stop"))
    assert skill.playing is None
    skill.bus.emit(Message("ovos.adventure.reset", {"id": "mini"}))
    assert skill._load_game("mini") is None


def test_a_lost_game_starts_over(skill):
    import json
    data = json.loads(json.dumps(MINI))
    data["lives"] = 1
    data["actions"].append({"use": "*", "on": "door", "fail": True})
    skill.library.register({"id": "mini", "adventure": data,
                            "texts": {"en-US": dict(MINI_TEXTS["en-US"], lose=["The house is gone."])}})
    skill.handle_play(say("play the little house"))
    turn(skill, "take the lamp")
    turn(skill, "use the lamp on the door")
    assert skill.said[-1] == "The house is gone. Game over. Say play The little house to try again from the start."
    assert skill.playing is None and skill._load_game("mini") is None


def test_speech_to_text_may_write_emkay_otherwise(skill):
    """ "spil M.K. i rummet": the names that start with Emkay are found anyway."""
    from ovos_utils.ocp import MediaType
    from ovos_skill_adventure import spoken
    assert spoken("Spil M.K. i rummet") == "spil emkay i rummet"
    assert spoken("play em kay in space") == "play emkay in space"
    assert spoken("Emkay's Quest") == "emkay's quest"
    skill.library.register({"id": "space", "adventure": MINI, "texts": {"en-US": dict(MINI_TEXTS["en-US"], title="Emkay in space", names=["emkay in space"])}})
    found = skill.search_adventures("m k in space", MediaType.GAME)
    assert found and found[0].uri == "adventure:space" and found[0].match_confidence == 100
    found = skill.search_adventures("emkay in space", MediaType.MUSIC)
    assert found[0].match_confidence == 80                 # OCP thought it was music: the name still wins


def test_the_game_goes_first_through_ovos_core(skill):
    """ovos-core asks the active skills first (converse): a game on takes what is said,
    so "down" is the game's - not another skill's (screen brightness)."""
    skill.handle_play(say("play the little house"))
    answers = []
    skill.bus.on("skill.converse.pong", lambda m: answers.append(("pong", m.data["can_handle"])))
    skill.bus.on("skill.converse.response", lambda m: answers.append(("response", m.data["result"])))
    skill.bus.emit(Message(f"{skill.skill_id}.converse.ping", {}))
    skill.bus.emit(Message(f"{skill.skill_id}.converse.request", {"utterances": ["take the lamp"], "lang": "en-US"}))
    import time
    for _ in range(50):                       # ovos-workshop answers converse on a thread
        if ("response", True) in answers:
            break
        time.sleep(0.1)
    time.sleep(0.2)
    assert ("pong", True) in answers and ("response", True) in answers
    assert "lamp" in skill.playing[1].g["inventory"]
    assert sent(skill, "intent.service.skills.activate")                  # it keeps itself active
    turn(skill, "stop playing")
    assert sent(skill, "intent.service.skills.deactivate")                # and lets go when the game ends


def test_stop_stops_the_game(skill):
    """ovos-core's stop pipeline asks the skill (can_stop) and then stops it."""
    skill.handle_play(say("play the little house"))
    answers = []
    skill.bus.on("skill.stop.pong", lambda m: answers.append(m.data["can_handle"]))
    skill.bus.emit(Message(f"{skill.skill_id}.stop.ping", {}))
    assert answers == [True]
    skill.bus.emit(Message(f"{skill.skill_id}.stop", {}))
    assert not skill.playing and not skill.can_stop()
    assert "Say play" in skill.said[-1] or "Say continue" in skill.said[-1]


def test_a_standing_screen(skill):
    """Emkay's screen stands: the room in the full width, and what you carry big, with names."""
    import base64
    skill.handle_play(say("play the little house"))
    turn(skill, "take the lamp")
    svg = lambda: base64.b64decode(skill.gui["image"].split(",")[1]).decode()
    assert 'viewBox="0 0 800 500"' in svg()
    skill.bus.emit(Message("ovos.phal.sensor", {"sensor_id": "screen_orientation", "state": "portrait"}))
    assert 'viewBox="0 0 480 960"' in svg() and "The hall" in svg() and ">Lamp<" in svg()
    assert "YOU CARRY" in svg() and "WAYS OUT" in svg()
    skill.settings["layout"] = "landscape"
    skill._show()
    assert 'viewBox="0 0 800 500"' in svg()


def test_say_it_is_a_game(skill):
    """ "play the game the sunken ship": OCP may have thought it was music, but a game it is."""
    from ovos_utils.ocp import MediaType
    assert skill.search_adventures("the game the little house", MediaType.MUSIC)[0].match_confidence == 100
    assert skill.search_adventures("the little house adventure", MediaType.MOVIE)[0].match_confidence == 100
    assert skill.search_adventures("the little house", MediaType.MUSIC)[0].match_confidence == 80


def test_an_installed_adventure_is_found_at_once(skill):
    """Installed from the store or the control panel: the skill looks again, no restart."""
    looked = []
    skill.library.discover = lambda: looked.append(True)
    skill.bus.emit(Message("ovos.pip.install.complete", {"packages": ["ovos-adventure-plugin-night-watch"]}))
    assert looked == [True]


def test_background_music_is_low_and_steady(skill):
    """The band plays under the game: quiet, and not turned down while Emkay speaks."""
    played = []
    skill._band = lambda data: played.append(data)
    skill._music = None
    skill.handle_play(say("play the little house"))
    import time
    for _ in range(20):
        if played:
            break
        time.sleep(0.05)
    assert played and played[-1]["steady"] is True and played[-1]["volume"] <= 0.15


def _named_lines(skill):
    return [m.data["samples"] for m in sent(skill, "padatious:register_intent") if ":named" in m.data["name"]]


def test_only_the_names_there_are_start_one(skill):
    """ "continue the little house" is the skill's, "start a timer" never is: named.intent has the
    adventures' own names, and a new adventure's too."""
    skill._know_names()
    lines = _named_lines(skill)[-1]
    assert not any("{" in line for line in lines)
    assert "(continue|resume) the little house" in lines and "let's play little house" in lines
    count = len(_named_lines(skill))
    skill._know_names()
    assert len(_named_lines(skill)) == count                      # nothing new: nothing to train
    skill.bus.emit(Message("ovos.adventure.register", {"id": "space", "adventure": MINI, "texts": {
        "en-US": dict(MINI_TEXTS["en-US"], title="Emkay in space", names=[])}}))
    lines = _named_lines(skill)[-1]
    assert "(play|start) emkay in space" in lines and "(play|start) m k in space" in lines
    name = [m for m in sent(skill, "padatious:register_intent") if ":named" in m.data["name"]][-1].data["name"]
    skill.bus.emit(say("continue the little house").forward(name, {"utterance": "continue the little house"}))
    assert skill.playing[0].id == "mini"


def test_start_the_adventure_over(skill):
    skill.handle_play(say("play the little house"))
    turn(skill, "take the lamp")
    turn(skill, "stop playing")
    assert skill._load_game("mini")["inventory"] == ["lamp"]
    skill.handle_play(say("start the adventure over"))
    assert skill.playing[1].g["inventory"] == [] and "Welcome back" not in skill.said[-1]
