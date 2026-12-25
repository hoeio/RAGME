// Films the real app into docs/demo/ragme-<version>.gif and puts it on top of the README. Run it for every release, after raising the version:
//   node docs/demo/record.mjs
// Needs Node 22, Google Chrome and ffmpeg. The version comes from pyproject.toml; change the scenes at the bottom to show what is new.
import {spawn, execFileSync} from "node:child_process";
import fs from "node:fs";
import path from "node:path";

const root = path.resolve(import.meta.dirname, "../.."), W = "/private/tmp/ragme-demo", PORT = "8798", wide = 1000, high = 640, FPS = 12;
const version = fs.readFileSync(root + "/pyproject.toml", "utf8").match(/^version = "(.+)"/m)[1];
const sleep = ms => new Promise(r => setTimeout(r, ms));
const until = async (f, what, ms = 180000) => { for (const t = Date.now(); Date.now() - t < ms; await sleep(80)) { const v = await f(); if (v) return v; } throw Error("Waited too long for " + what); };

fs.mkdirSync(W, {mode: 0o700}); // the log holds the key to the app. Stops here if a recording is already running
const kids = [];
try {
  fs.cpSync(root + "/eval/corpus", W + "/Company", {recursive: true}); // made-up documents
  const log = fs.openSync(W + "/log", "w");
  kids.push(spawn("./ragme.sh", [], {cwd: root, stdio: ["ignore", log, log], env: {...process.env, RAGME_HOME: W + "/home", RAGME_OUT: W + "/RAGME Output", RAGME_TRASH: W + "/trash", RAGME_PORT: PORT, RAGME_NO_BROWSER: "1", RAGME_TODAY: "2026-12-23"}}));
  kids.push(spawn("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", ["--headless=new", "--remote-debugging-pipe", "--user-data-dir=" + W + "/chrome", "--no-first-run", "about:blank"], {stdio: ["ignore", "ignore", "ignore", "pipe", "pipe"]})); // a private pipe: no port another program could use
  const url = await until(() => fs.readFileSync(W + "/log", "utf8").match(/http:\S+/)?.[0], "RAGME");
  const [, , , out, back] = kids[1].stdio, waiting = new Map(); let id = 0, sessionId, rest = "";
  back.setEncoding("utf8").on("data", d => { const all = (rest + d).split("\0"); rest = all.pop(); for (const x of all) { const m = JSON.parse(x), w = waiting.get(m.id); waiting.delete(m.id); w && (m.error ? w[1](Error(m.error.message)) : w[0](m.result)); } });
  const send = (method, params = {}) => new Promise((a, b) => { waiting.set(++id, [a, b]); out.write(JSON.stringify({id, method, params, sessionId}) + "\0"); });
  const tab = await until(async () => (await send("Target.getTargets")).targetInfos.find(t => t.type == "page"), "Chrome");
  ({sessionId} = await send("Target.attachToTarget", {targetId: tab.targetId, flatten: true}));
  const js = async code => { const r = await send("Runtime.evaluate", {expression: code, awaitPromise: true, returnByValue: true}); if (r.exceptionDetails) throw Error(r.exceptionDetails.exception?.description); return r.result.value; };

  await send("Emulation.setDeviceMetricsOverride", {width: wide, height: high, deviceScaleFactor: 2, mobile: false});
  await send("Emulation.setEmulatedMedia", {features: [{name: "prefers-color-scheme", value: "light"}]});
  await send("Page.navigate", {url});
  await until(() => js("typeof S=='object'&&S.ready").catch(() => 0), "the models");
  await js(`add(${JSON.stringify(W + "/Company")})`); await sleep(2000);
  await until(() => js("!S.indexing&&S.docs>40"), "the index");
  await send("Emulation.setScrollbarsHidden", {hidden: true});
  // headless Chrome draws no pointer
  await js(`{const p=document.createElement("div");p.id="pointer";p.innerHTML='<svg width="22" height="26" viewBox="0 0 22 26"><path d="M2 2v19l5-5 3.5 8 3.5-1.5-3.5-7.5h7z" fill="#111" stroke="#fff" stroke-width="1.6"/></svg>';Object.assign(p.style,{position:"fixed",left:"520px",top:"500px",zIndex:99,pointerEvents:"none",transition:"left .45s, top .45s"});document.body.append(p)}`);

  // ---- filming: a frame lasts as long as it did, divided by the speed of its moment
  const shots = []; let caption = "", speed = 1, rolling = true;
  const film = (async () => { while (rolling) { const t = Date.now(), {data} = await send("Page.captureScreenshot", {format: "png"}); const f = `${W}/f${String(shots.length).padStart(5, "0")}.png`; fs.writeFileSync(f, data, "base64"); shots.push({f, t, caption, speed}); await sleep(Math.max(0, 1000 / FPS - (Date.now() - t))); } })();
  film.catch(() => {});
  const type = async text => { await js("$('#t').focus()"); for (const c of text) { await send("Input.insertText", {text: c}); await sleep(8); } await sleep(250); };
  const click = async find => { // find: code that gives the element
    await js(`(${find}).scrollIntoView({block:"nearest"})`);
    const [x, y] = await js(`{const r=(${find}).getBoundingClientRect();[r.x+r.width/2,r.y+r.height/2]}`);
    await js(`Object.assign($("#pointer").style,{left:"${x}px",top:"${y}px"})`); await sleep(520);
    await js(`(${find}).click()`);
  };
  const mode = m => click(`document.querySelector("[name=m][value=${m}]").closest("label")`);
  const go = async faster => { await click("$('#go')"); await until(() => js("!!ctl"), "the start", 5000); await sleep(500); speed = faster; await until(() => js("!ctl"), "the answer"); speed = 1; };
  const button = (text, where = "#thread") => `[...document.querySelectorAll("${where} button")].filter(b=>b.checkVisibility()&&${text instanceof RegExp ? text + ".test(b.textContent.trim())" : `b.textContent.trim()==${JSON.stringify(text)}`})`;

  // ---- the scenes
  caption = "Ask: every sentence is tied to its source";
  await type("How long can parental leave last, and up to what age of the child?"); await go(1.5); await sleep(500);
  await click(button(/^\d+$/) + "[0]"); await sleep(2200);
  await click("$('#new')"); caption = "Write: a Word document with citations"; await mode("write");
  await type("Write a short memo on the second-quarter 2026 results."); await go(11); await sleep(1500);
  caption = "Revise: changes are marked, each with its own Undo";
  await type("Shorten the second paragraph."); await go(10); await sleep(300);
  await js(`${button("Undo")}.at(-1).scrollIntoView({block:"center",behavior:"smooth"})`); await sleep(3000);
  await click("$('#new')"); caption = "Do: nothing moves until you say so"; await mode("do");
  await type("Move the Kestrel NDA file into a folder called NDAs."); await go(10); await sleep(1300);
  await click(button("Move file") + ".at(-1)"); await sleep(300); speed = 9; await until(() => js("!ctl"), "the move"); speed = 1; await sleep(900);
  caption = "All of it on your Mac. Nothing leaves it"; await sleep(1500);
  rolling = false; await film;
  if (!fs.existsSync(W + "/Company/NDAs/NDA_Narae_Kestrel.md")) throw Error("The file was not moved: do not publish this recording.");

  // ---- the strip under the picture, set by the same browser so it uses the same type
  const strips = {};
  for (const c of new Set(shots.map(s => s.caption))) {
    await send("Page.navigate", {url: "data:text/html," + encodeURIComponent(`<body style="margin:0;height:56px;display:flex;align-items:center;justify-content:space-between;padding:0 32px;box-sizing:border-box;background:#111315;color:#fff;font:600 20px system-ui"><span>${c}</span><span style="background:#86efc5;color:#0c1f18;padding:3px 10px;border-radius:5px;font-size:16px">RAGME ${version}</span>`)});
    await sleep(300); const {data} = await send("Page.captureScreenshot", {format: "png", clip: {x: 0, y: 0, width: wide, height: 56, scale: 1}});
    fs.writeFileSync(strips[c] = `${W}/strip${Object.keys(strips).length}.png`, data, "base64");
  }
  const list = (name, file) => { fs.writeFileSync(W + name, shots.map((s, i) => `file '${file(s)}'\nduration ${(((shots[i + 1]?.t ?? s.t + 1500) - s.t) / 1000 / s.speed).toFixed(4)}`).join("\n") + `\nfile '${file(shots.at(-1))}'\n`); return ["-f", "concat", "-safe", "0", "-i", W + name]; };
  const name = `docs/demo/ragme-${version}.gif`, gif = root + "/" + name;
  execFileSync("ffmpeg", ["-v", "error", "-y", ...list("/top", s => s.f), ...list("/bottom", s => strips[s.caption]), "-filter_complex",
    `[0]fps=${FPS}[a];[1]fps=${FPS}[b];[a][b]vstack,scale=1200:-1:flags=lanczos,split[c][d];[c]palettegen=max_colors=96:stats_mode=full[p];[d][p]paletteuse=dither=none:diff_mode=rectangle`, gif], {stdio: "inherit"});
  for (const f of fs.readdirSync(root + "/docs/demo")) if (/^ragme-.*\.gif$/.test(f) && !gif.endsWith("/" + f)) fs.rmSync(root + "/docs/demo/" + f); // earlier ones stay in git
  const readme = root + "/README.md"; fs.writeFileSync(readme, fs.readFileSync(readme, "utf8").replace(/docs\/demo\/ragme-[^)]*\.gif/, name));
  console.log(gif, (fs.statSync(gif).size / 1e6).toFixed(1) + " MB", shots.length + " frames filmed");
} finally {
  for (const k of kids) k.kill();
  await sleep(3000);
  fs.rmSync(W, {recursive: true, force: true});
}
process.exit();
