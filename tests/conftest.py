"""Shared fixtures: a small adventure of the tests' own, and the skill on a fake bus."""
import itertools
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

_TMP = tempfile.mkdtemp(prefix="adventure-tests-")
os.environ["XDG_CONFIG_HOME"] = os.path.join(_TMP, "config")
os.environ["XDG_DATA_HOME"] = os.path.join(_TMP, "data")

import pytest  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
#: Emkay's languages (emkay-voice/design's languages.json) have every text. Other
#: languages come one file at a time from OVOS Localize, so they may be partial.
LANGS = ["ca-ES", "da-DK", "de-DE", "en-US", "es-ES", "eu-ES", "fr-FR", "gl-ES", "it-IT", "nb-NO", "nl-NL",
         "pt-BR", "pt-PT", "sv-SE"]
_ids = itertools.count(1)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


#: two rooms, a lamp, a key behind a picture, a locked door, a dark cellar and the way out
MINI = {
    "format": 1, "id": "mini", "start": "hall", "win": "garden",
    "music": {"style": "bossa", "tempo": 70, "parts": ["bass", "piano"]},
    "rooms": {
        "hall": {"exits": {"cellar": {}, "garden": {"locked": "door_open", "locked_say": "door_locked"}}},
        "cellar": {"dark": True, "exits": {"hall": {}}},
        "garden": {"exits": {}},
    },
    "items": {
        "lamp": {"in": "hall", "take": True, "light": True, "at": [10, 10, 50]},
        "picture": {"in": "cellar"},
        "key": {"in": "cellar", "hidden": True, "take": True},
        "door": {"in": "hall"},
    },
    "actions": [
        {"look": "picture", "unless": "key_seen", "set": "key_seen", "show": "key", "say": "key_seen"},
        {"use": "key", "on": "hall.garden", "set": "door_open", "say": "door_unlocked"},
        {"use": "key", "on": "door", "set": "door_open", "say": "door_unlocked"},
    ],
    "hints": [
        {"unless": "has:lamp", "say": ["hint_lamp_1", "hint_lamp_2"]},
        {"unless": "has:key", "say": ["hint_key"]},
        {"say": ["hint_door"]},
    ],
}

MINI_TEXTS = {
    "en-US": {
        "title": "The little house", "names": ["little house"], "about": "A test.",
        "intro": ["You are in a little house."], "win": ["You are out in the sunny garden!"],
        "rooms": {"hall": {"name": "the hall", "names": ["hall"], "description": "A hall."},
                  "cellar": {"name": "the cellar", "names": ["cellar", "down"], "description": "A cellar."},
                  "garden": {"name": "the garden", "names": ["garden", "outside"], "description": "A garden."}},
        "items": {"lamp": {"name": "the lamp", "names": ["lamp"], "here": "A lamp stands here.", "description": "An oil lamp."},
                  "picture": {"name": "the picture", "names": ["picture"], "here": "A picture hangs on the wall.",
                              "description": "A picture."},
                  "key": {"name": "the key", "names": ["key"], "here": "A key lies here.", "description": "A key."},
                  "door": {"name": "the door", "names": ["door", "front door"], "description": "The front door."}},
        "exits": {"hall.garden": {"names": ["the front door", "out"], "here": "The front door leads out."}},
        "say": {"key_seen": "Behind the picture is a key!", "door_unlocked": "The door is unlocked.",
                "door_locked": "The door is locked.", "hint_lamp_1": "It's dark down there.",
                "hint_lamp_2": "Take the lamp.", "hint_key": "Look at the picture.", "hint_door": "Use the key on the door."},
    },
}

PICTURES = {"hall": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 500"><rect width="800" height="500" fill="#123"/></svg>',
            "lamp": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><defs><linearGradient id="g"/></defs>'
                    '<circle cx="50" cy="50" r="40" fill="url(#g)"/></svg>'}


@pytest.fixture
def words():
    from ovos_skill_adventure.engine import nest
    w = nest(load(ROOT / "locale" / "en-US" / "adventure.json"))
    w["say"] = {k: (v[0] if isinstance(v, list) else v) for k, v in w["say"].items()}
    return w


@pytest.fixture
def mini():
    from ovos_skill_adventure.engine import Adventure
    return Adventure("mini", json.loads(json.dumps(MINI)), MINI_TEXTS["en-US"], PICTURES)


@pytest.fixture
def skill():
    from ovos_utils.fakebus import FakeBus
    from ovos_skill_adventure import AdventureSkill
    import ovos_skill_adventure as package
    AdventureSkill.__del__ = lambda self: None
    package.random.choice = lambda options: options[0]
    bus = FakeBus()
    bus.sent = []
    original = bus.emit

    def emit(message):
        bus.sent.append(message)
        return original(message)
    bus.emit = emit
    s = AdventureSkill(bus=bus, skill_id=f"ovos-skill-adventure.test{next(_ids)}")
    s.library.found.clear()
    s.library.register({"id": "mini", "adventure": MINI, "texts": MINI_TEXTS, "pictures": PICTURES})
    s.said, s.pages = [], []
    s.speak = lambda text, *a, **k: s.said.append(text)
    s.gui.show_page = lambda page, **k: s.pages.append(page)
    s.gui.release = lambda: None
    s._band = lambda data: None
    yield s
    s.shutdown()


def sent(skill, msg_type):
    return [m for m in skill.bus.sent if m.msg_type == msg_type]
