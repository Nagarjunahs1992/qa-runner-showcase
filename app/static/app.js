// QA Runner front end — plain JS, no build step.
const $ = (s, r = document) => r.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const ago = (t) => { if (!t) return ""; const s = Date.now() / 1000 - t; return s < 60 ? "just now" : s < 3600 ? `${Math.floor(s / 60)} min ago` : s < 86400 ? `${Math.floor(s / 3600)} h ago` : new Date(t * 1000).toLocaleDateString(); };

async function api(path, opts = {}) {
  const r = await fetch(path, { headers: opts.body && !(opts.body instanceof FormData) ? { "Content-Type": "application/json" } : {}, ...opts });
  if (r.status === 401) { location.href = "/login"; throw new Error("login required"); }
  const data = r.headers.get("content-type")?.includes("json") ? await r.json() : await r.text();
  if (!r.ok) throw new Error(typeof data === "object" ? (typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail)) : data);
  return data;
}

function badge(status, results) {
  const label = results && results.tests != null ? `${status} · ${results.passed}/${results.tests}` : status;
  return `<span class="badge ${esc(status)}">${esc(label)}</span>`;
}

/* ---------------------------------------------------------------- home */
function initHome() {
  let envs = [];
  const tree = $("#tree");

  async function loadEnvs() {
    envs = await api("/api/envs");
    $("#env").innerHTML = envs.length ? envs.map((e) => `<option>${esc(e.name)}</option>`).join("")
      : `<option value="">No environments — ask an admin</option>`;
    showKeys();
  }
  function showKeys() {
    const e = envs.find((x) => x.name === $("#env").value);
    $("#envKeys").textContent = e ? `Variables: ${e.keys.join(", ")}` : "";
  }
  $("#env").onchange = showKeys;

  async function loadTests(refresh = false) {
    tree.innerHTML = `<p class="muted">Collecting tests…</p>`;
    try {
      const data = await api("/api/tests" + (refresh ? "?refresh=1" : ""));
      tree.innerHTML = data.folders.map((f) => `
        <details class="folder" open data-folder="${esc(f.name)}">
          <summary><label><input type="checkbox" class="fsel"> <b>${esc(f.name)}</b></label>
            <span class="count" data-testid="count-${esc(f.name)}">${f.count}</span></summary>
          ${f.files.map((fl) => `<div class="file mono small">${esc(fl.path)}</div>
            ${fl.tests.map((t) => `<label class="test" data-text="${esc((t.name + " " + (t.param || "") + " " + t.description).toLowerCase())}">
              <input type="checkbox" class="tsel" value="${esc(t.id)}">
              <span><b>${esc(t.name)}</b>${t.param ? ` <span class="param">${esc(t.param)}</span>` : ""}
              <br><span class="desc">${esc(t.description || "—")}</span></span></label>`).join("")}`).join("")}
        </details>`).join("") || `<p class="muted">No tests found.</p>`;
      tree.insertAdjacentHTML("afterbegin", `<p class="muted small">${data.total} tests in ${data.folders.length} folders</p>`);
      updateCount();
    } catch (e) { tree.innerHTML = `<p class="err">${esc(e.message)}</p>`; }
  }

  function visibleTests(root = tree) { return [...root.querySelectorAll(".test")].filter((l) => !l.classList.contains("hidden")).map((l) => $(".tsel", l)); }
  function updateCount() {
    const n = tree.querySelectorAll(".tsel:checked").length;
    $("#selCount").textContent = `${n} selected`;
    tree.querySelectorAll(".folder").forEach((f) => {
      const all = visibleTests(f), on = all.filter((c) => c.checked).length;
      const box = $(".fsel", f); box.checked = all.length && on === all.length; box.indeterminate = on > 0 && on < all.length;
    });
  }
  tree.addEventListener("change", (e) => {
    if (e.target.classList.contains("fsel")) visibleTests(e.target.closest(".folder")).forEach((c) => (c.checked = e.target.checked));
    updateCount();
  });
  $("#filter").oninput = (e) => {
    const q = e.target.value.toLowerCase().trim();
    tree.querySelectorAll(".test").forEach((l) => l.classList.toggle("hidden", q && !l.dataset.text.includes(q)));
    updateCount();
  };
  $("#selAll").onclick = () => { visibleTests().forEach((c) => (c.checked = true)); updateCount(); };
  $("#selNone").onclick = () => { tree.querySelectorAll(".tsel").forEach((c) => (c.checked = false)); updateCount(); };
  $("#refresh").onclick = () => loadTests(true);

  $("#runBtn").onclick = async () => {
    $("#runErr").textContent = "";
    const tests = [...tree.querySelectorAll(".tsel:checked")].map((c) => c.value);
    const runBy = $("#runBy").value.trim();
    if (!runBy) { $("#runErr").textContent = "Enter your name in 'Run by'"; $("#runBy").focus(); return; }
    if (!tests.length) { $("#runErr").textContent = "Select at least one test"; return; }
    try {
      const run = await api("/api/runs", { method: "POST", body: JSON.stringify({ env: $("#env").value, run_by: runBy, tests }) });
      location.href = `/runs/${run.id}`;
    } catch (e) { $("#runErr").textContent = e.message; }
  };

  async function loadRuns() {
    const runs = await api("/api/runs");
    $("#runs").innerHTML = runs.map((r) => `<tr><td><a href="/runs/${esc(r.id)}">${ago(r.created)}</a></td><td>${esc(r.env)}</td>
      <td>${esc(r.run_by)}</td><td>${badge(r.status, r.results)}</td></tr>`).join("") || `<tr><td colspan="4" class="muted">No runs yet</td></tr>`;
  }
  async function loadCI() {
    const files = await api("/api/ci-reports");
    $("#ci").innerHTML = files.map((f) => `<li><a target="_blank" href="/api/ci-reports/file/${encodeURI(f.path)}">${esc(f.path)}</a>
      <span class="muted small">${ago(f.modified)} · ${f.size_kb} KB</span></li>`).join("") || `<li class="muted">No CI reports yet</li>`;
  }
  async function loadGit(fetchRemote = false) {
    const g = await api("/api/git" + (fetchRemote ? "?fetch=1" : ""));
    if (!g.enabled) { $("#git").innerHTML = `<p class="muted">Suite folder is not a git repository.</p>`; return; }
    let html = `<p><span class="mono">${esc(g.branch)} @ ${esc(g.head)}</span><br><span class="muted small">${esc(g.head_message)}</span></p>`;
    if (g.error) html += `<p class="muted small">${esc(g.error)}</p>`;
    if (g.incoming.length) {
      html += `<p class="warn">${g.incoming.length} new commit(s) not pulled yet</p><ul class="commits">` +
        g.incoming.map((c) => `<li><span class="mono">${esc(c.sha)}</span> ${esc(c.message)} <span class="muted small">— ${esc(c.author)}, ${esc(c.when)}</span></li>`).join("") + "</ul>" +
        `<details><summary class="small">Changed files (${g.changed_files.length})</summary><pre class="mono small">${esc(g.changed_files.join("\n"))}</pre></details>` +
        (window.IS_ADMIN ? `<button class="pri small" id="pull">Pull latest</button>` : `<p class="muted small">Ask an admin to pull the latest code.</p>`);
    } else if (fetchRemote) html += `<p class="ok small">Up to date.</p>`;
    $("#git").innerHTML = html;
    const pull = $("#pull");
    if (pull) pull.onclick = async () => { try { await api("/api/git/pull", { method: "POST" }); await loadGit(); await loadTests(true); } catch (e) { alert(e.message); } };
  }
  $("#fetch").onclick = () => loadGit(true);

  loadEnvs(); loadTests(); loadRuns(); loadCI(); loadGit();
  setInterval(loadRuns, 5000);
}

/* ----------------------------------------------------------------- run */
function initRun(id) {
  async function tick() {
    const r = await api(`/api/runs/${id}`);
    $("#status").outerHTML = `<span id="status" data-testid="run-status">${badge(r.status)}</span>`;
    $("#meta").innerHTML = `<div><span>Environment</span><b>${esc(r.env)}</b></div><div><span>Run by</span><b>${esc(r.run_by)}</b></div>
      <div><span>Account</span><b>${esc(r.user)}</b></div><div><span>Tests</span><b>${r.count}</b></div>
      <div><span>Commit</span><b class="mono">${esc(r.commit || "—")}</b></div>
      <div><span>Duration</span><b>${r.finished ? Math.round(r.finished - r.started) + " s" : r.started ? "running…" : "queued"}</b></div>`;
    if (r.results && r.results.tests != null) {
      const x = r.results;
      $("#counts").innerHTML = `<span class="c pass">${x.passed} passed</span><span class="c fail">${x.failures} failed</span>
        <span class="c err">${x.errors} errors</span><span class="c skip">${x.skipped} skipped</span>` +
        (x.failed_tests.length ? `<ul class="failed">${x.failed_tests.map((t) => `<li class="mono small">${esc(t)}</li>`).join("")}</ul>` : "");
    }
    if (r.changes_since_last_run && r.changes_since_last_run.length)
      $("#changes").innerHTML = `<details><summary class="small">Code changed since the previous run (${r.changes_since_last_run.length} files)</summary>
        <pre class="mono small">${esc(r.changes_since_last_run.join("\n"))}</pre></details>`;
    const log = $("#log"); const atBottom = log.scrollTop + log.clientHeight >= log.scrollHeight - 20;
    log.textContent = r.log; if (atBottom) log.scrollTop = log.scrollHeight;
    if (r.has_report) { const a = $("#reportLink"); a.href = `/api/runs/${id}/report`; a.classList.remove("hidden"); }
    if (["queued", "running"].includes(r.status)) setTimeout(tick, 1500);
  }
  tick().catch((e) => ($("#log").textContent = e.message));
}

/* --------------------------------------------------------------- admin */
function initAdmin() {
  async function list() {
    const envs = await api("/api/envs");
    $("#envList").innerHTML = envs.map((e) => `<li><a href="#" data-name="${esc(e.name)}">${esc(e.name)}</a>
      <span class="muted small">${e.keys.length} variables</span></li>`).join("") || `<li class="muted">No environments yet</li>`;
  }
  $("#envList").onclick = async (e) => {
    const a = e.target.closest("a"); if (!a) return; e.preventDefault();
    const d = await api(`/api/admin/envs/${a.dataset.name}`);
    $("#envName").value = d.name; $("#envContent").value = d.content; $("#envMsg").textContent = "";
  };
  $("#saveEnv").onclick = async () => {
    try { await api(`/api/admin/envs/${encodeURIComponent($("#envName").value.trim())}`, { method: "PUT", body: JSON.stringify({ content: $("#envContent").value }) });
      $("#envMsg").textContent = "Saved and encrypted ✓"; list(); } catch (e) { $("#envMsg").textContent = e.message; }
  };
  $("#delEnv").onclick = async () => {
    const n = $("#envName").value.trim(); if (!n || !confirm(`Delete environment '${n}'?`)) return;
    await api(`/api/admin/envs/${encodeURIComponent(n)}`, { method: "DELETE" });
    $("#envName").value = ""; $("#envContent").value = ""; list();
  };
  $("#upload").onsubmit = async (e) => {
    e.preventDefault();
    try { const r = await api("/api/admin/envs/upload", { method: "POST", body: new FormData(e.target) });
      $("#envMsg").textContent = `Uploaded '${r.saved}' ✓`; e.target.reset(); list(); } catch (err) { $("#envMsg").textContent = err.message; }
  };
  list();
}
