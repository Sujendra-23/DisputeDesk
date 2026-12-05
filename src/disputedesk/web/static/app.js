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

  function el(tag, text, cls) {
    const node = document.createElement(tag);
    if (text !== undefined && text !== null) node.textContent = String(text);
    if (cls) node.className = cls;
    return node;
  }

  function screenshot(path) {
    if (!path || !/^screenshots\/[A-Za-z0-9_-]+\/\d{4}\.png$/.test(path)) return null;
    const link = el("a");
    link.href = "/" + path;
    link.target = "_blank";
    const img = el("img", null, "thumb");
    img.src = "/" + path;
    img.alt = "browser screenshot";
    img.loading = "lazy";
    link.appendChild(img);
    return link;
  }

  function stepBox(id) {
    const key = id || "intake";
    if (!steps.has(key)) {
      const box = el("details", null, "step");
      box.open = true;
      box.appendChild(el("summary", "Step " + key));
      $("steps").appendChild(box);
      steps.set(key, box);
    }
    return steps.get(key);
  }

  function renderPlan(plan, revised) {
    const box = el("div", null, "plan card");
    box.appendChild(el("h3", "Plan v" + plan.version + (revised ? " (revised)" : "")));
    box.appendChild(el("p", plan.revision_reason, "muted"));
    const list = el("ol");
    for (const step of plan.steps) {
      const item = el("li");
      item.appendChild(el("strong", step.evidence_key + " @ " + step.site + ": "));
      item.appendChild(document.createTextNode(step.goal));
      list.appendChild(item);
    }
    box.appendChild(list);
    $("plans").appendChild(box);
  }

  function setStatus(text) { $("status").textContent = text; }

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
        $("memory").textContent = p.enabled === false ? "Memory off for this run." :
          "Preferences: " + JSON.stringify(p.preferences || {}) +
          " · Lessons: " + ((p.lessons || []).join("; ") || "none yet");
        break;
      case "memory.customer_history":
        $("memory").appendChild(el("div", p.known ?
          "Customer history: " + p.disputes_total + " earlier disputes, " +
          p.disputes_lost_by_customer + " lost by the customer" : "Customer history: first dispute"));
        break;
      case "plan.created": renderPlan(p, false); break;
      case "plan.revised": renderPlan(p, true); break;
      case "browser.action": {
        const box = stepBox(p.step_id);
        const row = el("div", null, "action");
        row.appendChild(el("span", p.action, "tag"));
        row.appendChild(el("span", " " + (p.url || "")));
        const shot = screenshot(p.screenshot);
        if (shot) row.appendChild(shot);
        box.appendChild(row);
        break;
      }
      case "browser.action.refused":
        stepBox(p.step_id).appendChild(el("div", "refused: " + p.reason, "refused"));
        break;
      case "step.result":
        stepBox(p.id).appendChild(el("div", (p.success ? "✓ done" : "✗ failed") +
          (p.reason ? " — " + p.reason : ""), p.success ? "ok" : "refused"));
        break;
      case "verify.result": {
        const row = el("div", null, "card");
        row.appendChild(el("strong", p.status + " (" + p.strategy + ")"));
        row.appendChild(el("p", p.explanation));
        if ((p.missing || []).length) row.appendChild(el("p", "Missing: " + p.missing.join(", "), "muted"));
        $("verify").appendChild(row);
        break;
      }
      case "decision":
        $("decision").textContent = "";
        $("decision").appendChild(el("strong", p.decision.toUpperCase() +
          " · confidence " + Number(p.confidence).toFixed(2)));
        $("decision").appendChild(el("p", p.rationale));
        break;
      case "approval.requested":
        setStatus("awaiting approval");
        $("approve-link").hidden = false;
        break;
      case "approval.resolved": setStatus("approved (" + p.action + "), submitting…"); $("approve-link").hidden = true; break;
      case "submit.confirmed": setStatus("submitted · confirmation " + p.confirmation); break;
      case "record.completed": if (p.status) setStatus(p.status.replace(/_/g, " ")); break;
      case "budget.exhausted": setStatus("stopped: budget exhausted"); break;
      case "run.failed": setStatus("failed (" + p.reason + ")"); break;
      case "intake.failed": setStatus("intake failed"); break;
    }
    if (event.type.startsWith("guardrail.")) {
      const list = $("guardrails");
      if (list.firstElementChild && list.firstElementChild.classList.contains("muted")) list.innerHTML = "";
      list.appendChild(el("li", event.type + ": " + (p.reason || p.reasons || p.field || JSON.stringify(p)), "guard"));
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
      if (!data.running && data.events.length === 0 && $("status").textContent === "loading…") setStatus("not running");
      if (data.events.length === 500) return poll();
    } catch (error) { /* transient network error: try again next tick */ }
    setTimeout(poll, 2000);
  }
  poll();
})();
