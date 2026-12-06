// Live runs are off in this static build. Set to an API origin to turn them on.
const LIVE_API_BASE = "";

const $ = (id) => document.getElementById(id);
const STANCE = { would_sign_up: "would sign up", would_not: "would not sign up", undecided: "undecided" };
const STAGES = [
  ["queued", "Queued"], ["building_crowd", "Building the crowd"], ["crowd_reacting", "Crowd reacting"],
  ["checking_trust", "Checking trust"], ["finding_failures", "Finding failure modes"],
];
const prefersReduced = matchMedia("(prefers-reduced-motion: reduce)").matches;

// Small DOM helper. Always uses textContent, so run data can never inject markup.
const STANCE_ORDER = ["would_sign_up", "undecided", "would_not"];
function sortByStance(agents) {
  return [...agents].sort((a, b) => STANCE_ORDER.indexOf(a.stance) - STANCE_ORDER.indexOf(b.stance));
}

function el(tag, props = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "text") n.textContent = v;
    else if (k === "class") n.className = v;
    else n.setAttribute(k, v);
  }
  for (const kid of kids) if (kid) n.append(kid);
  return n;
}
const pct = (x) => Math.round(x * 100) + "%";
const scrollTo = (node) => node.scrollIntoView({ behavior: prefersReduced ? "auto" : "smooth", block: "start" });

function say(text) { $("status").replaceChildren(text ? el("div", { class: "msg", text }) : ""); }

// ---------- saved runs list ----------
async function loadCards() {
  const list = $("cards");
  try {
    const res = await fetch("runs/index.json");
    const runs = (await res.json()).runs || [];
    if (!runs.length) throw new Error("none");
    for (const r of runs) {
      const b = el("button", { class: "card", type: "button", "data-slug": r.slug },
        el("strong", { text: r.title }), el("span", { class: "muted", text: r.one_line }));
      b.addEventListener("click", () => { location.hash = "run=" + r.slug; });
      list.append(el("li", {}, b));
    }
  } catch {
    list.replaceChildren(el("li", { class: "panel", text: "Saved runs are being prepared." }));
  }
}

// ---------- dots ----------
function dotGrid(agents, id) {
  const g = el("div", { class: "grid", role: "group", "aria-label": "One dot per AI customer" });
  if (id) g.id = id;
  for (const a of agents) {
    const label = (a.name ? a.name + ": " : "Customer " + a.id + ": ") + (STANCE[a.stance] || a.stance);
    g.append(el("span", { class: "dot " + a.stance, role: "img", "aria-label": label, title: label }));
  }
  return g;
}

function legend(counts) {
  const ul = el("ul", { class: "legend" });
  for (const k of Object.keys(STANCE)) {
    ul.append(el("li", {}, el("span", { class: "dot " + k, "aria-hidden": "true" }), `${counts[k] || 0} ${STANCE[k]}`));
  }
  return ul;
}

// ---------- report ----------
function section(title, id) {
  const h = el("h2", { id, text: title, tabindex: "-1" });
  return el("section", { class: "sec", "aria-labelledby": id }, h);
}

function crowdSection(run) {
  const s = section("AI customers", "h-crowd");
  const c = run.crowd;
  s.append(el("p", { class: "muted", text: run.crowd_description || "" }),
    el("p", { class: "big", text: `${pct(c.share_sign_up)} would sign up` }),
    dotGrid(sortByStance(c.agents), "crowd-grid"), legend(c.counts),
    el("h3", { text: "Top objections" }));
  for (const o of run.objections || []) {
    s.append(el("blockquote", {}, el("p", { text: o.quote }), el("footer", { text: "— " + o.agent })));
  }
  return s;
}

function trustSection(t) {
  const s = section("Can we trust it?", "h-trust");
  s.append(el("p", {}, el("span", { class: "chip", text: "Grade " + t.grade, "aria-label": "Grade " + t.grade })),
    el("p", { text: t.meaning }),
    el("p", { text: `Graded on ${t.n_cases} past startups with known outcomes.` }));
  if (t.auc != null) {
    const ci = Array.isArray(t.auc_ci) ? ` (interval ${t.auc_ci[0].toFixed(2)} to ${t.auc_ci[1].toFixed(2)})` : "";
    s.append(el("p", { text: `AUC: ${t.auc.toFixed(2)}${ci}. 0.50 is a coin flip, 1.00 is perfect.` }));
  }
  s.append(el("p", { text: t.herd_index == null
    ? "Herding index: Not enough interaction to measure."
    : `Herding index: ${t.herd_index.toFixed(2)}. How much the crowd copies each other. Higher means be more careful.` }));
  if (t.stale) s.append(el("div", { class: "warn", role: "note", text: "Warning: this check may be out of date. " + (t.stale_reason || "") }));
  if (t.grade === "D" || t.grade === "F") s.append(el("p", { class: "warn strong", text: "This is not a forecast. Ask real people." }));
  return s;
}

function segmentSection(sg) {
  const s = section(sg.title || "By segment", "h-seg");
  const tb = el("tbody");
  for (const r of sg.rows) {
    tb.append(el("tr", {}, el("th", { scope: "row", text: r.segment }),
      el("td", { text: `${r.sign_up} of ${r.total}` }), el("td", { text: r.price })));
  }
  s.append(el("table", { class: "seg" },
    el("thead", {}, el("tr", {}, el("th", { scope: "col", text: "Segment" }),
      el("th", { scope: "col", text: "Would sign up" }), el("th", { scope: "col", text: "What they said about price" }))), tb));
  if (sg.takeaway) s.append(el("p", { class: "strong", text: sg.takeaway }));
  if (sg.note) s.append(el("p", { class: "muted", text: sg.note }));
  return s;
}

function pitchBlock(text) {
  const p = el("p", { class: "muted pitch", text });
  if (text.length <= 700) return p;
  return el("details", { class: "pitch-more" }, el("summary", { text: "The full pitch, as given to the simulation" }), p);
}

function failSection(pm) {
  const s = section("Why it fails", "h-fail");
  if (!pm.failure_modes.length && !pm.fix) {
    s.append(el("p", { text: "No pre-mortem was run for this simulation: it tests who would pay, not how to fix the idea." }));
    return s;
  }
  const ol = el("ol");
  for (const f of [...pm.failure_modes].sort((a, b) => a.rank - b.rank)) {
    ol.append(el("li", {}, el("strong", { text: f.title }), el("p", { text: f.why }),
      el("p", { text: "Cheapest real-world test: " + f.cheapest_test })));
  }
  s.append(ol, el("h3", { text: "The fix we tried" }));
  const fx = pm.fix;
  if (!fx) { s.append(el("p", { text: "No fix was tried for this run." })); return s; }
  const side = (label, part) => el("div", {}, el("h4", { text: `${label}: ${pct(part.share_sign_up)} would sign up` }), dotGrid(part.agents));
  s.append(el("p", { text: fx.description }),
    el("div", { class: "compare" }, side("Before", fx.before), side("After", fx.after)),
    el("p", { text: `Gain ${fx.gain >= 0 ? "+" : ""}${fx.gain.toFixed(2)} against a noise margin of ${fx.noise_margin.toFixed(2)}.` }),
    el("p", {}, el("span", { class: "badge" + (fx.adopted ? "" : " no"), text: fx.adopted ? "Adopted" : "Rejected" }), " " + fx.reason));
  if (Array.isArray(pm.tried) && pm.tried.length > 1) {
    const ul = el("ul", { class: "tried" });
    for (const t of pm.tried) {
      const res = t.error ? "could not be tested"
        : `${t.would_sign_up} of ${t.total} would sign up, gain ${t.gain >= 0 ? "+" : ""}${t.gain.toFixed(2)}`;
      ul.append(el("li", {},
        el("span", { class: "badge" + (t.adopted ? "" : " no"), text: t.adopted ? "Adopted" : "Rejected" }),
        ` Round ${t.round}: ${t.label}. ${res}.`));
    }
    s.append(el("h3", { text: "Every fix tried" }), ul,
      el("p", { class: "muted", text: `A fix is adopted only if its gain beats the noise margin of ${fx.noise_margin.toFixed(2)}. Round 2 starts from the adopted fix, if any.` }));
  }
  return s;
}

function renderRun(run) {
  const r = $("report");
  const st = run.settings || {};
  r.replaceChildren(
    el("h2", { text: run.title, class: "big" }),
    pitchBlock(run.pitch),
    crowdSection(run), ...(run.segments ? [segmentSection(run.segments)] : []),
    trustSection(run.trust), failSection(run.premortem),
    el("footer", { class: "sec" },
      el("p", { text: "A simulation is not real customers. Use the tests above with real people." }),
      el("p", { class: "muted", text: run.data_flow_note }),
      el("p", { class: "muted", text: `Model: ${st.model}. Agents: ${st.agents}. Rounds: ${st.rounds}.` }),
      el("p", { text: "Source code (AGPL-3.0): https://github.com/b5x0/launch-rehearsal-demo" })));
  r.hidden = false;
  scrollTo(r);
}

async function openSaved(slug) {
  if (!/^[\w-]+$/.test(slug)) return;
  try {
    const res = await fetch(`runs/${slug}.json`);
    if (!res.ok) throw new Error();
    renderRun(await res.json());
  } catch {
    say("That saved run could not be loaded. Pick another one below.");
  }
}

// ---------- live runs (off unless LIVE_API_BASE is set) ----------
function showProgress(status) {
  const idx = STAGES.findIndex(([k]) => k === status);
  const ol = el("ol", { class: "steps" });
  STAGES.forEach(([, label], i) => ol.append(el("li", { class: i < idx ? "done" : i === idx ? "now" : "", text: label })));
  $("status").replaceChildren(el("div", { class: "msg" }, el("p", { text: "Rehearsal in progress." }), ol));
}

function showFailure(msg) {
  const again = el("button", { class: "btn secondary", type: "button", text: "Open a saved run instead" });
  again.addEventListener("click", () => scrollTo($("cards-section")));
  $("status").replaceChildren(el("div", { class: "msg" }, el("p", { text: msg || "Something went wrong." }), again));
}

async function liveRun(pitch) {
  const btn = $("pitch-form").querySelector("button");
  btn.disabled = true;
  try {
    showProgress("queued");
    const start = await fetch(`${LIVE_API_BASE}/api/demo/run`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ pitch }),
    });
    if (!start.ok) throw new Error("The server did not accept the idea.");
    const { job_id } = await start.json();
    for (;;) {
      await new Promise((r) => setTimeout(r, 2000));
      const job = await (await fetch(`${LIVE_API_BASE}/api/demo/job/${encodeURIComponent(job_id)}`)).json();
      if (job.status === "failed") throw new Error(job.error || "The run failed.");
      if (job.status === "done") { say("Done."); renderRun(job.result); return; }
      showProgress(job.status);
    }
  } catch (e) {
    showFailure(e && e.message ? e.message : "The run could not be completed.");
  } finally {
    btn.disabled = false;
  }
}

// ---------- wiring ----------
const pitchBox = $("pitch");
pitchBox.addEventListener("input", () => { $("counter").textContent = `${pitchBox.value.length} / 600`; });

$("pitch-form").addEventListener("submit", (e) => {
  e.preventDefault();
  if (!LIVE_API_BASE) {
    say("Live runs are off for this demo. Open one of the saved runs below — they are real simulations.");
    scrollTo($("cards-section"));
    return;
  }
  const pitch = pitchBox.value.trim();
  if (!pitch) { say("Please describe your idea first."); return; }
  liveRun(pitch);
});

function route() {
  const m = location.hash.match(/^#run=([\w-]+)$/);
  if (m) openSaved(m[1]);
  else $("report").hidden = true;
}
addEventListener("hashchange", route);
loadCards();
route();
