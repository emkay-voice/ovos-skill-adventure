"""Every language has every word and text, and the panel's page agrees with them."""
import re

import pytest

from conftest import LANGS, ROOT, load


def _fields(text):
    return [set(re.findall(r"\{\w+\}", t)) for t in (text if isinstance(text, list) else [text])]


@pytest.mark.parametrize("lang", LANGS)
def test_every_language_has_every_word(lang):
    from ovos_skill_adventure.engine import nest
    flat = load(ROOT / "locale" / lang / "adventure.json")
    assert not any(isinstance(v, dict) for v in flat.values())      # flat, as OVOS Localize reads it
    english, words = nest(load(ROOT / "locale" / "en-US" / "adventure.json")), nest(flat)
    assert set(words["verbs"]) == set(english["verbs"]) and all(words["verbs"].values())
    assert words["quit"] and words["restart"]
    assert set(words["say"]) == set(english["say"])
    for key, text in english["say"].items():
        for fields in _fields(words["say"][key]):
            assert fields == _fields(text)[0], (lang, key)


@pytest.mark.parametrize("lang", LANGS)
def test_intents_and_skill_json(lang):
    for name in ("play", "list"):
        lines = [l for l in (ROOT / "locale" / lang / f"{name}.intent").read_text(encoding="utf-8").splitlines() if l]
        assert len(lines) >= 3
        for line in lines:
            assert line.count("(") == line.count(")") and set(re.findall(r"\{(\w+)\}", line)) <= {"adventure"}
    info = load(ROOT / "locale" / lang / "skill.json")
    assert info["skill_id"] == "ovos-skill-adventure.emkay-voice" and "emkay" in info["tags"]


@pytest.mark.parametrize("lang", LANGS)
def test_no_line_is_only_a_verb_and_any_name(lang):
    """ "(play|start) {adventure}" took "start a timer for five minutes": a line with an open
    name also says adventure or game. Names on their own are in named.intent."""
    folder = ROOT / "locale" / lang
    words = set(re.findall(r"\w+", (folder / "adventure_words.voc").read_text(encoding="utf-8").lower()))
    for line in (folder / "play.intent").read_text(encoding="utf-8").splitlines():
        if "{adventure}" in line:
            beside = re.sub(r"^\([^)]*\)", "", line.replace("{adventure}", ""))      # not the verbs
            assert words & set(re.findall(r"\w+", beside.lower())), line
    named = (folder / "named.intent").read_text(encoding="utf-8").splitlines()     # filled with the names there are
    assert len(named) >= 2 and all("{adventure}" in line for line in named)


@pytest.mark.parametrize("lang", LANGS)
def test_every_line_has_a_word_play_requires(lang):
    """play.required: without "adventure" or "game" it is never play.intent – Padatious
    guessed "start een timer van vijf minuten" was. So every line has to say one."""
    folder = ROOT / "locale" / lang
    words = [w for w in (folder / "play.required").read_text(encoding="utf-8").splitlines() if w]
    for line in (folder / "play.intent").read_text(encoding="utf-8").splitlines():
        assert not line or any(re.search(rf"\b{re.escape(w)}\b", line) for w in words), line


@pytest.mark.parametrize("lang", LANGS)
def test_control_panel_texts(lang):
    page = (ROOT / "controlpanel.json").read_text(encoding="utf-8")
    wanted = set(re.findall(r'"(adventure\.[\w.]+)"', page))
    texts = load(ROOT / "locale" / lang / "controlpanel.json")
    assert wanted <= set(texts), sorted(wanted - set(texts))
