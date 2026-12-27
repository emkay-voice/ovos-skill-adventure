# <img src='https://raw.githubusercontent.com/emkay-voice/ovos-skill-adventure/main/icon.png' card_color='#6D4C9F' width='50' height='50' style='vertical-align:bottom'/> Adventures

**Voice adventures: explore, pick things up and solve puzzles by voice.** The room is on the screen,
with the things in it and what you carry, and the jam band plays along. Made for
[Emkay](https://emkay.ai), works on any OpenVoiceOS.

This is the engine. The adventures themselves are plugins, so anyone can make a new one, as data:
rooms, things, rules, pictures and music, in as many languages as you like. The first is
[the sunken ship](https://github.com/emkay-voice/ovos-adventure-plugin-sunken-ship), built on Åke
Forslund's Underwater Adventure.

## Examples

```
"let's play an adventure"            "what adventures do you have?"  "what games can I play?"
"play the sunken ship"               "continue the sunken ship"
"look"  "look at the plaque"         "take the torch"
"go out"  "go to the galley"  "up"   "use the key on the door"
"what am I carrying?"  "where am I?" "help"
"start over"                         "stop playing"

"nu spiller vi et eventyr", "spil det sunkne skib", "tag lygten", "brug nøglen på døren",
"hjælp", "hold op med at spille"                                        (Danish)
```

While you play, everything you say goes to the game first – before any other skill's intents –
until you say *stop* or *stop playing* (the game is saved), or a few minutes pass in silence. **Help** gives a hint for the problem you are stuck on: a small one first, then a
bigger one, and at last the answer.

## "Play ..." and OCP

OpenVoiceOS lets its media player (OCP) answer every *play ...*. So the skill is a common play
skill too: when OCP searches for "the sunken ship", the skill answers with the adventure as a game
(`MediaType.GAME`), and OCP hands it over. *Play an adventure* (or *play a game*) without a name, and
the skill asks which one. The adventures are in OCP's menu on the screen too, and when a game ends,
OCP is told, so *pause*, *next* and *play* are the music's again. Without OCP, the skill's own
intents do the same, and *continue the sunken ship* and *let's play the sunken ship* always go to them:
they know the adventures you have by name (`named.intent`, filled in when an adventure is found or
registered), so *start a timer* is never an adventure. Speech to text may write *Emkay* as *M.K.*,
*em kay* or *emkai*; the skill reads them all as Emkay, so *play Emkay in space* finds its adventure anyway. And if OCP
takes a name for music, say that it is a game: *play the game the sunken ship* or *play the sunken
ship adventure* ("spil spillet det sunkne skib", "spil eventyret det sunkne skib") – then the
adventure wins whatever OCP guessed.

## Saved as you go

The game is saved after every move. Say *continue the sunken ship* and you are back where you were,
tomorrow too. With [My Emkay](https://github.com/emkay-voice/ovos-PHAL-plugin-sync) the save follows
you to your other devices: start in the kitchen, carry on in the living room.

## Pictures and music

Each room is a picture, and the things in it are drawn on top: take the torch, and it leaves the floor
and turns up in the strip of things you carry at the bottom. In a dark room only the torch's circle of
light is seen.

The music comes from [the jam band](https://github.com/emkay-voice/ovos-skill-jamband) as quiet
background music, and each adventure picks its own style and tempo; when you win it changes. No jam
band, no music: the adventures work without it.

## On a standing screen

On a standing screen – Emkay on a phone – the picture stands too: the adventure and the room's name
on top, the room in the full width, then what you carry, big and with names, and the ways out.
Emkay's browser tells the skill which way the screen stands, and when you turn the phone, the
picture turns with it. The **Layout** setting can also be set to `portrait` or `landscape`.

<img src='https://raw.githubusercontent.com/emkay-voice/ovos-skill-adventure/main/screenshot-portrait.png' alt='An adventure on a standing screen' height='400'/>

## Make your own adventure

Two ways:

- **As a plugin**: a Python package with `adventure.json`, the texts in `locale/<lang>/adventure.json`
  and pictures in `pictures/*.svg`, and an entry point in the group `ovos.adventure`. The format is in
  [ADVENTURES.md](https://github.com/emkay-voice/ovos-skill-adventure/blob/main/ADVENTURES.md); the sunken ship is a complete example.
- **In [Emkay Blocks](https://blocks.emkay.ai)**: put rooms, exits, things and rules together as
  blocks, give the rooms a picture and the adventure music from the jam band, and Blocks makes it a
  skill. That skill hands its adventure to this one over the bus (`ovos.adventure.register`).

## Settings

In the control panel (*Adventures*): see the adventures installed and the saved games, start one on
the device, start over, stop, and change the settings below.

The music is background music: low, and never turned down while Emkay speaks. Your move is heard
without the wake word, however long you think – the listener's hybrid mode, through
[ovos-patient-listening](https://github.com/emkay-voice/ovos-patient-listening). After a quiet
while it says "take your time", then "are you still there?", and then the game waits, saved, for
the wake word. On a device that hears its own music as words (one without echo cancellation), turn
`listen_during_music` off.

## Without the control panel

The settings are in `~/.config/mycroft/skills/ovos-skill-adventure.emkay-voice/settings.json`:

| Setting | Default | What it does |
|---|---|---|
| `pictures` | `true` | Show each room as a picture |
| `music` | `true` | Background music from the jam band |
| `music_volume` | `20` | How loud the music is, 5–100. 30 is the adventure's own volume |
| `layout` | `"auto"` | `"auto"` (as the screen stands), `"portrait"` or `"landscape"` |
| `listen_during_music` | `true` | Hear your move without the wake word while the music plays |
| `answer_seconds` | `60` | How long it waits for your move before it says "take your time" |
| `break_seconds` | `600` | After "I need a break": how long it listens for "ready" before it wants the wake word |
| `calm` | not set | `true` gives half as long again to answer. Not set, it follows the learner in [ovos-teacher-core](https://github.com/emkay-voice/ovos-teacher-core), if you have it |

For example, no music and more time to think:

```json
{
  "music": false,
  "answer_seconds": 120
}
```

OpenVoiceOS makes the file the first time the skill runs: add your lines inside its `{ }` and keep
the rest. Changes work at once.

The adventures are plugins with no settings of their own: install one to have it
(`pip install ovos-adventure-plugin-sunken-ship`), uninstall it to be rid of it.

## For developers

On the bus, under `ovos.adventure.`:

- `register` `{id, adventure, texts: {lang: {...}}, pictures: {name: svg}}` – an adventure from a skill;
  `unregister` `{id}`. At start the skill sends `ovos.adventure.discover`, and a skill with an
  adventure answers by registering it again.
- `start` `{id, fresh?}`, `stop`, `reset` `{id}`, `list` → `list.response` `{adventures: [...]}`.

The engine (`engine.py`) is plain Python with no OVOS in it: `Adventure(id, data, texts)` and
`Engine(adventure, game, words).handle("take the torch")`. The game is a small dict that is saved as
JSON.

## Languages

Catalan, Danish, Dutch, English, French, Galician, German, Italian, Norwegian (bokmål), Portuguese
(Brazil and Portugal), Spanish, Swedish and Basque. Everything except English and Danish is machine
translated and only loosely read through by a native Dane – corrections are very welcome.

## Category

**Entertainment**

## Tags

#game #adventure #interactive-fiction #kids #emkay

## Questions and ideas

Ask, share an idea or show what you made in [Store & Skills](https://github.com/orgs/emkay-voice/discussions/categories/store-skills) in Emkay's discussions – reading needs no account. Something that doesn't work goes in this repo's [issues](https://github.com/emkay-voice/ovos-skill-adventure/issues).

## License

Apache-2.0. Made by [emkay-voice](https://github.com/emkay-voice), maintained by Andreas Lorensen.
