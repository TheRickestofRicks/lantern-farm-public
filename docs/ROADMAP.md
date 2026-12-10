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

- **Sound effects.** Done: the first batch (till, water, plant, harvest, chop,
  mine, cook, eat, coins, a lantern chime for the end of a turn) and a second
  batch (footsteps for wood floors, dirt and grass, snow and mud, a door,
  slime combat, unearthing, foraging, a fireplace start with a soft ambient
  loop, and a sparkle for discoveries and level-ups), with a mute button and
  volume slider.
- **Music.** Done: a music system with its own mute and volume, quiet gaps
  between tracks rather than a constant loop, tracks chosen by area, season,
  day or night and rain, a fade-out when you change area, and sunrise and
  sunset pieces. All tracks share a five-note "lantern theme" motif: farm
  themes for every season, hills themes, a cave theme, a town market theme, and
  night and rain variants. Later: more variety per season, more hill and town
  variants, and tracks for special days.
- Sounds and music are made with ElevenLabs.

## Chatbot play

- `cli.py export` / `cli.py import` let a chatbot with no shell or MCP play a
  turn by copy and paste. See [CHATBOT_PROMPT.md](../CHATBOT_PROMPT.md).
