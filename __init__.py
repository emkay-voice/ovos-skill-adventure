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
from ovos_patient_listening import PatientListening
from ovos_utils import classproperty
from ovos_utils.process_utils import RuntimeRequirements
from ovos_utils.ocp import MediaEntry, MediaType, PlaybackType, PlayerState, Playlist
from ovos_workshop.decorators import intent_handler, ocp_featured_media, ocp_search
from ovos_workshop.resource_files import ResourceFile
from ovos_workshop.skills.common_play import OVOSCommonPlaybackSkill
from ovos_workshop.skills.converse import ConversationalSkill

from .engine import Engine, nest, normalize
from .library import Library
from .picture import compose, data_url

BUS = "ovos.adventure."
ICON = "https://raw.githubusercontent.com/emkay-voice/ovos-skill-adventure/main/icon.png"
#: how speech to text may write "Emkay" - the adventures' names often start with it
_EMKAY = re.compile(r"\b(?:em ?k[ae][yjie]?|em ?kay|m ?kay|m ?k|emkai|emkej|emkey|emke|emca[yi]?)\b")

#: the ways the same is written, for the intent that knows the adventures' names
EMKAY_WRITTEN = ("m k", "em kay", "emkai")


def spoken(text):
    """A name or what was said, the way it is compared: normalized, and "m k" read as "emkay"."""
    return _EMKAY.sub("emkay", normalize(text))


DEFAULTS = {"music": True, "music_volume": 20, "pictures": True, "layout": "auto",
            "listen_during_music": True}


class AdventureSkill(PatientListening, ConversationalSkill, OVOSCommonPlaybackSkill):
    """A common play skill too: OCP takes every "play ...", so "play the sunken
    ship" comes here through OCP's search, as a game (MediaType.GAME)."""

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
        self._orientation = None       # "portrait" or "landscape", as the screen says
        self._lock = threading.Lock()
        self._named = {}               # lang -> the lines of named.intent, with the names
        self._name_handler = False
        kwargs.setdefault("supported_media", list(MediaType))   # OCP may not know it is a game
        kwargs.setdefault("skill_voc_filename", "adventure_skill")
        kwargs.setdefault("skill_icon", ICON)
        super().__init__(*args, playback_handler=self._ocp_play, pause_handler=self._ocp_pause,
                         resume_handler=self._ocp_resume, **kwargs)

    def initialize(self):
        self.add_event("ovos.phal.sensor", self.handle_sensor)
        threading.Thread(target=self._ask_orientation, daemon=True).start()
        self.add_event(f"{self.skill_id}.turn", self.handle_turn)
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
        # an adventure installed from the store or the control panel: found at once, no restart
        self.add_event("ovos.pip.install.complete", self.handle_installed)
        self._know_names()

    # -- the screen: standing or lying -----------------------------------------

    def _ask_orientation(self):
        """Emkay's browser tells which way the screen stands (ovos-phal-plugin-browser)."""
        answer = self.bus.wait_for_response(
            Message("ovos.phal.sensor.get", {"sensor_ids": ["screen_orientation"]}),
            "ovos.phal.sensor.get.response", timeout=3)
        reading = ((answer.data.get("sensors") or {}).get("screen_orientation") or {}) if answer else {}
        if reading.get("state") in ("portrait", "landscape"):
            self._orientation = reading["state"]

    def handle_sensor(self, message):
        data = message.data or {}
        if data.get("sensor_id") == "screen_orientation" and data.get("state") in ("portrait", "landscape"):
            changed = data["state"] != self._orientation
            self._orientation = data["state"]
            if changed and self.playing:
                self._show()

    def _portrait(self):
        """A standing screen: set so, or (auto) the screen says it stands."""
        layout = self._setting("layout")
        if layout in ("portrait", "landscape"):
            return layout == "portrait"
        return self._orientation == "portrait"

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

    def _from_the_start(self, utterance):
        """"Start over", and "start the adventure over" with the adventure in between."""
        said = normalize(utterance).split()
        for phrase in self._words()["restart"]:
            rest = iter(said)
            if all(word in rest for word in normalize(phrase).split()):
                return True
        return False

    # -- the adventures -----------------------------------------------------------

    def handle_register(self, message):
        try:
            adventure_id = self.library.register(message.data)
            self._know_names()
            self.bus.emit(message.response({"id": adventure_id}))
        except ValueError as e:
            self.bus.emit(message.response({"error": str(e)}))

    def handle_installed(self, message=None):
        self.library.discover()
        self._know_names()

    def handle_unregister(self, message):
        self.bus.emit(message.response({"removed": self.library.unregister(message.data.get("id"))}))

    def _find(self, utterance):
        """The adventure named in what was said, or the only one there is."""
        adventures = self.library.all(self.lang)
        said = spoken(utterance)
        found = []
        for a in adventures:
            for name in a.names():
                n = spoken(name)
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
            adventure = self._ask_which(adventures)
            if adventure is None:
                return
        self.start(adventure, fresh=self._from_the_start(message.data.get("utterance", "")))

    def _name_intent(self):
        """named.intent's lines ("(play|start) {adventure}") with the names of the adventures
        there are, so "continue the sunken ship" is the skill's and "start a timer" never is."""
        names = [name for name, _ in list(self.intent_service.registered_intents)]
        # an older ovos-workshop has the file's ending in the intent's name
        intent = f"{self.skill_id}:named" + (".intent" if "play.intent" in names else "")
        for lang in self.native_langs:
            found = ResourceFile(self.load_lang(self.res_dir, lang).types.intent, "named.intent").file_path
            lines = Path(found).read_text(encoding="utf-8").split("\n") if found else []
            samples = [line.replace("{adventure}", name) for line in lines if line.strip()
                       for name in self._spoken_names(lang)]
            if samples and samples != self._named.get(lang):
                self._named[lang] = samples
                path = Path(self.file_system.path) / f"named_{lang}.intent"
                path.write_text("\n".join(samples) + "\n", encoding="utf-8")
                self.intent_service.register_padatious_intent(intent, str(path), lang)
        if self._named and not self._name_handler:
            self._name_handler = True
            self.add_event(intent, self.handle_play, "mycroft.skill.handler", activation=True, is_intent=True)

    def _spoken_names(self, lang):
        """The adventures' names in this language, with "Emkay" as speech to text may write it too."""
        names = {normalize(n) for a in self.library.all(lang) for n in a.names()} - {""}
        for name in list(names):
            if "emkay" in name:
                names.update(name.replace("emkay", written) for written in EMKAY_WRITTEN)
        return sorted(names)

    def _ask_which(self, adventures):
        """"Which adventure? I have ..." - and the answer picks it."""
        answer = self.ask_patiently(self._say("which", list=self._join([a.title for a in adventures])),
                                    reminders=1)
        return self._find(answer) if answer else None

    @intent_handler("list.intent")
    def handle_list(self, message):
        adventures = self.library.all(self.lang)
        if not adventures:
            self.speak(self._say("no_adventures"))
            return
        self.speak(self._say("list", list=self._join([a.title for a in adventures])))

    # -- OCP: "play ..." -------------------------------------------------------------------

    def _know_names(self):
        """The adventures there are now, by name, for the skill's own intent and for OCP."""
        self._name_intent()
        self._ocp_keywords()

    def _ocp_keywords(self):
        """Adventure names as OCP game names, so OCP knows "play the dragon's egg" is a game."""
        try:
            names = sorted({n for a in self.library.all(self.lang) for n in [a.title, *a.names()] if n})
            if names:
                self.register_ocp_keyword(MediaType.GAME, "game_name", names)
        except Exception as e:                      # an older OCP, or none
            self.log.debug(f"no OCP keywords: {e}")

    def _entry(self, adventure, confidence):
        return MediaEntry(uri=f"adventure:{adventure.id if adventure else ''}",
                          title=adventure.title if adventure else self.skill_aliases[0],
                          image=ICON, skill_icon=ICON, playback=PlaybackType.SKILL,
                          media_type=MediaType.GAME, match_confidence=confidence)

    @ocp_search()
    def search_adventures(self, phrase, media_type=MediaType.GENERIC):
        """"play the sunken ship" -> that adventure; "play an adventure" -> the skill asks which."""
        adventures = self.library.all(self.lang)
        if not adventures:
            return []
        said = spoken(phrase)
        game = media_type in (MediaType.GAME, MediaType.GENERIC)
        best, length, words, spoken_name = None, 0, 0, ""
        for a in adventures:
            for name in [a.title, *a.names()]:
                n = spoken(name)
                if n and re.search(rf"(?<!\w){re.escape(n)}(?!\w)", said) and len(n) > length:
                    best, length, words, spoken_name = a, len(n), len(n.split()), n
        game_words = self._game_words()
        if best:
            # the name, and at most an article or a word like "the game" ("play the game the sunken ship")
            rest = re.sub(rf"(?<!\w){re.escape(spoken_name)}(?!\w)", " ", said).split()
            whole = length >= len(said) - 4 or all(w in game_words or len(w) <= 3 for w in rest)
            if any(w in game_words for w in rest):
                return [self._entry(best, 100)]     # said it is a game: then it is, whatever OCP guessed
            # OCP may take "play the dragon's egg" for music or a film: a whole adventure name still wins
            return [self._entry(best, (100 if whole else 90) if game else (80 if whole else 60 if words > 1 else 0))]
        if game and self.voc_match(phrase, "adventure_words"):
            only = adventures[0] if len(adventures) == 1 else None
            return [self._entry(only, 75)]
        return []

    def _game_words(self):
        """The words that say it is a game ("the game", "the adventure"), one by one."""
        try:
            lines = self.voc_list("adventure_words")
        except Exception:
            lines = []
        return {w for line in lines for w in normalize(line).split()}

    @ocp_featured_media()
    def featured_adventures(self):
        """All adventures, for OCP's menu on the screen."""
        playlist = Playlist(title=self.skill_aliases[0], image=ICON, skill_icon=ICON,
                            playback=PlaybackType.SKILL, media_type=MediaType.GAME, match_confidence=100)
        for a in self.library.all(self.lang):
            playlist.add_entry(self._entry(a, 100))
        return playlist

    def _ocp_play(self, message=None):
        data = message.data if message else {}
        uri = data.get("uri") or (data.get("media") or {}).get("uri") or ""
        adventure_id = uri.split(":", 1)[1] if uri.startswith("adventure:") else ""
        adventure = self.library.get(adventure_id, self.lang) if adventure_id else None
        if adventure is None and self._current_query:
            adventure = self._find(self._current_query)
        if adventure is None:
            adventures = self.library.all(self.lang)
            adventure = self._ask_which(adventures) if adventures else None
        if adventure is None:
            self._ocp_stopped()
            return
        self.start(adventure)

    def _ocp_pause(self, message=None):
        self._save()
        self._stop_music()
        self.done_waiting()            # paused: the wake word again until it goes on
        return True

    def _ocp_resume(self, message=None):
        if self.playing:
            self._music = None
            self._play_music()
            self.speak(self.playing[1].describe(), expect_response=True)
            self.wait_patiently(listen=self._hears_over_music())
        return True

    def _ocp_stopped(self):
        """Tell OCP the game is over, so "next", "pause" and "play" are its own again."""
        playing = getattr(self, "_playing", None)
        if playing is not None and playing.is_set():
            playing.clear()
            self.bus.emit(Message("ovos.common_play.player.state", {"state": PlayerState.STOPPED}))

    def start(self, adventure, fresh=False):
        saved = None if fresh else (self._load_game(adventure.id) or self._synced_game(adventure.id))
        if saved and not saved.get("won") and not saved.get("lost"):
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
        self.wait_patiently(listen=self._hears_over_music())

    def _leave(self):
        """Out of the active skills: what is said is everybody's again."""
        try:
            self.deactivate()
        except Exception:
            pass

    def _hears_over_music(self):
        """Your next move is heard without the wake word (ovos-patient-listening) -
        unless the music plays and listen_during_music is off: on a device
        without echo cancellation the listener would hear the music as words."""
        return not self._music or bool(self._setting("listen_during_music"))

    def can_converse(self, message=None):
        return self.playing is not None

    def converse(self, message=None):
        """While a game is on, what is said goes to the game - before any other
        skill's intents ("down" is the game's, not the screen brightness'). The
        answer to ovos-core is quick; the turn is played on the skill's own event."""
        if not self.playing or message is None:
            return False
        utterance = (message.data.get("utterances") or [""])[0]
        self.answered()
        self.bus.emit(message.forward(f"{self.skill_id}.turn", {"utterance": utterance}))
        return True

    def handle_turn(self, message):
        if self.playing:
            self.play_turn(message.data.get("utterance", ""))

    def play_turn(self, utterance):
        turn = self.break_turn(utterance)      # "I need a break" ... "ready" (ovos-patient-listening)
        if turn == "break":
            self._save()
            self._stop_music()
            return
        if turn == "back":
            self._ocp_resume()
            return
        if turn:                               # on a break: only "ready" goes on
            return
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
            self.done_waiting()
            self._leave()
            self._ocp_stopped()
            return
        if engine.g.get("lost"):
            self._show()
            self._forget_save(adventure.id)
            self.speak(answer + " " + self._say("lost", title=adventure.title))
            self.end()
            return
        self._save()
        self._show()
        if engine.g["room"] != room:
            self._play_music()
        self.speak(answer, expect_response=True)
        self.wait_patiently(listen=self._hears_over_music())

    def end(self):
        self.playing = None
        self.done_waiting()
        self._leave()
        self._stop_music()
        self._ocp_stopped()
        try:
            self.gui.release()
        except Exception:
            pass

    def can_stop(self, message=None):
        """The stop pipeline asks first: "stop" ends a game that is on."""
        return bool(self.playing)

    def stop(self):
        """"Stop": the game is saved and ends - "play ..." goes on with it."""
        if self.playing:
            self._save()
            bye = self._say("bye", title=self.playing[0].title)
            self.end()
            self.speak(bye)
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
        self.gui["image"] = data_url(compose(adventure, engine, adventure.title,
                                             portrait=self._portrait(), words=self._words()))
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
        # background music: low, and never turned down while Emkay speaks (steady)
        volume = min(1.0, float(music.get("volume", 0.2)) * self._setting("music_volume") / 30)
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
                          "saved": bool(saved and not saved.get("won") and not saved.get("lost")),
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
