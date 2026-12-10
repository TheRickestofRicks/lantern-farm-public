// Music: its own mute and volume, gesture-gated, quiet gaps between tracks, track choice by area,
// season, time and rain, sunrise and sunset pieces, and a fade-out when you change area.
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
    this.loop = false;
    this.paused = true;
    this.playbackRate = 1;
    this._listeners = {};
  }
  FakeAudio.prototype.pause = function () { this.paused = true; };
  FakeAudio.prototype.addEventListener = function (type, fn) { this._listeners[type] = fn; };
  FakeAudio.prototype.cloneNode = function () {
    const copy = new FakeAudio(this.src);
    copy._listeners = this._listeners;
    return copy;
  };
  FakeAudio.prototype.play = function () {
    if (broken) return Promise.reject(new Error("NotAllowedError"));
    this.paused = false;
    played.push({ src: this.src, volume: this.volume, loop: this.loop, rate: this.playbackRate });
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
  const dom = makeDom({ storedVolume: "0.6" });
  await waitFor(() => dom.window.document.querySelectorAll("button.tile").length > 0);
  const win = dom.window;
  const ev = (code) => win.eval(code);
  const J = (code) => JSON.parse(win.eval("JSON.stringify(" + code + ")"));
  const musicNames = () => played.filter((p) => /\/music\//.test(p.src)).map((p) => p.src.replace(/^.*\/music\//, "").replace(/\.mp3$/, ""));

  // Defaults and settings controls.
  out.timing = J("MUSIC_TIMING");
  out.defaultVolume = ev("MUSIC_DEFAULT_VOLUME");
  out.toggle = win.document.getElementById("music-toggle").getAttribute("aria-pressed");
  out.slider = win.document.getElementById("music-volume").value;
  out.box = win.document.getElementById("music-enabled").checked;
  out.manifest = J("MUSIC_TRACKS");

  // Short timings for the rest of the test.
  ev("MUSIC_TIMING.firstMin = 30; MUSIC_TIMING.firstMax = 40; MUSIC_TIMING.gapMin = 150; MUSIC_TIMING.gapMax = 160;" +
     "MUSIC_TIMING.areaMin = 30; MUSIC_TIMING.areaMax = 40; MUSIC_TIMING.stingGapMin = 30; MUSIC_TIMING.stingGapMax = 40;" +
     "MUSIC_TIMING.fadeMs = 600; MUSIC_TIMING.quickFadeMs = 100; MUSIC_TIMING.muteFadeMs = 100;");

  // Nothing plays before a gesture, however long we wait and however many renders happen.
  const base = JSON.parse(JSON.stringify(win.lastData || ev("lastData")));
  const render = (patch) => {
    const d = JSON.parse(JSON.stringify(base));
    patch(d);
    win.render(d);
    return d;
  };
  const me = ev("PLAYER");
  const put = (d, area) => { d.players = d.players || {}; d.players[me] = Object.assign({}, d.players[me] || {}, { row: 2, col: 2, area: area }); };
  render((d) => { put(d, "farm"); d.state.season = "winter"; d.state.weather = "sun"; d.time.night = false; });
  await pause(120);
  out.beforeGesture = musicNames();

  // First key press starts the first track shortly after, at the music volume (not the sound volume).
  win.document.dispatchEvent(new win.KeyboardEvent("keydown", { key: "x", bubbles: true }));
  await pause(120);
  out.afterGesture = musicNames();
  out.trackVolume = played.length ? Number(played[played.length - 1].volume.toFixed(2)) : null;
  out.soundVolumeUntouched = ev("soundVolume");

  // After the track ends there is a quiet gap, then another track (never a constant loop).
  const audio1 = ev("musicAudio");
  out.firstLoop = audio1.loop;
  const n1 = played.length;
  audio1._listeners.ended();
  await pause(60);
  out.duringGap = played.length - n1;
  await pause(250);
  out.afterGap = played.length - n1;

  // Track choice by area, season, time of day and rain.
  const add = (t) => ev("MUSIC_TRACKS.push(" + JSON.stringify(t) + ")");
  // From here on use a small test manifest, so the choices are deterministic.
  ev("MUSIC_TRACKS.length = 0");
  add({ id: "farm_winter", group: "farm", season: "winter", kind: "theme" });
  add({ id: "t_farm_spring", group: "farm", season: "spring", kind: "theme" });
  add({ id: "t_farm_night", group: "farm", mood: "night", kind: "theme" });
  add({ id: "t_farm_rain", group: "farm", mood: "rain", kind: "theme" });
  add({ id: "t_hills", group: "hills", kind: "theme" });
  add({ id: "t_cave", group: "cave", kind: "theme" });
  add({ id: "t_town", group: "town", kind: "theme" });
  const pick = (group, season, mood) => {
    ev("musicLastId = null");
    const t = win.musicPick({ group: group, season: season, mood: mood });
    return t ? t.id : null;
  };
  out.pick = {
    farmWinter: pick("farm", "winter", "day"),
    farmSpring: pick("farm", "spring", "day"),
    farmNight: pick("farm", "winter", "night"),
    farmRain: pick("farm", "spring", "rain"),
    hills: pick("hills", "summer", "day"),
    cave: pick("cave", "winter", "day"),
    town: pick("town", "autumn", "night"),
    farmSummerFallback: pick("farm", "summer", "day"),
  };
  // Never the same twice in a row when there is a choice.
  add({ id: "t_hills2", group: "hills", kind: "theme" });
  ev("musicLastId = 't_hills'");
  out.noRepeat = win.musicPick({ group: "hills", season: "summer", mood: "day" }).id;

  // The page context: rain wins over night, caves use the cave group.
  out.ctxRain = J("musicContext(" + JSON.stringify(Object.assign({}, base, { state: Object.assign({}, base.state, { weather: "storm" }), time: Object.assign({}, base.time, { night: true }) })) + ")");

  // Sunrise piece on a new day; sunset piece when the clock crosses sunset once.
  add({ id: "s_rise", group: "farm", kind: "sunrise" });
  add({ id: "s_set", group: "farm", kind: "sunset" });
  ev("musicStop(); musicClearTimer();");
  played.length = 0;
  const d0 = render((d) => { put(d, "farm"); d.state.season = "winter"; d.state.weather = "sun"; d.time.night = false; d.time.minute = 100; d.time.sunset = 900; });
  const day = Number(d0.state.day);
  render((d) => { put(d, "farm"); d.state.day = day + 1; d.time.minute = 100; d.time.sunset = 900; });
  await pause(60);
  out.sunrise = musicNames();
  ev("musicStop(); musicClearTimer();");
  played.length = 0;
  render((d) => { put(d, "farm"); d.state.day = day + 1; d.time.minute = 880; d.time.sunset = 900; });
  render((d) => { put(d, "farm"); d.state.day = day + 1; d.time.minute = 905; d.time.sunset = 900; });
  await pause(60);
  out.sunset = musicNames();
  ev("musicStop(); musicClearTimer();");
  played.length = 0;
  render((d) => { put(d, "farm"); d.state.day = day + 1; d.time.minute = 910; d.time.sunset = 900; });
  out.sunsetOnce = musicNames().length;

  // Changing area fades the track out, then a later one starts.
  ev("musicStop(); musicClearTimer(); musicLastId = null;");
  played.length = 0;
  render((d) => { put(d, "farm"); d.state.day = day + 1; d.time.minute = 300; d.time.sunset = 900; d.state.season = "winter"; });
  await pause(100);
  const playing = ev("musicAudio");
  out.playingBeforeArea = !!playing;
  render((d) => { put(d, "mine"); d.state.day = day + 1; d.time.minute = 305; d.time.sunset = 900; d.state.season = "winter"; });
  await pause(350);
  out.fadingVolume = playing.volume < 0.25 && !playing.paused;
  await pause(400);
  out.fadedPaused = playing.paused;
  await pause(150);
  out.cavePlayed = musicNames().slice(-1)[0];

  // Cabin and farm are the same group: stepping inside does not cut the music.
  ev("musicStop(); musicClearTimer();");
  played.length = 0;
  render((d) => { put(d, "farm"); d.state.day = day + 1; d.time.minute = 300; d.state.season = "winter"; });
  await pause(100);
  const cur = ev("musicAudio");
  render((d) => { put(d, "cabin"); d.state.day = day + 1; d.time.minute = 301; d.state.season = "winter"; });
  await pause(800);
  out.cabinKeepsPlaying = !!cur && !cur.paused && ev("musicAudio") === cur;

  // Mute: separate from the sound effects, remembered, and stops the music.
  win.document.getElementById("music-toggle").click();
  out.mutedStored = win.localStorage.getItem("lantern-farm-music");
  out.soundStoredAfterMute = win.localStorage.getItem("lantern-farm-sound");
  out.mutedToggle = win.document.getElementById("music-toggle").getAttribute("aria-pressed");
  out.mutedBox = win.document.getElementById("music-enabled").checked;
  await pause(250);
  out.mutedPaused = cur.paused;
  played.length = 0;
  await pause(250);
  out.mutedSilent = musicNames().length;
  // Volume is its own setting too.
  const slider = win.document.getElementById("music-volume");
  slider.value = "40";
  slider.dispatchEvent(new win.Event("input", { bubbles: true }));
  out.volumeStored = win.localStorage.getItem("lantern-farm-music-volume");
  out.volumeLabel = win.document.getElementById("music-volume-label").textContent;
  out.soundVolumeStored = win.localStorage.getItem("lantern-farm-sound-volume");
  // Back on: music resumes.
  const box = win.document.getElementById("music-enabled");
  box.checked = true;
  box.dispatchEvent(new win.Event("change", { bubbles: true }));
  await pause(150);
  out.resumed = musicNames().length > 0;
  out.resumedVolume = Number(played[played.length - 1].volume.toFixed(2));
  ev("musicStop(); musicClearTimer();");
  dom.window.close();

  // A broken Audio (autoplay rejected) never throws.
  const dom2 = makeDom({ brokenAudio: true });
  await waitFor(() => dom2.window.document.querySelectorAll("button.tile").length > 0);
  const w2 = dom2.window;
  w2.eval("MUSIC_TIMING.firstMin = 10; MUSIC_TIMING.firstMax = 20; MUSIC_TIMING.gapMin = 40; MUSIC_TIMING.gapMax = 50;");
  w2.document.dispatchEvent(new w2.KeyboardEvent("keydown", { key: "x", bubbles: true }));
  await pause(150);
  out.brokenOk = true;
  w2.eval("musicStop(); musicClearTimer();");

  // Stored settings: music off and a stored volume are honoured at load.
  const dom3 = makeDom({});
  dom3.window.localStorage.setItem("lantern-farm-music", "0");
  dom3.window.localStorage.setItem("lantern-farm-music-volume", "0.5");
  dom3.window.eval("loadMusicSettings(); syncMusicControls();");
  out.storedOff = dom3.window.document.getElementById("music-toggle").getAttribute("aria-pressed");
  out.storedVolume = dom3.window.document.getElementById("music-volume").value;

  process.stdout.write(JSON.stringify(out));
  process.exit(0);
})().catch((err) => { console.error(err); process.exit(1); });
