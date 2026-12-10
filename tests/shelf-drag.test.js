// Keepsake shelf window: drag a keepsake from the backpack into a shelf slot (and back),
// the same way the chest works. Records the command the page sends.
const { JSDOM, VirtualConsole } = require("jsdom");
const fs = require("fs");

const payload = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const html = fs.readFileSync(process.argv[3], "utf8");
const vc = new VirtualConsole();
vc.on("jsdomError", (err) => { console.error(err); });

const sent = [];
const dom = new JSDOM(html, {
  runScripts: "dangerously",
  resources: "usable",
  url: "http://127.0.0.1:8790/?shelf=1",
  pretendToBeVisual: true,
  virtualConsole: vc,
  beforeParse(window) {
    try { window.localStorage.setItem("lantern-farm-art-pack", "storybook"); } catch (err) {}
    window.fetch = async function (url, opts) {
      const path = String(url);
      if (path.indexOf("/api/do") !== -1) {
        let command = "";
        try { command = JSON.parse(opts.body).command; } catch (err) {}
        sent.push(command);
        if (/shelf 2$/.test(command)) {
          return { ok: true, status: 200, json: async () => Object.assign({}, payload, { ok: false, message: "The shelf only holds food." }) };
        }
        return { ok: true, status: 200, json: async () => Object.assign({}, payload, { ok: true, message: "Moved." }) };
      }
      return { ok: true, status: 200, json: async () => payload };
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

(async () => {
  await waitFor(() => dom.window.document.getElementById("shelf-grid") &&
                      dom.window.document.querySelectorAll("#shelf-grid .chest-cell").length > 0);
  const win = dom.window;
  const doc = win.document;
  const out = {};
  out.modalHidden = doc.getElementById("shelf-modal").hidden;
  out.shelfCells = doc.querySelectorAll("#shelf-grid .chest-cell").length;
  out.packFoodCells = doc.querySelectorAll("#shelf-pack-grid .pack-cell[data-item]").length;
  const src = doc.querySelector("#shelf-pack-grid .pack-cell[data-item]");
  const dest = doc.querySelector("#shelf-grid .chest-cell");
  out.srcItem = src ? src.dataset.item : null;
  out.destStore = dest ? dest.dataset.store : null;
  out.destIndex = dest ? dest.dataset.index : null;
  out.srcStore = src ? src.dataset.store : null;
  out.srcIndex = src ? src.dataset.index : null;

  const fire = (el, type, x, y) => {
    el.dispatchEvent(new win.MouseEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: y, button: 0 }));
  };
  const drag = async (from, to) => {
    doc.elementFromPoint = () => to;
    fire(from, "pointerdown", 10, 10);
    fire(from, "pointermove", 60, 60);
    fire(to, "pointerup", 60, 60);
    await pause(60);
  };

  sent.length = 0;
  await drag(src, dest);
  out.intoShelf = sent.slice();

  // Dragging a stack from the shelf back into the backpack.
  const filled = doc.querySelector("#shelf-grid .chest-cell");
  const emptyPack = doc.querySelector("#shelf-pack-grid .pack-cell");
  sent.length = 0;
  if (filled && emptyPack) {
    filled.dataset.item = filled.dataset.item || "turnip";
    await drag(filled, emptyPack);
  }
  out.outOfShelf = sent.slice();

  // A refused drop explains itself inside the shelf window.
  const second = doc.querySelectorAll("#shelf-grid .chest-cell")[1];
  const src2 = doc.querySelector("#shelf-pack-grid .pack-cell[data-item]");
  await drag(src2, second);
  out.refusedNote = doc.getElementById("shelf-note").textContent;

  // The placard under a keepsake on the shelf shows its words and who placed it.
  const cards = Array.from(doc.querySelectorAll("#shelf-grid .shelf-placard")).map((el) => el.textContent);
  out.placards = cards;

  process.stdout.write(JSON.stringify(out));
  process.exit(0);
})().catch((err) => { console.error(err); process.exit(1); });
