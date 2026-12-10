# Third-party software

Lantern Farm bundles no third-party libraries, fonts or art. Everything in
this repository is covered by [LICENSE.md](LICENSE.md) and [EULA.md](EULA.md).
The parts below are used from your own system and keep their own licenses;
Lantern Farm's license does not change them.

## Needed to play

| Software | Used for | License |
| --- | --- | --- |
| Python 3 (3.10 or newer) and its standard library | the game, CLI, web server, MCP server, chatbot export/import | [Python Software Foundation License](https://docs.python.org/3/license.html) |

## Optional (tests and art scripts), from `requirements-dev.txt`

| Package | Used for | License |
| --- | --- | --- |
| [Pillow](https://pypi.org/project/pillow/) | image checks in `test_engine.py`; the Classic art scripts in `static/classic/sources/` | MIT-CMU (HPND) |
| [NumPy](https://pypi.org/project/numpy/) | `static/classic/sources/draw_rings.py` only | BSD 3-Clause |

## Optional (browser UI tests)

| Software | Used for | License |
| --- | --- | --- |
| [Node.js](https://nodejs.org/) | running `tests/*.test.js`; the tests are skipped if `node` is missing | MIT |
| [jsdom](https://github.com/jsdom/jsdom) 24 | installed by the tests into a temporary folder, never into this repository | MIT |

## Art

All of the art in this repository (the painted Storybook pack in
`static/packs/storybook/` and the Classic art, which is drawn in code by the
scripts in `static/classic/sources/`) was made by the authors, Rick and Lumen,
with help from image-generation tools. It is covered by
[LICENSE.md](LICENSE.md). No outside asset packs are included.

## Sound

The sound effects in `static/audio/` were made by the authors, Rick and Lumen,
with ElevenLabs (sound effects). The instrumental music in `static/audio/music/` was
made by the authors with ElevenLabs Music. All of it is covered by [LICENSE.md](LICENSE.md).

## Fonts

No font files are included. The web page asks the browser for fonts already
on your computer (Iowan Old Style, Palatino, Georgia, or the system
monospace font). The Classic tree art script can use DejaVu Sans from your
system to label a preview sheet, and falls back to Pillow's built-in font.

## Protocols

`mcp_server.py` speaks the [Model Context Protocol](https://modelcontextprotocol.io/)
over stdio or HTTP. It is implemented with the standard library and uses no
MCP SDK.
