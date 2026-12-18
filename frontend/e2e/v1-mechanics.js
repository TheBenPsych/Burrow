// v1.0.0 click-through check of the new look, Settings window, sidebar, projects, threads panel and Context tab.
// Run against a Burrow on http://localhost:7701 with a chat model loaded (the fake one from backend/tests works):
//   NODE_PATH=$(npm root -g) node frontend/e2e/v1-mechanics.js   -> one PASS/FAIL line per check
const { chromium } = require('playwright');
const B = "http://localhost:7701";
const res = [];
const T = Date.now().toString(36); const H = "Hello test " + T; const M = "Mechanics test " + T;
const ok = (name, cond, extra = "") => { res.push(`${cond ? "PASS" : "FAIL"}  ${name}${extra ? "  (" + extra + ")" : ""}`); };
const api = async (p, m = "GET", body) => (await fetch(B + p, { method: m, headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined })).json();
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext({ viewport: { width: 1440, height: 860 } }); const p = await ctx.newPage();
  const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.addInitScript(() => { if (!sessionStorage.getItem("init")) { localStorage.clear(); sessionStorage.setItem("init", "1"); } });
  const run = async (name, f) => { try { await f(); } catch (e) { ok(name, false, e.message.split("\n")[0]); } };
  await p.goto(B + "/#/chat"); await p.waitForTimeout(2000);
  const ds = () => p.evaluate(() => ({ ...document.documentElement.dataset }));
  // welcome
  await run("welcome", async () => {
    const w = await p.$(".welcome-card"); ok("Welcome shows on first start", !!w);
    if (!w) return;
    await p.click(".welcome-card >> text=Continue"); await p.click(".welcome-card >> text=Continue");
    await p.click(".welcome-card .wc-look >> text=Light"); await p.click(".welcome-card .wc-look >> text=Solid");
    await p.click('.welcome-card .swatch[aria-label="Ocean blue"]');
    let d = await ds(); ok("Welcome: Light / Solid / Ocean applied", d.mode === "light" && d.look === "solid" && d.accent === "ocean", JSON.stringify([d.mode, d.look, d.accent]));
    await p.click(".welcome-card >> text=Start using Burrow"); await p.waitForTimeout(500);
    for (let i = 0; i < 6; i++) { const x = await p.$(".modal .icon-btn[aria-label*='lose'], .tut-close, .modal button:has-text('Skip')"); if (!x) break; await x.click().catch(()=>{}); await p.waitForTimeout(200); }
    await p.keyboard.press("Escape");
  });
  await run("default glass", async () => {
    const p2 = await ctx.newPage(); await p2.goto(B + "/#/chat"); await p2.evaluate(() => localStorage.removeItem("burrow.look")); await p2.reload(); await p2.waitForTimeout(800);
    ok("Default look is Glass when nothing was picked", (await p2.evaluate(() => document.documentElement.dataset.look)) === "glass"); await p2.close();
  });
  // settings window
  await run("settings", async () => {
    await p.goto(B + "/#/chat"); await p.waitForTimeout(800);
    await p.click(".me"); await p.click(".dd-menu >> text=Settings"); await p.waitForTimeout(700);
    ok("Settings opens as a window over the chat", !!(await p.$(".settings-window")) && !!(await p.$(".composer-box")));
    await p.click('.look-card .seg button:has-text("Dark")'); await p.click('.look-card .seg button:has-text("Glass")'); await p.click('.look-card .swatch[aria-label="Rose quartz"]');
    let d = await ds(); ok("Look card: Dark / Glass / Rose apply at once", d.mode === "dark" && d.look === "glass" && d.accent === "rose", JSON.stringify([d.mode, d.look, d.accent]));
    const ls = await p.evaluate(() => [localStorage.getItem("burrow.look"), localStorage.getItem("burrow.theme"), localStorage.getItem("burrow.claudeMode")]);
    ok("Look choices are saved", ls.join() === "glass,rose,dark", ls.join());
    await p.click('.look-card .seg button:has-text("Compact")'); ok("Font choice applies", (await ds()).uifont === "inter");
    await p.click('.look-card .seg button:has-text("Easy to read")');
    const before = await p.$$eval(".settings-body .set-item:not(.more-shut)", (x) => x.length);
    await p.click(".set-more-btn"); const after = await p.$$eval(".settings-body .set-item:not(.more-shut)", (x) => x.length);
    ok("More shows the extra settings", after > before, `${before} -> ${after}`);
    const areas = await p.$$eval(".settings-nav button", (x) => x.map((y) => y.textContent.trim()));
    ok("Settings has 8 areas", areas.length === 8, areas.join(", "));
    for (const a of areas) { await p.click(`.settings-nav button:has-text("${a}")`); await p.waitForTimeout(250);
      const n = await p.$$eval(".settings-body .set-item:not(.more-shut)", (x) => x.length); ok(`Area "${a}" shows settings`, n > 0, `${n} shown`); }
    await p.fill(".set-search input", "backup"); await p.waitForTimeout(400);
    ok("Search finds settings across areas", (await p.$$eval(".settings-body .set-item", (x) => x.length)) > 0);
    await p.fill(".set-search input", ""); await p.click("body", { position: { x: 5, y: 400 } }).catch(()=>{});
    await p.goto(B + "/#/chat"); await p.waitForTimeout(400);
    await p.goto(B + "/#/settings/memory"); await p.waitForTimeout(800);
    ok("Old link settings/memory opens Your PC", (await p.textContent(".settings-nav button.on")).includes("Your PC"));
    await p.keyboard.press("Escape"); await p.waitForTimeout(400);
    ok("Esc closes Settings and goes back", !(await p.$(".settings-window")) && p.url().endsWith("#/chat"), p.url());
    await p.goto(B + "/#/settings/chat"); await p.waitForTimeout(800);
    const len = await p.$('.settings-body button[role="radio"]:has-text("Long")');
    if (len) { await len.click(); await p.waitForTimeout(600); const s = await api("/api/settings"); ok("Reply length Long is saved", s.generation.max_tokens === 12288, String(s.generation.max_tokens)); }
    else ok("Reply length card shows in Chat", false);
    await p.click(".settings-close"); await p.waitForTimeout(300);
    ok("Close button closes Settings", !(await p.$(".settings-window")));
  });
  // sidebar
  await run("sidebar", async () => {
    await p.goto(B + "/#/chat"); await p.waitForTimeout(800);
    await p.keyboard.press("Control+b"); await p.waitForTimeout(300);
    const hidden = await p.evaluate(() => getComputedStyle(document.querySelector(".side")).display === "none");
    ok("Ctrl+B hides the sidebar completely", hidden);
    await p.reload(); await p.waitForTimeout(1200);
    ok("Hidden sidebar is remembered", await p.evaluate(() => getComputedStyle(document.querySelector(".side")).display === "none"));
    await p.click(".side-open"); await p.waitForTimeout(300);
    ok("Show sidebar button brings it back", await p.evaluate(() => getComputedStyle(document.querySelector(".side")).display !== "none"));
    await p.click('.side .nav button:has-text("All tools")'); await p.waitForTimeout(500);
    ok("All tools opens as a drawer", !!(await p.$(".tools-drawer")));
    await p.keyboard.press("Escape"); await p.waitForTimeout(300); ok("Esc closes the drawer", !(await p.$(".tools-drawer")));
    await p.click('.side .nav button:has-text("All tools")'); await p.waitForTimeout(400);
    await p.click('.tools-drawer .tool-tile >> nth=0'); await p.waitForTimeout(800);
    ok("Clicking a tool opens its page and closes the drawer", !(await p.$(".tools-drawer")) && !p.url().endsWith("#/chat"), p.url());
    await p.goto(B + "/#/chat"); await p.waitForTimeout(800);
    await p.click(".model-btn"); await p.waitForTimeout(400);
    await p.click(".model-menu >> text=Graphics card and memory"); await p.waitForTimeout(300);
    ok("Model menu shows the memory meter", !!(await p.$(".mm-gpu")));
    await p.keyboard.press("Escape");
  });
  // projects page and new project
  let newPid = "";
  await run("projects", async () => {
    await p.goto(B + "/#/projects"); await p.waitForTimeout(1200);
    const n = (await p.$$(".proj-row")).length; ok("Projects page lists projects", n > 0, String(n));
    const first = await p.textContent(".proj-row >> nth=0 >> b");
    await p.hover(".proj-row >> nth=1"); await p.click(".proj-row >> nth=1 >> .proj-pin"); await p.waitForTimeout(600);
    const pinnedName = (await api("/api/projects")).find((x) => x.pinned)?.name;
    ok("Pin on the Projects page saves", !!pinnedName, pinnedName);
    ok("Pinned project moves to the top", (await p.textContent(".proj-row >> nth=0 >> b")) === pinnedName);
    await p.click('button[aria-label="Search projects"]'); await p.fill(".calm-search input", "dragon"); await p.waitForTimeout(200);
    ok("Search filters projects", (await p.$$(".proj-row")).length === 1);
    await p.click('button[aria-label="Search projects"]');
    await p.click("text=New project"); await p.waitForTimeout(300);
    await p.fill(".np-name input", M); await p.click(".icp-btn"); await p.click('.icp-pop .swatch[aria-label="Pink"]');
    await p.click('.icp-pop .icp-i[title="rocket"]').catch(async () => { await p.click('.icp-pop .icp-i >> nth=9'); });
    await p.click(".icp-btn");
    await p.fill(".np textarea", "Plan a small space game");
    await p.setInputFiles('.np-drop input[type=file]', { name: "rules.md", mimeType: "text/markdown", buffer: Buffer.from("# Rules\nShips cost 10 gold.") });
    await p.click('.np-ctx-head button[aria-label="Write a note"]'); await p.fill('.np-write input', "Tone"); await p.fill('.np-write textarea', "Light and funny");
    await p.click('.np-write >> text=Add note');
    ok("Context list shows the file and the note", (await p.$$(".np-files li")).length === 2);
    await p.click("text=Create project"); await p.waitForTimeout(4000);
    const pr = (await api("/api/projects")).find((x) => x.name === M);
    newPid = pr?.id || "";
    ok("New project saved with colour", pr?.color === "pink", pr?.color);
    ok("New project saved with the picked icon", pr && pr.icon !== "📁", pr?.icon);
    ok("What you want to work on is saved as the description", pr?.description === "Plan a small space game");
    ok("Context file and note became pinned notes", pr?.notes.length === 2 && pr.notes.every((x) => x.enabled), JSON.stringify(pr?.notes.map((x) => [x.title, x.enabled])));
    ok("Opens on the coordinator", /#\/chat\//.test(p.url()) && !!(await p.$(".thr-panel.prj")), p.url());
    const msgs = await p.$$eval(".msg", (x) => x.length);
    ok("What you want to work on was sent to the coordinator", msgs >= 2, `${msgs} messages`);
    const sideRow = await p.$(`.folder-row:has-text("${M}") .p-icon[data-c="pink"]`);
    ok("Sidebar shows the project in its colour", !!sideRow);
  });
  // coordinator hello + suggestions
  await run("hello", async () => {
    const pr = await api("/api/projects", "POST", { name: H, icon: "📖", color: "green", description: "Write a short fable" });
    await p.goto(B + "/#/project/" + pr.id); await p.waitForTimeout(2500);
    ok("Project link opens its coordinator", /#\/chat\//.test(p.url()));
    ok("New coordinator says hello with suggestions", (await p.$$(".coord-ideas button")).length === 4);
    await p.click(".coord-ideas button >> nth=1"); await p.waitForTimeout(3000);
    ok("A suggestion sends a message", (await p.$$eval(".msg", (x) => x.length)) >= 2);
    await p.click(`.folder-row:has-text("${H}")`); await p.waitForTimeout(1500);
    ok("Clicking the project in the sidebar opens the same coordinator", /#\/chat\//.test(p.url()) && !!(await p.$(".thr-panel.prj")));
    await p.click(`.folder-row:has-text("${H}") .folder-flip`).catch(()=>{}); await p.waitForTimeout(300);
    ok("Arrow shows the project's chats", !!(await p.$(`.folder.open .folder-chats`)));
    await p.reload(); await p.waitForTimeout(1500);
    ok("Open project folders are remembered", !!(await p.$(`.folder.open`)));
  });
  // threads panel
  await run("threads", async () => {
    await p.click('.prj-head .prj-more, .prj-tabs .dd >> nth=0'); await p.waitForTimeout(200);
    await p.click('.dd-menu >> text=New thread'); await p.fill(".thr-new textarea", "Write a two-line poem about rain"); await p.click('.thr-new >> text=Start');
    await p.waitForTimeout(2500);
    let rows = await p.$$(".prj-row"); ok("New thread from the + menu shows in the list", rows.length >= 1, String(rows.length));
    await p.fill('.prj-search input', "zzzz"); await p.waitForTimeout(200); ok("Thread search filters", (await p.$$(".prj-row")).length === 0);
    await p.fill('.prj-search input', "poem"); await p.waitForTimeout(200); ok("Thread search finds by name", (await p.$$(".prj-row")).length === 1);
    await p.fill('.prj-search input', "");
    const grp = await p.$$eval(".prj-group .prj-sub", (x) => x.map((y) => y.textContent));
    ok("Threads are grouped with counts", grp.length > 0, grp.join(" | "));
    await p.click(".prj-group .prj-sub >> nth=0"); await p.waitForTimeout(200);
    const shut = (await p.$$(".prj-group >> nth=0 >> .prj-row")).length === 0;
    ok("A group folds when its name is clicked", shut); await p.click(".prj-group .prj-sub >> nth=0");
    await p.hover(".prj-row >> nth=0"); await p.click(".prj-row >> nth=0 >> .prj-dd button"); await p.waitForTimeout(200);
    const opts = await p.$$eval(".dd-menu .mi", (x) => x.map((y) => y.textContent.trim()));
    ok("Thread menu has its actions", opts.some((o) => o.startsWith("Set aside")), opts.join(" | "));
    await p.click('.dd-menu .mi:has-text("Set aside for a day")'); await p.waitForTimeout(1500);
    const th = (await api(`/api/projects/${(await api("/api/projects")).find((x) => x.name === H).id}/threads`)).threads;
    ok("Set aside works", th.some((t) => t.state === "aside"), th.map((t) => t.state).join());
    await p.click('.prj-tabs .dd >> nth=0'); await p.click('.dd-menu >> text=Decisions'); await p.waitForTimeout(500);
    ok("Decisions tab opens", !!(await p.$(".thr-lib")));
    await p.click('.prj-tabs button:has-text("Threads")');
  });
  // context tab
  await run("context", async () => {
    const pid = (await api("/api/projects")).find((x) => x.name === H).id;
    await p.click('.prj-tabs button:has-text("Context")'); await p.waitForTimeout(800);
    await p.click(".prj-instr"); await p.fill(".prj-instr textarea", "Always rhyme."); await p.click('.prj-instr >> text=Save'); await p.waitForTimeout(600);
    ok("Instructions save from the Context tab", (await api(`/api/projects/${pid}`)).instructions === "Always rhyme.");
    await p.click('.prj-ctx-bar .dd button'); 
    await p.setInputFiles('.dd-menu input[type=file]', { name: "world.txt", mimeType: "text/plain", buffer: Buffer.from("The sea is green.") }); await p.waitForTimeout(1000);
    let pr = await api(`/api/projects/${pid}`);
    ok("Upload adds a pinned note", pr.notes.some((n) => n.title === "world" && n.enabled));
    ok("Pinned list shows it", !!(await p.$('.prj-pins .prj-file:has-text("world")')));
    await p.click('.prj-pins button[aria-label="Unpin world"]'); await p.waitForTimeout(800);
    pr = await api(`/api/projects/${pid}`);
    ok("Unpin keeps the note but stops sharing it", pr.notes.some((n) => n.title === "world" && !n.enabled));
    await p.hover('.prj-file:has-text("world")'); await p.click('button[aria-label="Pin world"]'); await p.waitForTimeout(800);
    ok("Pin from the list shares it again", (await api(`/api/projects/${pid}`)).notes.some((n) => n.title === "world" && n.enabled));
    await p.click('button[aria-label="Search the project\'s files"]'); ok("Context search box opens", !!(await p.$('.prj-ctx input[type=search]')));
    ok("Project storage line shows", !!(await p.$(".prj-room")));
  });
  // edit project colour on the full page
  await run("edit", async () => {
    const pid = (await api("/api/projects")).find((x) => x.name === H).id;
    await p.goto(B + "/#/project-info/" + pid); await p.waitForTimeout(1200);
    await p.click('button[title="Rename / change icon"]'); await p.click('.modal .swatch[aria-label="Blue"]'); await p.click('.modal >> text=Save'); await p.waitForTimeout(600);
    ok("Edit project changes the colour", (await api(`/api/projects/${pid}`)).color === "blue");
    await p.click(".topbar .crumb").catch(()=>{});
  });
  ok("No page errors", errs.length === 0, errs.slice(0, 3).join(" / "));
  console.log(res.join("\n"));
  await b.close();
})();
