// Sound effects: your own successful actions play a short sound, muted/volume are
// remembered in localStorage, polls stay silent, and a broken Audio never breaks play.
const { JSDOM, VirtualConsole } = require("jsdom");
const fs = require("fs");

const payload = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const html = fs.readFileSync(process.argv[3], "utf8");

const vc = new VirtualConsole();
vc.on("jsdomError", (err) => { console.error(err); });

let doOk = true;
const played = [];

function installAudio(window, broken) {
  function FakeAudio(src) {
    this.src = src;
    this.volume = 1;
    this.preload = "";
    this._listeners = {};
  }
  FakeAudio.prototype.addEventListener = function (type, fn) { this._listeners[type] = fn; };
  FakeAudio.prototype.cloneNode = function () {
    const copy = new FakeAudio(this.src);
    copy._listeners = this._listeners;
    return copy;
  };
  FakeAudio.prototype.play = function () {
    if (broken) return Promise.reject(new Error("NotAllowedError"));
    played.push({ src: this.src, volume: this.volume });
    return Promise.resolve();
  };
  window.Audio = FakeAudio;
}

function makeDom(opts) {
  opts = opts || {};
  return new JSDOM(html, {
    runScripts: "dangerously",
    resources: "usable",
    url: "http://127.0.0.1:8790/",
    pretendToBeVisual: true,
    virtualConsole: vc,
    beforeParse(window) {
      try {
        window.localStorage.setItem("lantern-farm-art-pack", "storybook");
        if (opts.storedOn !== undefined) window.localStorage.setItem("lantern-farm-sound", opts.storedOn);
        if (opts.storedVolume !== undefined) window.localStorage.setItem("lantern-farm-sound-volume", opts.storedVolume);
      } catch (err) {}
      installAudio(window, opts.brokenAudio);
      window.fetch = async function (url) {
        const path = String(url);
        if (path.indexOf("/api/do") !== -1) {
          return { ok: true, status: 200, json: async () => Object.assign({}, payload, { ok: doOk, message: doOk ? "ok" : "no" }) };
        }
        return { ok: true, status: 200, json: async () => payload };
      };
    },
  });
}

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
const names = () => played.map((p) => p.src.replace(/^.*\/static\/audio\//, "").replace(/\.mp3$/, ""));

(async () => {
  const out = {};

  // 1. Defaults: on, quiet (30%).
  const dom = makeDom();
  await waitFor(() => dom.window.document.querySelectorAll("button.tile").length > 0);
  const win = dom.window;
  out.defaultToggle = win.document.getElementById("sound-toggle").getAttribute("aria-pressed");
  out.defaultBox = win.document.getElementById("sound-effects").checked;
  out.defaultSlider = win.document.getElementById("sound-volume").value;

  // Command -> sound mapping.
  out.mapping = {};
  for (const cmd of ["till", "water", "plant strawberry", "harvest", "pluck", "forage", "chop", "mine",
                     "cook soup", "eat bread", "sell 1", "buy seeds", "end turn", "pass turn", "rest",
                     "unearth", "dig worms", "move 1 1", "look", "fish"]) {
    out.mapping[cmd] = win.soundForCommand(cmd);
  }

  // Your own successful action plays its sound at the quiet default volume.
  played.length = 0;
  await win.actCmd("till");
  await pause(30);
  out.tillPlayed = names();
  out.tillVolume = played.length ? played[0].volume : null;

  // A failed action is silent.
  played.length = 0;
  doOk = false;
  await win.actCmd("water");
  await pause(30);
  doOk = true;
  out.failedPlayed = names();

  // Discovery: a new recipe in discovered_recipes adds the lantern chime.
  played.length = 0;
  const before = { discovered_recipes: ["a"], inventory: { xp: { skills: { farming: { level: 1 } } } } };
  const afterRecipe = { discovered_recipes: ["a", "b"], inventory: { xp: { skills: { farming: { level: 1 } } } } };
  const afterLevel = { discovered_recipes: ["a"], inventory: { xp: { skills: { farming: { level: 2 } } } } };
  win.playActionSounds("move 1 1", before, afterRecipe);
  win.playActionSounds("move 2 2", before, afterLevel);
  win.playActionSounds("move 3 3", before, before);
  out.progressPlayed = names();

  // Header mute toggle: remembers "0", and muted means silent.
  played.length = 0;
  win.document.getElementById("sound-toggle").click();
  out.mutedStored = win.localStorage.getItem("lantern-farm-sound");
  out.mutedToggle = win.document.getElementById("sound-toggle").getAttribute("aria-pressed");
  out.mutedBox = win.document.getElementById("sound-effects").checked;
  await win.actCmd("chop");
  await pause(30);
  out.mutedPlayed = names();

  // Settings checkbox turns it back on.
  const box = win.document.getElementById("sound-effects");
  box.checked = true;
  box.dispatchEvent(new win.Event("change"));
  out.unmutedStored = win.localStorage.getItem("lantern-farm-sound");

  // Volume slider.
  const slider = win.document.getElementById("sound-volume");
  slider.value = "60";
  slider.dispatchEvent(new win.Event("input"));
  out.volumeStored = win.localStorage.getItem("lantern-farm-sound-volume");
  out.volumeLabel = win.document.getElementById("sound-volume-label").textContent;

  // 2. Reload with stored mute and volume: both restored.
  const dom2 = makeDom({ storedOn: "0", storedVolume: "0.6" });
  await waitFor(() => dom2.window.document.querySelectorAll("button.tile").length > 0);
  out.reloadToggle = dom2.window.document.getElementById("sound-toggle").getAttribute("aria-pressed");
  out.reloadSlider = dom2.window.document.getElementById("sound-volume").value;

  // 3. Audio that refuses to play (autoplay blocked) never throws out of actCmd.
  const dom3 = makeDom({ brokenAudio: true });
  await waitFor(() => dom3.window.document.querySelectorAll("button.tile").length > 0);
  let threw = false;
  try { await dom3.window.actCmd("till"); } catch (err) { threw = true; }
  await pause(30);
  out.brokenThrew = threw;
  out.brokenToast = dom3.window.document.getElementById("toast").textContent;

  process.stdout.write(JSON.stringify(out));
  process.exit(0);
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
