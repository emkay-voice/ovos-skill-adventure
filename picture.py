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

"""The picture of where you are: the room, the things in it, what you carry.

A room's picture is an SVG 800 x 500. A thing's picture is an SVG 100 x 100;
the adventure says where in the room it is drawn ("at": [x, y, size] - its
top left corner, and how big). The
engine puts them together as one plain SVG - no scripts, no animation, no
images inside - so it shows on every screen, the Mark II's too."""
import base64
import re

W, H = 800, 500
_INNER = re.compile(r"<svg\b[^>]*>(.*)</svg>", re.S)


def inner(svg):
    """What is inside a picture's <svg> element."""
    m = _INNER.search(svg or "")
    return m.group(1) if m else ""


def _defs_free(svg, prefix):
    """A thing's ids made its own, so two pictures' gradients don't clash."""
    return re.sub(r'(id="|url\(#|href="#)([\w-]+)', lambda m: f"{m.group(1)}{prefix}-{m.group(2)}", svg)


def _placeholder(text):
    return (f'<rect width="{W}" height="{H}" fill="#14202b"/>'
            f'<text x="{W / 2}" y="{H / 2}" font-family="sans-serif" font-size="34" fill="#8fa3b8" '
            f'text-anchor="middle">{text}</text>')


def _scene(adventure, engine, title):
    """The room as it is: its picture, the things in it, a voice, and the dark."""
    g = engine.g
    room = g["room"]
    pics = adventure.pictures
    data = adventure.rooms.get(room, {})
    body = inner(pics.get(data.get("picture", room))) or _placeholder(title)
    parts = [body]
    # the things in the room, where the adventure puts them
    for item in engine.items_here():
        at = adventure.items[item].get("at")
        pic = pics.get(adventure.items[item].get("picture", item))
        if at and pic:
            x, y, size = (list(at) + [100])[:3]
            parts.append(f'<g transform="translate({x} {y}) scale({size / 100:.3f})">'
                         f'{_defs_free(inner(pic), item)}</g>')
    # a voice of the adventure's (a ship's computer with a red lamp): its picture where it is seen,
    # lit while it speaks
    for name, voice in (adventure.data.get("voices") or {}).items():
        rooms = voice.get("rooms", "*")
        if rooms != "*" and room not in rooms:
            continue
        pic = pics.get(voice.get("picture") if engine.voice == name else voice.get("off"))
        at = voice.get("at")
        if at and pic:
            x, y, size = (list(at) + [100])[:3]
            parts.append(f'<g transform="translate({x} {y}) scale({size / 100:.3f})">'
                         f'{_defs_free(inner(pic), "voice-" + name)}</g>')
    # a dark room is seen by the light you carry: a cone, dark around it
    if engine.is_dark(room):
        parts.append('<defs><radialGradient id="torch" cx="0.5" cy="0.55" r="0.6">'
                     '<stop offset="0.35" stop-color="#000" stop-opacity="0"/>'
                     '<stop offset="1" stop-color="#000" stop-opacity="0.82"/></radialGradient></defs>'
                     f'<rect width="{W}" height="{H}" fill="url(#torch)"/>')
    return parts


def _carried(adventure, engine):
    g = engine.g
    pics = adventure.pictures
    if g.get("won"):
        return []                            # out of it: the last picture is just the end
    return [i for i in g["inventory"] if pics.get(adventure.items.get(i, {}).get("picture", i))]


def compose(adventure, engine, title="", portrait=False, words=None):
    """The SVG of the game as it is now: 800 x 500 lying, or 480 x 960 standing."""
    if portrait:
        return _portrait(adventure, engine, title, words or {})
    g = engine.g
    pics = adventure.pictures
    parts = _scene(adventure, engine, title)
    # what you carry, small along the bottom
    carried = _carried(adventure, engine)
    if carried:
        size, gap = 56, 8
        width = len(carried) * (size + gap) + gap
        x0 = W - width - 12
        parts.append(f'<rect x="{x0}" y="{H - size - 2 * gap - 10}" width="{width}" height="{size + 2 * gap}" '
                     f'rx="12" fill="#000" fill-opacity="0.45"/>')
        for n, item in enumerate(carried):
            pic = pics[adventure.items[item].get("picture", item)]
            x = x0 + gap + n * (size + gap)
            parts.append(f'<g transform="translate({x} {H - size - gap - 10}) scale({size / 100:.3f})">'
                         f'{_defs_free(inner(pic), "inv-" + item)}</g>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">'
            + "".join(parts) + "</svg>")


PW, PH = 480, 960
FONT = 'font-family="DejaVu Sans, Verdana, sans-serif"'


def _esc(text):
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _fit(text, width, size):
    """A font size that lets text fit a width (roughly: a letter is 0.58 of the size)."""
    return max(14, min(size, int(width / (0.58 * max(1, len(text))))))


def _portrait(adventure, engine, title, words):
    """Standing: the adventure and the room's name on top, the room in the full width, then
    what you carry - big, with names - and the ways out."""
    g = engine.g
    pics = adventure.pictures
    room = g["room"]
    say = (words or {}).get("say", {})
    name = adventure.text("rooms", room, "name").capitalize() or title
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {PW} {PH}" width="{PW}" height="{PH}">',
           '<defs><linearGradient id="pbg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#101a2a"/>'
           '<stop offset="1" stop-color="#05080f"/></linearGradient></defs>',
           f'<rect width="{PW}" height="{PH}" fill="url(#pbg)"/>',
           f'<text x="{PW / 2}" y="40" {FONT} font-size="{_fit(title, PW - 40, 20)}" fill="#8fb4d8" text-anchor="middle" '
           f'letter-spacing="2">{_esc(title.upper())}</text>',
           f'<text x="{PW / 2}" y="88" {FONT} font-size="{_fit(name, PW - 40, 34)}" font-weight="bold" fill="#ffffff" '
           f'text-anchor="middle">{_esc(name)}</text>']
    # the room, 800 x 500 scaled to the width, with rounded corners
    k = PW / W
    top = 112
    out.append(f'<clipPath id="room"><rect x="0" y="{top}" width="{PW}" height="{H * k}" rx="0"/></clipPath>'
               f'<g clip-path="url(#room)"><g transform="translate(0 {top}) scale({k:.3f})">'
               + "".join(_scene(adventure, engine, title)) + '</g></g>')
    y = top + H * k + 22
    # what you carry: big, three to a row, each with its name
    carried = _carried(adventure, engine)
    label = say.get("hud_carrying", "")
    if carried:
        out.append(f'<text x="24" y="{y + 16}" {FONT} font-size="16" fill="#8fb4d8" letter-spacing="2">{_esc(label.upper())}</text>')
        y += 30
        per = 3 if len(carried) <= 9 else 4
        size = 96 if per == 3 else 72
        gap = (PW - 48 - per * size) / (per - 1)
        for n, item in enumerate(carried[:per * 3]):
            cx = 24 + (n % per) * (size + gap)
            cy = y + (n // per) * (size + 34)
            pic = pics[adventure.items[item].get("picture", item)]
            out.append(f'<rect x="{cx - 4:.1f}" y="{cy - 4}" width="{size + 8}" height="{size + 8}" rx="16" fill="#ffffff" fill-opacity="0.06"/>'
                       f'<g transform="translate({cx:.1f} {cy}) scale({size / 100:.3f})">{_defs_free(inner(pic), "p-" + item)}</g>')
            names = (adventure.texts.get("items", {}).get(item) or {}).get("names") or []
            iname = (names[0] if names else adventure.text("items", item, "name")).capitalize()
            out.append(f'<text x="{cx + size / 2:.1f}" y="{cy + size + 24}" {FONT} font-size="{_fit(iname, size + gap - 6, 15)}" '
                       f'fill="#dfe8f2" text-anchor="middle">{_esc(iname)}</text>')
        y += ((len(carried[:per * 3]) - 1) // per + 1) * (size + 34) + 10
    # the ways out
    ways = []
    for exit_id, e in adventure.exits(room).items():
        names = (adventure.texts.get("exits", {}).get(exit_id) or {}).get("names") or []
        to_name = adventure.text("rooms", e["to"], "name")
        ways.append(to_name if e["to"] in g.get("visited", []) and to_name else (names[0] if names else to_name))
    ways = [w for w in ways if w]
    if ways and y < PH - 80 and not g.get("won"):
        out.append(f'<text x="24" y="{y + 16}" {FONT} font-size="16" fill="#8fb4d8" letter-spacing="2">{_esc(say.get("hud_ways", "").upper())}</text>')
        y += 30
        x = 24
        for w in ways:
            fs = 17
            width = len(w) * fs * 0.58 + 28
            if x + width > PW - 24:
                x, y = 24, y + 48
            if y > PH - 50:
                break
            out.append(f'<rect x="{x:.1f}" y="{y}" width="{width:.1f}" height="38" rx="19" fill="#ffffff" fill-opacity="0.08" '
                       f'stroke="#8fb4d8" stroke-opacity="0.5"/>'
                       f'<text x="{x + width / 2:.1f}" y="{y + 25}" {FONT} font-size="{fs}" fill="#ffffff" text-anchor="middle">{_esc(w)}</text>')
            x += width + 10
    out.append("</svg>")
    return "".join(out)


def data_url(svg):
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")
