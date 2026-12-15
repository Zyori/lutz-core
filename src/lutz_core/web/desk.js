"use strict";
const $ = selector => document.querySelector(selector);
const names = {study: "Study", collection: "Collection", wallets: "Wallets", jobs: "Jobs"};
const escapeText = text => String(text).replaceAll("&", "&amp;").replaceAll('"', "&quot;")
  .replaceAll("<", "&lt;").replaceAll(">", "&gt;");
const money = value => value == null ? "Unpriced" : "$" + escapeText(value);
let state, active, lastAnswer, search;

async function request(action, fields = {}) {
  const response = await fetch("/api", {
    method: "POST",
    headers: {"Content-Type": "application/json", "X-Lutz": $('meta[name="lutz"]').content},
    body: JSON.stringify({action, fields}),
    signal: AbortSignal.timeout(25000),
  });
  const {error, state: next, result} = await response.json();
  if (!response.ok) throw Error(error);
  state = next;
  $("#error").textContent = "";
  return result;
}

function field(name, title, required = true, limit = 200) {
  return `<label>${title}<input name="${name}" maxlength="${limit}" ${required ? "required" : ""}></label>`;
}

function form(action, fields, label, hidden = {}) {
  const ids = Object.entries(hidden).map(([key, value]) =>
    `<input type="hidden" name="${key}" value="${escapeText(value)}">`).join("");
  return `<form data-action="${action}">${ids}${fields}<button class="primary">${label}</button></form>`;
}

function fold(title, content, open = false) {
  return `<details ${open ? "open" : ""}><summary>${title}</summary>${content}</details>`;
}

function practice() {
  const {lesson, total, due, streak} = state.study;
  const add = form("study.add",
    field("topic", "Topic", true, 100) + field("prompt", "Question", true, 1000) +
    field("answer", "Answer") + field("hint", "Hint (optional)", false, 500), "Add card");
  const progress = Array.from({length: 60}, (_, i) => {
    const angle = i * Math.PI / 30;
    const length = i % 5 ? 102 : 94;
    return `<line x1="${length * Math.sin(angle)}" y1="${-length * Math.cos(angle)}"
      x2="${116 * Math.sin(angle)}" y2="${-116 * Math.cos(angle)}"
      stroke="${i * total < due * 60 ? "#95f2c7" : "#354752"}"/>`;
  }).join("");
  const dial = `<aside><svg viewBox="-120 -120 240 240" aria-hidden="true">${progress}</svg>
    <div><strong>${due}</strong><small>Due today</small></div></aside>`;
  const result = lastAnswer ? `<p role="status">${lastAnswer.correct ? "Correct" : "Expected " + escapeText(lastAnswer.expected)} ·
    Review ${escapeText(lastAnswer.next_review)}<br>${escapeText(lastAnswer.feedback)}</p>` : "";
  const question = lesson ? `
    <small>${escapeText(lesson.topic)}</small>
    <h1>${escapeText(lesson.prompt)}</h1>
    ${form("study.answer", field("answer", "Your answer"), "Check", {lesson: lesson.number, card_id: lesson.card_id})}
    ${lesson.hint ? fold("Show hint", escapeText(lesson.hint)) : ""}` :
    `<h1>${total ? "All caught up." : "What are you learning?"}</h1>`;
  const proposals = state.review.map(p => {
    const decisions = p.status === "accepted" ? [["revoked", "Forget"]] : [["accepted", "Remember"], ["dismissed", "Dismiss"]];
    return `<article><small>Coaching note · ${p.status}</small><h2>${escapeText(p.title)}</h2>
      <p>${escapeText(p.evidence)} ${escapeText(p.counter)}</p><p>${escapeText(p.lesson)}</p>
      <div class="row">${decisions.map(([status, label]) => form("study.review", "", label, {id:p.id, status})).join("")}</div></article>`;
  }).join("");
  return `<section class="practice"><div>${result}${question}</div>${dial}</section>
    <div class="row"><p>${total} cards · ${streak} day streak</p>${fold("Add a card", add, !total)}</div>${proposals}`;
}

function collection() {
  const {groups, items, watchlist} = state.collection;
  const create = fold("New collection", form("collection.group", field("label", "Name"), "Create"), !groups.length);
  if (!groups.length) return "<h1>Start a collection</h1>" + create;
  const labels = Object.fromEntries(groups.map(g => [g.group_key, g.label]));
  const group = `<label>Collection<select name="group_key">${groups.map(g =>
    `<option value="${escapeText(g.group_key)}">${escapeText(g.label)}</option>`).join("")}</select></label>`;
  const title = field("title", "Item");
  const owned = form("collection.item", group + title + field("cost", "Cost ($)", false)
    + field("value", "Estimate ($)", false), "Save");
  const watch = form("collection.watch", group + title + field("target", "Target ($)"), "Watch");
  const list = (records, watching) => records.map(item => {
    const update = watching ? form("collection.acquire", field("cost", "Paid ($)"), "Add to inventory", {watch_id:item.watch_id})
      : form("collection.value", field("value", "Estimate ($)"), "Update", {item_id:item.item_id});
    const price = watching ? "Target " + money(item.target_max_dollars)
      : "Cost " + money(item.cost_dollars) + " · Estimate " + money(item.est_value_dollars);
    return `<article><small>${escapeText(labels[item.group_key])}</small><h2>${escapeText(item.title)}</h2>
      <div class="row"><p>${price}</p>${fold(watching ? "Mark acquired" : "Update estimate", update)}</div></article>`;
  }).join("");
  return `<h1>Inventory</h1><div class="row">${fold("Add item", owned)}${fold("Watch an item", watch)}${create}</div>
    ${list(items, false)}<h2>Watchlist · ${watchlist.length}</h2>${list(watchlist, true)}`;
}

function wallets() {
  const add = form("wallets.add", `<label>Network<select name="chain">
    <option value="ethereum">Ethereum</option><option value="base">Base</option><option value="solana">Solana</option>
    </select></label>` + field("address", "Public address", true, 64) + field("label", "Label (optional)", false, 80), "Track");
  const rows = state.wallets.map(w => `<article><small>${escapeText(w.chain)} · ${escapeText(w.label)}</small>
    <h2>${w.balance === null ? "No reading" : escapeText(w.balance + " " + w.symbol)}</h2>
    <p>${escapeText(w.address)}</p><div class="row"><p>${w.observed_at ? escapeText(new Date(w.observed_at).toLocaleString()) : ""}</p>
    ${form("wallets.refresh", "", "Refresh", {chain:w.chain, address:w.address})}</div>
    ${w.error ? `<p>${escapeText(w.error)}</p>` : ""}</article>`).join("");
  return `<h1>Native balances</h1><p>Public addresses only. Never enter a private key or seed phrase.
    Refresh sends the address to the network provider. A reading stays cached for two minutes.</p>
    ${fold("Add wallet", add, !rows)}${rows}`;
}

function jobs() {
  const fields = field("board", "Employer board", true, 110) + field("keyword", "Title contains", false)
    + field("location", "Location contains", false);
  const rows = search ? `<p>${search.matches} matches in ${search.listings} listings · Showing ${search.jobs.length}</p>` +
    search.jobs.map(job => `<article><small>${escapeText(job.location)}</small>
      <h2><a href="${escapeText(job.url)}" target="_blank" rel="noreferrer">${escapeText(job.title)} ↗</a></h2></article>`).join("") : "";
  return `<h1>Search openings</h1><p>Use a Greenhouse board like <code>riotgames</code> or an Ashby board like <code>ashby/openai</code>.
    Only the board name goes to the provider.</p>${form("jobs.search", fields, "Search")}${rows}`;
}

function render() {
  if (!state.enabled.includes(active)) active = state.enabled[0];
  $("nav").innerHTML = state.enabled.map(name =>
    `<button data-tab="${name}" aria-pressed="${name === active}">${names[name]}</button>`).join("");
  $("#switches").innerHTML = state.sections.map(name =>
    `<label><input type="checkbox" value="${name}" ${state.enabled.includes(name) ? "checked" : ""}>${names[name]}</label>`).join("");
  $("#desk").innerHTML = active ? ({study:practice, collection, wallets, jobs})[active]() :
    "<h1>Choose a section</h1><p>Use Customize to show a section. Hidden records stay saved.</p>";
  if (active === "jobs" && search) {
    for (const [name, value] of Object.entries(search.fields)) $("form").elements[name].value = value;
  }
}

function report(error) {
  $("#error").textContent = error.message;
  $("#error").scrollIntoView({block:"nearest"});
}

$("#settings").onclick = () => {
  $("#switches").hidden = !$("#switches").hidden;
  $("#settings").setAttribute("aria-expanded", String(!$("#switches").hidden));
};
$("#switches").onchange = async ({target}) => {
  try {
    await request("toggle", {name:target.value, enabled:target.checked});
    render();
  } catch (error) {
    target.checked = !target.checked;
    report(error);
  }
};
$("nav").onclick = ({target}) => {
  if (target.dataset.tab) {
    active = target.dataset.tab;
    $("#error").textContent = "";
    render();
  }
};
$("#desk").onsubmit = async event => {
  event.preventDefault();
  const el = event.target;
  const {action} = el.dataset;
  const fields = Object.fromEntries(new FormData(el));
  if (action === "study.answer") {
    fields.lesson = Number(fields.lesson);
    fields.card_id = Number(fields.card_id);
  }
  fields.request_id = el.dataset.id ||= crypto.randomUUID();
  const button = el.querySelector("button");
  button.disabled = true;
  try {
    const result = await request(action, fields);
    if (action === "study.answer") lastAnswer = result;
    if (action === "jobs.search") search = {...result, fields};
    render();
    if (result?.error) report(Error(result.error));
  } catch (error) {
    report(error);
    button.disabled = false;
  }
};
request("state").then(render).catch(report);
