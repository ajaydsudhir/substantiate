// Substantiate chat frontend (step 262). No build step. Server text is only ever set
// with textContent, never as HTML, so an answer that contains markup shows as text.
// Keys live in sessionStorage (this tab only): never in persistent browser storage,
// cookies or the URL.

const POLL_MS = 1000;
const KEY_FIELDS = {
  openai: "key-openai",
  anthropic: "key-anthropic",
  gemini: "key-gemini",
  tavily: "key-tavily",
};
const STORE = {
  access: "substantiate.accessKey",
  session: "substantiate.session",
  key: (name) => `substantiate.key.${name}`,
};

const $ = (id) => document.getElementById(id);
let session = sessionStorage.getItem(STORE.session);
let objectUrl = null;

function accessKey() {
  return $("access-key").value.trim();
}

function providerKeys() {
  const keys = {};
  for (const [name, id] of Object.entries(KEY_FIELDS)) {
    const value = $(id).value.trim();
    if (value) keys[`${name}_api_key`] = value;
  }
  return keys;
}

async function errorText(response) {
  try {
    const body = await response.json();
    if (typeof body.detail === "string") return body.detail;
  } catch (_) {
    // Not JSON: fall through to the status line.
  }
  return `request failed (${response.status})`;
}

async function call(path, { method = "GET", body, sessionId } = {}) {
  const headers = { "X-API-Key": accessKey() };
  if (sessionId) headers["X-Session-ID"] = sessionId;
  if (body) headers["Content-Type"] = "application/json";
  const response = await fetch(path, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) throw new Error(await errorText(response));
  return response.json();
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = String(text);
  if (className) node.className = className;
  return node;
}

function addMessage(kind, text) {
  const bubble = element("div", text, `message ${kind}`);
  $("chat").appendChild(bubble);
  bubble.scrollIntoView({ block: "end" });
}

function setBusy(busy) {
  $("ask").disabled = busy;
}

function renderStatus(record) {
  $("status-value").textContent = record.status;
  $("confidence-value").textContent = record.answer_confidence || "none";
  const spent = record.spent_usd ?? "0";
  const cap = record.cost_cap_usd;
  $("cost-value").textContent =
    cap === null || cap === undefined ? `${spent} USD (no cap recorded)` : `${spent} / ${cap} USD`;
  const meter = $("cost-meter");
  const hasCap = cap !== null && cap !== undefined && Number(cap) > 0;
  meter.value = hasCap ? Math.min(1, Number(spent) / Number(cap)) : 0;
  const gaps = $("gaps");
  gaps.replaceChildren(...(record.gaps || []).map((gap) => element("li", gap)));
}

function renderClaims(claims) {
  const list = $("claims");
  list.replaceChildren();
  for (const claim of claims) {
    const item = element("li", null, "claim");
    item.appendChild(element("span", claim.text));
    item.appendChild(element("span", claim.verification_status, "claim-status"));
    if (claim.relationships.length) {
      const icon = element("button", "evidence", "icon");
      icon.type = "button";
      icon.title = "Open the evidence for this claim";
      icon.addEventListener("click", () => showClaimEvidence(claim.relationships));
      item.appendChild(icon);
    } else {
      item.appendChild(element("span", "no evidence", "note"));
    }
    list.appendChild(item);
  }
}

function safeLink(origin) {
  try {
    const url = new URL(origin);
    if (url.protocol === "https:" || url.protocol === "http:") {
      const link = element("a", origin);
      link.href = url.href;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      return link;
    }
  } catch (_) {
    // Not a URL: show as text below.
  }
  return element("span", origin);
}

async function fetchImageUrl(path) {
  const response = await fetch(path, { headers: { "X-API-Key": accessKey() } });
  if (!response.ok) throw new Error(await errorText(response));
  const blob = await response.blob();
  if (objectUrl) URL.revokeObjectURL(objectUrl);
  objectUrl = URL.createObjectURL(blob);
  return objectUrl;
}

// One icon per claim opens the list of every evidence item the claim rests on.
async function showClaimEvidence(relationships) {
  const panel = $("evidence");
  const detail = element("div", null, "evidence-detail");
  panel.replaceChildren();
  for (const relationship of relationships) {
    const button = element("button", relationship.relationship_type, "evidence-item");
    button.type = "button";
    button.addEventListener("click", () => showEvidence(relationship.evidence_id, detail));
    panel.appendChild(button);
  }
  panel.appendChild(detail);
  await showEvidence(relationships[0].evidence_id, detail);
}

async function showEvidence(evidenceId, target = $("evidence")) {
  const panel = target;
  panel.replaceChildren(element("p", "Loading evidence", "note"));
  try {
    const evidence = await call(`/v1/evidence/${evidenceId}`);
    panel.replaceChildren();
    panel.appendChild(element("p", `Type: ${evidence.modality}`, "note"));
    const source = element("p", null, "source");
    source.appendChild(safeLink(evidence.source.origin));
    source.appendChild(
      element(
        "span",
        ` · ${evidence.source.published_on || "undated"} · tier ${evidence.source.credibility_tier || "unrated"}`,
      ),
    );
    panel.appendChild(source);
    const where = [];
    if (evidence.location.page !== null) where.push(`page ${evidence.location.page}`);
    if (evidence.location.section) where.push(`section ${evidence.location.section}`);
    if (where.length) panel.appendChild(element("p", where.join(", "), "note"));
    panel.appendChild(element("blockquote", evidence.content));
    if (evidence.image) {
      const frame = element("div", null, "page-frame");
      const image = element("img", null, "page-image");
      image.alt = "Source page";
      frame.appendChild(image);
      panel.appendChild(frame);
      const url = await fetchImageUrl(evidence.image.url);
      image.onload = () => drawBox(frame, image, evidence.image.box_px);
      image.src = url;
    }
  } catch (error) {
    panel.replaceChildren(element("p", error.message, "error"));
  }
}

function drawBox(frame, image, box) {
  if (!box) return;
  const scale = image.clientWidth / image.naturalWidth;
  const overlay = element("div", null, "box");
  overlay.style.left = `${box.x0 * scale}px`;
  overlay.style.top = `${box.y0 * scale}px`;
  overlay.style.width = `${(box.x1 - box.x0) * scale}px`;
  overlay.style.height = `${(box.y1 - box.y0) * scale}px`;
  frame.appendChild(overlay);
}

async function renderTrace(investigationId) {
  const events = await call(`/v1/investigations/${investigationId}/trace`, {
    sessionId: session,
  });
  $("trace").replaceChildren(
    ...events.map((event) =>
      element(
        "li",
        `${event.stage} · ${event.cost_usd} USD · ${JSON.stringify(event.decision)}`,
      ),
    ),
  );
}

async function finish(investigationId) {
  let record;
  for (;;) {
    record = await call(`/v1/investigations/${investigationId}`, { sessionId: session });
    renderStatus(record);
    if (record.status === "awaiting_review") {
      await showReview(investigationId);
      return;
    }
    if (record.status !== "running") break;
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
  }
  if (record.status === "failed") {
    addMessage("error", `Run failed: ${record.failure || "unknown"}`);
  } else {
    addMessage("answer", `${record.answer} [${record.answer_status}]`);
  }
  const claims = await call(`/v1/investigations/${investigationId}/claims`, { sessionId: session });
  renderClaims(claims);
  await renderTrace(investigationId);
}

const REASONS = {
  conflict: "conflicting evidence",
  stalled: "evidence is not enough yet",
  before_answer: "review before the answer",
};

function actionButton(label, onClick) {
  const button = element("button", label);
  button.type = "button";
  button.addEventListener("click", onClick);
  return button;
}

function claimButtons(investigationId, claimId) {
  const row = element("div", null, "review-actions");
  row.appendChild(
    actionButton("Ask for more", () =>
      decide(investigationId, [{ type: "search", claim_id: claimId }]),
    ),
  );
  row.appendChild(
    actionButton("Confirm sufficient", () =>
      decide(investigationId, [{ type: "confirm", claim_id: claimId }]),
    ),
  );
  return row;
}

function candidateRow(investigationId, claimId, candidate) {
  const row = element("div", null, "candidate");
  row.appendChild(
    element(
      "p",
      `${candidate.relationship_type} · ${candidate.verification_status} · ${candidate.origin || "origin unknown"}`,
      "note",
    ),
  );
  row.appendChild(element("p", candidate.explanation));
  row.appendChild(element("blockquote", candidate.excerpt));
  const actions = element("div", null, "review-actions");
  actions.appendChild(actionButton("Open", () => showEvidence(candidate.evidence_id)));
  if (claimId) {
    actions.appendChild(
      actionButton("Use", () =>
        decide(investigationId, [
          { type: "select", claim_id: claimId, evidence_id: candidate.evidence_id },
        ]),
      ),
    );
    actions.appendChild(
      actionButton("Drop", () =>
        decide(investigationId, [
          { type: "drop", claim_id: claimId, evidence_id: candidate.evidence_id },
        ]),
      ),
    );
  }
  row.appendChild(actions);
  return row;
}

// Shows the decision the run waits for. Each button sends one action with the
// session's access key; the server checks it against the pending request.
async function showReview(investigationId) {
  const panel = $("review");
  panel.hidden = false;
  let review;
  try {
    review = await call(`/v1/investigations/${investigationId}/review`, { sessionId: session });
  } catch (error) {
    panel.replaceChildren(element("p", error.message, "error"));
    return;
  }
  panel.replaceChildren(
    element("h3", `Review: ${REASONS[review.reason] || review.reason}`),
  );
  if (review.claim_text) {
    panel.appendChild(element("p", review.claim_text, "review-claim"));
    for (const candidate of review.candidates) {
      panel.appendChild(candidateRow(investigationId, review.claim_id, candidate));
    }
    panel.appendChild(claimButtons(investigationId, review.claim_id));
  } else {
    for (const claim of review.claims) {
      panel.appendChild(element("p", claim.text, "review-claim"));
      panel.appendChild(claimButtons(investigationId, claim.id));
    }
  }
}

async function decide(investigationId, actions) {
  setBusy(true);
  try {
    const body = { actions };
    const keys = providerKeys();
    if (Object.keys(keys).length) body.keys = keys;
    await call(`/v1/investigations/${investigationId}/decisions`, {
      method: "POST",
      body,
      sessionId: session,
    });
    $("review").hidden = true;
    $("review").replaceChildren();
    addMessage("system", "Decision sent. The run continues.");
    await finish(investigationId);
  } catch (error) {
    addMessage("error", error.message);
  } finally {
    setBusy(false);
  }
}

async function ask(event) {
  event.preventDefault();
  const text = $("question").value.trim();
  if (!text) return;
  const body = {
    query: text,
    source: $("source").value,
    low_cost: $("low-cost").checked,
    review: $("review-mode").checked,
  };
  const keys = providerKeys();
  if (Object.keys(keys).length) body.keys = keys;
  addMessage("question", text);
  $("question").value = "";
  setBusy(true);
  try {
    if (!session) {
      session = (await call("/v1/sessions", { method: "POST" })).id;
      sessionStorage.setItem(STORE.session, session);
    }
    const started = await call(`/v1/sessions/${session}/ask`, {
      method: "POST",
      body,
      sessionId: session,
    });
    await finish(started.investigation_id);
  } catch (error) {
    addMessage("error", error.message);
  } finally {
    setBusy(false);
  }
}

function saveSettings() {
  sessionStorage.setItem(STORE.access, accessKey());
  for (const [name, id] of Object.entries(KEY_FIELDS)) {
    sessionStorage.setItem(STORE.key(name), $(id).value.trim());
  }
  $("keys-note").textContent = "Saved for this tab. Keys are sent with each question and never stored on the server.";
}

function restoreSettings() {
  $("access-key").value = sessionStorage.getItem(STORE.access) || "";
  for (const [name, id] of Object.entries(KEY_FIELDS)) {
    $(id).value = sessionStorage.getItem(STORE.key(name)) || "";
  }
}

function init() {
  restoreSettings();
  $("ask-form").addEventListener("submit", ask);
  $("save-keys").addEventListener("click", saveSettings);
  $("low-cost").addEventListener("change", (event) => {
    $("banner").hidden = !event.target.checked;
  });
}

init();
