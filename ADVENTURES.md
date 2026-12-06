# Making an adventure

An adventure is data: one file with how the world is put together, one file per language with every
word the player hears, and a picture per room and per thing. No code. The engine does the talking,
the parsing, the saving, the pictures and the music.

[ovos-adventure-plugin-sunken-ship](https://github.com/emkay-voice/ovos-adventure-plugin-sunken-ship)
is a complete example – copy it and change it.

## The files

```
adventure.json                 the world: rooms, things, rules, hints, music
locale/en-US/adventure.json    the words, one file per language
pictures/<name>.svg            800 x 500 for a room; things are drawn into a square
__init__.py                    def folder(): return Path(__file__).resolve().parent
pyproject.toml                 [project.entry-points."ovos.adventure"]
                               my-adventure = "my_package:folder"
```

A skill can bring the same three things over the bus instead – see "From a skill" at the end.

## adventure.json

```json
{
 "format": 1,
 "id": "sunken-ship",
 "start": "cabin",
 "win": "outside",
 "inventory": [],
 "music": {"style": "bossa", "tempo": 62, "parts": ["bass", "piano", "strings"], "volume": 0.25},
 "win_music": {"style": "reggae", "tempo": 96},
 "rooms": {...},
 "items": {...},
 "actions": [...],
 "hints": [...]
}
```

You win by reaching the `win` room. `inventory`: what the player carries from the start. The music is the jam band's background music: any of its styles,
the parts to play, and the volume (0–1; the player's setting of 30 % plays it as given). A room can have its own
`music`.

### Rooms

```json
"cabin": {"picture": "cabin",
          "exits": {"corridor": {},
                    "hatch": {"to": "outside", "locked": "hatch_open", "locked_say": "hatch_locked"}}},
"corridor": {"picture": "corridor", "dark": true, "exits": {"cabin": {}, "galley": {}}}
```

- An exit's key is the room it leads to, unless `to` says otherwise. The exit's id is
  `<room>.<key>` (`cabin.hatch`) – that is what rules and texts use.
- `locked`: a condition that must be true to go through; `locked_say`: what is said otherwise.
- `dark`: you can't go in without something giving light (an item with `"light": true`). A
  `dark_say` – in the room, or at the top for every dark room – says what is said then. `dark` can
  also be a condition: the room is dark while it holds (`"has:cloak"`: dark while you wear the cloak).
- `locked` can be a list: all of them must hold (`["has:gold", "has:silver"]`).

### Things

```json
"torch":  {"in": "cabin", "take": true, "light": true, "at": [560, 380, 90]},
"key":    {"in": "corridor", "hidden": true, "take": true, "at": [600, 240, 50]},
"welder": {"in": "engine", "take": "welder_loose", "stuck": "welder_stuck", "at": [470, 260, 140]},
"controls": {"in": "bridge", "use_here": true}
```

- `in`: the room. `take`: `true`, or a condition that must be true first (`stuck` is said while it
  isn't). Without `take` it stays where it is.
- `hidden`: not seen until a rule `show`s it. `visible`: `{"needs": ..., "unless": ...}`.
- `light`: it lights up dark rooms when carried. `use_here`: it can be used without being carried.
- `at`: `[x, y, size]` – where its picture is drawn on the room's picture: its top left corner, in the
  room's 800 x 500, and how big (100 is its own size).

### Conditions

Everywhere a condition is used (`needs`, `unless`, `locked`, `take`, hints): a flag name (`door_open`),
`has:<thing>`, `in:<room>`, or `!` in front to turn it around. Several in a list: all of them for
`needs`, any of them for `unless`.

### Rules

The first rule that fits is used. A rule names a verb (`look`, `take`, `go`, `use`) and what it is
about; `use` can have `on` – a thing or an exit id, or `*` for anything.

```json
{"look": "plaque", "unless": "key_seen", "set": "key_seen", "show": "key", "say": "key_seen"},
{"use": "key", "on": "bridge.captain", "unless": "door_open", "set": "door_open", "say": "door_unlocked"},
{"use": "welder", "on": "cabin.hatch", "needs": "air_pocket", "else": "welder_needs_air",
 "set": "hatch_open", "say": "hatch_welded"},
{"use": "oxygen", "room": "captain", "say": "air_already"}
```

- `room`: only in that room. `needs` / `unless`: conditions; if `needs` isn't met, `else` is said.
- What happens: `set` (flags), `show` (hidden things), `give` (into the player's hands), `remove`
  (used up, gone), `move` (to a room), `say` (a text key).

- `points`: points for doing it, given only the first time. *Score* tells the player how many they
  have; at the end the win says it too. The most there are is every rule's points added up, or
  `"max_points"` at the top when some can't all be had (two ways to solve the same thing).

- `"*"` as the thing or the `on`: any. The first rule that fits wins, so put the right answers first
  and a `"*"` rule after them for everything else.
- `fail`: it went wrong. With `"lives": 3` at the top the player has three chances: each `fail` takes
  one ("You have 2 chances left") and `move`s them back where the rule says; the last one loses the
  game – the texts' `lose` is said, and the game starts over next time. `"remove": "*"` takes away the
  thing that was used, whatever it was – the T. rex ate it.

```json
{"use": "bone", "on": "trex", "unless": "trex_calm", "remove": "bone", "set": "trex_calm", "say": "trex_fetch"},
{"use": "*", "on": "trex", "unless": "trex_calm", "remove": "*", "fail": true, "say": "trex_chase", "move": "guardroom"}
```

A `go` rule happens on the way in: the room is described first, then what the rule says – unless the
rule `move`s you somewhere else.

### Voices

Someone in the adventure who talks – the ship's computer, a parrot, a ghost – with a picture that shows
while it speaks, like a red lamp lighting up:

```json
"voices": {"computer": {"picture": "lamp_on", "off": "lamp_off", "at": [690, 30, 80], "rooms": ["bridge", "lab"],
                        "chatter": ["computer_1", "computer_2"], "every": 4}}
```

- A rule with `"voice": "computer"` is said by it: its `picture` is shown while it speaks; otherwise
  its `off` picture (both are optional). `rooms`: where it is seen and heard, or `"*"` for everywhere.
- `chatter` and `every`: it speaks up by itself every so many moves, with one of these text keys.

### Hints

From the top, the first hint that isn't done yet is the one given; each *help* goes one step further
down its list, and a new problem starts from its first, small hint again.

```json
{"unless": "has:torch", "say": ["hint_torch_1", "hint_torch_2"]},
{"unless": "door_open", "needs": "has:key", "say": ["hint_door_1", "hint_door_2"]}
```

## locale/&lt;lang&gt;/adventure.json

Every word the player hears, in that language – as flat keys, each a text or a list of texts, so
[OVOS Localize](https://github.com/OpenVoiceOS/ovos-localize) can translate it like any other locale
file. Only the names in it are understood, so give each thing the ways people say it.

```json
{
 "title": "The sunken ship",
 "names": ["sunken ship", "the shipwreck", "underwater adventure"],
 "about": "Trapped in a wreck at the bottom of the sea – find a way out.",
 "intro": ["...", "...", "You are trapped."],
 "win": ["The hatch swings open ...", "..."],
 "room.cabin.name": "the cabin",
 "room.cabin.names": ["cabin"],
 "room.cabin.description": "You are in a small cabin. ...",
 "item.torch.name": "the torch",
 "item.torch.names": ["torch", "flashlight", "the lamp"],
 "item.torch.here": "Your torch lies on the floor ...",
 "item.torch.description": "Your trusty torch. ...",
 "exit.cabin.corridor.names": ["the bulkhead", "out"],
 "exit.cabin.corridor.here": "A bulkhead leads out into darkness.",
 "flag.cabin:air_pocket": "A pocket of air has formed around the hatch.",
 "say.key_seen": "Looking closer, you find a small key ...",
 "say.hint_torch_1": "It's dark out there. ..."
}
```

- `room.<room>.names`: also the room's names – *go to the galley* works from wherever the galley is an exit.
- `….here`: said when the room is described and the thing or exit is there.
- `flag.<room>:<flag>`: added to the room's description when the flag is set.
- `say.<key>`: every text key the rules, exits and hints use. A list gives one at random.

The verbs (*take*, *look at*, *use … on …*) are the engine's – an adventure doesn't need its own. They are
in the engine's own `locale/<lang>/adventure.json`, flat too (`verbs.take`, `say.unknown`).

Check that the adventure can be won in each language: the sunken ship's `tests/walkthroughs.json` and
`tests/test_adventure.py` do that for all 14.

## Pictures

SVG, since they are drawn into one picture with the things and the strip of what you carry.

- A room: `viewBox="0 0 800 500"`.
- A thing: a square `viewBox`; it is scaled to its `size` and placed at its `at`.
- No scripts, no SMIL animation (the screen can't play them), no external files. Ids are made unique
  by the engine.

## From a skill

A skill (one made in Emkay Blocks, say) sends the same as data:

```python
self.bus.emit(Message("ovos.adventure.register", {
    "id": "my-adventure",
    "adventure": {...},                        # adventure.json
    "texts": {"en-US": {...}, "da-DK": {...}},  # locale/<lang>/adventure.json, flat keys
    "pictures": {"cabin": "<svg ...>"}}))
```

and sends it again when it hears `ovos.adventure.discover` (the adventure skill may start after it).
`ovos.adventure.unregister` `{id}` takes it away.
