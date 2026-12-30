"use strict";
/* The ship designer. The program works out every statistic and price; this only draws them and sends changes. */
const Designer = (() => {
  let d = null, view = null, replaces = null, base = null, tab = "Weaponry", turn = 0, test = null, against = "@base", fights = 10000, shownSize = null, shownKind = "standard", addTo = 1;
  const TABS = ["Hull", "Weaponry", "Armor", "Engines", "Equipment"];
  const money = n => (n < 0 ? "−$" : "$") + fmt(Math.abs(n)), extra = n => n ? (n < 0 ? "−$" : "+$") + fmt(Math.abs(n)) : "no cost";
  const more = n => n ? `$${fmt(Math.abs(n))} ${n > 0 ? "more" : "less"}` : "the same";
  const hullOf = () => data.parts.hulls.find(x => x.name === d.hull), weaponOf = n => data.parts.weapons.find(w => w.name === n);
  const letter = size => data.parts.letters[size + 1], many = () => view.options.batteries > 1, group = (w, b) => d.guns.filter(g => g.weapon === w && g.battery === b).length;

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
    view = null; test = null; replaces = null; base = null; await work({ design: { hull, guns: [], name: "" } }); draw();
  });
  async function refresh() {                         /* after the list changes */
    if (!view) return; if (replaces && !shipOf(replaces)) replaces = null; if (base && !shipOf(base)) base = null;
    try { await work({ design: d, base }); } catch (e) { view = d = null; draw(); }
  }

  /* ---- the outline ---- */
  function shape(hull) {                             /* seen from above, nose to the right */
    const big = Math.log10(hull.tons), L = Math.min(400, 170 + 62 * big), x = 390 - L / 2, X = 390 + L / 2, m = 215, p = (...a) => a.map(([q, y], i) => `${i ? "L" : "M"}${x + q * L} ${m + y}`).join("") + "Z";
    const both = (...a) => p(...a, ...a.filter(([, y]) => y).reverse().map(([q, y]) => [q, -y]));
    if (hull.cargo / hull.tons >= .54) return { x, X, w: 58, path: both([0, -34], [.06, -58], [.7, -58], [.74, -34], [.9, -30], [1, -12]), mid: .38, holds: true };
    if (hull.tons <= 30) return { x, X, w: 64, path: both([0, -20], [.02, -64], [.22, -62], [.45, -26], [.78, -17], [1, 0]), mid: .4 };
    return { x, X, w: 50, path: both([0, -28], [.08, -48], [.3, -50], [.62, -40], [.86, -26], [1, -8]), mid: .42 };
  }
  function outline() {
    const hull = hullOf(), s = view.ship, f = shape(hull), rooms = view.mounts, g = svg("svg", { viewBox: "0 0 780 430", role: "group", "aria-label": `Outline of the ship: ${hull.name}` });
    const text = (x, y, t, o = {}) => { const e = svg("text", { x, y, ...o }); e.textContent = t; return e; };
    const part = (name, label, ...kids) => aim(null, name, label, ...kids), aim = (first, name, label, ...kids) => { const e = svg("g", { class: "part" + (tab === name ? " on" : ""), role: "button", tabindex: 0, "aria-label": label }, ...kids), go = () => { if (first) first(); tab = name; draw(); $("#design .tabs [aria-selected=true]").focus({ preventScroll: true }); }; e.addEventListener("click", go); e.addEventListener("keydown", k => { if (k.key === "Enter" || k.key === " ") { k.preventDefault(); go(); } }); return e; };
    const callout = (name, x, y, end, title, ...rows) => part(name, `${title}: ${rows.join(", ")}`, svg("rect", { x: end ? x - 128 : x, y: y - 20, width: 128, height: 30 + 19 * rows.length, class: "pad" }), text(end ? x - 10 : x + 10, y, title, { class: "title", "text-anchor": end ? "end" : "start" }), ...rows.map((r, i) => text(end ? x - 10 : x + 10, y + 20 + 19 * i, r, { class: "val", "text-anchor": end ? "end" : "start" })));
    const armor = d.armor, ring = svg("ellipse", { cx: 390, cy: 215, rx: (f.X - f.x) / 2 + 26, ry: f.w + 24, class: "ring" + (s.field ? " lit" : "") });
    if (s.field) ring.setAttribute("stroke-width", 1.5 + d.shield);
    const L = f.X - f.x, burn = [-1, 1].map(k => svg("path", { d: `M${f.x + 2} ${215 + k * 15 - 9}h-15v18h15z`, class: "engine" }));
    g.append(part("Armor", `Power field ${d.shield}`, ring), ...burn, part("Hull", `Hull: ${hull.name}`, svg("path", { d: f.path, class: "body", "stroke-width": 1.5 + 2 * armor }),
      ...(f.holds ? [.18, .32, .46, .6].map(q => svg("path", { d: `M${f.x + q * L} 165v100`, class: "seam" })) : []), text(f.x + f.mid * L, 210, hull.name, { "text-anchor": "middle", class: "title" }), text(f.x + f.mid * L, 230, `${fmt(s.dp)} DP`, { "text-anchor": "middle", class: "val" })));
    const labels = [], stats = view.options, count = f => d.guns.filter(q => f(weaponOf(q.weapon))).length, points = rooms.flatMap(b => b.points), turrets = count(w => w.turret), free = count(w => !w.points && !w.turret);
    labels.push(callout("Engines", 4, 180, false, "Engines", `Move ${s.move}`, `Offense ${s.off}`, `Defense ${s.dfn}`, ...(s.engine ? [`${s.engine} free SP${s.engine > 1 ? "s" : ""}`] : [])),
      callout("Armor", 776, 158, true, "Power field", s.field ? `Level ${d.shield}` : "None", s.field ? `${fmt(s.field)} points` : ""), callout("Armor", 776, 254, true, "Armor", `${s.armor}`, `DR ${s.dr}, PEN ${s.pen}`));
    const fitted = s.gear.length; labels.push(callout("Equipment", 4, 312, false, "Equipment", fitted ? `${fitted} fitted` : "None fitted"));
    labels.push(callout("Weaponry", 4, 40, false, "Weaponry", `${points.filter(q => q.weapon).length} of ${points.length} hardpoints`, ...(turrets ? [`${turrets} of ${stats.turrets} turrets`] : []), ...(free ? [`${free} need${free > 1 ? "" : "s"} none`] : [])));
    const lead = (cx, y, top) => { const hx = Math.max(f.x + 24, Math.min(f.x + .72 * L, 390 + (cx - 460) * L / 760)); return [hx, svg("path", { d: `M${cx} ${y}L${hx} ${215 + (top ? -1 : 1) * 38}`, class: "lead" })]; };
    const slot = (q, b, ...kids) => {
      const label = (q.over ? `No hardpoint left for ${q.weapon}` : `Size ${q.size} hardpoint${q.extra ? ", extra" : ""}: ${q.weapon ? `${q.n > 1 ? q.n + "x " : ""}${q.weapon}${q.joined ? ", on joined hardpoints" : ""}` : "empty"}`) + (many() ? `, battery ${b}` : "") + (q.weapon ? "" : ". Add a weapon");
      const e = aim(q.weapon ? null : () => { shownSize = data.parts.letters.indexOf(q.size) - 1; addTo = b; if (shownKind === "split") shownKind = "standard"; }, "Weaponry", label); e.setAttribute("class", "slot" + (q.over ? " over" : "") + (q.extra ? " extra" : "") + (q.weapon ? " full" : "") + (b > 1 ? " second" : "")); e.append(svg("title"), ...kids); e.firstChild.textContent = label; g.append(e);
    };
    const short = n => n.replace(" (military)", " mil.").replace(" (split)", ""), all = b => [...b.points, ...b.over.map(q => ({ ...q, over: true }))];
    if (!many()) {                                   /* a box for each hardpoint, with its weapon's name */
      const list = all(rooms[0]), half = Math.ceil(list.length / 2), gap = 636 / half, w = Math.min(136, gap - 8);
      list.forEach((q, i) => {
        const top = i % 2 === 0, row = top ? half : list.length - half, cx = 460 + ((i >> 1) - (row - 1) / 2) * gap, y = top ? 28 : 402, [hx, line] = lead(cx, y + (top ? 18 : -18), top), n = q.weapon ? (q.n > 1 ? `${q.n}x ` : "") + short(q.weapon) : "+ Add";
        slot(q, 1, line, svg("circle", { cx: hx, cy: 215 + (top ? -1 : 1) * 38, r: 4.5, class: "point" }), svg("rect", { x: cx - w / 2, y: y - 18, width: w, height: 36, rx: 4 }), text(cx, y - 2, n, { "text-anchor": "middle", ...(7 * n.length > w - 8 ? { textLength: w - 8, lengthAdjust: "spacingAndGlyphs" } : {}) }),
          text(cx, y + 12, q.over ? "no hardpoint" : `size ${q.size}${q.extra ? ", extra" : ""}${q.joined ? ", joined" : ""}`, { "text-anchor": "middle", class: "small" }));
      });
    } else rooms.forEach((b, k) => {                 /* a circle for each hardpoint, with its size, and the weapons beside each battery's name */
      const top = !k, list = all(b), wide = top ? 636 : 312, mid = top ? 460 : k === 1 ? 300 : 620, gap = Math.min(52, wide / list.length), y = top ? 44 : 384;
      const sum = Object.entries(d.guns.filter(q => q.battery === k + 1 && !weaponOf(q.weapon).turret).reduce((o, q) => ({ ...o, [q.weapon]: (o[q.weapon] || 0) + 1 }), {})).map(([n, c]) => `${c}x ${short(n)}`).join(", ") || "empty", words = `Battery ${k + 1}: ${sum}`, most = Math.floor(wide / 6.6);
      list.forEach((q, i) => { const cx = mid + (i - (list.length - 1) / 2) * gap; slot(q, k + 1, lead(cx, y, top)[1], svg("circle", { cx, cy: y, r: Math.min(16, gap / 2 - 2) }), text(cx, y + 5, q.over ? "!" : q.size, { "text-anchor": "middle" })); });
      g.append(text(mid, top ? 18 : 420, words.length > most ? words.slice(0, most - 1) + "…" : words, { "text-anchor": "middle", class: "val" }));
    });
    g.append(...labels);
    return g;
  }

  /* ---- the panels ---- */
  const stepper = (label, value, less, more, note, shown) => h("div.stepper", null, h("div", null, h("b", null, label), h("small", null, note)), h("button", { type: "button", disabled: !less, onclick: less || null, "aria-label": `${label} down` }, "−"), h("output", null, shown ?? fmt(value)), h("button", { type: "button", disabled: !more, onclick: more || null, "aria-label": `${label} up` }, "+"));
  const count = (key, label, note, top, step = 1) => h("label.amount", null, h("span", null, h("b", null, label), h("small", null, note)), (() => { const e = h("input", { type: "number", min: key === "other" ? -1000000 : 0, max: top, step, value: d[key], onchange: () => e.value !== "" && e.checkValidity() ? change(x => x[key] = +e.value)() : e.value = d[key] }); return e; })());
  const box = (key, label, cost, note) => h("label.pickone", null, h("input", { type: "checkbox", checked: d[key], onchange: e => change(x => x[key] = e.target.checked)() }), h("span", null, h("b", null, label), note ? h("small", null, note) : null), h("span.cost", null, extra(cost)));
  const tick = (key, note) => { const x = view.options.gear[key]; return x ? box(key, x.name, x.price, note || x.about) : null; };      /* nothing for a hull that cannot have it */
  const radio = (key, value, label, cost, note) => h("label.pickone", null, h("input", { type: "radio", name: "pick-" + key, checked: d[key] === value, onchange: () => change(x => x[key] = value)() }), h("span", null, h("b", null, label), h("small", null, note)), h("span.cost", null, cost));
  const each = (key, label, note, top = 999) => count(key, label, `${view.options.each[key] ? money(view.options.each[key]) + " each." : "No price yet."}${note ? " " + note : ""}`, top);
  const level = (key, label, note, prices) => stepper(label, d[key], d[key] ? change(x => x[key]--) : null, d[key] < prices.length - 1 ? change(x => x[key]++) : null, `${note}${d[key] ? ` Level ${d[key]} costs ${money(prices[d[key]])}.` : ""}${d[key] < prices.length - 1 ? ` Next level ${extra(prices[d[key] + 1] - prices[d[key]])}.` : ""}`);
  const does = w => {
    const reach = w.reach ? `, reaches ${fmt(w.reach)} km` : "", left = w.shots && !w.salvo ? `, ${w.shots} shot${w.shots === 1 ? "" : "s"} a battle` : "", slow = w.recharge ? `, ${w.recharge} round to recharge` : "", place = w.turret || w.points === 1 ? "" : w.points ? `, ${w.points} hardpoints` : ", no hardpoint, one to a ship";
    if (w.turret) return "Shoots only at missiles and torpedoes, three times a round. Takes no hardpoint.";
    if (w.salvo) return `${w.salvo > 1 ? `${w.salvo} missiles at once, ${fmt(w.damage)} ${w.type} each` : `One warhead of ${fmt(w.damage)} ${w.type}`}, ${w.shots} launches a battle${reach}${slow}`;
    if (w.fires === "Rocket") return "Fires one rocket a round. Fast and hard to shoot down. Buy rockets below.";
    if (w.fires) return `Fires one siege missile or parasite a round. ${w.split} fit on a hardpoint. Buy those below.`;
    if (w.launcher) return "Fires one missile, rocket or parasite a round. Buy those below.";
    if (w.effect) return `${w.effect[0].toUpperCase() + w.effect.slice(1)}, Intensity ${fmt(w.intensity)}, −1 per ${fmt(w.km)} km${reach}${left}${place}`;
    return `${fmt(w.damage)} ${w.type}, ${w.rof} shot${w.rof === 1 ? "" : "s"}, −1 per ${fmt(w.km)} km${w.bonus ? `, ${signed(w.bonus)} to hit` : ""}${reach}${slow}${left}${w.strip ? ", double effect on power fields" : ""}${place}`;
  };
  const panels = {
    Hull: () => data.parts.hulls.map(x => radio("hull", x.name, x.name, money(x.price), `${x.cls} class, ${fmt(x.tons)} tons, ${fmt(x.dp)} DP, hardpoints ${x.sizes}, Move ${x.move}, Offense ${x.off}, Defense ${x.dfn}${x.engine ? `, ${x.engine} free maneuver SP` : ""}, cargo ${fmt(x.cargo)} tons, crew ${x.crew} to ${x.full}`)),
    Weaponry: () => {
      const p = data.parts, o = view.options, b = many() ? Math.min(addTo, o.batteries) : 0, share = b > 1 ? o.outside : 1, top = shownKind === "split" ? o.size - 2 : o.size, only = shownSize != null && shownSize <= top ? shownSize : top, sizes = []; for (let k = top; k >= -1; k--) sizes.push([String(k), `Size ${letter(k)}`]);
      const list = p.weapons.filter(w => w.turret ? o.turrets && shownKind === "standard" : w.size === only && (shownKind === "split" ? w.split > 1 && !w.launcher : (w.split === 1 || w.launcher) && w.military === (shownKind === "military")));
      const groups = [...new Map(d.guns.map(g => [g.weapon + "|" + g.battery, g])).values()], lance = d.guns.map(g => ({ ...g, more: weaponOf(g.weapon).lance })).filter(g => g.more), shared = lance.some(g => d.guns.some(q => q.battery === g.battery && q.weapon !== g.weapon));
      const less = (x, g, n) => { for (; n > 0; n--) x.guns.splice(x.guns.findLastIndex(q => q.weapon === g.weapon && q.battery === g.battery), 1); }, rooms = Array(o.batteries).fill(0).map((_, k) => [String(k + 1), k ? `Battery ${k + 1}` : "Battery 1, main"]);
      return [groups.length ? h("div", null, h("h3", null, "Fitted"), groups.map(g => { const w = weaponOf(g.weapon), n = group(g.weapon, g.battery), step = Math.min(n, n % w.split || w.split), full = w.turret ? n >= o.turrets : !w.points; return h("div.gun", null, h("b", null, `${n}x ${g.weapon}`),
          many() && !w.turret ? choose(String(g.battery), rooms, v => change(x => x.guns.forEach(q => { if (q.weapon === g.weapon && q.battery === g.battery) q.battery = +v; }))(), `Battery for ${g.weapon}`) : null,
          h("button", { type: "button", onclick: change(x => less(x, g, step)), "aria-label": `Fewer ${g.weapon}` }, "−"), h("button", { type: "button", disabled: full, onclick: change(x => { for (let k = 0; k < w.split; k++) x.guns.push({ weapon: g.weapon, battery: g.battery }); }), "aria-label": `More ${g.weapon}` }, "+")); }),
        shared || d.lance ? box("lance", "Laser Lance fires with the other guns", Math.max(0, ...lance.map(g => g.more)), "Otherwise it needs a battery of its own.") : null) : h("p.muted", null, "No weapons yet. Add one from the list."),
        many() ? h("p.muted", null, `In a round, only one battery can fire at each enemy. Weapons and extra hardpoints outside battery 1 cost ${o.outside === .5 ? "half" : pct(o.outside)}.`) : null,
        h("h3", null, "Add a weapon"), h("div.pick", null, choose(String(only), sizes, v => { shownSize = +v; draw(); }, "Size"), choose(shownKind, [["standard", "Standard"], ["military", "Military"], ...(o.size > 0 ? [["split", "Split hardpoint"]] : [])], v => { shownKind = v; shownSize = null; draw(); }, "Kind of weapon"), many() ? choose(String(b), rooms, v => { addTo = +v; draw(); }, "Add to battery") : null),
        shownKind === "split" ? h("p.muted", null, `Three guns on one size ${letter(only + 2)} hardpoint, for the price of one full-size gun. Each fires by itself.`) : shownKind === "military" ? h("p.muted", null, "A quarter more damage for 45% more money.") : null,
        list.map(w => { const at = w.turret && many() ? 1 : b, taken = w.turret ? d.guns.filter(g => g.weapon === w.name).length >= o.turrets : !w.points && d.guns.some(g => g.weapon === w.name); return h("div.arm", null, h("span", null, h("b", null, w.name), h("small", null, does(w))), h("span.cost", null, extra(w.price * w.split * (w.turret ? 1 : share))),
          h("button", { type: "button", disabled: taken, "aria-label": `Add ${w.name}`, onclick: change(x => { for (let k = 0; k < w.split; k++) x.guns.push({ weapon: w.name, battery: at }); }) }, w.split > 1 ? `Add ${w.split}` : "Add")); }),
        h("h3", null, "Extra hardpoints"), h("p.muted", null, "Two in all. Weapons for them are bought separately."),
        o.extra.map((q, k) => stepper(`Size ${q.letter}`, d.extra[k], d.extra[k] ? change(x => x.extra[k]--) : null, view.next.length ? change(x => x.extra[k]++) : null, view.next.length ? `Next one ${money(view.next[k])}.` : "No room for more.")),
        many() && d.extra.some(n => n) ? h("label.amount", null, h("span", null, h("b", null, "They join")), choose(String(d.extras_in), rooms, v => change(x => x.extras_in = +v)(), "Battery for extra hardpoints")) : null,
        h("h3", null, "Ammunition"), each("missiles", "Missiles aboard", p.weapons.some(w => w.fires) ? "Siege missiles, for a Siege Tube." : "For a Missile Tube."), each("rockets", "Rockets aboard", p.weapons.some(w => w.fires) ? "For a Rocket Tube. 15% of a missile's damage." : "A tenth of a missile's damage."), each("parasites", "Parasites aboard", "Disrupts instead of doing damage.")];
    },
    Armor: () => { const o = view.options; return [h("h3", null, "Armor"), o.armor.map((x, k) => radio("armor", k, x.name, extra(x.price), `DR ${x.dr}, PEN Defense ${fmt(x.pen)}`)), h("h3", null, "Power field"), o.shield.map((x, k) => radio("shield", k, k ? `Level ${k}` : "None", extra(x.price), x.field ? `Absorbs ${fmt(x.field)} points before armor` : "No power field")), tick("recharge"),
      h("h3", null, "Hull hardening"), o.hardening.map((x, k) => radio("hardening", k, k ? `Level ${k}` : "None", extra(x.price), k ? `${fmt(x.bp)} Buffer Points, ${x.share}% of DP` : "No Buffer Points")), o.gear.screen ? h("h3", null, "Against missiles") : null, tick("screen")]; },
    Engines: () => { const o = view.options, hull = hullOf(); return [h("p.muted", null, `The hull sets the limits: Move ${hull.move}, Offense ${hull.off}, Defense ${hull.dfn}. An upgrade gives maneuver success points every round without a roll${hull.engine ? `, on top of the ${hull.engine} this hull comes with` : ""}.`), h("h3", null, "Engine upgrade"), o.engine.map((x, k) => radio("engine", k, k ? `Level ${k}` : "None", extra(x), k ? `${k} more maneuver SP${k > 1 ? "s" : ""} every round` : "The hull's own engine")),
      h("h3", null, "Boosts"), tick("flywheel"), each("nitro", "Nitro charges", "One use, +4 to movement.", 99), each("fuel", "Extra fuel", "Each allows one more Hard Burn. A ship carries 10 fuel, one of it spent getting up to speed.", 99)]; },
    Equipment: () => { const o = view.options, e = h("input", { type: "text", maxLength: 500, value: d.notes, onchange: () => change(x => x.notes = e.value)() }); return [h("h3", null, "Electronics"), tick("suite", "Cuts range penalties by the sensor operator's level."), level("ecm", "ECM", "Harder to hit, for enemies whose sensor roll is lower. Can blind missiles.", o.ecm), level("jammer", "Jammer", "Takes 2 a level from enemy sensor rolls. A level 3 operator ignores it.", o.jammer), tick("stealth"), tick("drone"),
      h("p.muted", null, "The Sensor Suite and ECM each cost the sensor operator 8 REA a round. Other devices cost 5, and the stealth hull and drone cost none."),
      h("h3", null, "Protection from resisted attacks"), h("p.muted", null, "Each adds half the ship's DP to its Resistance against one kind."), tick("firewall", "Against computer viruses."), tick("slick", "Against tractor beams and harpoons."), tick("shielding", "Against EMP weapons and parasites."),
      h("h3", null, "Flares and decoys"), tick("canister"), each("flares", "Flares aboard", "Draws one missile away."), each("decoys", "Decoys aboard", "Takes a hit meant for the ship on 1 to 3 on 1d6."),
      h("h3", null, "Boarding"), tick("grappler"), tick("penetrator"), each("marines", "Marines aboard", "Adds 1 to the fight for the bridge, attacking or defending.", 99), tick("guard"), h("h3", null, "Power"), tick("capacitor"),
      h("h3", null, "Comfort and other costs"), box("lux", "Lux Styling", o.lux, `For all ${hullOf().full} crew. No effect in combat.`), count("other", "Other cost", "Anything the lists leave out", 100000000, "any"), h("label.amount", null, h("span", null, h("b", null, "Notes")), e)]; },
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
    const pts = 100 * (chance(test.results[row.after]) - .5), rate = view.options.rate, worth = Math.round(pts * rate / 50) * 50, cost = test.extra, name = d.name || "The new design";
    const first = Math.abs(pts) < 2 ? `${name} and ${test.base} are about even. The difference, ${pts.toFixed(1)} points, is within the noise.` : `${name} beats ${test.base} in ${(50 + pts).toFixed(1)}% of fights, ${Math.abs(pts).toFixed(1)} points ${pts > 0 ? "better" : "worse"} than even.`;
    const second = Math.abs(pts) < 2 ? `It costs ${more(cost)}.` : pts > 40 ? `It costs ${more(cost)}. So close to certain, more strength no longer shows, so a price cannot be read from this fight.` : `Upgrades for this class of hull cost about ${money(10 * rate)} for 10 points, so that is worth about ${money(worth)}. It costs ${more(cost)}.`;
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
    if (!data.parts) { box.replaceChildren(h("div.begin", null, h("h2", null, "Design a ship"), h("p", null, "The ships spreadsheet in use has the old rules and prices, which the designer no longer uses. You can still fight with its ships."), h("p", null, "Get the latest ships, load a newer spreadsheet, or choose “Use the original ships” on the set-up screen."))); return; }
    if (!view) {
      box.replaceChildren(h("div.begin", null, h("h2", null, "Design a ship"), h("p", null, "Start from a ship on the list, change one thing, and see what it does to its chance of winning. Or start from a bare hull."),
        h("div.starts", null, h("div", null, h("h3", null, "Copy a ship"), data.ships.map(s => h("button", { type: "button", onclick: () => open(s.name) }, h("b", null, s.name), h("small", null, `${s.hull}, ${money(s.price)}${s.design ? ", your design" : ""}`)))),
          h("div", null, h("h3", null, "Start from a hull"), data.parts.hulls.map(x => h("button", { type: "button", onclick: () => fresh(x.name) }, h("b", null, x.name), h("small", null, `${x.cls} class, hardpoints ${x.sizes}, ${money(x.price)}`))))))); return;
    }
    const s = view.ship, w = view.was, one = (t, k) => h("div", null, h("small", null, t), h("b", null, fmt(s[k])), w && w[k] !== s[k] ? h("i" + (s[k] > w[k] ? ".ok" : ".no"), null, ` ${s[k] > w[k] ? "+" : "−"}${fmt(Math.abs(s[k] - w[k]))}`) : null);
    const compare = choose(base || "", [["", "Nothing"], ...data.ships.map(x => [x.name, x.name])], guard(async v => { base = v || null; test = null; if (against === "@base" && !base) against = "@all"; await work({ design: { ...d, source: base || "" }, base }); }), "Compare with"), p = view.paste;
    if (against === "@base" && !base) against = "@all"; if (against[0] !== "@" && !shipOf(against)) against = base ? "@base" : "@all";
    box.replaceChildren(
      h("div.work", null, h("div.bar1", null, h("button", { type: "button", onclick: () => { view = d = null; test = null; draw(); } }, "◀ Start another"), drawSave()),
        h("div.panel.draw", null, outline(), h("div.stats", null, one("DP", "dp"), one("Minor wound at", "wound"), one("Buffer Points", "bp"), one("Power field", "field"), one("Armor DR", "dr"), one("PEN Defense", "pen"), one("Move limit", "move"), one("Offense limit", "off"), one("Defense limit", "dfn"), one("Free SPs", "engine")),
          s.problems.length ? h("p.warn", null, "Rules check: " + s.problems.join("; ") + ". You can still save it and fight with it.") : null, view.hints.map(t => h("p.muted", null, t))),
        h("div.two", null, h("div.panel", null, h("h2", null, "Price"), h("table", null, view.items.map(x => h("tr", null, h("td", null, x.text), h("td.n", null, money(x.cost)))), h("tr.sum", null, h("td", null, "Total"), h("td.n", null, money(s.price))))),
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
