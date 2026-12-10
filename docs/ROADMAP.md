# Roadmap

Lantern Farm is developed by Rick and Lumen. This is the short public roadmap;
day-to-day planning happens in a private development repository, and finished
work is listed in [PATCH_NOTES.md](PATCH_NOTES.md).

## Planned

- Tool upgrades at 8 ore per tier and flat chest upgrade costs (see the
  Planned changes section of [RULES.md](RULES.md)).
- Picking items up off the ground costs 1 energy and 1 minute.
- More cabin flooring (tile, stone) from rotating honour-store stock.
- Classic-style sprinkler sprays for the Classic art pack (low priority).
- More seasonal shop stock and more slime types deeper in the mine.

## Sound and music

- **Sound effects.** The first batch of ten short, cozy sounds is in the web
  page (till, water, plant, harvest, chop, mine, cook, eat, coins, and a
  lantern chime for the end of a turn), with a mute button and volume slider.
  Next batch: footsteps for different ground (wood floors, dirt and grass,
  snow, mud), a door opening, slime combat, unearthing, foraging, and a
  fireplace (starting it, plus a soft ambient loop).
- **Music.** Tracks share a five-note "lantern theme" motif: seasonal farm and
  hills themes, a mysterious cave theme, a town market theme, and night and
  rain variants, plus a short sunrise sting and sunset music. Music comes and
  goes with quiet gaps between tracks rather than looping constantly, and has
  its own mute and volume, separate from the sound effects. The first test
  track is the winter farm.
- Sounds and music are made with ElevenLabs.

## Chatbot play

- `cli.py export` / `cli.py import` let a chatbot with no shell or MCP play a
  turn by copy and paste. See [CHATBOT_PROMPT.md](../CHATBOT_PROMPT.md).
