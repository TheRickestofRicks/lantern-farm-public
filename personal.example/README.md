# personal.example

A template for the gitignored `personal/` overlay. Copy it:

    cp -r personal.example personal

then run `./setup.sh --name1 <name> --name2 <name>`, which writes your real
`personal/config.local.json` with fresh web keys. Merge in anything from
`config.local.json.example` below that you want (for example optional
features). See docs/PERSONAL_OVERLAY.md.

- `config.local.json.example` — optional settings to merge into your config.
- `art/packs/storybook/` — put PNG overrides here, using the same paths as
  `static/packs/storybook/` (for example `items/hoe.png`).
- `notes/` — anything you like; the game never reads it.
