// Select a tile, then change area: the tile cursor must clear instead of keeping its old r/c.
const { JSDOM, VirtualConsole } = require("jsdom");
const fs = require("fs");

const payloadFarm = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const html = fs.readFileSync(process.argv[3], "utf8");
const payloadCabin = JSON.parse(fs.readFileSync(process.argv[4], "utf8"));

const vc = new VirtualConsole();
vc.on("jsdomError", (err) => { console.error(err); });

let nextPayload = payloadCabin;
const dom = new JSDOM(html, {
  runScripts: "dangerously",
  resources: "usable",
  url: "http://127.0.0.1:8790/",
  pretendToBeVisual: true,
  virtualConsole: vc,
  beforeParse(window) {
    try { window.localStorage.setItem("lantern-farm-art-pack", "storybook"); } catch (err) {}
    window.fetch = async function (url) {
      const path = String(url);
      if (path.indexOf("/api/state") !== -1) return { ok: true, status: 200, json: async () => payloadFarm };
      if (path.indexOf("/api/do") !== -1) {
        return { ok: true, status: 200, json: async () => Object.assign({}, nextPayload, { ok: true, message: "ok" }) };
      }
      return { ok: false, status: 404, json: async () => ({}) };
    };
  },
});

function waitFor(check, tries) {
  return new Promise((resolve, reject) => {
    let n = 0;
    const tick = () => {
      try { if (check()) return resolve(); } catch (err) { return reject(err); }
      n += 1;
      if (n > (tries || 100)) return reject(new Error("timeout waiting for render"));
      setTimeout(tick, 20);
    };
    tick();
  });
}

const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

waitFor(() => dom.window.document.querySelectorAll("button.tile").length > 0).then(async () => {
  const win = dom.window;
  const tiles = Array.from(win.document.querySelectorAll("button.tile"));
  tiles[tiles.length - 1].click();
  await pause(40);
  const before = win.eval("selected ? selected.r + ',' + selected.c : null");
  const selectedClassBefore = win.document.querySelectorAll("button.tile.selected").length;
  await win.actCmd("enter cabin");
  await pause(60);
  const after = win.eval("selected ? selected.r + ',' + selected.c : null");
  const selectedClassAfter = win.document.querySelectorAll("button.tile.selected").length;
  process.stdout.write(JSON.stringify({ before, after, selectedClassBefore, selectedClassAfter }));
  process.exit(0);
}).catch((err) => {
  console.error(String((err && err.stack) || err));
  process.exit(1);
});
