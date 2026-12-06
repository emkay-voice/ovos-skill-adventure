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

"""Where the adventures come from.

1. Plugins: a Python package with an entry point in the group
   "ovos.adventure" that gives the folder of its adventure:

       [project.entry-points."ovos.adventure"]
       sunken-ship = "ovos_adventure_plugin_sunken_ship:folder"

   The folder holds adventure.json, locale/<lang>/adventure.json and
   pictures/*.svg.

2. Over the bus: a skill (one made in Emkay Blocks, say) sends
   "ovos.adventure.register" with {"id", "adventure", "texts": {lang: {...}},
   "pictures": {name: svg}} - the same things, as data.
"""
import json
from importlib.metadata import entry_points
from pathlib import Path

from ovos_utils.log import LOG

from .engine import Adventure

GROUP = "ovos.adventure"


def _lang_keys(lang):
    lang = (lang or "en-US").replace("_", "-")
    base = lang.split("-")[0].lower()
    return [lang, lang.lower(), base]


def pick(texts, lang):
    """The texts in this language: the exact tag, the same language, or English."""
    by_key = {k.lower(): v for k, v in texts.items()}
    for key in _lang_keys(lang):
        if key.lower() in by_key:
            return by_key[key.lower()]
    for key, value in by_key.items():
        if key.split("-")[0] == _lang_keys(lang)[2]:
            return value
    return by_key.get("en-us") or by_key.get("en") or next(iter(by_key.values()), {})


def read_folder(folder):
    """An adventure's folder as the same data the bus brings."""
    folder = Path(folder)
    data = json.loads((folder / "adventure.json").read_text(encoding="utf-8"))
    texts = {}
    for f in sorted((folder / "locale").glob("*/adventure.json")):
        texts[f.parent.name] = json.loads(f.read_text(encoding="utf-8"))
    pictures = {f.stem: f.read_text(encoding="utf-8") for f in sorted((folder / "pictures").glob("*.svg"))}
    return {"id": data.get("id", folder.name), "adventure": data, "texts": texts, "pictures": pictures}


class Library:
    """Every adventure known: plugins found at start, and those registered."""

    def __init__(self):
        self.found = {}                       # id -> {"id", "adventure", "texts", "pictures", "from"}

    def discover(self):
        import importlib
        importlib.invalidate_caches()        # a plugin installed since the last look
        try:
            eps = entry_points(group=GROUP)
        except TypeError:                    # Python < 3.10
            eps = entry_points().get(GROUP, [])
        for ep in eps:
            try:
                folder = ep.load()()
                entry = read_folder(folder)
                entry["from"] = ep.value
                self.found[entry["id"]] = entry
            except Exception as e:
                LOG.error(f"adventure plugin {ep.name} could not be loaded: {e}")
        return self

    def register(self, entry, source="bus"):
        """An adventure sent over the bus. Returns its id, or raises ValueError."""
        if not isinstance(entry, dict) or not entry.get("id") or not isinstance(entry.get("adventure"), dict):
            raise ValueError("an adventure has an id and its adventure")
        data = entry["adventure"]
        if "start" not in data or data["start"] not in data.get("rooms", {}):
            raise ValueError("an adventure starts in one of its rooms")
        self.found[entry["id"]] = {"id": entry["id"], "adventure": data, "texts": entry.get("texts") or {},
                                   "pictures": entry.get("pictures") or {}, "from": source}
        return entry["id"]

    def unregister(self, adventure_id):
        return self.found.pop(adventure_id, None) is not None

    def get(self, adventure_id, lang):
        entry = self.found.get(adventure_id)
        if not entry:
            return None
        return Adventure(entry["id"], entry["adventure"], pick(entry["texts"], lang), entry["pictures"])

    def all(self, lang):
        return [self.get(i, lang) for i in self.found]
