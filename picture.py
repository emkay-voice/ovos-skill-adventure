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


def compose(adventure, engine, title=""):
    """The SVG of the game as it is now."""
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
    # what you carry, small along the bottom
    carried = [i for i in g["inventory"] if pics.get(adventure.items.get(i, {}).get("picture", i))]
    if g.get("won"):
        carried = []                         # out of it: the last picture is just the end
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


def data_url(svg):
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")
