# Copyright 2026 emkay-voice
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Voice adventures: explore, pick things up and solve puzzles by voice.

"Let's play the sunken ship" - and you are in it: the room on the screen,
the things in it, what you carry; music from the jam band. Say "look",
"take the torch", "go to the corridor", "use the key on the door", "what am
I carrying", "help". The game is saved as you go - also for your other
devices with My Emkay. Adventures are plugins (ovos-adventure-plugin-...)
or registered over the bus by a skill, one made in Emkay Blocks too. Made
for Emkay, works on any OpenVoiceOS. See README.md and ADVENTURES.md.
"""
import json
import random
import re
import threading
from pathlib import Path

from ovos_bus_client.message import Message
from ovos_utils import classproperty
from ovos_utils.process_utils import RuntimeRequirements
from ovos_workshop.decorators import intent_handler
from ovos_workshop.skills import OVOSSkill

from .engine import Engine, nest, normalize
from .library import Library
from .picture import compose, data_url

BUS = "ovos.adventure."
DEFAULTS = {"music": True, "music_volume": 30, "pictures": True}


class AdventureSkill(OVOSSkill):

    @classproperty
    def runtime_requirements(self):
        return RuntimeRequirements(
            internet_before_load=False, network_before_load=False,
            requires_internet=False, requires_network=False,
            no_internet_fallback=True, no_network_fallback=True)

    def __init__(self, *args, **kwargs):
        self.library = Library()
        self.playing = None            # (adventure, engine) while a game is on
        self._music = None             # what the band plays now
        self._lock = threading.Lock()
        super().__init__(*args, **kwargs)

    def initialize(self):
        self.library.discover()
        for msg_type, handler in (("register", self.handle_register),
                                  ("unregister", self.handle_unregister),
                                  ("list", self.handle_panel_list),
                                  ("start", self.handle_panel_start),
                                  ("reset", self.handle_panel_reset),
                                  ("stop", self.handle_panel_stop)):
            self.add_event(BUS + msg_type, handler)
        # skills that register an adventure over the bus do it when asked too,
        # so a restart of this skill finds them again
        self.bus.emit(Message(BUS + "discover"))

    # -- settings and texts --------------------------------------------------

    def _setting(self, key):
        return self.settings.get(key, DEFAULTS[key])

    def _words(self):
        return nest(self.resources.load_json_file("adventure.json"))

    def _say(self, key, **values):
        text = self._words()["say"][key]
        return (random.choice(text) if isinstance(text, list) else text).format(**values)

    def _match(self, utterance, key):
        said = f" {normalize(utterance)} "
        return any(f" {normalize(w)} " in said for w in self._words()[key])

    # -- the adventures -----------------------------------------------------------

    def handle_register(self, message):
        try:
            adventure_id = self.library.register(message.data)
            self.bus.emit(message.response({"id": adventure_id}))
        except ValueError as e:
            self.bus.emit(message.response({"error": str(e)}))

    def handle_unregister(self, message):
        self.bus.emit(message.response({"removed": self.library.unregister(message.data.get("id"))}))

    def _find(self, utterance):
        """The adventure named in what was said, or the only one there is."""
        adventures = self.library.all(self.lang)
        said = normalize(utterance)
        found = []
        for a in adventures:
            for name in a.names():
                n = normalize(name)
                if n and re.search(rf"(?<!\w){re.escape(n)}(?!\w)", said):
                    found.append((len(n), a.id))
        if found:
            return self.library.get(max(found)[1], self.lang)
        return adventures[0] if len(adventures) == 1 else None

    # -- saving --------------------------------------------------------------------

    def _save_path(self, adventure_id):
        folder = Path(self.file_system.path) / "saves"
        folder.mkdir(parents=True, exist_ok=True)
        return folder / f"{adventure_id}.json"

    def _load_game(self, adventure_id):
        try:
            return json.loads(self._save_path(adventure_id).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _save(self):
        if not self.playing:
            return
        adventure, engine = self.playing
        self._save_path(adventure.id).write_text(json.dumps(engine.g), encoding="utf-8")
        self.bus.emit(Message("ovos.sync.set", {"ns": self.skill_id, "key": f"save:{adventure.id}",
                                                "value": engine.g}))

    def _forget_save(self, adventure_id):
        self._save_path(adventure_id).unlink(missing_ok=True)
        self.bus.emit(Message("ovos.sync.set", {"ns": self.skill_id, "key": f"save:{adventure_id}", "value": None}))

    def _synced_game(self, adventure_id):
        """A game saved on another of your devices (My Emkay), if newer."""
        answer = self.bus.wait_for_response(
            Message("ovos.sync.get", {"ns": self.skill_id, "key": f"save:{adventure_id}"}),
            "ovos.sync.get.response", timeout=1.5)
        value = answer.data.get("value") if answer else None
        return value if isinstance(value, dict) and value.get("room") else None

    # -- playing ---------------------------------------------------------------------

    @intent_handler("play.intent")
    def handle_play(self, message):
        """"Let's play an adventure", "play the sunken ship"."""
        adventures = self.library.all(self.lang)
        if not adventures:
            self.speak(self._say("no_adventures"))
            return
        adventure = self._find(message.data.get("adventure") or message.data.get("utterance", ""))
        if adventure is None:
            self.speak(self._say("which", list=self._join([a.title for a in adventures])))
            return
        self.start(adventure, fresh=self._match(message.data.get("utterance", ""), "restart"))

    @intent_handler("list.intent")
    def handle_list(self, message):
        adventures = self.library.all(self.lang)
        if not adventures:
            self.speak(self._say("no_adventures"))
            return
        self.speak(self._say("list", list=self._join([a.title for a in adventures])))

    def start(self, adventure, fresh=False):
        saved = None if fresh else (self._load_game(adventure.id) or self._synced_game(adventure.id))
        if saved and not saved.get("won"):
            engine = Engine(adventure, saved, self._words())
            self.playing = (adventure, engine)
            self._show()
            self._play_music()
            self.speak(self._say("welcome_back", title=adventure.title) + " " + engine.describe(),
                       expect_response=True)
        else:
            engine = Engine(adventure, adventure.new_game(), self._words())
            self.playing = (adventure, engine)
            self._show()
            self._play_music()
            intro = " ".join(adventure.texts.get("intro", []))
            self.speak((intro + " " + engine.describe()).strip(), expect_response=True)
        self._save()
        self._keep_active()

    def _keep_active(self):
        activate = getattr(self, "activate", None)
        if activate:
            try:
                activate()
            except Exception:
                pass

    def can_converse(self, message=None):
        return self.playing is not None

    def converse(self, message=None):
        """While a game is on, what is said goes to the game."""
        if not self.playing or message is None:
            return False
        utterance = (message.data.get("utterances") or [""])[0]
        self.play_turn(utterance)
        return True

    def play_turn(self, utterance):
        adventure, engine = self.playing
        if self._match(utterance, "quit"):
            self._save()
            self.end()
            self.speak(self._say("bye", title=adventure.title))
            return
        if self._match(utterance, "restart"):
            self.start(adventure, fresh=True)
            return
        room = engine.g["room"]
        answer = engine.handle(utterance)
        if engine.g["won"]:
            self._show()
            self._play_music(won=True)
            self._forget_save(adventure.id)
            self.speak(answer + " " + self._say("won", moves=engine.g["moves"]))
            self.playing = None
            return
        self._save()
        self._show()
        if engine.g["room"] != room:
            self._play_music()
        self.speak(answer, expect_response=True)
        self._keep_active()

    def end(self):
        self.playing = None
        self._stop_music()
        try:
            self.gui.release()
        except Exception:
            pass

    def stop(self):
        if self.playing:
            self._save()
            self.end()
            return True
        return False

    def _join(self, names):
        word = self._words()["say"]["and"]
        return names[0] if len(names) == 1 else ", ".join(names[:-1]) + f" {word} " + names[-1]

    # -- the screen and the music --------------------------------------------------------

    def _show(self):
        if not self.playing or not self._setting("pictures"):
            return
        adventure, engine = self.playing
        self.gui["image"] = data_url(compose(adventure, engine, adventure.title))
        self.gui["title"] = adventure.title
        self.gui["caption"] = adventure.text("rooms", engine.g["room"], "name").capitalize()
        self.gui["fill"] = "PreserveAspectFit"
        self.gui["background_color"] = "#000000"
        self.gui.show_page("SYSTEM_ImageFrame", override_idle=True)

    def _play_music(self, won=False):
        if not self._setting("music") or not self.playing:
            return
        adventure, engine = self.playing
        music = adventure.music(engine.g["room"], won)
        if music == self._music:
            return
        self._stop_music()
        if not music:
            return
        volume = min(1.0, float(music.get("volume", 0.3)) * self._setting("music_volume") / 30)
        data = dict(music, volume=round(volume, 2),
                    lang=self.lang, steady=True)
        threading.Thread(target=self._band, args=(data,), daemon=True).start()
        self._music = music

    def _band(self, data):
        self.bus.wait_for_response(Message("ovos.jamband.background.start", data),
                                   "ovos.jamband.background.start.response", timeout=5)

    def _stop_music(self):
        if self._music:
            self.bus.emit(Message("ovos.jamband.background.stop", {"finish": True}))
            self._music = None

    # -- the control panel ----------------------------------------------------------------

    def handle_panel_list(self, message):
        items = []
        for a in self.library.all(self.lang):
            saved = self._load_game(a.id)
            items.append({"id": a.id, "title": a.title, "text": a.texts.get("about", ""),
                          "saved": bool(saved and not saved.get("won")),
                          "rooms": len(a.rooms), "from": self.library.found[a.id].get("from", "")})
        self.bus.emit(message.response({"items": items, "playing": self.playing[0].id if self.playing else ""}))

    def handle_panel_start(self, message):
        adventure = self.library.get((message.data or {}).get("id"), self.lang)
        if not adventure:
            self.bus.emit(message.response({"error": "unknown adventure"}))
            return
        self.start(adventure)
        self.bus.emit(message.response({"started": adventure.id}))

    def handle_panel_reset(self, message):
        adventure_id = (message.data or {}).get("id")
        self._forget_save(adventure_id)
        self.bus.emit(message.response({"reset": adventure_id}))

    def handle_panel_stop(self, message):
        self.bus.emit(message.response({"stopped": self.stop()}))
