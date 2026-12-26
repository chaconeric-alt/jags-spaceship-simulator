"use strict";
/* The ship designer. The program works out every statistic and price; this only draws them and sends changes. */
const Designer = (() => {
  let d = null, view = null, replaces = null, base = null, tab = "Weaponry", turn = 0, test = null, against = "@base", fights = 10000, crew = null, shownSize = null;
  const TABS = ["Hull", "Weaponry", "Armor", "Engines", "Equipment"];
  const money = n => (n < 0 ? "−$" : "$") + fmt(Math.abs(n)), extra = n => n ? (n < 0 ? "−$" : "+$") + fmt(Math.abs(n)) : "no cost";
  const more = n => n ? `$${fmt(Math.abs(n))} ${n > 0 ? "more" : "less"}` : "the same";
  const hullOf = () => data.parts.hulls.find(x => x.name === d.hull), weaponOf = n => data.parts.weapons.find(w => w.name === n);

  async function work(ask) {
    const mine = ++turn, good = view && view.design;
    try {
      const v = await api("/api/design", ask); if (mine !== turn) return;
      if (view && JSON.stringify(v.design) !== JSON.stringify(view.design)) test = null;
      view = v; d = v.design; base = v.base; draw();
    } catch (e) { if (mine === turn && good) { d = copy(good); draw(); } throw e; }
  }
  const change = f => guard(async () => { f(d); await work({ design: d, base }); });
  const open = guard(async name => {
    const s = shipOf(name); test = null; view = null; base = null; await work({ copy: name }); replaces = s.design ? name : null;
    if (!d.name) { let n = 2; while (data.ships.some(x => x.name === `${name} ${n}`)) n++; d.name = `${name} ${n}`; }
    draw(); screen("design");
  });
  const fresh = guard(async hull => {
    const p = data.parts; view = null; test = null; replaces = null; base = null;
    await work({ design: { hull, armor: p.armors[0].name, shield: p.shields[0].name, guns: [], name: "" } }); draw();
  });
  async function refresh() {                         /* after the list changes */
    if (!view) return; if (replaces && !shipOf(replaces)) replaces = null; if (base && !shipOf(base)) base = null;
    try { await work({ design: d, base }); } catch (e) { view = d = null; draw(); }
  }

  /* ---- the outline ---- */
  function slots() {                                 /* which weapon sits on which hardpoint */
    const h0 = hullOf().hardpoints, points = [...Array(h0).fill(0).map(() => ({ kind: "hull" })), ...Array(d.extra0).fill(0).map(() => ({ kind: "extra0" })), ...Array(d.extra1).fill(0).map(() => ({ kind: "extra1" }))], more = [];
    d.guns.map((g, i) => ({ ...g, i })).sort((x, y) => (y.battery > 0) - (x.battery > 0)).forEach(g => {
      const need = weaponOf(g.weapon).points; if (!need) { more.push({ kind: "free", gun: g }); return; }
      for (let k = 0; k < need; k++) {
        const order = g.battery ? ["extra1", "hull", "extra0"] : ["hull", "extra0"]; let at = null;
        for (const o of order) if (!at) at = points.find(p => p.kind === o && !p.gun);
        if (at) { at.gun = g; at.also = k > 0; } else more.push({ kind: "over", gun: g, also: k > 0 });
      }
    });
    return [...points, ...more];
  }
  function shape(hull) {                             /* seen from above, nose to the right */
    const big = Math.log10(hull.tons), L = Math.min(400, 170 + 62 * big), x = 390 - L / 2, X = 390 + L / 2, m = 215, p = (...a) => a.map(([q, y], i) => `${i ? "L" : "M"}${x + q * L} ${m + y}`).join("") + "Z";
    const both = (...a) => p(...a, ...a.filter(([, y]) => y).reverse().map(([q, y]) => [q, -y]));
    if (hull.mounts) return { x, X, w: 62, path: both([0, -38], [.12, -60], [.4, -46], [.62, -40], [.8, -20], [1, 0]), mid: .42 };
    if (hull.cargo / hull.tons >= .54) return { x, X, w: 58, path: both([0, -34], [.06, -58], [.7, -58], [.74, -34], [.9, -30], [1, -12]), mid: .38, holds: true };
    if (hull.tons <= 30) return { x, X, w: 64, path: both([0, -20], [.02, -64], [.22, -62], [.45, -26], [.78, -17], [1, 0]), mid: .4 };
    return { x, X, w: 50, path: both([0, -28], [.08, -48], [.3, -50], [.62, -40], [.86, -26], [1, -8]), mid: .42 };
  }
  function outline() {
    const hull = hullOf(), s = view.ship, f = shape(hull), all = slots(), g = svg("svg", { viewBox: "0 0 780 430", role: "group", "aria-label": `Outline of the ship: ${hull.name}` });
    const text = (x, y, t, o = {}) => { const e = svg("text", { x, y, ...o }); e.textContent = t; return e; };
    const part = (name, label, ...kids) => { const e = svg("g", { class: "part" + (tab === name ? " on" : ""), role: "button", tabindex: 0, "aria-label": label }, ...kids), go = () => { tab = name; draw(); $("#design .tabs [aria-selected=true]").focus({ preventScroll: true }); }; e.addEventListener("click", go); e.addEventListener("keydown", k => { if (k.key === "Enter" || k.key === " ") { k.preventDefault(); go(); } }); return e; };
    const callout = (name, x, y, end, title, ...rows) => part(name, `${title}: ${rows.join(", ")}`, svg("rect", { x: end ? x - 128 : x, y: y - 20, width: 128, height: 30 + 19 * rows.length, class: "pad" }), text(end ? x - 10 : x + 10, y, title, { class: "title", "text-anchor": end ? "end" : "start" }), ...rows.map((r, i) => text(end ? x - 10 : x + 10, y + 20 + 19 * i, r, { class: "val", "text-anchor": end ? "end" : "start" })));
    const armor = data.parts.armors.findIndex(a => a.name === d.armor), ring = svg("ellipse", { cx: 390, cy: 215, rx: (f.X - f.x) / 2 + 26, ry: f.w + 24, class: "ring" + (s.field ? " lit" : "") });
    if (s.field) ring.setAttribute("stroke-width", 1.5 + s.field / 500);
    const L = f.X - f.x, burn = [-1, 1].map(k => svg("path", { d: `M${f.x + 2} ${215 + k * 15 - 9}h-15v18h15z`, class: "engine" }));
    g.append(part("Armor", `Shield ${d.shield}`, ring), ...burn, part("Hull", `Hull: ${hull.name}`, svg("path", { d: f.path, class: "body", "stroke-width": 1.5 + 2 * armor }),
      ...(f.holds ? [.18, .32, .46, .6].map(q => svg("path", { d: `M${f.x + q * L} 165v100`, class: "seam" })) : []), text(f.x + f.mid * L, 210, hull.name, { "text-anchor": "middle", class: "title" }), text(f.x + f.mid * L, 230, `${fmt(s.dp)} DP`, { "text-anchor": "middle", class: "val" })));
    const labels = [], up = k => d[k] ? ` (${signed(d[k])})` : "";
    labels.push(callout("Engines", 4, 180, false, "Engines", `Move ${s.move}${up("move")}`, `Offense ${s.off}${up("off")}`, `Defense ${s.dfn}${up("dfn")}`),
      callout("Armor", 776, 158, true, "Shield", s.field ? `${d.shield}` : "None", s.field ? `${fmt(s.field)} power field` : ""), callout("Armor", 776, 254, true, "Armor", `${d.armor}`, `DR ${s.dr}, PEN ${s.pen}`));
    const fitted = s.gear.length; labels.push(callout("Equipment", 4, 306, false, "Equipment", fitted ? `${fitted} fitted` : "None fitted"));
    const used = d.guns.reduce((a, q) => a + weaponOf(q.weapon).points, 0), have = hull.hardpoints + d.extra0 + d.extra1; labels.push(callout("Weaponry", 4, 40, false, "Weaponry", `${used} of ${have} hardpoints`));
    const half = Math.ceil(all.length / 2), tight = half > 5, gap = 636 / half, w = Math.min(124, gap - 8);
    all.forEach((q, i) => {
      const top = i % 2 === 0, k = i >> 1, row = top ? half : all.length - half, cx = 460 + (k - (row - 1) / 2) * gap, y = top ? 28 : 402, n = q.gun ? q.also ? "and this one" : q.gun.weapon : q.kind === "hull" ? "Empty" : "Empty extra";
      const hx = Math.max(f.x + 24, Math.min(f.x + .72 * L, 390 + (cx - 460) * L / 760)), label = `${q.kind === "over" ? "No hardpoint left for" : q.kind === "free" ? "Needs no hardpoint:" : "Hardpoint:"} ${n}${q.gun && q.gun.battery ? `, battery ${q.gun.battery}` : ""}`;
      const c = "slot " + q.kind + (q.gun ? " full" : "") + (q.gun && q.gun.battery || q.kind === "extra1" ? " second" : ""), e = part("Weaponry", label + (q.gun ? "" : ". Add a weapon"));
      e.setAttribute("class", c); e.append(svg("title")); e.firstChild.textContent = label;
      if (tight) e.append(svg("path", { d: `M${cx} ${y}L${hx} ${215 + (top ? -1 : 1) * 38}`, class: "lead" }), svg("circle", { cx, cy: y, r: Math.min(11, gap / 2 - 1) }), text(cx, y + 4, q.gun ? "" : "+", { "text-anchor": "middle" }));
      else e.append(svg("path", { d: `M${cx} ${y + (top ? 18 : -18)}L${hx} ${215 + (top ? -1 : 1) * 38}`, class: "lead" }), svg("circle", { cx: hx, cy: 215 + (top ? -1 : 1) * 38, r: 4.5, class: "point" }), svg("rect", { x: cx - w / 2, y: y - 18, width: w, height: 36, rx: 4 }),
        text(cx, y + (q.gun && (q.gun.battery || q.kind === "over") ? -2 : 4), q.gun ? n.replace("Lureax ", "").replace(" (prototype)", "").replace(new RegExp(`^(${data.parts.classes.join("|")}) `), "") : "+ " + (w < 100 ? "Add" : "Add weapon"), { "text-anchor": "middle", ...(w < 118 ? { textLength: Math.min(w - 8, 7 * n.length), lengthAdjust: "spacingAndGlyphs" } : {}) }), ...(q.kind === "over" ? [text(cx, y + 12, "no hardpoint", { "text-anchor": "middle", class: "small" })] : q.gun && q.gun.battery ? [text(cx, y + 12, `battery ${q.gun.battery}`, { "text-anchor": "middle", class: "small" })] : []));
      g.append(e);
    });
    g.append(...labels);
    return g;
  }

  /* ---- the panels ---- */
  const stepper = (label, value, less, more, note, shown) => h("div.stepper", null, h("div", null, h("b", null, label), h("small", null, note)), h("button", { type: "button", disabled: !less, onclick: less || null, "aria-label": `${label} down` }, "−"), h("output", null, shown ?? fmt(value)), h("button", { type: "button", disabled: !more, onclick: more || null, "aria-label": `${label} up` }, "+"));
  const count = (key, label, note, top, step = 1) => h("label.amount", null, h("span", null, h("b", null, label), h("small", null, note)), (() => { const e = h("input", { type: "number", min: key === "other" ? -1000000 : 0, max: top, step, value: d[key], onchange: () => e.value !== "" && e.checkValidity() ? change(x => x[key] = +e.value)() : e.value = d[key] }); return e; })());
  const tick = (key, label, cost, note, extraWork) => h("label.pickone", null, h("input", { type: "checkbox", checked: d[key], onchange: e => change(x => { x[key] = e.target.checked; extraWork && extraWork(x); })() }), h("span", null, h("b", null, label), note ? h("small", null, note) : null), h("span.cost", null, extra(cost)));
  const radio = (key, value, label, cost, note) => h("label.pickone", null, h("input", { type: "radio", name: "pick-" + key, checked: d[key] === value, onchange: () => change(x => { x[key] = value; if (key === "hull" && x.hardening) x.bp = Math.round(data.parts.hulls.find(q => q.name === value).dp / 5); })() }), h("span", null, h("b", null, label), h("small", null, note)), h("span.cost", null, cost));
  const panels = {
    Hull: () => data.parts.hulls.map(x => radio("hull", x.name, x.name, x.price == null ? "no price given" : money(x.price), `${fmt(x.tons)} tons, ${fmt(x.dp)} DP, ${x.hardpoints} hardpoints, Move ${x.move}, Offense ${x.off}, Defense ${x.dfn}, cargo ${fmt(x.cargo)} tons, crew ${x.crew} to ${x.full}${x.kind === "Ship" ? "" : ". A station: it can only shift a tick or two, and several batteries can fire at it at once"}${x.part ? `. Its ${x.part.toLowerCase()} can be aimed at` : ""}`)),
    Weaponry: () => {
      const p = data.parts, next = n => p.hard[n] * 2 ** d["extra" + n], top = hullOf().size, only = shownSize != null && shownSize <= top ? shownSize : top, kinds = p.weapons.filter(w => w.size === only), lance = Math.max(0, ...d.guns.map(g => weaponOf(g.weapon).lance)), tube = d.guns.map(g => weaponOf(g.weapon)).find(w => w.launcher), ammo = tube ? tube.ammo : [500, 100];
      return [d.guns.length ? h("div", null, h("h3", null, "Fitted"), d.guns.map((g, i) => h("div.gun", null, h("b", null, g.weapon), choose(String(g.battery), [["0", "Battery 0, main guns"], ["1", "Battery 1, a second target"], ...(g.battery > 1 ? [[String(g.battery), "Battery " + g.battery]] : [])], v => change(x => x.guns[i].battery = +v)(), `Battery for ${g.weapon}`), h("button", { type: "button", onclick: change(x => x.guns.splice(i, 1)), "aria-label": `Remove ${g.weapon}` }, "Remove"))),
        lance ? tick("lance", "Laser Lance fires with the other guns", lance, "Otherwise it needs a battery of its own.") : null) : h("p.muted", null, "No weapons yet. Add one from the list."),
        h("h3", null, "Hardpoints"),
        [0, 1].map(n => stepper(`Extra, battery ${n}`, d["extra" + n], d["extra" + n] ? change(x => x["extra" + n]--) : null, d["extra" + n] < 6 ? change(x => x["extra" + n]++) : null, `${n ? "For a gun with its own target." : "For a gun beside the main ones."} Next one ${money(next(n))}.`)),
        h("h3", null, "Add a weapon"), top ? h("label.muted", null, "Weapons made for ", choose(String(only), p.classes.slice(0, top + 1).map((c, i) => [String(i), `${c} class`]).reverse(), v => { shownSize = +v; draw(); }, "Class of weapon")) : null, kinds.map(w => h("div.arm", null, h("span", null, h("b", null, w.name), h("small", null, (w.launcher ? "Fires a missile or rocket each round" : w.effect ? `${w.effect[0].toUpperCase() + w.effect.slice(1)}, Intensity ${fmt(w.intensity)}, −1 per ${fmt(w.km)} km${w.reach ? `, reaches ${fmt(w.reach)} km` : ""}${w.shots ? `, ${w.shots} a battle` : ""}` : `${fmt(w.damage)} ${w.type}, ${w.rof} shot${w.rof === 1 ? "" : "s"}, −1 per ${fmt(w.km)} km${w.bonus ? `, ${signed(w.bonus)} to hit` : ""}${w.recharge ? `, ${w.recharge} to recharge` : ""}${w.shots ? `, ${w.shots} a battle` : ""}`) + (w.points === 1 ? "" : w.points ? `, ${w.points} hardpoints` : ", no hardpoint"))), h("span.cost", null, extra(w.price)),
          h("button", { type: "button", "aria-label": `Add ${w.name}`, onclick: change(x => { const alone = w.lance > 0 && x.guns.some(g => g.battery === 0 && g.weapon !== w.name); x.guns.push({ weapon: w.name, battery: alone ? 1 : 0 }); }) }, "Add"))),
        h("h3", null, "Ammunition"), count("missiles", "Missiles aboard", `${money(ammo[0])} each, not in the price`, 999), count("rockets", "Rockets aboard", `${money(ammo[1])} each, not in the price`, 999), data.parts.parasite == null ? null : count("parasites", "Parasites aboard", `${money(data.parts.parasite)} each, not in the price. A missile that disrupts instead of doing damage.`, 999)];
    },
    Armor: () => [h("h3", null, "Armor"), data.parts.armors.map(x => radio("armor", x.name, x.name, extra(x.price), `DR ${x.dr}, PEN Defense ${x.pen}`)), h("h3", null, "Shield"), data.parts.shields.map(x => radio("shield", x.name, x.name, extra(x.price), x.field ? `${fmt(x.field)} power field` : "No power field")),
      tick("recharge", data.parts.gear.recharge.name, data.parts.gear.recharge.price, "The engineer restores 10% of the field per success point. Needs a shield."), h("h3", null, "Hardening"),
      tick("hardening", "MIL Hardening", Math.floor((hullOf().price || 0) / 2), "Costs half the hull's price. Adds Buffer Points worth 20% of the ship's DP.", x => x.bp = x.hardening ? Math.round(hullOf().dp / 5) : 0), d.hardening || d.bp ? count("bp", "Buffer Points", "Change this only if the ship is special", 10000000) : null],
    Engines: () => { const p = data.parts.points, keys = Object.keys(p).map(Number), hull = hullOf(); return [h("p.muted", null, "Each limit starts at the hull's own. Points added to one limit cost less after the first."), [["move", "Move", "move"], ["off", "Offense", "off"], ["dfn", "Defense", "dfn"]].map(([k, t, m]) => { const at = d[k], can = n => keys.includes(n); return stepper(t, at, can(at - 1) ? change(x => x[k]--) : null, can(at + 1) ? change(x => x[k]++) : null, `Hull ${hull[m]}, ${at ? `${signed(at)} for ${money(p[at])}` : "nothing added"}.${can(at + 1) ? ` Next point ${extra(p[at + 1] - p[at])}.` : ""}`, hull[m] + at); }),
      tick("flywheel", data.parts.gear.flywheel.name, data.parts.gear.flywheel.price, "Fill it with 10 engineering success points, then boosts give more."), h("h3", null, "Nitro"), tick("rig", "Nitro Rig", data.parts.rig, "Needed to use nitro."), stepper("Nitro charges", d.nitro, d.nitro ? change(x => { x.nitro--; if (!x.nitro) x.rig = false; }) : null, d.nitro < 99 ? change(x => { if (!x.nitro) x.rig = true; x.nitro++; }) : null, `${money(data.parts.nitro)} each. One use, +4 to movement.`)]; },
    Equipment: () => { const p = data.parts, e = h("input", { type: "text", maxLength: 500, value: d.notes, onchange: () => change(x => x.notes = e.value)() }); return [h("h3", null, "Electronics"), tick("suite", p.gear.suite.name, p.gear.suite.price, "Cuts range penalties by the sensor operator's level."), stepper("ECM", d.ecm, d.ecm ? change(x => x.ecm--) : null, d.ecm < p.ecm.length - 1 ? change(x => x.ecm++) : null, `Harder to hit, and can blind missiles. ${d.ecm ? `Level ${d.ecm} costs ${money(p.ecm[d.ecm].price)}.` : ""}${d.ecm < p.ecm.length - 1 ? ` Next level ${extra(p.ecm[d.ecm + 1].price - p.ecm[d.ecm].price)}.` : ""}`),
      p.jammer.length > 1 ? stepper("Jammer", d.jammer, d.jammer ? change(x => x.jammer--) : null, d.jammer < p.jammer.length - 1 ? change(x => x.jammer++) : null, `Takes 2 a level from enemy sensor rolls. ${d.jammer ? `Level ${d.jammer} costs ${money(p.jammer[d.jammer].price)}.` : ""}${d.jammer < p.jammer.length - 1 ? ` Next level ${extra(p.jammer[d.jammer + 1].price - p.jammer[d.jammer].price)}.` : ""}`) : null,
      p.gear.stealth ? tick("stealth", p.gear.stealth.name, p.gear.stealth.price, "From 1 tick or more, an enemy needs a good sensor roll to aim or lock on. A Hard Burn gives it away.") : null, h("p.muted", null, "Each device in use costs the sensor operator 5 REA a round. The stealth hull costs none."),
      p.gear.drone ? tick("drone", p.gear.drone.name, p.gear.drone.price, "Flies ahead and adds 2 to every sensor operator roll.") : null,
      p.gear.firewall ? [h("h3", null, "Protection from resisted attacks"), h("p.muted", null, "Each adds half the ship's DP to its Resistance against one kind."), [["firewall", "Against computer viruses."], ["slick", "Against tractor beams and harpoons."], ["shielding", "Against EMP weapons and parasites."]].map(([k, note]) => tick(k, p.gear[k].name, p.gear[k].price, note))] : null,
      p.gear.grappler ? [h("h3", null, "Boarding"), tick("grappler", p.gear.grappler.name, p.gear.grappler.price, "Grapples at 14 instead of the usual 12."), tick("penetrator", p.gear.penetrator.name, p.gear.penetrator.price, "Opens the enemy hull without a gun."), count("marines", "Marines aboard", `${money(p.marine)} each. Each adds 1 to the fight for the bridge, attacking or defending.`, 99), tick("guard", p.gear.guard.name, p.gear.guard.price, "Boarders take 2 off their security and computer rolls.")] : null,
      h("h3", null, "Power"), tick("capacitor", p.gear.capacitor.name, p.gear.capacitor.price, "Energy weapons gain 10% damage per engineering success point, up to double."), h("h3", null, "Flares and decoys"), tick("canister", "Flare Canister", p.canister, "Lets the ship launch flares at missiles, and decoys."), count("flares", "Flares aboard", "$100 each, not in the price", 999), p.gear.stealth ? count("decoys", "Decoys aboard", `${money(p.decoy)} each, not in the price. Draws half the shots until it is hit.`, 999) : null,
      h("h3", null, "Comfort and other costs"), tick("lux", "Lux Styling", p.lux * hullOf().full, `$${p.lux} for each of ${hullOf().full} crew. No effect in combat.`), count("other", "Other cost", "Anything the lists leave out", 100000000, "any"), h("label.amount", null, h("span", null, h("b", null, "Notes")), e)]; },
  };

  /* ---- trying it out ---- */
  function foes() {
    if (against === "@base") return base ? [{ ship: base, name: `${base}, the original` }] : [];
    if (against === "@all") return data.opponents.map(o => ({ ship: o.ship, count: o.count, name: `${o.name}: ${o.count > 1 ? o.count + "x " : ""}${o.ship}` }));
    return [{ ship: against }];
  }
  const tryIt = guard(async () => {
    const x = newEntry(data.ships[0].name); test = await fightOut({ mode: "compare", design: d, base, against: foes(), fights, adaptive: true, crew: x.crew }); test.base = base; test.extra = view.was ? view.ship.price - view.was.price : 0; test.changes = view.changes.length; draw(); $("#test").scrollIntoView({ block: "nearest" });
  });
  const chance = r => (r.a + (r.none + r.ran) / 2) / r.n;     /* a fight nobody wins counts as half */
  function verdict() {
    const row = test.rows.find(r => r.even); if (!row) return null;
    const pts = 100 * (chance(test.results[row.after]) - .5), worth = Math.round(pts * 1.2) * 100, cost = test.extra, name = d.name || "The new design";
    const first = Math.abs(pts) < 2 ? `${name} and ${test.base} are about even. The difference, ${pts.toFixed(1)} points, is within the noise.` : `${name} beats ${test.base} in ${(50 + pts).toFixed(1)}% of fights, ${Math.abs(pts).toFixed(1)} points ${pts > 0 ? "better" : "worse"} than even.`;
    const second = Math.abs(pts) < 2 ? `It costs ${more(cost)}.` : pts > 40 ? `It costs ${more(cost)}. So close to certain, more strength no longer shows, so a price cannot be read from this fight.` : `At $1,200 for 10 points, that is worth about ${money(worth)}. It costs ${more(cost)}.`;
    return [h("p.verdict", null, first), h("p", null, second), test.changes > 1 ? h("p.muted", null, `This is the effect of all ${test.changes} changes together. To see one alone, make only that change.`) : null];
  }
  function drawTest() {
    const sel = choose(against, [...(base ? [["@base", `${base}, the original`]] : []), ["@all", "Every standard opponent"], ...data.ships.map(s => [s.name, s.name])], v => { against = v; draw(); }, "Opponent");
    const n = h("input", { type: "number", min: 100, max: 200000, value: fights, "aria-label": "Fights", onchange: () => { if (n.checkValidity()) fights = +n.value; else n.value = fights; } });
    const seen = i => { run = test; shown = i; drawResults(); $("[data-screen=results]").disabled = false; screen("results"); };
    return h("div.panel", { id: "test" }, h("h2", null, "Try it out"), h("div.pick", null, "Fight", sel, n, "times", h("button.go", { type: "button", onclick: tryIt, disabled: !foes().length }, "Run the test")),
      h("p.muted", null, base ? `The ${against === "@base" ? "design fights the original" : "design and the original each fight the same opponent"}, both with the usual crew: pilot +2, engineer +2, gunners +4. Saving first is not needed.` : "Pick a ship to compare with to see what your changes are worth."),
      test ? [verdict(), h("div.wide", null, h("table", null, h("tr", null, h("th", null, "Opponent"), h("th.n", null, test.base || "–"), h("th.n", null, "New design"), h("th.n", null, "Change"), h("th.n", null, "Rounds"), h("th")), test.rows.map(r => {
        const now = chance(test.results[r.after]), was = r.even ? .5 : r.before == null ? null : chance(test.results[r.before]), diff = was == null ? null : 100 * (now - was);
        return h("tr", null, h("td", null, r.foe), h("td.n", null, r.even ? "50% (even)" : pct(was)), h("td.n", null, h("b", null, pct(now))), h("td.n" + (diff == null || Math.abs(diff) < 2 ? "" : diff > 0 ? ".ok" : ".no"), null, diff == null ? "–" : `${diff < 0 ? "−" : "+"}${Math.abs(diff).toFixed(1)}`), h("td.n", null, test.results[r.after].rounds.toFixed(1)), h("td", null, h("button", { type: "button", onclick: () => seen(r.after) }, "Details")));
      }))), h("p.muted", null, "Chance of winning, with a fight nobody wins counted as half. Changes under 2 points are noise.")] : null);
  }

  /* ---- saving ---- */
  const save = as => guard(async () => {
    const linked = data.shared && data.shared.saves; if (linked) busy("Saving to the shared list", "Google can take up to half a minute to answer.", .5);
    const name = d.name, out = await api("/api/design/save", { design: d, replaces: as ? null : replaces }); busy(); replaces = name.trim().replace(/\s+/g, " "); d.name = replaces; view.design = copy(d); take(out);
  });
  const remove = guard(async () => { if (data.shared && data.shared.saves) busy("Removing it from the list", "Google can take up to half a minute to answer.", .5); const n = replaces; replaces = null; const out = await api("/api/design/delete", { name: n }); busy(); out.note = `${n} was deleted from the list. It is still open here, so you can save it again.`; take(out); });
  const toClipboard = async (text, note) => { await navigator.clipboard.writeText(text); notice(note, true); };
  function drawSave() {
    const e = h("input", { type: "text", maxLength: 60, value: d.name, placeholder: "Name the ship", "aria-label": "Ship name", oninput: () => { d.name = e.value; view.design.name = e.value; label(); } }), b1 = h("button.go", { type: "button" }), sure = h("button.plain", { type: "button", onclick: () => { if (sure.textContent !== "Delete") remove(); else sure.textContent = "Delete it for good?"; } }, "Delete");
    let go; b1.addEventListener("click", () => save(go)());
    const label = () => { const same = replaces && d.name.trim() === replaces; go = !same; b1.textContent = same ? "Save changes" : "Save to the list"; b1.disabled = !d.name.trim(); }; label();
    return h("div.savebar", null, e, b1, replaces ? h("button", { type: "button", onclick: () => { mode === "spread" ? sides.a.push(newEntry(replaces)) : sides.a.push(newEntry(replaces)); drawSides(); screen("setup"); } }, "Set up a battle with it") : null, replaces ? sure : null);
  }
  function draw() {
    const box = $("#design"), keep = box.querySelector(".parts") ? box.querySelector(".parts").scrollTop : 0, was = box.dataset.tab;
    if (!view) {
      box.replaceChildren(h("div.begin", null, h("h2", null, "Design a ship"), h("p", null, "Start from a ship on the list, change one thing, and see what it does to its chance of winning. Or start from a bare hull."),
        h("div.starts", null, h("div", null, h("h3", null, "Copy a ship"), data.ships.map(s => h("button", { type: "button", onclick: () => open(s.name) }, h("b", null, s.name), h("small", null, `${s.hull}, ${money(s.price)}${s.design ? ", your design" : ""}`)))),
          h("div", null, h("h3", null, "Start from a hull"), data.parts.hulls.map(x => h("button", { type: "button", onclick: () => fresh(x.name) }, h("b", null, x.name), h("small", null, `${fmt(x.tons)} tons, ${x.hardpoints} hardpoints, ${x.price == null ? "no price given" : money(x.price)}`))))))); return;
    }
    const s = view.ship, w = view.was, one = (t, k) => h("div", null, h("small", null, t), h("b", null, fmt(s[k])), w && w[k] !== s[k] ? h("i" + (s[k] > w[k] ? ".ok" : ".no"), null, ` ${s[k] > w[k] ? "+" : "−"}${fmt(Math.abs(s[k] - w[k]))}`) : null);
    const compare = choose(base || "", [["", "Nothing"], ...data.ships.map(x => [x.name, x.name])], guard(async v => { base = v || null; test = null; if (against === "@base" && !base) against = "@all"; await work({ design: { ...d, source: base || "" }, base }); }), "Compare with"), p = view.paste;
    if (against === "@base" && !base) against = "@all"; if (against[0] !== "@" && !shipOf(against)) against = base ? "@base" : "@all";
    box.replaceChildren(
      h("div.work", null, h("div.bar1", null, h("button", { type: "button", onclick: () => { view = d = null; test = null; draw(); } }, "◀ Start another"), drawSave()),
        h("div.panel.draw", null, outline(), h("div.stats", null, one("DP", "dp"), one("Minor wound at", "wound"), one("Buffer Points", "bp"), one("Power field", "field"), one("Armor DR", "dr"), one("PEN Defense", "pen"), one("Move limit", "move"), one("Offense limit", "off"), one("Defense limit", "dfn")),
          s.problems.length ? h("p.warn", null, "Rules check: " + s.problems.join("; ") + ". You can still save it and fight with it.") : null, view.hints.map(t => h("p.muted", null, t))),
        h("div.two", null, h("div.panel", null, h("h2", null, "Price"), h("table", null, view.items.filter(x => x.cost || !/^(Standard armor|No shield)$/.test(x.text)).map(x => h("tr", null, h("td", null, x.text), h("td.n", null, money(x.cost)))), h("tr.sum", null, h("td", null, "Total"), h("td.n", null, money(s.price))))),
          h("div.panel", null, h("h2", null, "Changes"), h("div.pick", null, "Compared with", compare), w ? view.changes.length ? h("table", null, view.changes.map(x => h("tr", null, h("td", null, x.text), h("td.n", null, extra(x.cost)))), h("tr.sum", null, h("td", null, "Difference in price"), h("td.n", null, extra(s.price - w.price)))) : h("p.muted", null, `Nothing yet. This is the same ship as ${base}.`) : h("p.muted", null, "Pick a ship to see what sets this one apart."))),
        drawTest(),
        h("details.panel.more", null, h("summary", null, "Copy this ship into a spreadsheet by hand"), h("p", null, "In the Ships tab, click the first empty cell in column A and paste the main row. ", `Then click column ${p.column} of the same row and paste the rest. The columns between them have formulas and fill themselves in.`),
          h("div.pick", null, h("button", { type: "button", onclick: guard(() => toClipboard(p.main, "The main row is copied. Paste it into column A.")), disabled: !d.name.trim() }, "Copy the main row"), h("button", { type: "button", onclick: guard(() => toClipboard(p.more, `The rest is copied. Paste it into column ${p.column} of the same row.`)) }, "Copy the rest"), data.shared && data.shared.sheet ? h("a", { href: data.shared.sheet, target: "_blank", rel: "noreferrer" }, "Open the Google Sheet") : null))),
      h("div.parts", null, h("div.tabs", { role: "tablist" }, TABS.map(t => h("button", { type: "button", role: "tab", "aria-selected": String(t === tab), onclick: () => { tab = t; draw(); } }, t === "Armor" ? "Defenses" : t))), h("div.options", { role: "tabpanel" }, panels[tab]())));
    box.dataset.tab = tab; box.querySelector(".parts").scrollTop = was === tab ? keep : 0;
  }
  return { open, refresh: () => view ? refresh() : draw() };
})();

/* ---- the group's shared list ---- */
function sharing() {
  const box = $("#sharing"), s = data.shared, link = h("input", { type: "url", value: s ? s.link : "", placeholder: "Paste the link here", "aria-label": "Link to the shared list" });
  const connect = v => guard(async () => { box.close(); if (v) busy("Connecting to the shared list", "Google can take up to half a minute to answer.", .4); const d = await api("/api/connect", { link: v === true ? link.value : "" }); busy(); if (!d.note && d.shared) d.note = d.shared.saves ? "Connected. Ships you save go to the shared list." : "Connected. The viewer reads this sheet but cannot save to it."; take(d); });
  const a = (url, t) => h("a", { href: url, target: "_blank", rel: "noreferrer" }, t);
  box.replaceChildren(h("div", null, h("h2", null, "Shared ship list"), h("p", null, "Paste the link your group was given. The viewer then gets the latest ships each time it starts. With a web app link, which ends in /exec, ships you save are added to the group's Google Sheet for everyone."),
    h("div.pick", null, link, h("button.go", { type: "button", onclick: connect(true) }, "Connect")),
    s ? h("div.pick", null, s.sheet ? a(s.sheet, "Open the Google Sheet") : null, s.download ? a(s.download, "Download the latest") : null, h("button.plain", { type: "button", onclick: connect(false) }, "Stop following it")) : null,
    s && !s.direct ? h("p.warn", null, "This sheet is private. “Download the latest” gets it through your browser, where you are signed in to Google. Then use “Load a ships spreadsheet”.") : null,
    h("details.more", null, h("summary", null, "For the sheet's owner: set up saving, once"), h("ol", null, h("li", null, "In the Google Sheet, choose Extensions > Apps Script."), h("li", null, "Delete what is there, ", h("button", { type: "button", onclick: guard(async () => { const r = await fetch("google-sheet.gs"); await navigator.clipboard.writeText(await r.text()); box.close(); notice("The script is copied. Paste it into Apps Script and save it.", true); }) }, "copy the script"), ", paste it in and save."),
      h("li", null, "Choose Deploy > New deployment, click the gear and pick Web app."), h("li", null, "Set “Execute as” to Me and “Who has access” to Anyone, then click Deploy."), h("li", null, "Allow access. Google warns that it has not verified the app, because it is your own script: choose Advanced, then “Go to” the project."), h("li", null, "Copy the web app URL. Paste it above, and give it to your group.")),
      h("p.muted", null, "Anyone with that link can read this one spreadsheet and add or change designs made in the viewer. They cannot change other rows. Share it the way you would a password.")),
    h("div.pick", null, h("button", { type: "button", onclick: () => box.close() }, "Close"))));
  box.showModal();
}
