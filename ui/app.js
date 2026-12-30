"use strict";
const $ = s => document.querySelector(s);
const svg = (t, a = {}, ...k) => { const e = document.createElementNS("http://www.w3.org/2000/svg", t); for (const x in a) e.setAttribute(x, a[x]); e.append(...k); return e; };
/* h("div.card", {onclick: f}, children...) builds an element; text is always added as text */
function h(tag, props, ...kids) {
  const [name, ...cls] = tag.split("."), e = document.createElement(name); if (cls.length) e.className = cls.join(" ");
  for (const [k, v] of Object.entries(props || {})) { if (k.startsWith("on")) e.addEventListener(k.slice(2), v); else if (k in e && k !== "list") e[k] = v; else e.setAttribute(k, v); }
  e.append(...kids.flat(9).filter(x => x !== null && x !== undefined && x !== false)); return e;
}
const fmt = n => Math.round(n).toLocaleString("en-US"), pct = x => x == null ? "–" : (100 * x).toFixed(1) + "%", signed = n => (n < 0 ? "−" : "+") + Math.abs(n);
const LEVELS = [[1, "Beginner"], [2, "Professional"], [3, "Expert"], [4, "Master"]];
const copy = x => JSON.parse(JSON.stringify(x));
let data, mode = "battle", sides = { a: [], b: [] }, run = null, shown = 0, fight = null, at = 0, timer = null, noteTimer;

async function api(path, body, raw) {
  let r;
  try { r = await fetch(path, body === undefined ? {} : { method: "POST", body: raw ? body : JSON.stringify(body) }); }
  catch { throw new Error("The app is not answering. Check that its window is still open, then try again."); }
  const j = await r.json(); if (!r.ok) throw new Error(j.error); return j;
}
function notice(t, good) { $("#notice").classList.toggle("good", !!good); $("#notice").textContent = t; $("#notice").hidden = !t; clearTimeout(noteTimer); if (t) noteTimer = setTimeout(() => notice(""), 12000); }
const guard = f => async (...a) => { try { notice(""); await f(...a); } catch (e) { busy(); notice(e.message); } };
function busy(head, text, part) { $("#busy").hidden = !head; if (head) { $("#busyhead").textContent = head; $("#busytext").textContent = text; $("#busybar").style.width = 100 * part + "%"; } }
function screen(name) {
  stop(); for (const s of document.querySelectorAll(".screen")) s.hidden = s.id !== name;
  for (const b of document.querySelectorAll("nav button")) b.dataset.screen === name ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current");
}

/* ---------- set up ---------- */
const gunText = g => `${g.qty}x ${g.name}`;
const trying = () => $("#trial").checked && !!data.trial, fighter = () => trying() && data.trial.fighter;
const shipOf = n => data.ships.find(s => s.name === n) || (data.trial && data.trial.fighter && data.trial.fighter.name === n ? data.trial.fighter : undefined);
/* what a ship costs with its trial gear, which counts only while the switch is on */
function priceOf(x) {
  const s = shipOf(x.ship), p = trying() && data.trial.prices[x.ship]; if (!p) return s.price;
  return s.price + Object.entries(x.trial.gear).reduce((t, [k, on]) => t + (on ? p.gear[k] || 0 : 0), 0) + (x.trial.guns ? p.guns[x.trial.guns] || 0 : 0) + defectsOf(x).reduce((t, d) => t + p.defects[d.key], 0);
}
/* the defects a ship has, of those its hull and guns allow */
function defectsOf(x) {
  const p = trying() && data.trial.prices[x.ship]; if (!p || !p.defects) return [];
  return data.trial.defects.flatMap(k => k.degrees.filter(d => x.trial.defects[k.key] === d.key && d.key in p.defects));
}
function defectForm(x, redraw, cost) {
  const p = data.trial.prices[x.ship], set = (kind, key) => { if (key) x.trial.defects[kind] = key; else delete x.trial.defects[kind]; redraw(); };
  const kinds = data.trial.defects.filter(k => k.degrees.some(d => d.key in p.defects)); if (!kinds.length) return null;
  const many = kinds.filter(k => k.degrees.length > 1), one = kinds.filter(k => k.degrees.length === 1);
  return h("fieldset.trial", null, h("legend", null, "Defects (Proxima culture)"),
    many.map(k => h("label", { title: k.degrees.map(d => `${d.name}: ${d.about}`).join("\n") }, k.name + " ", choose(x.trial.defects[k.key] || "", [["", "Sound"], ...k.degrees.filter(d => d.key in p.defects).map(d => [d.key, `${d.name} (${cost(p.defects[d.key])})`])], v => set(k.key, v), k.name + " defect"))),
    one.map(k => h("label", { title: k.degrees[0].about }, h("input", { type: "checkbox", checked: !!x.trial.defects[k.key], onchange: e => set(k.key, e.target.checked ? k.degrees[0].key : "") }), ` ${k.name} (${cost(p.defects[k.degrees[0].key])})`)),
    defectsOf(x).map(d => h("p.muted", null, h("b", null, d.name + ": "), d.about)));
}
function trialForm(x, redraw) {
  const p = trying() && data.trial.prices[x.ship]; if (!p) return [];
  const cost = n => n ? `${n < 0 ? "−" : "+"}$${fmt(Math.abs(n))}` : "free", gun = data.trial.guns.find(g => g.key === x.trial.guns), on = data.trial.gear.filter(g => x.trial.gear[g.key]);
  return [h("fieldset.trial", null, h("legend", null, "Trial rules"),
    data.trial.gear.filter(g => g.key in p.gear).map(g => h("label", { title: g.about }, h("input", { type: "checkbox", checked: !!x.trial.gear[g.key], onchange: e => { x.trial.gear[g.key] = e.target.checked; redraw(); } }), ` ${g.name} (${cost(p.gear[g.key])})`)),
    Object.keys(p.guns).length ? h("label", null, "Guns ", choose(x.trial.guns, [["", "As they are"], ...data.trial.guns.filter(g => g.key in p.guns).map(g => [g.key, `${g.name} (${cost(p.guns[g.key])})`])], v => { x.trial.guns = v; redraw(); }, "Trial guns")) : null,
    [...on, ...(gun ? [gun] : [])].map(g => h("p.muted", null, h("b", null, g.name + ": "), g.about))), defectForm(x, redraw, cost)].filter(Boolean);
}
function newEntry(name, count = 1) {
  const own = shipOf(name).crew, c = copy(own || data.crews[0]); if (!own) { c.pilot.bonus = c.engineer.bonus = 2; c.pilot.level = c.engineer.level = 2; }
  return { ship: name, count, trial: { gear: {}, guns: "", defects: {} }, goal: "cripple", crew: { pilot: c.pilot, gunner: c.gunner, engineer: c.engineer, sensors: c.sensors, gunners: null, captain: c.captain, assistant: c.assistant, alone: c.alone }, orders: { range: "auto", posture: "auto", engineer: "auto", gunnery: "auto" }, open: false };
}
function statBlock(s) {
  const one = (l, v) => h("div", null, h("small", null, l), h("b", null, v));
  return [h("div.stats", null, one("Hull", s.hull), one("Price", "$" + fmt(s.price)), one("DP", fmt(s.dp)), one("Buffer Points", fmt(s.bp)), one("Power field", fmt(s.field)), one("Armor DR", s.dr), one("PEN Defense", s.pen),
    one("Move limit", s.move), one("Offense limit", s.off), one("Defense limit", s.dfn), s.engine ? one("Free SPs", s.engine) : null, s.missiles ? one("Missiles", s.missiles) : null, s.rockets ? one("Rockets", s.rockets) : null),
    h("div.wide", null, h("table", null, h("tr", null, ["Weapon", "Damage", "Shots", "Km per −1", "To hit"].map((t, i) => h(i ? "th.n" : "th", null, t))),
      s.guns.map(g => h("tr", null, h("td", null, gunText(g) + (g.battery ? `, battery ${g.battery}` : "") + (g.recharge ? `, ${g.recharge} to recharge` : "") + (g.shots ? `, ${g.shots} shot${g.shots === 1 ? "" : "s"} a battle` : "")), h("td.n", null, g.launcher ? "by missile" : g.effect ? `${g.effect}, Intensity ${fmt(g.intensity)}` : `${fmt(g.damage)} ${g.type}`), h("td.n", null, g.rof), h("td.n", null, g.launcher ? "–" : fmt(g.km)), h("td.n", null, g.launcher ? "–" : signed(g.bonus)))))),
    s.gear.length ? h("p.muted", null, "Equipment: " + s.gear.join(", ")) : null, s.notes ? h("p.muted", null, s.notes) : null,
    s.problems.length ? h("p.warn", null, "Rules check: " + s.problems.join("; ") + ".") : null,
    s.local ? h("p.warn", null, "This design is on this computer only. Open it and save it again to put it in the shared list.") : null,
    h("div.pick", null, h("button", { type: "button", onclick: () => Designer.open(s.name) }, s.design ? "Open in the designer" : "Design a ship from this one"))];
}
function drawShips() {
  const q = $("#find").value.toLowerCase();
  const list = [...data.ships, ...(fighter() ? [fighter()] : [])].filter(s => [s.name, s.hull, ...s.guns.map(g => g.name), ...s.gear].join(" ").toLowerCase().includes(q));
  const add = (side, s) => e => { e.preventDefault(); const have = sides[side].find(x => x.ship === s.name); if (have && mode === "battle") have.count = Math.min(12, have.count + 1); else sides[side].push(newEntry(s.name)); drawSides(); };
  $("#ships").replaceChildren(...list.map(s => h("details.ship", null, h("summary", null, h("b", null, s.name), h("small", null, `${s.hull}, $${fmt(s.price)}, ${s.guns.map(gunText).join(" + ") || "unarmed"}`),
    h("span.add", null, h("button.a", { type: "button", onclick: add("a", s), title: `Add ${s.name} to side A` }, "+ A"), h("button.b", { type: "button", onclick: add("b", s), title: `Add ${s.name} to side B` }, "+ B"))), ...statBlock(s).filter(Boolean))));
  if (!list.length) $("#ships").append(h("p.muted", null, "No ship matches."));
}
const choose = (value, options, set, label) => { const e = h("select", { onchange: () => set(e.value), "aria-label": label }, options.map(([v, t]) => h("option", { value: v }, t))); e.value = value; return e; };
const number = (o, k, min, max, label, after) => { const e = h("input", { type: "number", min, max, value: o[k], required: true, "aria-label": label, onchange: () => { if (e.value !== "" && e.checkValidity()) { o[k] = +e.value; after && after(); } else e.value = o[k]; } }); return e; };
function crewText(x) {
  const c = x.crew, l = n => LEVELS[n - 1][1], g = c.gunners ? "gunners set one by one" : `gunners ${signed(c.gunner.bonus)} ${l(c.gunner.level)}`;
  return `Pilot ${signed(c.pilot.bonus)} ${l(c.pilot.level)}, ${g}, ${c.engineer.level ? `engineer ${signed(c.engineer.bonus)} ${l(c.engineer.level)}` : "no engineer"}${c.assistant.level && c.engineer.level ? " and assistant" : ""}${c.captain.level ? `, captain ${signed(c.captain.bonus)} ${l(c.captain.level)}` : ""}${c.alone ? ", one person" : ""}`;
}
function crewForm(x, redraw) {
  const c = x.crew, s = shipOf(x.ship), guns = s.guns.flatMap(g => Array(g.qty).fill(g.name));
  const row = (label, o, none) => [h("span", null, label),
    choose(o.level, [...(none ? [[0, "None aboard"]] : []), ...LEVELS.map(([v, t]) => [v, `${t} (level ${v})`])], v => { o.level = +v; redraw(); }, label + " level"),
    o.level ? number(o, "bonus", -5, 20, label + " skill", redraw) : h("span"), o.level && !none ? number(o, "rea", 0, 40, label + " REA", redraw) : h("span")];
  const crews = [...data.crews, ...(trying() ? data.trial.crews : [])], preset = crews.map((k, i) => [i, k.name]);
  return [h("div.crew", null, h("span.h", null, "Crew"), h("span.h", null, "Level"), h("span.h", null, "Skill"), h("span.h", null, "REA"),
      row("Pilot", c.pilot), c.gunners ? c.gunners.map((g, i) => row(`Gunner ${i + 1}`, g)) : row("Gunners", c.gunner), row("Engineer", c.engineer, true), c.engineer.level ? row("Assistant engineer", c.assistant, true) : null, row("Sensors", c.sensors), row("Captain (Tactics)", c.captain, true)),
    h("p.muted", null, h("label", null, h("input", { type: "checkbox", checked: c.alone, onchange: e => { c.alone = e.target.checked; if (c.alone) c.engineer.level = c.assistant.level = c.captain.level = 0; redraw(); } }), " One person flies and fires, sharing the pilot's REA between shots and dodges")),
    h("p.muted", null, h("label", null, h("input", { type: "checkbox", checked: !!c.gunners, onchange: e => { c.gunners = e.target.checked ? guns.map(() => copy(c.gunner)) : null; redraw(); } }), ` Set each gunner separately (${guns.join(", ") || "no guns"})`)),
    h("p.muted", null, "Copy a crew from the spreadsheet: ", choose("", [["", "Choose"], ...preset], v => { if (v === "") return; const k = copy(crews[v]); x.crew = { pilot: k.pilot, gunner: k.gunner, engineer: k.engineer, sensors: k.sensors, captain: k.captain, assistant: k.assistant, alone: k.alone, gunners: k.gunners.length ? guns.map((_, i) => copy(k.gunners[i] || k.gunner)) : null }; redraw(); }, "Copy a crew")),
    h("div.orders", null,
      h("label", null, "Range to hold", choose(x.orders.range, [["auto", "Captain decides"], ...[0, 1, 2, 3, 4, 5, 6, 8, 10, 13].map(n => [n, n === 1 ? "1 tick" : n + " ticks"]), [30, "As far as possible"]], v => x.orders.range = v, "Range to hold")),
      h("label", null, "Spare pilot points", choose(x.orders.posture, [["auto", "Captain decides"], [0, "Offense first"], [1, "Defense first"], [2, "Split evenly"]], v => x.orders.posture = v, "Spare pilot points")),
      c.engineer.level ? h("label", null, "Engineer generally", choose(x.orders.engineer, [["auto", "Captain decides"], [1, "Boosts the engines"], [2, "Hard Burns, to get away or give chase"], ...(s.gear.includes("Flywheel") ? [[3, "Charges the flywheel to level 1, then boosts"], [6, "Charges the flywheel to level 2, then boosts"]] : []), ...(s.gear.includes("Shield Recharge") ? [[4, "Recharges the shields"]] : []), ...(s.gear.includes("Capacitor") ? [[5, "Charges the weapons"]] : []), [0, "Only repairs damage"]], v => x.orders.engineer = v, "Engineer generally")) : null,
      h("label", null, "Gunners", choose(x.orders.gunnery, [["auto", "Captain decides"], [0, "Fire as often as they can"], [1, "Aim, then fire"]], v => x.orders.gunnery = v, "Gunners")))];
}
function drawSides() {
  for (const k of ["a", "b"]) {
    const spread = mode === "spread" && k === "b", list = sides[k], total = list.reduce((t, x) => t + x.count * priceOf(x), 0);
    const box = $(k === "a" ? "#sideA" : "#sideB");
    box.replaceChildren(h("h2", null, spread ? "Opponents, one fight each" : `Side ${k.toUpperCase()}`, h("small", null, spread ? h("button.plain", { onclick: () => { for (const o of data.opponents) sides.b.push(newEntry(o.ship, o.count)); drawSides(); }, disabled: !data.opponents.length }, "Add the standard opponents") : list.length ? `$${fmt(total)} in all` : "")),
      ...(list.length ? list.map((x, i) => {
        const card = h("div.card"), draw = () => {
          const was = card.querySelector("details.more"); if (was) x.open = was.open;
          card.replaceChildren(h("div.top", null, number(x, "count", 1, 12, `How many ${x.ship}`, drawSides), h("h3", null, x.ship), h("button.plain", { onclick: () => { list.splice(i, 1); drawSides(); } }, "Remove")),
            ...statBlock({ ...shipOf(x.ship), price: priceOf(x) }).filter(Boolean), ...trialForm(x, drawSides), h("label.muted", null, "Wins by ", choose(x.goal, [["cripple", "crippling every enemy"], ["run", "crippling, but may run if losing"], ["escape", "escaping"], ["board", "boarding or crippling"]], v => x.goal = v, "How this ship wins")),
            h("details.more", { open: x.open, ontoggle: e => x.open = e.target.open }, h("summary", null, "Crew and orders: " + crewText(x)), ...crewForm(x, draw)));
        }; draw(); return card;
      }) : [h("div.empty", null, `Add a ship from the list with ${k === "a" ? "“+ A”" : "“+ B”"}.`)]));
  }
  label();
}
function label() { const n = +$("#fights").value, many = mode === "spread" ? sides.b.length : 1; $("#go").textContent = many > 1 ? `Run ${fmt(n)} ${n === 1 ? "fight" : "fights"} against each` : n === 1 ? "Run the fight" : `Run ${fmt(n)} fights`; $("#go").disabled = !sides.a.length || !sides.b.length; }

async function fightOut(ask) {                     /* runs a job to its end, showing how far it is */
  let job = await api("/api/run", ask);
  while (job.state === "waiting" || job.state === "running") {
    const ready = data.ready || (data.ready = (await api("/api/status")).ready), k = job.results.length;
    busy(ready ? (job.total > 1 ? `Battle ${k + 1} of ${job.total}` : "Working out tactics") : "Getting the engine ready", ready ? `Captains try plans against each other, then the fights are run. A new match-up takes from a few seconds to a minute, and very large ships such as Galleons can take 20 minutes or more. ${Math.round(job.elapsed || 0)} s so far.` : "This happens once when the app starts, and takes longest the first time it is used on a computer.", (k + .1) / job.total);
    await new Promise(r => setTimeout(r, 300)); job = await api("/api/job/" + job.id);
  }
  busy(); if (job.state === "failed") throw new Error(job.error); return job;
}
const start = guard(async e => {
  e.preventDefault();
  const clean = l => l.map(({ open, ...x }) => x);
  const job = await fightOut({ mode, a: clean(sides.a), b: clean(sides.b), start: +$("#start").value, fights: +$("#fights").value, adaptive: !!$("#adaptive").value, max_rounds: +$("#limit").value, seed: $("#seed").value, charged: $("#charged").checked, converge: $("#converge").checked, trial: trying(), surprise: trying() ? $("#surprise").value : "ready", tweaks: trying() ? tweaked() : [] });
  run = job; shown = 0; drawResults(); $("[data-screen=results]").disabled = false; screen("results");
  if (job.fights === 1 && job.total === 1) await watch({ fight: 0 });
});

/* ---------- results ---------- */
function shares(r) { const n = r.n; return { a: r.a / n, b: r.b / n, d: (r.none + r.ran) / n }; }
function winBar(r, small) { const s = shares(r); return h("div.win" + (small ? ".small" : ""), { role: "img", "aria-label": `Side A ${pct(s.a)}, side B ${pct(s.b)}, no winner ${pct(s.d)}` }, [["fa", s.a], ["fn", s.d], ["fb", s.b]].filter(x => x[1]).map(([c, v]) => h("i." + c, { style: `flex:${v} 0 0` }))); }
function tipOn(e, t) { const b = $("#tip"); b.textContent = t; b.hidden = false; b.style.left = Math.min(innerWidth - b.offsetWidth - 8, e.clientX + 12) + "px"; b.style.top = e.clientY - 34 + "px"; }
function histogram(r) {
  let last = 1, seen = 0; for (let i = 1; i < r.length.length && seen < .995 * r.n; i++) { seen += r.length[i]; last = i; }
  const longer = r.n - seen;
  const size = Math.max(1, Math.ceil(last / 50)), bins = []; for (let i = 1; i <= last; i += size) bins.push([i, r.length.slice(i, i + size).reduce((a, b) => a + b, 0)]);
  const W = 1000, H = 170, top = Math.max(...bins.map(b => b[1])), w = Math.min(60, W / bins.length), s = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `Fight length in rounds. Half end by round ${r.median}.` });
  bins.forEach(([i, n], k) => {
    const x = k * w, y = n / top * (H - 45), name = size > 1 ? `Rounds ${i} to ${i + size - 1}` : `Round ${i}`;
    if (n) s.append(svg("path", { d: `M${x + 1} ${H - 24}v${-y + Math.min(4, y)}q0 -4 4 -4h${Math.max(0, w - 10)}q4 0 4 4v${y - Math.min(4, y)}z`, fill: "var(--soft)" }));
    if (n === top) { const t = svg("text", { x: x + w / 2, y: H - 30 - y, "text-anchor": "middle" }); t.textContent = pct(n / r.n); s.append(t); }
    if (k % Math.ceil(30 / w) === 0) { const t = svg("text", { x: x + w / 2, y: H - 7, "text-anchor": "middle" }); t.textContent = i; s.append(t); }
    s.append(svg("rect", { x, y: 0, width: w, height: H - 24, class: "hit" })); s.lastChild.addEventListener("mousemove", e => tipOn(e, `${name}: ${fmt(n)} fights, ${pct(n / r.n)}`)); s.lastChild.addEventListener("mouseleave", () => $("#tip").hidden = true);
  });
  s.append(svg("line", { x1: 0, x2: bins.length * w, y1: H - 24, y2: H - 24, stroke: "var(--line)" })); return [s, longer ? h("p.muted", null, `${fmt(longer)} of ${fmt(r.n)} fights lasted longer than round ${last}.`) : null];
}
const nameA = () => run.results[0].ships.filter(s => s.side === 0).map(s => s.name).join(" and ");
function drawResults() {
  const box = $("#results"), r = run.results[shown], s = shares(r), moe = 1.96 * Math.sqrt(Math.max(s.a * (1 - s.a), s.b * (1 - s.b)) / r.n), kids = [];
  if (run.total > 1 && !run.rows) kids.push(h("div.panel", null, h("h2", null, `${nameA()} against each opponent`), h("div.wide", null, h("table", null,
    h("tr", null, h("th", null, "Opponent"), h("th", null, "Share of fights"), h("th.n", null, "A wins"), h("th.n", null, "Opponent wins"), h("th.n", null, "No winner"), h("th.n", null, "Average rounds"), h("th")),
    run.results.map((x, i) => { const q = shares(x); return h("tr" + (i === shown ? ".on" : ""), null, h("td", null, x.foe), h("td", null, winBar(x, true)), h("td.n", null, pct(q.a)), h("td.n", null, pct(q.b)), h("td.n", null, pct(q.d)), h("td.n", null, x.rounds.toFixed(1)), h("td", null, h("button", { onclick: () => { shown = i; drawResults(); } }, "Details"))); }))),
    h("div.key", null, h("span", null, h("i.fa"), "Side A"), h("span", null, h("i.fn"), "No winner"), h("span", null, h("i.fb"), "Opponent"))));
  const foe = r.ships.filter(x => x.side === 1).map(x => x.name).join(" and "), one = r.n === 1;
  const lead = Math.abs(s.a - s.b) <= moe && !one ? `${nameA()} and ${foe} are about even` : s.d > s.a && s.d > s.b ? "Most fights have no winner" : s.a > s.b ? `${nameA()} ${one ? "won" : `wins ${pct(s.a)} of fights`}` : `${foe} ${one ? "won" : `wins ${pct(s.b)} of fights`}`;
  const w = (want, t, n) => h("button", { disabled: !n, onclick: guard(() => watch({ want, after: -1 })) }, t), pick = h("input", { type: "number", min: 1, max: r.n, value: 1, "aria-label": "Fight number" });
  kids.push(h("div.panel", null, h("p.verdict", null, lead), winBar(r), h("div.key", null, h("span", null, h("i.fa"), "Side A wins ", h("b", null, pct(s.a))), h("span", null, h("i.fn"), "No winner ", h("b", null, pct(s.d))), h("span", null, h("i.fb"), "Side B wins ", h("b", null, pct(s.b))), one ? null : h("span.muted", null, `${fmt(r.n)} fights, give or take ${(100 * moe).toFixed(1)} points. Seed ${run.seed}.`)),
    h("div.kpi", null, [[r.rounds.toFixed(1), "average rounds"], [r.median, "half are over by round"], [`${r.low} to ${r.high}`, "rounds in the middle 80%"], [pct(r.near), "reached boarding range"], [pct(r.away / r.n), "won by escaping"], ...(r.boarded ? [[pct(r.boarded / r.n), "won by boarding"]] : []), ...(r.parted ? [[pct(r.parted / r.n), "parted by agreement"]] : []), ...(r.gave_up ? [[pct(r.gave_up / r.n), "won by the enemy giving up"]] : []), [pct(r.ran / r.n), "broke off and got away"]].map(([v, t]) => h("div", null, h("b", null, v), h("span", null, t))))));
  kids.push(h("div.panel", null, h("h2", null, "Watch one of these fights"), h("div.pick", null, w("a", "One side A won", r.a), w("b", "One side B won", r.b), w("draw", "One with no winner", r.none + r.ran), h("span", null, "or fight number"), pick, h("button", { onclick: guard(() => watch({ fight: pick.value - 1 })) }, "Watch"))));
  if (!one) kids.push(h("div.panel.hist", null, h("h2", null, "How many rounds the fights lasted"), histogram(r)));
  const blew = r.ships.some(x => x.destroyed), hid = r.ships.some(x => x.hides);
  const head = ["Ship", "Survived", "Shots", "Hit", "Damage dealt", "DP lost", "Average range", "First disrupted", "Missiles fired", "Missiles that hit", "Nitro used", "Hard Burns", "Fuel used", "Ended with no fuel", "Ran", "Escaped", ...(blew ? ["Blew up"] : []), ...(hid ? ["Rounds hidden"] : [])];
  kids.push(h("div.panel", null, h("h2", null, "Ships, per fight"), h("div.wide", null, h("table", null, h("tr", null, head.map((t, i) => h(i ? "th.n" : "th", null, t))), r.ships.map(x => h("tr", null, h("td", null, h("i." + (x.side ? "fb" : "fa"), { style: "display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:7px" }), x.name),
    [pct(x.survived), x.shots.toFixed(1), pct(x.hit), fmt(x.dealt), `${fmt(x.taken)} of ${fmt(x.dp)}`, x.range == null ? "–" : x.range.toFixed(1), x.disrupted == null ? "never" : "round " + x.disrupted.toFixed(1), x.launched.toFixed(1), pct(x.missile_hit), x.nitro.toFixed(1), x.burns.toFixed(1), x.fuel.toFixed(1), pct(x.dry), pct(x.ran), pct(x.escaped), ...(blew ? [pct(x.destroyed)] : []), ...(hid ? [x.hides ? x.dark.toFixed(1) : "–"] : [])].map(t => h("td.n", null, t))))))));
  kids.push(h("div.panel", null, h("h2", null, "Tactics the captains settled on"), r.orders.map(o => h("p", null, h("b", null, o.ship + ": "), o.text)), h("p.muted", null, `A better plan might still add up to ${r.unsettled} points.`)));
  box.replaceChildren(...kids);
}

/* ---------- watch ---------- */
async function watch(q) {
  fight = await api("/api/replay", { job: run.id, battle: shown, ...q }); at = 0; $("[data-screen=watch]").disabled = false; drawWatch(); screen("watch"); show(0);
}
const info = i => run.results[shown].ships[i], sideClass = i => i == null ? "" : info(i).side ? ".b" : ".a";
const STATE = ["", "Out of the fight", "Escaped"];
function rollView(r) {
  const bit = (v, t, c = "") => h("div.bit" + c, null, h("b", null, v), h("small", null, t));
  return h("div.roll", null, h("h3", null, r.name), h("div", null, bit(r.dice, "4d6−4", ".die"), r.mods.map(([k, v]) => bit(signed(v), k)), bit("= " + String(r.total).replace("-", "−"), r.need == null ? "total" : `needs ${r.need}`, ".sum"), r.need == null ? null : h("div.bit.say" + (r.ok ? ".ok" : ".no"), null, `${r.ok ? "Made" : "Failed"} by ${Math.abs(r.by)}`)));
}
const rollText = r => `${r.name}: ${r.dice}${r.mods.map(([k, v]) => ` ${signed(v)} ${k}`).join("")} = ${r.total}` + (r.need == null ? "" : ` against ${r.need}, ${r.ok ? "made" : "failed"} by ${Math.abs(r.by)}`);
function drawWatch() {
  const go = (t, f, title, c = "") => h("button" + c, { onclick: () => { stop(); f(); }, title }, t);
  const lines = h("div.sofar", { id: "lines" }); let round = 0, phase = -1;
  fight.steps.forEach((s, i) => {
    if (s.r !== round) { lines.append(h("h3", { "data-i": i }, `Round ${s.r}`)); round = s.r; phase = -1; }
    if (s.p !== phase) { lines.append(h("h4", { "data-i": i }, fight.phases[s.p])); phase = s.p; }
    lines.append(h("button.e" + (s.tone ? "." + s.tone : "") + (s.k === "hold" ? ".hold" : "") + sideClass(s.s), { "data-i": i, onclick: () => { stop(); show(i); } }, s.h, s.rolls.map(r => h("small", null, rollText(r))), s.lines.map(t => h("small", null, t))));
  });
  const box = (t, c, on) => h("label", null, h("input", { type: "checkbox", checked: on, onchange: e => { lines.classList.toggle(c, !e.target.checked); mark(); } }), " " + t);
  const all = h("label", null, h("input", { type: "checkbox", onchange: e => { lines.classList.toggle("sofar", !e.target.checked); mark(); } }), " Whole fight");
  $("#watch").replaceChildren(h("div.line"), h("div.stage", null,
    h("div.controls", null, go("◀ Round", () => jump("r", -1), "Previous round (Shift + Left)"), go("◀ Phase", () => jump("p", -1), "Previous phase"), go("◀ Step", () => show(at - 1), "Previous step (Left)"), go("Step ▶", () => show(at + 1), "Next step (Right)", ".go"), go("Phase ▶", () => jump("p", 1), "Next phase"), go("Round ▶", () => jump("r", 1), "Next round (Shift + Right)"),
      h("button", { id: "play", onclick: play, title: "Play or pause (Space)" }, "Play"), choose("1200", [["2500", "Slow"], ["1200", "Normal"], ["400", "Fast"]], v => { speed = +v; if (timer) { stop(); play(); } }, "Speed"), go("End", () => show(fight.steps.length - 1), "Go to the end (End)"), h("span.where")),
    h("div.phases"), h("div", { id: "step" }), h("div.fleet")),
    h("div.log", null, h("div.tools", null, h("h2", null, "Combat log"), h("button", { onclick: save }, "Save as text"), h("button", { onclick: guard(() => watch({ fight: (fight.fight + 1) % fight.of })), disabled: fight.of < 2 }, "Next fight"), h("div", { style: "flex-basis:100%" }), all, box("Rolls and reasons", "norolls", true), box("Guns that held fire", "nohold", true)), lines));
  speed = 1200;
}
let speed = 1200;
function save() { const a = h("a", { href: URL.createObjectURL(new Blob([fight.text.replace(/\n/g, "\r\n")], { type: "text/plain" })), download: `JAGS fight ${fight.fight + 1}, seed ${fight.seed}.txt` }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000); }
function jump(k, d) {
  const S = fight.steps, key = s => k === "r" ? s.r : s.r * 10 + s.p; let i = at;
  if (d > 0) { while (i < S.length - 1 && key(S[i]) === key(S[at])) i++; } else { while (i > 0 && key(S[i - 1]) === key(S[at])) i--; if (i === at && i > 0) { i--; while (i > 0 && key(S[i - 1]) === key(S[i])) i--; } }
  show(i);
}
function stop() { clearInterval(timer); timer = null; const b = $("#play"); if (b) b.textContent = "Play"; }
function play() { if (timer) return stop(); if (at === fight.steps.length - 1) show(0); $("#play").textContent = "Pause"; timer = setInterval(() => { if (at >= fight.steps.length - 1) return stop(); show(at + 1); }, speed); }
function mark() {
  for (const e of $("#lines").children) { const i = +e.dataset.i; e.classList.toggle("later", i > at); e.classList.toggle("now", i === at && e.tagName === "BUTTON"); }
  const now = $("#lines .now"); if (now && now.offsetParent) $("#lines").scrollTop = now.offsetTop - $("#lines").clientHeight * .6;
}
function show(i) {
  at = Math.max(0, Math.min(fight.steps.length - 1, i)); const s = fight.steps[at];
  $(".where").textContent = `Fight ${fight.fight + 1} of ${fmt(fight.of)}, round ${s.r}, step ${at + 1} of ${fmt(fight.steps.length)}`;
  $(".phases").replaceChildren(...fight.phases.slice(0, 4).map((p, k) => h("span" + (k === s.p ? ".on" : ""), null, p)));
  const box = h("div.step" + sideClass(s.s), null, h("h2", null, s.h), s.rolls.map(rollView), s.lines.map(t => h("p", null, t))); box.id = "step"; $("#step") ? $("#step").replaceWith(box) : $(".phases").after(box);
  $(".fleet").replaceChildren(...s.ships.map((x, k) => {
    const f = info(k), lost = x.lost / f.dp, scale = Math.max(2, lost), cond = lost < 1 / 3 ? "" : lost < 1 ? "Light damage" : lost < 2 ? "Major damage" : "Critical damage";
    return h("div.unit" + sideClass(k) + (x.state ? ".out" : "") + (s.s === k ? ".act" : ""), null, h("h3", null, f.name, h("small", null, STATE[x.state] || cond)),
      h("div.dp", { title: "DP lost. The marks are a third of DP, full DP and twice DP, where damage gets more serious." }, h("i", { style: `width:${100 * lost / scale}%` }), [1 / 3, 1, 2].map(m => h("s", { style: `left:calc(${100 * m / scale}% - 1px)` }))),
      h("div", null, `${fmt(x.lost)} of ${fmt(f.dp)} DP lost`), h("div", null, [`Disruption ${x.dis}`, f.bp ? `BP ${fmt(x.bp)} of ${fmt(f.bp)}` : "", f.field ? `Field ${fmt(x.field)} of ${fmt(f.field)}` : "", x.virus ? `Systems virus −${x.virus}` : ""].filter(Boolean).join(", ")), x.grip || x.blind ? h("div", null, h("b", null, [x.grip ? "Held: " + ["", "slowed", "every tick costs 2", "stopped", "engines shut down"][x.grip] : "", x.blind ? "Sensors: " + ["", "weakened", "half strength", "barely working", "shut down"][x.blind] : ""].filter(Boolean).join(", "))) : null, s.missiles.filter(m => m.target === k).map(m => h("div", null, h("b", null, m.d ? `Missile incoming, ${m.d} ${m.d === 1 ? "tick" : "ticks"} out` : "Missile alongside, goes off next round"))));
  }));
  drawLine(s); mark();
}
function drawLine(s) {
  const all = fight.steps.flatMap(x => x.ships.map(y => y.pos)); fight.lo ??= Math.min(...all) - 1; fight.hi ??= Math.max(...all) + 1;
  const { lo, hi } = fight, W = 1200, spots = {}, X = p => 50 + (p - lo) * (W - 100) / (hi - lo);
  s.ships.forEach((x, k) => { if (x.state !== 2) (spots[x.pos] ??= [[], []])[info(k).side].push(k); });
  const wide = k => 24 + 7.6 * (info(k).name.length + (s.ships[k].state === 1 ? 6 : 0)), lanes = [], lane = {};
  for (const [p, two] of Object.entries(spots)) two.forEach((list, side) => list.forEach(k => {   // names sit behind the ship, on the first lane with room
    const x = X(+p) + (two[0].length && two[1].length ? (side ? 10 : -10) : 0); let end = side === 1; if (!end && x < wide(k) + 10) end = true; if (end && x > W - wide(k) - 10) end = false;
    const a = end ? x - 12 : x - wide(k), b = end ? x + wide(k) : x + 12; let n = 0; while ((lanes[n] ??= []).some(q => a < q[1] && b > q[0])) n++;
    lanes[n].push([a, b]); lane[k] = { n, x, end };
  }));
  fight.deep = Math.max(fight.deep || 2, lanes.length); const up = 20 + fight.deep * 20, H = up + 34;
  const g = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "The Position Line: " + s.ships.map((x, k) => `${info(k).name} at ${x.pos}`).join(", ") });
  g.append(svg("line", { x1: X(lo), x2: X(hi), y1: up, y2: up, class: "rule" }));
  const every = Math.ceil((hi - lo) / 30); for (let p = lo; p <= hi; p++) { const big = p % 5 === 0; g.append(svg("line", { x1: X(p), x2: X(p), y1: up, y2: up + (big ? 9 : 5), class: "tick" })); if ((hi - lo < 30) || p % (5 * Math.ceil(every / 5)) === 0) { const t = svg("text", { x: X(p), y: up + 24, "text-anchor": "middle" }); t.textContent = p; g.append(t); } }
  for (const [p, two] of Object.entries(spots)) two.forEach((list, side) => list.forEach(k => {
    const { n, x: cx, end } = lane[k], y = up - 11 - n * 20, foes = s.ships.filter((q, j) => info(j).side !== side && !q.state), near = foes.length ? foes.reduce((a, q) => Math.abs(q.pos - p) < Math.abs(a - p) ? q.pos : a, foes[0].pos) : side ? lo : hi, d = near === +p ? (side ? -1 : 1) : Math.sign(near - p);
    const c = side ? "var(--b)" : "var(--a)", dead = s.ships[k].state === 1, t = svg("text", { x: cx + (end ? 14 : -14), y: y + 4, "text-anchor": end ? "start" : "end", class: "name", opacity: dead ? .55 : 1 }); t.textContent = info(k).name + (dead ? " (out)" : "");
    g.append(svg("path", { d: `M${cx + 9 * d} ${y}L${cx - 8 * d} ${y - 7}v14z`, fill: dead ? "none" : c, stroke: c, "stroke-width": 2 }), t);
  }));
  $(".line").replaceChildren(g);
}

/* ---------- wiring ---------- */
/* the trial rules' switch: what it shows, and who has to leave when it goes off */
const tweaked = () => [...document.querySelectorAll("#tweaks input:checked")].map(x => x.value);
function trials() {
  const ticked = tweaked(); $("#tweaks").hidden = !trying();
  $("#tweaks").replaceChildren(...(data.trial ? data.trial.tweaks : []).map(x => h("label.check", { title: x.about }, h("input", { type: "checkbox", value: x.key, checked: ticked.includes(x.key) }), ` ${x.name}`)));
  const on = trying(), s = $("#surprise"), was = s.value; $("#trial").closest("label").hidden = !data.trial;
  s.replaceChildren(...(on ? data.trial.surprise.map(x => h("option", { value: x.key }, x.key === "ready" ? "Ready" : x.name)) : [])); if (on) s.value = data.trial.surprise.some(x => x.key === was) ? was : "ready";
  const about = on ? data.trial.surprise.find(x => x.key === s.value).about : ""; $("#surprised").hidden = !on; $("#surprisetext").textContent = about; $("#surprisetext").hidden = !about; $("#start").disabled = !!about;
  if (!on && data.trial && data.trial.fighter) for (const k of ["a", "b"]) sides[k] = sides[k].filter(x => x.ship !== data.trial.fighter.name);
}
function take(d) { if (data?.converge !== d.converge) $("#converge").checked = d.converge;
  if (data?.start !== d.start) $("#start").value = d.start;
  $("#pace").textContent = d.pace; $("#pace").hidden = !d.pace;
  data = d; $("#reset").hidden = !d.own; $("#refresh").hidden = !(d.shared && d.shared.direct);
  $("#book").textContent = d.book + (d.shared && d.shared.when ? `, ${new Date(1000 * d.shared.when).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}` : "");
  for (const k of ["a", "b"]) sides[k] = sides[k].filter(x => shipOf(x.ship)); trials(); drawShips(); drawSides(); Designer.refresh(); if (d.note) notice(d.note, true);
}
for (const b of document.querySelectorAll("nav button")) b.addEventListener("click", () => screen(b.dataset.screen));
for (const r of document.querySelectorAll("[name=mode]")) r.addEventListener("change", () => { mode = r.value; drawSides(); });
$("#trial").addEventListener("change", () => { trials(); drawShips(); drawSides(); }); $("#surprise").addEventListener("change", trials);
$("#find").addEventListener("input", drawShips); $("#fights").addEventListener("input", label); $("#run").addEventListener("submit", start);
$("#load").addEventListener("click", () => $("#file").click());
$("#file").addEventListener("change", guard(async e => { const f = e.target.files[0]; e.target.value = ""; if (f) take(await api("/api/sheet", f, true)); }));
$("#reset").addEventListener("click", guard(async () => take(await api("/api/reset", {}))));
document.addEventListener("keydown", e => {
  if ($("#watch").hidden || /INPUT|SELECT/.test(e.target.tagName)) return;
  const act = { ArrowRight: () => e.shiftKey ? jump("r", 1) : show(at + 1), ArrowLeft: () => e.shiftKey ? jump("r", -1) : show(at - 1), Home: () => show(0), End: () => show(fight.steps.length - 1), " ": play }[e.key];
  if (act) { e.preventDefault(); if (e.key !== " ") stop(); act(); }
});
$("#refresh").addEventListener("click", guard(async () => { busy("Getting the latest ships", "Google can take up to half a minute to answer.", .3); const out = await api("/api/refresh", {}); take(out); busy(); notice(out.note || "The ships are up to date.", true); }));
$("#share").addEventListener("click", () => sharing());
/* starts once every script is loaded */
document.addEventListener("DOMContentLoaded", guard(async () => {
  take(await api("/api/data"));
  if (data.shared && data.shared.direct) try { take(await api("/api/refresh", {})); } catch (e) { notice(`${e.message} The ships from last time are in use.`); }
}));
