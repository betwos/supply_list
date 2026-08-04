/* School Supply Finder — all list data lives in this browser.
 *
 * The server is stateless: it only proxies price searches. Lists, quantities,
 * checked state and fetched prices are kept in localStorage under KEY, which
 * is what lets this deploy to Render with no database attached.
 */

const KEY = "supply.entities.v1";
// Optional trailing quantity on an item line: "glue sticks x4", "pens ×2",
// "folders *6". Requires an explicit x/×/* separator so "3 ring binder" and
// "crayons 24 pack" are left alone.
const QTY_RE = /\s*[x×*]\s*(\d{1,4})\s*$/i;
const $ = s => document.querySelector(s);
const app = () => document.getElementById("app");
const money = n => "$" + Number(n).toFixed(2);
const esc = s => (s ?? "").replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const uid = () => Math.random().toString(36).slice(2, 9);

let entities = load();
let currentId = null;
let serverCfg = { searchConfigured: true, maxItemsPerRequest: 25 };
let storageWarning = "";

function load() { try { return JSON.parse(localStorage.getItem(KEY)) || []; } catch { return []; } }

function save() {
  try {
    localStorage.setItem(KEY, JSON.stringify(entities));
    storageWarning = "";
  } catch (err) {
    // Quota is ~5MB and cached price results are the bulk of it. Say so rather
    // than silently losing the last edit.
    storageWarning = "Browser storage is full — recent changes may not have " +
      "been saved. Delete an old list to free space.";
  }
}

function cur() { return entities.find(e => e.id === currentId); }
function checkedCount(e) { return e.items.filter(i => e.checked[i]).length; }
function allChecked(e) { return e.items.length > 0 && e.items.every(i => e.checked[i]); }
function resultFor(e, item) { return (e.results || []).find(r => r.item === item); }
function notFound(r) { return !!r && (r.error || !r.products.length); }
function qtyOf(e, item) { return (e.qty && e.qty[item]) || 1; }
function estTotal(e) {
  let sum = 0, remaining = 0, priced = 0;
  for (const it of e.items) {
    const r = resultFor(e, it);
    if (!r || notFound(r)) continue;
    const cost = r.products[0].price * qtyOf(e, it);
    sum += cost; priced++;
    if (!e.checked[it]) remaining += cost;   // "still to buy"
  }
  return { sum, remaining, priced, total: e.items.length };
}

if (!entities.length) {
  entities.push({ id: uid(), name: "My List", items: [], checked: {}, qty: {}, results: null, fetchedAt: null });
  save();
}
render();

// Tells us whether searching will work at all (SERPAPI_KEY set on the host)
// and how many items one request may carry. Failure here is not fatal — the
// app is still usable as a checklist.
fetch("/api/config")
  .then(r => r.json())
  .then(cfg => { serverCfg = { ...serverCfg, ...cfg }; render(); })
  .catch(() => {});

function render() { currentId ? renderDetail() : renderHome(); }

/* ---------------- Entities home ---------------- */
function renderHome() {
  const cards = entities.map(e => {
    const total = e.items.length, done = checkedCount(e);
    const complete = allChecked(e);
    const pct = total ? Math.round(done / total * 100) : 0;
    const badge = complete ? '<div class="badge done">&#10003;</div>'
                           : `<div class="badge">${done}/${total || 0}</div>`;
    const est = estTotal(e);
    const estTxt = (e.results && est.priced) ? ` &middot; ~${money(est.sum)}` : "";
    return `<button class="card" data-open="${e.id}">
      ${badge}
      <div class="cbody">
        <div class="cname">${esc(e.name)}</div>
        <div class="cmeta">${total} item${total===1?'':'s'} &middot; ${done} checked${estTxt}${complete?' &middot; complete':''}</div>
        <div class="prog"><i style="width:${pct}%"></i></div>
      </div>
    </button>`;
  }).join("");

  app().innerHTML =
    `<h1>&#127890; School Supply Lists</h1>
     <p class="sub">Make a list per kid or classroom. Open one to add items, price them, and check them off as you shop. A &#10003; means the whole list is done. Lists are saved in this browser.</p>
     ${configBanner()}
     <div class="cards">${cards}</div>
     <div class="row"><button id="newList">+ New list</button></div>`;

  // No prompt() here. Browsers stop showing dialogs for a page once the user
  // ticks "prevent this page from creating additional dialogs", and a cancelled
  // or empty prompt looked identical -- either way the button did nothing at
  // all. Create the list immediately and let them rename it inline instead.
  $("#newList").onclick = () => {
    const e = { id: uid(), name: "New list", items: [], checked: {},
                results: null, fetchedAt: null, qty: {} };
    entities.push(e); save(); currentId = e.id; render();
    const box = $("#name");
    if (box) { box.focus(); box.select(); }
  };
  app().querySelectorAll("[data-open]").forEach(b =>
    b.onclick = () => { currentId = b.dataset.open; render(); });
}

function configBanner() {
  const parts = [];
  if (!serverCfg.searchConfigured) {
    parts.push(`<div class="banner warn">&#9888;&#65039; Price search is off: the server has no
      <code>SERPAPI_KEY</code>. You can still build and check off lists.</div>`);
  }
  if (storageWarning) parts.push(`<div class="banner warn">${esc(storageWarning)}</div>`);
  return parts.join("");
}

/* ---------------- Entity detail ---------------- */
function renderDetail() {
  const e = cur();
  if (!e) { currentId = null; return render(); }

  const stamp = e.fetchedAt ? `<span class="spinner">prices as of ${new Date(e.fetchedAt).toLocaleString()}</span>` : "";

  app().innerHTML =
    `<a class="back" id="back">&#8592; All lists</a>
     <input class="nameinput" id="name" value="${esc(e.name)}">
     <p class="sub">One item per line. Add a quantity with <code>x4</code> (e.g. <code>glue sticks x4</code>). Save &amp; find prices, then tick items off as you buy them.</p>
     ${configBanner()}
     ${uploadBlock()}
     <textarea id="items" placeholder="pencils&#10;wide-ruled notebook&#10;glue sticks x4&#10;backpack">${esc(e.items.map(i => qtyOf(e, i) > 1 ? `${i} x${qtyOf(e, i)}` : i).join("\n"))}</textarea>
     <div class="row">
       <button id="go"${serverCfg.searchConfigured ? "" : " disabled"}>Save &amp; find supplies</button>
       <span id="status" class="spinner"></span>
       ${stamp}
     </div>
     <div id="dyn"></div>
     <div class="row"><button class="danger" id="del">Delete this list</button></div>`;

  $("#back").onclick = () => { syncItems(); currentId = null; render(); };
  $("#name").onchange = ev => { e.name = ev.target.value.trim() || "Untitled"; save(); };
  // Re-render only the dynamic region on blur, so a click on #go isn't lost
  // when the textarea blurs and the DOM rebuilds underneath the pointer.
  $("#items").onblur = () => { syncItems(); renderDyn(); };
  $("#go").onclick = runSearch;
  wireUpload();
  $("#del").onclick = () => {
    if (!confirm(`Delete "${e.name}"? This can't be undone.`)) return;
    entities = entities.filter(x => x.id !== e.id); save(); currentId = null; render();
  };
  renderDyn();
}

/* ---------------- Document upload ----------------
   Upload the school's supply list (PDF, photo, screenshot) and let Gemini
   read it. The extracted items land in the textarea rather than being applied
   straight to the list, so you can fix anything it misread before searching. */
function uploadBlock() {
  if (!serverCfg.extractConfigured) return "";
  const mb = serverCfg.maxUploadMB || 10;
  const n = serverCfg.maxUploadFiles || 5;
  return `<div class="drop" id="drop">
      <input type="file" id="file" multiple hidden
             accept=".pdf,.png,.jpg,.jpeg,.webp,.heic,.heif,.gif,.bmp,.tif,.tiff,.txt,.md,.csv">
      <div class="dropmain">
        <b>&#128196; Upload the school's supply list</b>
        <div class="drophint">PDF, photo or screenshot — drop it here or
          <button type="button" class="linkish" id="pick">choose a file</button>.
          Up to ${n} files, ${mb} MB each. The items appear below for you to check
          before searching.</div>
      </div>
      <div id="upstatus" class="upstatus"></div>
    </div>`;
}

function wireUpload() {
  const drop = document.getElementById("drop");
  if (!drop) return;
  const input = $("#file");

  $("#pick").onclick = () => input.click();
  input.onchange = () => { if (input.files.length) sendFiles(input.files); };

  // Without preventDefault on dragover the browser just navigates to the file.
  ["dragenter", "dragover"].forEach(ev => drop.addEventListener(ev, e => {
    e.preventDefault(); drop.classList.add("over");
  }));
  ["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, e => {
    e.preventDefault();
    if (ev === "dragleave" && drop.contains(e.relatedTarget)) return;
    drop.classList.remove("over");
  }));
  drop.addEventListener("drop", e => {
    const files = e.dataTransfer && e.dataTransfer.files;
    if (files && files.length) sendFiles(files);
  });
}

async function sendFiles(fileList) {
  const status = document.getElementById("upstatus");
  const files = [...fileList];
  const max = (serverCfg.maxUploadFiles || 5);
  if (files.length > max) {
    status.innerHTML = `<span class="err">Too many files — ${max} at a time.</span>`;
    return;
  }
  const limit = (serverCfg.maxUploadMB || 10) * 1024 * 1024;
  const big = files.find(f => f.size > limit);
  if (big) {   // check here too, so an oversized file fails instantly
    status.innerHTML = `<span class="err">${esc(big.name)} is over ${serverCfg.maxUploadMB || 10} MB.</span>`;
    return;
  }

  const fd = new FormData();
  files.forEach(f => fd.append("files", f));
  status.innerHTML = `<span class="working">Reading ${files.length === 1
    ? esc(files[0].name) : files.length + " documents"}… this takes a few seconds.</span>`;

  try {
    const res = await fetch("/api/extract", { method: "POST", body: fd });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `Upload failed (${res.status})`);
    if (!data.count) {
      status.innerHTML = `<span class="err">No supply items found in that document.</span>`;
      return;
    }
    fillItems(data.text);
    status.innerHTML = `<span class="ok">&#10003; Found ${data.count} item${data.count === 1 ? "" : "s"} — check them below, fix anything wrong, then Save &amp; find supplies.</span>`;
  } catch (err) {
    status.innerHTML = `<span class="err">${esc(err.message)}</span>`;
  } finally {
    $("#file").value = "";   // let the same file be re-picked after a failure
  }
}

/* Put extracted lines in the textarea. Appends rather than replaces: an upload
   on a list you've already typed into shouldn't silently delete your work. */
function fillItems(text) {
  const box = $("#items");
  if (!box) return;
  const existing = box.value.trim();
  box.value = existing ? `${existing}\n${text.trim()}` : text.trim();
  syncItems();     // de-dupes, so uploading twice doesn't double the list
  const e = cur();
  box.value = e.items.map(i => qtyOf(e, i) > 1 ? `${i} x${qtyOf(e, i)}` : i).join("\n");
  renderDyn();
  box.focus();
  box.setSelectionRange(box.value.length, box.value.length);
}

/* Banner + route + checklist + completion note — the part that changes as you
   type or search. Kept separate from the header so re-rendering it never
   removes the buttons a click is in flight on. */
function renderDyn() {
  const e = cur();
  const estimate = e.results ? estimateBlock(e) : "";
  const missing = (e.results || []).filter(notFound).map(r => r.item);
  const banner = missing.length
    ? `<div class="banner">&#9888;&#65039; No Walmart results for: <b>${missing.map(esc).join(", ")}</b>. Try a simpler or differently worded term.</div>`
    : "";
  const done = allChecked(e);
  const doneNote = `<div class="done-note" id="donenote"${done ? "" : ' style="display:none"'}>&#10003; All items checked — list complete!</div>`;
  document.getElementById("dyn").innerHTML = estimate + banner + doneNote + renderRoute(e) + renderChecklist(e);
  wireChecklist();
}

function estimateBlock(e) {
  const { sum, remaining, priced, total } = estTotal(e);
  const missing = total - priced;
  const note = `${priced} of ${total} item${total === 1 ? '' : 's'} priced` +
               (missing ? ` &middot; ${missing} not found` : "");
  return `<div class="estimate">
    <div>Estimated total <b>${money(sum)}</b></div>
    <div class="rem"><span id="remaining">${money(remaining)}</span> still to buy</div>
    <div class="enote">${note}</div>
  </div>`;
}

function renderRoute(e) {
  if (!e.results || !e.results.length) return "";
  const buckets = new Map();
  for (const r of e.results) {
    if (notFound(r)) continue;
    if (!buckets.has(r.section)) buckets.set(r.section, { order: r.section_order, items: [] });
    buckets.get(r.section).items.push(r.item);
  }
  if (!buckets.size) return "";
  const ordered = [...buckets.entries()].sort((a, b) => a[1].order - b[1].order);
  const secs = ordered.map(([name, b]) => `
    <div class="sec">
      <div class="sec-name">${esc(name)}</div>
      <div class="chips">${b.items.map(i =>
        `<span class="chip ${e.checked[i] ? 'done' : ''}">${esc(i)}</span>`).join("")}</div>
    </div>`).join("");
  return `<h2>&#129517; Shopping route</h2><div class="route">${secs}</div>`;
}

function renderChecklist(e) {
  if (!e.items.length) return "";
  const rows = e.items.map(item => {
    const r = resultFor(e, item);
    const done = !!e.checked[item];
    const cb = `<input type="checkbox" data-check="${esc(item)}" ${done ? "checked" : ""}>`;
    const name = `<span class="iname ${done ? "done" : ""}">${esc(item)}</span>`;
    const q = qtyOf(e, item);
    const qb = q > 1 ? `<span class="qty">×${q}</span>` : "";

    if (!r) {  // not searched yet
      return `<div class="item"><div class="head">
        <span class="left">${cb} ${name} ${qb}</span></div></div>`;
    }
    if (notFound(r)) {
      return `<div class="item notfound"><div class="head">
        <span class="left">${cb} ${name} ${qb} <span class="nf">not found</span></span></div></div>`;
    }
    const unit = r.products[0].price;
    const low = q > 1 ? `${money(unit)} ea · ${money(unit * q)}` : money(unit);
    const products = r.products.map(p => {
      const meta = [p.seller, p.rating ? `★ ${p.rating} (${p.reviews || 0})` : null]
        .filter(Boolean).map(esc).join(" · ");
      const link = p.url ? `<a href="${esc(p.url)}" target="_blank" rel="noopener">${esc(p.title)}</a>` : esc(p.title);
      return `<div class="product">
        <img src="${esc(p.thumbnail || '')}" alt="" onerror="this.style.visibility='hidden'">
        <div><div class="title">${link}</div><div class="meta">${meta}</div></div>
        <div class="price">${money(p.price)}</div></div>`;
    }).join("");
    return `<details class="item"><summary>
        <span class="left">${cb} ${name} ${qb}
          <span class="sectag">${esc(r.section)}</span>
          <span class="low">${q > 1 ? low : 'from ' + low}</span></span>
        <span class="chev">&#9654;</span></summary>
      <div class="products">${products}</div></details>`;
  }).join("");
  return `<h2>&#128722; Items</h2>${rows}`;
}

function wireChecklist() {
  app().querySelectorAll("input[data-check]").forEach(cb => {
    // Don't let a click on the checkbox toggle the surrounding <details>.
    cb.onclick = ev => ev.stopPropagation();
    cb.onchange = () => {
      const e = cur(), item = cb.dataset.check;
      if (cb.checked) e.checked[item] = true; else delete e.checked[item];
      save();
      // Light touch: update just this row + route, keep dropdowns open.
      const nameEl = cb.parentElement.querySelector(".iname");
      if (nameEl) nameEl.classList.toggle("done", cb.checked);
      refreshRouteChips();
      refreshDoneNote();
      refreshRemaining();
    };
  });
}

function refreshRemaining() {
  const el = document.getElementById("remaining");
  if (el) el.textContent = money(estTotal(cur()).remaining);
}

function refreshRouteChips() {
  const e = cur();
  document.querySelectorAll(".route .chip").forEach(chip => {
    chip.classList.toggle("done", !!e.checked[chip.textContent]);
  });
}

function refreshDoneNote() {
  const el = document.getElementById("donenote");
  if (el) el.style.display = allChecked(cur()) ? "" : "none";
}

/* Read the textarea into the entity, de-duped, preserving checked state. */
function syncItems() {
  const e = cur();
  const box = $("#items");
  if (!box) return;
  const seen = new Set(), items = [], qty = {};
  for (const line of box.value.split("\n").map(s => s.trim()).filter(Boolean)) {
    let q = 1, query = line;
    const m = line.match(QTY_RE);
    if (m) { q = Math.max(1, parseInt(m[1], 10)); query = line.slice(0, m.index).trim(); }
    if (!query || seen.has(query)) continue;
    seen.add(query); items.push(query); qty[query] = q;
  }
  const checked = {};
  for (const it of items) if (e.checked[it]) checked[it] = true;
  e.items = items; e.checked = checked; e.qty = qty;
  save();
}

const chunk = (arr, n) => Array.from(
  { length: Math.ceil(arr.length / n) }, (_, i) => arr.slice(i * n, i * n + n));

async function runSearch() {
  syncItems();
  const e = cur();
  if (!e.items.length) return;
  $("#go").disabled = true;

  // Send the list in chunks: a long list in one request risks the host's
  // request timeout, and chunking lets us show progress and keep whatever came
  // back if a later chunk fails.
  const batches = chunk(e.items, Math.max(1, serverCfg.maxItemsPerRequest || 25));
  const results = [];
  try {
    for (let i = 0; i < batches.length; i++) {
      $("#status").textContent =
        `Searching ${Math.min(results.length + batches[i].length, e.items.length)}/${e.items.length}…`;
      const res = await fetch("/api/search", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ items: batches[i] })
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || `Search failed (${res.status})`);
      results.push(...(data.results || []));
    }
    e.results = results;
    e.fetchedAt = Date.now();
    save();
    renderDetail();
  } catch (err) {
    if (results.length) {           // keep partial results rather than losing them
      e.results = results;
      e.fetchedAt = Date.now();
      save();
      renderDyn();
    }
    $("#status").textContent = "Error: " + err.message;
    $("#go").disabled = false;
  }
}
