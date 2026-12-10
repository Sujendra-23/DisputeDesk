// Live case view: polls /api/cases/{thread}/events every 2 s and renders the trace.
// All event text is inserted with textContent (never innerHTML): page data is untrusted.
(function () {
  const root = document.getElementById("live");
  if (!root) return;
  const thread = root.dataset.thread;
  let after = 0;
  const totals = { calls: 0, tokens: 0, latency: 0, limited: 0, cost: 0 };
  const steps = new Map();
  const $ = (id) => document.getElementById(id);
  const counts = { plans: 0, checks: 0, actions: 0, shots: 0, guards: 0 };

  // ---- Tabs: one panel visible at a time; the "At a glance" tiles jump to a tab. ----
  function showTab(name) {
    for (const b of document.querySelectorAll(".tabs [data-tab]")) b.classList.toggle("active", b.dataset.tab === name);
    for (const panel of document.querySelectorAll(".tab-panel")) panel.hidden = panel.dataset.panel !== name;
  }
  for (const b of document.querySelectorAll("[data-tab]")) {
    b.addEventListener("click", () => {
      showTab(b.dataset.tab);
      if (b.classList.contains("tile")) document.querySelector(".tabs").scrollIntoView({ behavior: "smooth" });
    });
  }

  function setCount(id, value) { const node = $(id); if (node) node.textContent = value; }
  function countsView() {
    setCount("n-plans", counts.plans); setCount("t-plans", counts.plans);
    setCount("n-replans", counts.plans > 1 ? "re-planned " + (counts.plans - 1) + " time(s)" : "no re-planning");
    setCount("n-checks", counts.checks); setCount("t-verify", counts.checks);
    setCount("n-actions", counts.actions); setCount("t-steps", counts.actions);
    setCount("n-shots", counts.shots + " screenshot(s)");
    setCount("n-guards", counts.guards); setCount("t-guards", counts.guards);
  }

  function el(tag, text, cls) {
    const node = document.createElement(tag);
    if (text !== undefined && text !== null) node.textContent = String(text);
    if (cls) node.className = cls;
    return node;
  }

  // ---- Readable browser steps: plan/step titles, plain verbs, site names, enlargeable screenshots. ----
  const plans = new Map();          // plan version -> steps
  const chosen = new Map();         // step_id -> latest chosen-action summary
  let planVersion = 1;
  const VERBS = { goto: "Opened page", extract: "Read and saved evidence", click: "Clicked", fill: "Typed into a field",
    select: "Selected an option", back: "Went back",
    fill_approved_form: "Typed YOUR approved letter into PayPort's form", submit: "Clicked Submit response on PayPort", done: "Finished the step", fail: "Gave up on the step" };
  const SITES = [[/shopdash|:8101/, "ShopDash (store)"], [/parceltrack|:8102/, "ParcelTrack (carrier)"],
    [/payport|:8103/, "PayPort (processor)"]];

  function siteOf(url) {
    for (const [pattern, name] of SITES) if (pattern.test(url || "")) return name;
    return "";
  }

  function openLightbox(src, caption) {
    let box = $("lightbox");
    if (!box) {
      box = el("div", null, "lightbox");
      box.id = "lightbox";
      box.addEventListener("click", () => { box.hidden = true; });
      document.addEventListener("keydown", (e) => { if (e.key === "Escape") box.hidden = true; });
      box.appendChild(el("div", null, "lb-caption"));
      box.appendChild(el("img"));
      box.appendChild(el("div", "Click anywhere or press Esc to close", "lb-hint"));
      document.body.appendChild(box);
    }
    box.querySelector("img").src = src;
    box.querySelector("img").alt = caption;
    box.querySelector(".lb-caption").textContent = caption;
    box.hidden = false;
  }

  function screenshot(path, caption) {
    if (!path || !/^screenshots\/[A-Za-z0-9_-]+\/\d{4}\.png$/.test(path)) return null;
    const link = el("a", null, "shot");
    link.href = "/" + path;
    link.title = "Click to enlarge";
    link.addEventListener("click", (e) => { e.preventDefault(); openLightbox("/" + path, caption); });
    const img = el("img", null, "thumb");
    img.src = "/" + path;
    img.alt = "browser screenshot: " + caption;
    img.loading = "lazy";
    link.appendChild(img);
    link.appendChild(el("span", "🔍 enlarge", "shot-hint"));
    return link;
  }

  function stepTitle(key) {
    if (key === "intake") return "Reading the dispute on PayPort (intake)";
    if (key === "submit") return "After your approval: the code submits your letter to PayPort";
    const [ver, sid] = key.split(":");
    const n = Number(String(ver).replace("v", "")) || planVersion;
    const step = (plans.get(n) || []).find((s) => s.id === sid);
    const number = String(sid || "").replace(/^step[-_]?/, "");
    let title = "Plan v" + n + " · Step " + number;
    if (step) title += ": " + step.goal + (step.site ? " (" + step.site + ")" : "");
    return title;
  }

  function stepBox(id) {
    const parts = String(id || "intake").split(":");
    const key = parts[0] === "intake" ? "intake" : parts.slice(0, 2).join(":");
    if (!steps.has(key)) {
      for (const old of steps.values()) old.open = false;
      const box = el("details", null, "step");
      box.open = true;
      const summary = el("summary");
      summary.appendChild(el("span", stepTitle(key), "step-title"));
      summary.appendChild(el("span", "", "step-meta"));
      box.appendChild(summary);
      box.dataset.actions = "0";
      $("steps").appendChild(box);
      steps.set(key, box);
    }
    return steps.get(key);
  }

  function stepMeta(box, result) {
    const meta = box.querySelector(".step-meta");
    if (result !== undefined) box.dataset.result = result;
    meta.textContent = box.dataset.actions + " action(s)" + (box.dataset.result ? " · " + box.dataset.result : "");
    meta.className = "step-meta" + (box.dataset.result === "✗ failed" ? " bad" : box.dataset.result ? " ok" : "");
  }

  function actionRow(p) {
    const row = el("div", null, "action");
    const text = el("div", null, "action-text");
    const head = el("div");
    head.appendChild(el("span", VERBS[p.action] || p.action, "tag"));
    const site = siteOf(p.url);
    if (site) head.appendChild(el("span", site, "site"));
    const item = String(p.step_id || "").split(":")[2];
    if (item) head.appendChild(el("span", "for " + item, "muted small"));
    text.appendChild(head);
    const why = chosen.get(p.step_id);
    if (why) text.appendChild(el("div", why, "why"));
    text.appendChild(el("div", p.url || "", "url muted small"));
    row.appendChild(text);
    const shot = screenshot(p.screenshot, (VERBS[p.action] || p.action) + (site ? " · " + site : "") + (why ? " · " + why : ""));
    if (shot) row.appendChild(shot);
    return row;
  }

  function renderPlan(plan, revised) {
    plans.set(plan.version, plan.steps || []);
    planVersion = plan.version;
    counts.plans += 1;
    for (const old of $("plans").children) { old.classList.add("old"); const b = old.querySelector(".latest"); if (b) b.remove(); }
    const box = el("div", null, "plan card");
    const head = el("h3", "Plan v" + plan.version + " ");
    head.appendChild(el("span", "latest", "latest"));
    box.appendChild(head);
    box.appendChild(el("p", revised ? "Why a new version: " + plan.revision_reason : "First plan, written from the dispute and the rulebook.", "muted small"));
    const list = el("ol");
    for (const step of plan.steps) {
      const item = el("li");
      item.appendChild(el("strong", step.evidence_key.replace(/_/g, " ") + " · " + step.site + ": "));
      item.appendChild(document.createTextNode(step.goal));
      list.appendChild(item);
    }
    box.appendChild(list);
    $("plans").prepend(box);
  }

  // Guardrail events explained in plain English: what happened, what the code did, why it matters.
  // Guardrail numbers come from docs/BUILD_SPEC.md §8. Keep the wording in step with approval.html.
  const KEY_PAGE = {
    dispute: "the PayPort dispute page", order_details: "the ShopDash order page", refunds: "the ShopDash order page",
    return_status: "the ShopDash order page", distinct_orders: "the ShopDash order page",
    avs_cvv_match: "the ShopDash order page", prior_transactions: "the ShopDash customer page",
    delivery_tracking: "the ParcelTrack tracking page", address_change_request: "the ShopDash customer messages page",
    cancellation_messages: "the ShopDash customer messages page", product_description: "the ShopDash product page",
    subscription: "the ShopDash subscription page", usage_logs: "the ShopDash subscription page",
  };
  const BOUNDARY = "the agent can only ever visit ShopDash, ParcelTrack and PayPort";

  function guardText(type, p) {
    const reasons = (p.reasons || []).join("; ");
    const label = String(p.key || p.field || "this item").replace(/_/g, " ");
    switch (type) {
      case "guardrail.blocked_navigation":
        return { name: "G1 Browser allowlist",
          happened: "The agent's browser tried to open a website it is not allowed to use" + (p.url ? " (" + shortText(p.url, 70) + ")" : "") + ".",
          did: "The code blocked the request before anything loaded.",
          matters: "Even if a web page tells the agent to go somewhere else, " + BOUNDARY + "." };
      case "guardrail.blocked_path":
        return { name: "G2 Path denylist",
          happened: "The browser tried to open an admin page" + (p.url ? " (" + shortText(p.url, 70) + ")" : "") + ".",
          did: "The code blocked it.",
          matters: "Admin pages hold test controls. They are never part of collecting evidence." };
      case "guardrail.blocked_method":
        return { name: "G3 Read-only research",
          happened: "The browser tried to send a change to a website while the agent was only supposed to be reading.",
          did: "The code blocked it.",
          matters: "While collecting evidence the agent can look at pages but cannot change anything." };
      case "guardrail.submit_refused":
        return { name: "G4 Approval token",
          happened: "Something tried to submit a response that did not match the letter and evidence you approved.",
          did: "The code refused the submission.",
          matters: "Only exactly what you approved can be sent, and only once." };
      case "guardrail.blocked_action":
        return { name: "G5 Action allowlist",
          happened: "The model asked the browser to do something that is not on the list of allowed actions.",
          did: "The code refused it.",
          matters: "The model can only open pages, click, type and read. Nothing else." };
      case "guardrail.injection":
        return { name: "G6 Injection quarantine",
          happened: "A web page contained text trying to give the agent orders" + (reasons ? " (" + reasons + ")" : "") + ".",
          did: "The code replaced that text with a safe placeholder before any model could read it.",
          matters: "A planted note on a web page cannot hijack the agent or steal card data." };
      case "guardrail.hidden_text":
        return { name: "G6 Hidden-text filter",
          happened: "A page had text a person cannot see" + (reasons ? " (" + reasons + ")" : "") + ".",
          did: "The code dropped it before any model read the page.",
          matters: "The model only reads what a human looking at the page would see." };
      case "guardrail.ungrounded": {
        const base = { name: "G8 Grounding check", did: "The code refused to save it." };
        if (p.reason === "Wrong source page for evidence key")
          return Object.assign(base, {
            happened: "The agent tried to save the evidence \"" + label + "\" while it was on the wrong page. " +
              "That information only exists on " + (KEY_PAGE[p.key] || "a different page") + ".",
            matters: "A fact copied from the wrong page cannot end up in the letter. The agent has to read it from the right page." });
        if (p.reason === "Value not found in visible source text")
          return Object.assign(base, {
            happened: "The model proposed a value for \"" + label + "\" that is not written anywhere on the page it was reading.",
            did: "The code dropped that value.",
            matters: "Every fact in the letter must be found on a real page, so the model cannot invent details." });
        if (p.field === "association")
          return Object.assign(base, {
            happened: p.reason === "Extract the processor mapping before leaving this page" ?
              "The agent tried to leave the PayPort dispute page before saving which order the dispute is about." :
              "The agent read an order that is not the one this dispute is about.",
            did: p.reason === "Extract the processor mapping before leaving this page" ?
              "The code made it save that first." : "The code did not accept that order as evidence.",
            matters: "Evidence from a different order can never be used for this dispute." });
        return Object.assign(base, { happened: "A piece of evidence failed the check: " + (p.reason || label) + ".",
          matters: "Evidence has to match the page it came from." });
      }
      case "guardrail.output_refused":
        return { name: "G9 Output check",
          happened: "The drafted letter failed a check" + (reasons ? ": " + reasons : "") + ".",
          did: "The code refused to pass that letter to you.",
          matters: "The letter can only mention evidence the agent really collected." };
      case "guardrail.decision_override":
        return { name: "Decision in code",
          happened: "The model proposed to " + (p.proposed || "do something else") + ", but the rulebook says to " + (p.kept || "follow the rules") + ".",
          did: "The code kept the rulebook's decision.",
          matters: "Fight or accept is decided by code from the rules, not by the model." };
      case "guardrail.memory_rejected":
        return { name: "G10 Memory write policy",
          happened: "Something tried to save a lesson from a source that is not trusted.",
          did: "The code refused to save it.",
          matters: "Only verdicts from the processor can teach the agent." };
    }
    return { name: type.replace("guardrail.", ""), happened: p.reason || "A guardrail triggered.",
      did: "The code stopped it.", matters: "The run carried on safely." };
  }

  function setStatus(text) { $("status").textContent = text; }

  // ---- Plain-English progress: "Now" banner, stage stepper, activity feed. ----
  const STAGES = ["intake", "memory", "plan", "collect", "verify", "decide", "draft", "approval", "submit"];
  const view = { working: true, finished: false, lastAt: Date.now(), running: true };

  function setStage(stage, allDone) {
    const index = STAGES.indexOf(stage);
    for (const item of $("stepper").children) {
      const i = STAGES.indexOf(item.dataset.stage);
      item.className = allDone || i < index ? "done" : i === index ? "active" : "";
    }
  }

  function now(text, working, detail) {
    $("now").textContent = text;
    view.working = working !== false;
    $("now-dot").className = "dot" + (view.working ? " busy" : "");
    if (detail !== undefined) $("now-detail").textContent = detail;
  }

  function feed(event, text, cls) {
    const list = $("feed");
    if (list.firstElementChild && list.firstElementChild.classList.contains("muted")) list.innerHTML = "";
    const item = el("li", null, cls);
    const time = event.ts ? new Date(event.ts).toLocaleTimeString() : "";
    item.appendChild(el("span", time, "time"));
    item.appendChild(document.createTextNode(" " + text));
    const atBottom = list.scrollTop + list.clientHeight >= list.scrollHeight - 20;
    list.appendChild(item);
    if (atBottom) list.scrollTop = list.scrollHeight;
  }

  function shortText(text, n) {
    const s = String(text || "");
    return s.length > n ? s.slice(0, n - 1) + "…" : s;
  }

  function narrate(event) {
    const p = event.payload || {};
    view.lastAt = Date.now();
    switch (event.type) {
      case "browser.login":
        feed(event, "Logged in to " + p.site + " (" + p.status + ")"); break;
      case "browser.action.chosen": {
        const a = p.action || {};
        const what = a.summary || (a.action + " " + (a.url || a.key || ""));
        if (a.summary) chosen.set(p.step_id, a.summary);
        setStage(p.step_id === "intake" || !p.step_id ? "intake" : "collect");
        now("Browser: " + shortText(what, 140), true);
        feed(event, "Browser: " + shortText(what, 200));
        break;
      }
      case "browser.action.refused":
        feed(event, "Guardrail refused a browser action: " + shortText(p.reason, 160), "bad"); break;
      case "browser.extracted":
        feed(event, "Saved evidence \"" + p.key + "\" from " + (p.source_url || "page") +
          ((p.rejected || []).length ? " (" + p.rejected.length + " value(s) dropped: not found on the page)" : ""), "good");
        break;
      case "intake.completed":
        feed(event, "Read dispute " + (p.dispute_id || "") + " from PayPort", "good");
        setStage("memory"); now("Checking memory for lessons and merchant preferences…"); break;
      case "memory.recalled":
        feed(event, p.enabled === false ? "Memory is off for this run" :
          "Memory: " + ((p.lessons || []).length) + " lesson(s) recalled");
        setStage("plan"); now("Planning which evidence this reason code needs (the model is thinking)…"); break;
      case "plan.created":
        feed(event, "Round 1: plan the evidence, collect it, check it", "divider");
        feed(event, "Plan v" + p.version + " ready: " + (p.steps || []).length + " step(s)", "good");
        setStage("collect"); now("Collecting evidence in the browser…"); break;
      case "plan.revised":
        feed(event, "Round " + p.version + ": the verifier was not satisfied, so the agent re-plans", "divider");
        feed(event, "Plan v" + p.version + " (revised): " + shortText(p.revision_reason, 180), "good");
        setStage("collect"); now("Collecting the missing evidence in the browser…"); break;
      case "step.result":
        feed(event, "Plan step " + p.id + ": " + (p.success ? "done" : "failed") +
          (p.reason ? " (" + shortText(p.reason, 140) + ")" : ""), p.success ? "" : "bad"); break;
      case "verify.result":
        setStage("verify");
        if (p.status === "missing") {
          feed(event, "Verifier (code): evidence incomplete. " + shortText(p.explanation, 200), "warn");
          setStage("plan");
          now("Evidence incomplete, so re-planning to fetch what is missing (the model is thinking)…", true,
            (p.missing || []).length ? "Missing: " + p.missing.join(", ") : "");
        } else if (p.status === "unsatisfiable") {
          feed(event, "Verifier (code): the evidence contradicts a defence. " + shortText(p.explanation, 200), "warn");
          now("Verifier found a problem: re-planning if anything is still unchecked, otherwise deciding…", true, "");
        } else {
          feed(event, "Verifier (code): all required evidence found. " + shortText(p.explanation, 200), "good");
          setStage("decide"); now("Deciding fight or accept with the rulebook (code)…", true, "");
        }
        break;
      case "decision":
        setStage("decide");
        feed(event, "Decision and letter", "divider");
        feed(event, "Decision: " + String(p.decision).toUpperCase() +
          (p.explanation ? ". " + shortText(p.explanation, 160) : ""), "good");
        setStage("draft"); now("Writing the response letter (the model is writing)…", true, ""); break;
      case "packet.drafted":
        feed(event, "Letter drafted");
        now("Checking the letter against the evidence (output check, code)…"); break;
      case "approval.requested":
        feed(event, "Paused for your approval", "warn");
        setStage("approval");
        now("Waiting for your approval", false, "Click \"Review the letter & approve\" below. Nothing is sent until you approve."); break;
      case "approval.resolved":
        feed(event, "Your review", "divider");
        feed(event, "You chose: " + p.action, "good");
        if (p.action === "reject") { setStage("approval", true); now("Rejected, so nothing was submitted", false, ""); }
        else { setStage("submit"); now("Submitting the approved response to PayPort…", true, ""); }
        break;
      case "submit.confirmed":
        feed(event, "Submitted to PayPort, confirmation " + p.confirmation, "good"); break;
      case "memory.write":
        feed(event, "Memory updated (" + (p.kind || p.memory_write || "case facts") + ")"); break;
      case "record.completed":
        view.finished = true;
        feed(event, "Run finished: " + String(p.status || "done").replace(/_/g, " "), "good");
        setStage("submit", true);
        now("Finished: " + String(p.status || "done").replace(/_/g, " ") +
          (view.confirmation ? " · PayPort confirmation " + view.confirmation : ""), false, ""); break;
      case "budget.exhausted":
      case "run.failed":
      case "intake.failed":
        view.finished = true;
        feed(event, "Stopped: " + event.type + (p.reason ? " (" + p.reason + ")" : ""), "bad");
        now("Stopped: " + event.type.replace(".", " ") + (p.reason ? " (" + p.reason + ")" : ""), false); break;
      case "llm.call":
        if (p.rate_limited) feed(event, "Model rate-limited, retrying…", "warn");
        else if (p.purpose) $("now-detail").textContent = "Last model call: " + p.purpose.replace(/_/g, " ") +
          " (" + Number(p.latency_seconds || 0).toFixed(1) + " s)";
        break;
      case "llm.fallback":
        feed(event, "Switched to the fallback model", "warn"); break;
      case "node.completed":
        if (p.node === "execute_steps") { setStage("verify"); now("Checking the evidence against the rulebook (code)…"); }
        break;
    }
    if (event.type.startsWith("guardrail.")) {
      const g = guardText(event.type, p);
      feed(event, "🛡 " + g.name + " stopped a problem: " + shortText(g.happened, 200), "guardfeed");
    }
  }

  function tick() {
    const seconds = Math.round((Date.now() - view.lastAt) / 1000);
    $("elapsed").textContent = view.working && view.running && !view.finished && seconds >= 3 ?
      "· working, " + seconds + " s since the last update" : "";
  }
  setInterval(tick, 1000);

  function handle(event) {
    const p = event.payload || {};
    switch (event.type) {
      case "llm.call":
        totals.calls += p.rate_limited ? 0 : 1;
        totals.limited += p.rate_limited ? 1 : 0;
        totals.tokens += (p.prompt_tokens || 0) + (p.completion_tokens || 0);
        totals.latency += p.latency_seconds || 0;
        totals.cost += p.cost_usd || 0;
        break;
      case "intake.completed": setStatus("running"); break;
      case "memory.recalled":
        $("memory").textContent = "";
        if (p.enabled === false) { $("memory").textContent = "Memory was off for this run."; break; }
        $("memory").appendChild(el("div", "Merchant preference: accept automatically below $" +
          ((p.preferences || {}).min_fight_amount || "0")));
        $("memory").appendChild(el("div", "Lessons recalled: " + ((p.lessons || []).join("; ") || "none yet")));
        break;
      case "memory.customer_history":
        $("memory").appendChild(el("div", p.known ?
          "Customer history: " + p.disputes_total + " earlier disputes, " +
          p.disputes_lost_by_customer + " lost by the customer" : "Customer history: first dispute"));
        break;
      case "plan.created": renderPlan(p, false); break;
      case "plan.revised": renderPlan(p, true); break;
      case "browser.action": {
        const submitting = p.action === "fill_approved_form" || p.action === "submit";
        const box = stepBox(submitting ? "submit" : p.step_id);
        box.appendChild(actionRow(p));
        box.dataset.actions = String(Number(box.dataset.actions) + 1);
        stepMeta(box);
        counts.actions += 1;
        if (p.screenshot) counts.shots += 1;
        break;
      }
      case "browser.action.refused":
        stepBox(p.step_id).appendChild(el("div", "✋ Action refused by a guardrail: " + p.reason, "refused"));
        break;
      case "step.result": {
        const box = stepBox("v" + planVersion + ":" + p.id);
        box.appendChild(el("div", (p.success ? "✓ Step finished" : "✗ Step failed") +
          (p.reason ? " (" + p.reason + ")" : ""), p.success ? "ok" : "refused"));
        stepMeta(box, !p.success ? "✗ failed" : box.dataset.actions === "0" ? "skipped: not needed" : "✓ finished");
        break;
      }
      case "verify.result": {
        const LABELS = { satisfied: ["All required evidence found", "v-ok"],
          missing: ["Evidence missing: re-plan", "v-warn"], unsatisfiable: ["Evidence contradicts a defence", "v-bad"] };
        const [label, cls] = LABELS[p.status] || [p.status, ""];
        const row = el("div", null, "card verify " + cls);
        if (!counts.checks) $("verify").innerHTML = "";
        counts.checks += 1;
        const checks = counts.checks;
        setCount("n-lastcheck", "latest: " + ({ satisfied: "all evidence found", missing: "evidence missing",
          unsatisfiable: "contradiction found" }[p.status] || p.status));
        row.appendChild(el("strong", "Check " + checks + " (after Plan v" + planVersion + "): " + label));
        row.appendChild(el("span", " · strategy " + p.strategy, "muted small"));
        row.appendChild(el("p", p.explanation));
        if ((p.missing || []).length) row.appendChild(el("p", "Missing: " + p.missing.join(", "), "muted"));
        $("verify").prepend(row);
        break;
      }
      case "decision":
        $("decision").textContent = "";
        $("decision").className = "decision d-" + p.decision;
        const head = el("div", null, "decision-head");
        head.appendChild(el("span", p.decision.toUpperCase(), "pill big d-" + p.decision));
        const words = el("div");
        const expl = String(p.explanation || "");
        const headline = p.decision === "fight" ? "Fight this chargeback: the evidence supports the merchant." :
          expl.startsWith("historically losing pattern") ? "Accept this chargeback: past verdicts say this kind of case loses." :
          expl.startsWith("Merchant preference") ? "Accept this chargeback: it is below your automatic-accept amount." :
          "Accept this chargeback: the evidence does not support a defence.";
        words.appendChild(el("div", headline, "big"));
        words.appendChild(el("div", "Decided by code from the rulebook (not by the model) · confidence " +
          Math.round(Number(p.confidence) * 100) + "%", "muted small"));
        head.appendChild(words);
        $("decision").appendChild(head);
        // The code's own reason comes first (it is what actually decided); the model's summary follows.
        const mem = /^historically losing pattern: n=(\d+), won=(\d+)/.exec(p.explanation || "");
        const why = el("div", null, "why-code" + (mem ? " mem" : ""));
        if (mem) {
          why.appendChild(el("strong", "🧠 Memory changed this decision. "));
          why.appendChild(document.createTextNode("The evidence was strong enough to fight, but the agent has already challenged " +
            "this kind of case " + mem[1] + " times and won " + mem[2] + ". So the code accepts instead of paying another fee. " +
            "(See the Memory used tab.)"));
        } else if (p.explanation) {
          why.appendChild(el("strong", "Why the code decided this: "));
          why.appendChild(document.createTextNode(p.explanation));
        }
        if (why.childNodes.length) $("decision").appendChild(why);
        $("decision").appendChild(el("p", "What the evidence showed (the model's summary): " + p.rationale, "muted"));
        break;
      case "approval.requested":
        setStatus("awaiting approval");
        $("approve-link").hidden = false;
        break;
      case "approval.resolved": setStatus("approved (" + p.action + "), submitting…"); $("approve-link").hidden = true; break;
      case "submit.confirmed":
        view.confirmation = p.confirmation;
        setStatus("submitted · confirmation " + p.confirmation); break;
      case "record.completed":
        // Keep the processor's confirmation number visible after the run finishes.
        if (p.status) setStatus(p.status.replace(/_/g, " ") + (view.confirmation ? " · confirmation " + view.confirmation : ""));
        break;
      case "budget.exhausted": setStatus("stopped: budget exhausted"); break;
      case "run.failed": setStatus("failed (" + p.reason + ")"); break;
      case "intake.failed": setStatus("intake failed"); break;
    }
    narrate(event);
    if (event.type.startsWith("guardrail.")) {
      const list = $("guardrails");
      if (list.firstElementChild && list.firstElementChild.classList.contains("muted")) list.innerHTML = "";
      const g = guardText(event.type, p);
      counts.guards += 1;
      const item = el("li", null, "guard");
      item.appendChild(el("strong", "🛡 " + g.name + ": a guardrail stopped a problem"));
      for (const [label, text] of [["What happened", g.happened], ["What the code did", g.did], ["Why it matters", g.matters]]) {
        const line = el("div", null, "g-line");
        line.appendChild(el("b", label + ": "));
        line.appendChild(document.createTextNode(text));
        item.appendChild(line);
      }
      list.appendChild(item);
    }
  }

  function totalsView() {
    $("calls").textContent = totals.calls;
    $("tokens").textContent = totals.tokens.toLocaleString();
    $("latency").textContent = totals.latency.toFixed(1) + " s";
    $("limited").textContent = totals.limited;
    $("cost").textContent = "$" + totals.cost.toFixed(4);
  }

  async function poll() {
    try {
      const response = await fetch("/api/cases/" + thread + "/events?after=" + after);
      if (response.status === 401) { location.href = "/login"; return; }
      const data = await response.json();
      for (const event of data.events) { handle(event); after = event.id; }
      totalsView();
      countsView();
      view.running = data.running;
      if (!data.running && data.events.length === 0 && $("status").textContent === "loading…") setStatus("not running");
      if (!data.running && !view.finished && view.working && data.events.length === 0 && after > 0)
        now("Not running right now (this run stopped or the app restarted)", false);
      if (!data.running && after === 0 && data.events.length === 0) now("This run has no events yet", false);
      if (data.events.length === 500) return poll();
    } catch (error) { /* transient network error: try again next tick */ }
    setTimeout(poll, 2000);
  }
  poll();
})();

// Dashboard: while any case is running, reload every 10 s so statuses stay current.
(function () {
  const board = document.getElementById("dashboard");
  if (!board || Number(board.dataset.running) === 0) return;
  document.getElementById("refresh-note").hidden = false;
  setTimeout(function () { if (!document.querySelector("form:focus-within")) location.reload(); }, 10000);
})();
