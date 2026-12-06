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

"""The adventure engine: an adventure is data, this plays it.

An adventure (see ADVENTURES.md) is a set of rooms with exits, things to look
at, pick up and use, flags, and rules that say what happens when:

    {"use": "key", "on": "bridge.door", "set": "door_open", "say": "unlocked"}

The texts are in the adventure's own language files, so the engine knows no
words of any adventure; what the player says is parsed with the engine's
verbs (look, take, go, use ... on ..., what am I carrying, help) and the
adventure's names for its rooms, things and exits.

A game is a plain dict, so it can be saved and shared:
{"room", "inventory", "flags", "shown", "moves", "visited", "hint", "won"},
and "lost" (no chances left), "fails", "points" once they happen.
"""
import random
import re
import unicodedata


def normalize(text):
    text = unicodedata.normalize("NFC", (text or "").lower())
    text = re.sub(r"[^\w\s']", " ", text)
    return " ".join(text.split())


def _list(value):
    if value is None:
        return []
    return [value] if isinstance(value, str) else list(value)


# what the first part of a flat key is gathered under: room.cabin.name -> texts["rooms"]["cabin"]["name"]
_GROUPS = {"room": "rooms", "item": "items", "exit": "exits", "flag": "flags"}


def nest(flat):
    """Texts as the files keep them - flat keys, which OVOS Localize can translate
    ("room.cabin.description", "exit.cabin.corridor.names", "say.key_seen", "verbs.look") -
    as the engine uses them: {"rooms": {"cabin": {"description": ...}}, "say": {...}, "verbs": {...}}."""
    out = {}
    for key, value in flat.items():
        kind, _, rest = key.partition(".")
        if not rest:
            out[key] = value
        elif kind in ("room", "item", "exit"):
            ident, _, field = rest.rpartition(".")
            out.setdefault(_GROUPS[kind], {}).setdefault(ident, {})[field] = value
        else:
            out.setdefault(_GROUPS.get(kind, kind), {})[rest] = value
    return out


class Adventure:
    """One adventure: its rules (language-neutral) and its texts in one language."""

    def __init__(self, adventure_id, data, texts, pictures=None):
        self.id = adventure_id
        self.data = data
        self.texts = nest(texts)
        self.pictures = pictures or {}          # name -> SVG text
        self.rooms = data["rooms"]
        self.items = data.get("items", {})
        self.actions = data.get("actions", [])

    @property
    def title(self):
        return self.texts.get("title", self.id)

    def names(self):
        """How the adventure is asked for: its title and other names."""
        return [self.title] + self.texts.get("names", [])

    def text(self, kind, key, field):
        return (self.texts.get(kind, {}).get(key) or {}).get(field, "")

    def say(self, key, **values):
        text = self.texts.get("say", {}).get(key, key)
        return text.format(**values) if values else text

    def exits(self, room):
        """The exits of a room: {exit id ("room.name"): its data}."""
        return {f"{room}.{name}": dict(e, to=e.get("to", name))
                for name, e in self.rooms[room].get("exits", {}).items()}

    def music(self, room=None, won=False):
        if won and self.data.get("win_music"):
            return self.data["win_music"]
        if room and self.rooms.get(room, {}).get("music"):
            return self.rooms[room]["music"]
        return self.data.get("music")

    def max_points(self):
        """The most points there are: "max_points", or every rule's points added up."""
        if self.data.get("max_points"):
            return int(self.data["max_points"])
        return sum(int(r.get("points", 0)) for r in self.actions)

    def new_game(self):
        start = self.data["start"]
        return {"room": start, "inventory": list(self.data.get("inventory", [])), "flags": [],
                "shown": [], "moves": 0, "visited": [start], "hint": 0, "won": False}


class Engine:
    """Plays one adventure for one game. `words` are the engine's own texts
    in the game's language (verbs and replies, locale/<lang>/adventure.json)."""

    def __init__(self, adventure, game, words):
        self.a = adventure
        self.g = game
        self.w = nest(words)
        self._used = None        # the thing used in the turn now ("remove": "*")
        self.voice = None        # who spoke the last answer: a voice of the adventure's, or the narrator (None)

    def _say(self, key, **values):
        """One of the engine's replies (a list: one of them, at random)."""
        text = self.w["say"][key]
        if isinstance(text, list):
            text = random.choice(text)
        return text.format(**values) if values else text

    # -- the state ------------------------------------------------------------

    def _has(self, cond):
        """A condition: a flag, "has:<thing>", "in:<room>", or "!<condition>"."""
        if cond.startswith("!"):
            return not self._has(cond[1:])
        if cond.startswith("has:"):
            return cond[4:] in self.g["inventory"]
        if cond.startswith("in:"):
            return self.g["room"] == cond[3:]
        return cond in self.g["flags"]

    def _ok(self, rule):
        return (all(self._has(c) for c in _list(rule.get("needs")))
                and not any(self._has(c) for c in _list(rule.get("unless"))))

    def _set(self, flags):
        for f in _list(flags):
            if f not in self.g["flags"]:
                self.g["flags"].append(f)

    def is_dark(self, room):
        """Is a room dark? "dark": true - or a condition: dark while it holds (while you wear the cloak)."""
        dark = self.a.rooms.get(room, {}).get("dark")
        if isinstance(dark, (str, list)):
            return all(self._has(c) for c in _list(dark))
        return bool(dark)

    def visible(self, item):
        """Is a thing to be seen where it is? A hidden thing once shown."""
        data = self.a.items.get(item, {})
        if item in self.g["inventory"] or item in self.g.get("gone", []):
            return False
        if data.get("hidden") and item not in self.g["shown"]:
            return False
        return self._ok(data.get("visible", {})) if isinstance(data.get("visible"), dict) else True

    def items_here(self):
        room = self.g["room"]
        return [i for i, d in self.a.items.items() if d.get("in") == room and self.visible(i)]

    def has_light(self):
        return any(self.a.items.get(i, {}).get("light") for i in self.g["inventory"])

    # -- what the player says -----------------------------------------------------

    def _names(self):
        """Every name that can be meant now: things here and carried, exits,
        rooms reachable - longest first. -> [(name, kind, id)]"""
        out = []
        for item in self.items_here() + self.g["inventory"]:
            texts = self.a.texts.get("items", {}).get(item, {})
            for n in [texts.get("name", item)] + texts.get("names", []):
                out.append((normalize(n), "item", item))
        for exit_id, e in self.a.exits(self.g["room"]).items():
            texts = self.a.texts.get("exits", {}).get(exit_id, {})
            room = self.a.texts.get("rooms", {}).get(e["to"], {})
            for n in texts.get("names", []) + [room.get("name", "")] + room.get("names", []):
                if n:
                    out.append((normalize(n), "exit", exit_id))
        # longest first; a thing before an exit of the same name - always in the same order
        return sorted({x for x in out if x[0]}, key=lambda x: (-len(x[0]), x[1] != "item", x[2], x[0]))

    def _mentioned(self, said):
        """The things and exits named in what was said, in the order said."""
        found, taken = [], [False] * len(said)
        for name, kind, ident in self._names():
            for m in re.finditer(rf"(?<!\w){re.escape(name)}(?!\w)", said):
                if not any(taken[m.start():m.end()]):
                    for k in range(m.start(), m.end()):
                        taken[k] = True
                    found.append((m.start(), kind, ident))
        return [(kind, ident) for _, kind, ident in sorted(found)]

    def _verb(self, said):
        """The verb said, by the longest of the engine's words for it."""
        best, length = None, 0
        for verb, phrases in self.w["verbs"].items():
            for p in phrases:
                p = normalize(p)
                if p and re.search(rf"(?<!\w){re.escape(p)}(?!\w)", said) and len(p) > length:
                    best, length = verb, len(p)
        return best

    def handle(self, utterance):
        """What was said -> what to answer (text). The game is changed in place."""
        said = normalize(utterance)
        self.voice = None
        verb = self._verb(said)
        named = self._mentioned(said)
        if verb is None:
            verb = "go" if any(k == "exit" for k, _ in named) else ("look" if not said else None)
        if verb is None:
            return self._say("unknown")
        self.g["moves"] += 1
        handler = getattr(self, f"_{verb}", None)
        text = handler(named) if handler else self._say("unknown")
        return self._chatter(text)

    def _chatter(self, text):
        """A voice that speaks up by itself now and then ("chatter": its lines, "every": so many moves)."""
        if self.voice or self.g.get("won") or self.g.get("lost"):
            return text
        for name, voice in (self.a.data.get("voices") or {}).items():
            every, lines = voice.get("every"), _list(voice.get("chatter"))
            rooms = voice.get("rooms", "*")
            if not every or not lines or (rooms != "*" and self.g["room"] not in rooms):
                continue
            if self.g["moves"] % int(every) == 0:
                self.voice = name
                return (text + " " + self.a.say(random.choice(lines))).strip()
        return text

    # -- the verbs ---------------------------------------------------------------------

    def _rule(self, verb, item=None, target=None):
        """The first rule for this, in this room: (rule, ok) or (None, False)."""
        for rule in self.a.actions:
            if rule.get(verb) is None or (rule.get(verb) not in (item, "*")):
                continue
            if rule.get(verb) == "*" and item is None:     # "any thing" is a thing, not none
                continue
            if "on" in rule and rule["on"] not in (target, "*"):
                continue
            if "on" not in rule and verb == "use" and target and rule.get("only_alone"):
                continue
            if rule.get("room") and rule["room"] != self.g["room"]:
                continue
            if any(self._has(c) for c in _list(rule.get("unless"))):
                continue
            return rule, self._ok({"needs": rule.get("needs")})
        return None, False

    def _do(self, rule):
        """Carry out a rule that matched: set flags, show, give, take away, move."""
        self._set(rule.get("set"))
        for item in _list(rule.get("show")):
            if item not in self.g["shown"]:
                self.g["shown"].append(item)
        for item in _list(rule.get("give")):
            if item not in self.g["inventory"]:
                self.g["inventory"].append(item)
        for item in _list(rule.get("remove")):
            if item == "*":                            # the thing that was used, whatever it was
                item = self._used
                if not item or item not in self.g["inventory"]:
                    continue
            if item in self.g["inventory"]:
                self.g["inventory"].remove(item)
            self.g.setdefault("gone", []).append(item)
        if rule.get("points"):
            at = self.a.actions.index(rule)
            if at not in self.g.setdefault("scored", []):
                self.g["scored"].append(at)
                self.g["points"] = self.g.get("points", 0) + int(rule["points"])
        text = self.a.say(rule["say"]) if rule.get("say") else ""
        if rule.get("voice") and text:
            self.voice = rule["voice"]
        if rule.get("fail"):
            return self._fail(text, rule.get("move"))
        if rule.get("move"):
            text = (text + " " + self._enter(rule["move"])).strip()
        return text

    def _fail(self, text, back=None):
        """It went wrong: one chance less (an adventure's "lives"), and back to where it says.
        With no chances left the game is lost."""
        self.g["fails"] = self.g.get("fails", 0) + 1
        lives = int(self.a.data.get("lives", 0) or 0)
        if lives and self.g["fails"] >= lives:
            self.g["lost"] = True
            return (text + " " + " ".join(self.a.texts.get("lose", []))).strip()
        if lives:
            text = (text + " " + self._say("lives_left", left=lives - self.g["fails"])).strip()
        if back:
            text = (text + " " + self._enter(back)).strip()
        return text

    def _look(self, named):
        if not named:
            return self.describe()
        kind, ident = named[0]
        rule, ok = self._rule("look", ident)
        if rule:
            return self._do(rule) if ok else self.a.say(rule.get("else", "")) or self._say("nothing_special")
        if kind == "exit":
            return self.a.text("exits", ident, "here") or self._say("nothing_special")
        return self.a.text("items", ident, "description") or self._say("nothing_special")

    def _take(self, named):
        items = [i for k, i in named if k == "item"]
        if not items:
            return self._say("not_here")
        item = items[0]
        if item in self.g["inventory"]:
            return self._say("have_it", name=self.a.text("items", item, "name"))
        rule, ok = self._rule("take", item)
        if rule:
            if not ok:
                return self.a.say(rule.get("else", "")) or self._say("cant_take")
            text = self._do(rule)
            if rule.get("keep", True) and item not in self.g["inventory"]:
                self.g["inventory"].append(item)
            return text or self._say("taken", name=self.a.text("items", item, "name"))
        data = self.a.items.get(item, {})
        take = data.get("take")
        if take is True or (isinstance(take, str) and self._has(take)):
            self.g["inventory"].append(item)
            return self._say("taken", name=self.a.text("items", item, "name"))
        stuck = data.get("stuck")
        return self.a.say(stuck) if stuck else self._say("cant_take")

    def _go(self, named):
        exits = [i for k, i in named if k == "exit"]
        if not exits:
            return self._say("cant_go")
        e = self.a.exits(self.g["room"])[exits[0]]
        if e.get("locked") and not all(self._has(c) for c in _list(e["locked"])):
            return self.a.say(e.get("locked_say", "")) or self._say("locked")
        to = e["to"]
        if self.is_dark(to) and not self.has_light():
            say = self.a.rooms[to].get("dark_say") or self.a.data.get("dark_say", "")
            return self.a.say(say) or self._say("too_dark")
        rule, ok = self._rule("go", to)
        if rule and ok:
            # what happens on the way: said after the room, unless it took you somewhere else
            text = self._do(rule)
            return text if rule.get("move") else (self._enter(to) + " " + text).strip()
        return self._enter(to)

    def _enter(self, room):
        self.g["room"] = room
        if room not in self.g["visited"]:
            self.g["visited"].append(room)
        if room == self.a.data.get("win") or self.a.rooms[room].get("win"):
            self.g["won"] = True
            text = " ".join(self.a.texts.get("win", [])) or self.describe()
            if self.a.max_points():
                text += " " + self._say("score", points=self.g.get("points", 0), max=self.a.max_points())
            return text
        return self.describe()

    def _use(self, named):
        if not named:
            return self._say("use_what")
        item_kind, item = named[0]
        target = named[1][1] if len(named) > 1 else None
        if item_kind == "item" and item not in self.g["inventory"] and not self.a.items.get(item, {}).get("use_here"):
            # things in the room can be used on, not with
            if target is None:
                target, item = item, None
        self._used = item or target
        rule, ok = self._rule("use", item, target)
        if rule is None and target and item:
            rule, ok = self._rule("use", target, item)            # "use the hatch with the weld"
        if rule:
            return self._do(rule) if ok else self.a.say(rule.get("else", "")) or self._say("nothing_happens")
        return self._say("nothing_happens")

    def _inventory(self, named):
        names = [self.a.text("items", i, "name") for i in self.g["inventory"]]
        if not names:
            return self._say("carrying_nothing")
        return self._say("carrying", list=self.join(names))

    def _hint(self, named):
        """Help: the first hint that fits where the game is - a little more each time."""
        for at, hint in enumerate(self.a.data.get("hints", [])):
            if self._ok(hint):
                steps = _list(hint["say"])
                if self.g.get("hint_at") != at:          # a new problem: from the first, small hint
                    self.g["hint_at"], self.g["hint"] = at, 0
                n = min(self.g.get("hint", 0), len(steps) - 1)
                self.g["hint"] = n + 1
                return self.a.say(steps[n])
        return self._say("no_hint")

    def _score(self, named):
        """Points, in an adventure that keeps score: "points" on a rule, given once."""
        if not self.a.max_points():
            return self._say("no_score")
        return self._say("score", points=self.g.get("points", 0), max=self.a.max_points())

    def _where(self, named):
        return self.describe()

    def join(self, names):
        word = self._say("and")
        return names[0] if len(names) == 1 else ", ".join(names[:-1]) + f" {word} " + names[-1]

    def describe(self):
        """The room: what it is, what is here, and the ways out."""
        room = self.g["room"]
        parts = [self.a.text("rooms", room, "description")]
        for item in self.items_here():
            here = self.a.text("items", item, "here")
            if here:
                parts.append(here)
        for exit_id in self.a.exits(room):
            here = self.a.text("exits", exit_id, "here")
            if here:
                parts.append(here)
        for flag in self.g["flags"]:
            extra = self.a.texts.get("flags", {}).get(f"{room}:{flag}")
            if extra:
                parts.append(extra)
        return " ".join(p for p in parts if p)
