(function () {
  'use strict';

  const vscode = acquireVsCodeApi();
  const restored = vscode.getState() || {};
  const app = {
    tab: restored.tab || 'workspace',
    backend: restored.backend || { connected: false, message: 'Connecting…' },
    project: restored.project || null,
    commits: restored.commits || [],
    history: restored.history || [],
    meta: restored.meta || null,
    task: restored.task || null,
    events: restored.events || [],
    patch: restored.patch || null,
    tests: restored.tests || [],
    testRetries: restored.testRetries || [],
    search: restored.search || null,
    searchLoading: false,
    busy: { connect: false, install: false, index: false, search: false, repair: false },
    trust: Boolean(restored.trust),
    liveIndex: null,
    defaults: restored.defaults || { method: 'D+', testCommand: '' },
    toastTimer: null
  };

  const $ = id => document.getElementById(id);
  const els = {
    banner: $('global-banner'), toast: $('toast'),
    connection: $('connection-pill'), connectionLabel: $('connection-label'),
    projectName: $('project-name'), runtime: $('runtime-card'), workspace: $('workspace-content'),
    searchScope: $('search-scope'), searchResults: $('search-results'), searchButton: $('search-button'),
    repairState: $('repair-state'), repairOutput: $('repair-output'), repairButton: $('repair-button'),
    cancelRepair: $('cancel-repair'), progressShell: $('repair-progress'),
    progressBar: $('progress-bar'), progressLabel: $('progress-label'), progressValue: $('progress-value'),
    history: $('history-list'), trustHint: $('trust-hint')
  };

  function esc(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function attr(value) { return esc(value); }
  function post(type, data) { vscode.postMessage(Object.assign({ type: type }, data || {})); }
  function save() {
    vscode.setState({
      tab: app.tab, backend: app.backend, project: app.project, commits: app.commits,
      history: app.history, meta: app.meta, task: app.task, events: app.events.slice(-160),
      patch: app.patch, tests: app.tests, testRetries: app.testRetries,
      search: app.search, trust: app.trust, defaults: app.defaults
    });
  }
  function toast(message, level) {
    els.toast.textContent = message;
    els.toast.className = 'toast';
    clearTimeout(app.toastTimer);
    app.toastTimer = setTimeout(() => { els.toast.className = 'toast hidden'; }, level === 'error' ? 7000 : 4200);
  }
  function showBanner(message, level) {
    els.banner.textContent = message;
    els.banner.className = 'banner ' + (level === 'error' ? 'error' : 'warning');
  }
  function hideBanner() { els.banner.className = 'banner hidden'; els.banner.textContent = ''; }
  function fmtTime(value) {
    if (!value) return '';
    const date = new Date(value);
    return isNaN(date.getTime()) ? String(value) : date.toLocaleString();
  }
  function shortCommit(value) { return String(value || '').slice(0, 12); }
  function statusText(value) { return String(value || 'unknown').replace(/_/g, ' '); }
  function stateClass(value) {
    const s = String(value || '').toLowerCase();
    if (['ready', 'connected', 'completed', 'passed', 'repaired', 'exact'].includes(s)) return 'success';
    if (['error', 'failed', 'cancelled', 'environment_error', 'codex_unavailable'].includes(s)) return 'failed';
    if (['indexing', 'queued', 'running', 'codex', 'testing', 'retrieval', 'preparing'].includes(s)) return 'running';
    return 'idle';
  }
  function setTab(tab) {
    app.tab = tab;
    document.querySelectorAll('.tab').forEach(node => node.classList.toggle('active', node.dataset.tab === tab));
    document.querySelectorAll('.panel').forEach(node => node.classList.toggle('active', node.id === 'panel-' + tab));
    save();
    if (tab === 'history') post('refreshHistory');
  }
  function revisionLabel(project, revision) {
    if (revision === 'WORKTREE') return 'Working tree · uncommitted';
    if (project && project.head && String(revision).startsWith(String(project.head).slice(0, 12))) return 'HEAD · ' + String(revision).slice(0, 12);
    return String(revision || 'HEAD');
  }
  function revisionOptions(selected) {
    const values = ['<option value="HEAD"' + (selected === 'HEAD' ? ' selected' : '') + '>HEAD · committed current</option>',
      '<option value="WORKTREE"' + (selected === 'WORKTREE' ? ' selected' : '') + '>WORKTREE · uncommitted current</option>'];
    app.commits.forEach(row => {
      const commit = row.commit || row.short;
      if (!commit) return;
      const label = String(row.short || commit).slice(0, 12) + ' · ' + String(row.subject || 'commit').slice(0, 72);
      values.push('<option value="' + attr(commit) + '"' + (selected === commit ? ' selected' : '') + '>' + esc(label) + '</option>');
    });
    return values.join('');
  }
  function syncRevisionSelects() {
    ['search-revision', 'repair-revision'].forEach(id => {
      const node = $(id);
      if (!node) return;
      const selected = node.value || 'HEAD';
      node.innerHTML = revisionOptions(selected);
      node.value = selected;
    });
  }

  function renderBackend() {
    const connected = Boolean(app.backend && app.backend.connected);
    const connecting = app.busy.connect;
    els.connection.className = 'connection-pill ' + (connecting ? 'connecting' : connected ? 'connected' : 'error');
    els.connectionLabel.textContent = connecting ? 'Connecting' : connected ? 'Local connected' : 'Offline';
    els.connection.title = (app.backend && app.backend.message) || '';
    if (!connected && !connecting) {
      showBanner('CodeIR backend is offline. ' + ((app.backend && app.backend.message) || 'Start it from Settings or click the connection pill.'), 'warning');
    } else if (!connecting) hideBanner();
    renderRuntime();
  }

  function renderRuntime() {
    if (!els.runtime) return;
    const state = app.backend || {};
    const runtime = state.runtime || {};
    const diagnostics = state.diagnostics || {};
    const connected = Boolean(state.connected);
    const codex = diagnostics.codex || {};
    const dense = diagnostics.dense || {};
    const installBusy = Boolean(app.busy.install);
    const pythonText = diagnostics.python
      ? 'Python ' + diagnostics.python
      : runtime.runtimeReady ? 'Isolated runtime ready' : 'Runtime not installed';
    const gitText = diagnostics.git ? 'Git ' + diagnostics.git : 'Checked after connection';
    const codexText = connected
      ? (codex.available ? (codex.version || 'Codex detected') : 'Codex not detected')
      : 'Checked after connection';
    const denseText = connected
      ? (dense.component_available ? 'Dense model downloads on first use' : 'BM25 / structure fallback')
      : 'BM25 / structure available without downloads';
    const chips = [
      ['python', pythonText, Boolean(diagnostics.python || runtime.runtimeReady)],
      ['git', gitText, Boolean(diagnostics.git)],
      ['codex', codexText, Boolean(codex.available)],
      ['dense', denseText, Boolean(dense.component_available || connected)]
    ].map(([label, text, ok]) => '<div class="runtime-item"><span class="runtime-dot ' + (ok ? 'ready' : 'pending') + '"></span><div><strong>' + esc(label.toUpperCase()) + '</strong><span>' + esc(text) + '</span></div></div>').join('');
    const mode = runtime.backendRoot
      ? (runtime.bundled ? 'Bundled backend' : 'Local backend checkout') + ' · ' + String(runtime.transport || 'direct')
      : 'Backend files not located';
    const actions = connected
      ? '<button class="ghost small" data-action="restartBackend">Reconnect</button><button class="ghost small" data-action="showLogs">Logs</button>'
      : '<button class="primary small" data-action="installRuntime"' + (installBusy ? ' disabled' : '') + '>' + (installBusy ? 'Installing runtime…' : 'Install dependencies & connect') + '</button><button class="ghost small" data-action="connect">Reconnect</button><button class="ghost small" data-action="showLogs">Logs</button>';
    els.runtime.innerHTML = '<div class="runtime-head"><div><p class="eyebrow">Local runtime</p><h3>' + (connected ? 'CodeIR is ready for this workspace' : 'Set up CodeIR on this machine') + '</h3><p class="hint">' + esc(mode) + '. Python, Git and your own signed-in Codex CLI stay on this computer.</p></div><span class="state-pill ' + (connected ? 'success' : 'idle') + '">' + (connected ? 'Connected' : 'Offline') + '</span></div><div class="runtime-grid">' + chips + '</div><div class="runtime-actions">' + actions + '<button class="ghost small" data-action="openSettings">Settings</button></div>';
  }

  function renderWorkspace() {
    const p = app.project;
    if (!p) {
      els.projectName.textContent = 'No project connected';
      els.workspace.innerHTML = '<div class="empty-state"><span class="empty-mark">IR</span><h2>Open a Python Git project</h2><p>CodeIR keeps committed revisions and your dirty working tree separate. Connect the workspace to inspect branch, commit, and index coverage.</p><button class="primary" data-action="connect">Connect workspace</button></div>';
      els.searchScope.textContent = 'No revision';
      return;
    }
    els.projectName.textContent = p.name || 'Git project';
    const headStatus = app.liveIndex && app.liveIndex.revision && app.liveIndex.revision.requested === 'HEAD' ? app.liveIndex : (p.index && p.index.HEAD) || {};
    const worktreeStatus = p.index && p.index.WORKTREE || {};
    const coverage = headStatus.coverage || (p.index && p.index.HEAD && p.index.HEAD.coverage) || {};
    const head = headStatus.coverage || coverage || {};
    const dirtyTag = p.dirty ? '<span class="tag danger">' + esc(p.dirty_count || 0) + ' uncommitted</span>' : '<span class="tag success">Clean</span>';
    const statusRows = [['HEAD', headStatus], ['WORKTREE', worktreeStatus]].map(pair => {
      const rev = pair[0], status = pair[1] || {};
      const progress = Number(status.progress || 0);
      const cls = stateClass(status.status);
      return '<div class="index-row"><span class="label">' + rev + '</span><div><div class="mini-track"><div class="mini-fill" style="width:' + attr(status.status === 'ready' ? 100 : progress) + '%"></div></div><div class="detail">' + esc(statusText(status.status || 'missing')) + ' · ' + esc(status.message || 'No index') + '</div></div><span class="state-pill ' + cls + '">' + esc(statusText(status.status || 'missing')) + '</span></div>';
    }).join('');
    const dirtyFiles = (p.dirty_files || []).slice(0, 8).map(row => '<code>' + esc((row && row.status ? row.status + ' ' : '') + (row && row.path ? row.path : row)) + '</code>').join('<br>');
    const warnings = headStatus.stale_reason ? '<div class="warning-box">' + esc(headStatus.stale_reason) + '</div>' : '';
    els.workspace.innerHTML =
      '<div class="card project-card"><div class="project-card-head"><div class="project-title-row"><span class="project-glyph">Py</span><div><h2>' + esc(p.name || 'Git project') + '</h2><p class="project-path">' + esc(p.path || '') + '</p><div class="tag-row"><span class="tag accent">' + esc(p.branch || 'DETACHED') + '</span><span class="tag mono">' + esc(shortCommit(p.head)) + '</span>' + dirtyTag + '<span class="tag">Git ' + esc(p.remote ? 'remote' : 'local') + '</span></div></div></div></div><div class="meta-grid"><div class="meta-cell"><span class="meta-label">Latest commit</span><span class="meta-value">' + esc(p.subject || '—') + '</span></div><div class="meta-cell"><span class="meta-label">Committed at</span><span class="meta-value">' + esc(fmtTime(p.committed_at) || '—') + '</span></div><div class="meta-cell"><span class="meta-label">Indexed files</span><span class="meta-value">' + esc(head.source_files || head.files || coverage.source_files || 0) + '</span></div><div class="meta-cell"><span class="meta-label">Functions / classes</span><span class="meta-value">' + esc((head.functions || coverage.functions || 0) + ' / ' + (head.classes || coverage.classes || 0)) + '</span></div></div></div>' +
      '<div class="card index-card"><div class="index-card-head"><div><h3>Index status</h3><p class="hint">Working-tree content is only used with an explicit WORKTREE selection.</p></div><button class="ghost small" data-action="index" data-revision="HEAD" data-dense="true">Build / update</button></div>' + statusRows + warnings + '</div>' +
      '<div class="card card-pad"><h3>Revision</h3><div class="revision-row" style="margin-top:8px"><label><select id="workspace-revision">' + revisionOptions('HEAD') + '</select></label><button class="primary small" data-action="indexSelected">Index revision</button></div><p class="hint" style="margin-top:7px">Dense indexing uses the configured encoder. BM25 and structural retrieval remain available if dense assets are missing.</p></div>' +
      (dirtyFiles ? '<div class="card card-pad"><h3>Uncommitted changes</h3><p class="hint">These paths are protected. Repair runs in an isolated workspace and patch application is blocked when it would overwrite user work.</p><div class="hint mono" style="margin-top:8px">' + dirtyFiles + '</div></div>' : '') +
      '<div class="card card-pad"><h3>Version discipline</h3><div class="tag-row"><span class="tag">Single-revision evidence</span><span class="tag">Historical files read-only</span><span class="tag">Patch conflict checks</span><span class="tag">Safe rollback</span></div></div>';
    els.searchScope.textContent = headStatus.status === 'ready' ? ((head.functions || 0) + ' functions · ' + shortCommit(p.head)) : statusText(headStatus.status || 'not indexed');
    syncRevisionSelects();
  }

  function renderSearch() {
    const r = app.search;
    if (app.searchLoading) {
      els.searchResults.innerHTML = '<div class="loading-state"><span class="spinner"></span><span>Retrieving revision-scoped evidence…</span></div>';
      return;
    }
    if (!r) {
      els.searchResults.innerHTML = '<div class="empty-state compact"><p>Results will appear here with file, function, line, score, and retrieval source.</p></div>';
      return;
    }
    const scope = r.scope || {};
    const warnings = (r.warnings || []).map(w => '<div class="warning-box">' + esc(w) + '</div>').join('');
    if (r.method === 'A') {
      els.searchResults.innerHTML = warnings + '<div class="empty-state compact"><span class="empty-mark">A</span><h2>Native Codex mode</h2><p>Method A deliberately injects no retrieval evidence. Codex explores the repository itself during repair.</p></div>';
      return;
    }
    const files = (r.files || []).slice(0, 8).map(item => resultItem(item, 'file')).join('');
    const funcs = (r.functions || []).slice(0, 14).map(item => resultItem(item, 'function')).join('');
    els.searchResults.innerHTML = warnings +
      '<div class="card card-pad"><div class="tag-row"><span class="tag accent">Adaptive hybrid retrieval</span><span class="tag mono">' + esc(revisionLabel(app.project, scope.revision)) + '</span><span class="tag">' + esc(r.timing && r.timing.total_ms ? r.timing.total_ms + ' ms' : '') + '</span><span class="tag ' + (r.dense_available ? 'success' : '') + '">' + (r.dense_available ? 'Dense ready' : 'BM25 fallback') + '</span></div><p class="hint" style="margin-top:8px">' + esc(r.routing && r.routing.strategy ? r.routing.strategy + ' · ' + r.routing.reason : '') + '</p></div>' +
      (funcs ? '<div class="result-group-title"><span>Functions</span><span>' + funcs.length + ' shown</span></div>' + funcs : '') +
      (files ? '<div class="result-group-title"><span>Files</span><span>' + files.length + ' shown</span></div>' + files : '') +
      (!funcs && !files ? '<div class="empty-state compact"><p>No matching code was found in this revision.</p></div>' : '');
  }

  function resultItem(item, kind) {
    const path = item.path || '';
    const line = item.start_line || 1;
    const endLine = item.end_line || line;
    const symbol = kind === 'function' ? (item.parent_class ? item.parent_class + ' · ' : '') + (item.qualified_name || item.parent_module || 'Function') : (item.symbols || []).join(', ');
    const score = Number(item.final_score || item.score || 0).toFixed(4);
    const snippet = item.snippet || '';
    const sources = (item.matched_by || item.source || '').toString ? (item.matched_by || item.source || '') : '';
    const chips = Array.isArray(sources) ? sources : String(sources).split('+').filter(Boolean);
    const relations = (item.relations || []).slice(0, 5);
    return '<button class="result-item" data-action="openLocation" data-path="' + attr(path) + '" data-line="' + attr(line) + '" data-end-line="' + attr(endLine) + '" data-revision="' + attr(item.revision || 'HEAD') + '" data-source-kind="' + attr(item.source_kind || 'commit') + '"><div class="result-head"><span class="rank">#' + esc(item.rank || '') + '</span><div class="result-title"><span class="result-path">' + esc(path) + '</span><span class="result-symbol">' + esc(symbol || (line ? 'line ' + line : '')) + '</span></div><span class="score">' + esc(score) + '</span></div>' + (snippet ? '<pre class="result-code">' + esc(snippet) + '</pre>' : '') + '<div class="result-foot"><span class="source-chip">' + esc(kind) + '</span><span class="source-chip">lines ' + esc(line + '–' + endLine) + '</span>' + chips.slice(0, 4).map(s => '<span class="source-chip">' + esc(s) + '</span>').join('') + relations.map(s => '<span class="source-chip">' + esc(s) + '</span>').join('') + '</div></button>';
  }

  function renderTrust() {
    els.trustHint.textContent = app.trust ? 'Workspace trusted · Codex and tests permitted' : 'Restricted mode · grant workspace trust to run repair';
    els.trustHint.style.color = app.trust ? 'var(--muted)' : 'var(--danger)';
    els.repairButton.disabled = app.busy.repair || !app.trust;
    if (!app.trust) showBanner('Workspace trust is required for Codex execution, tests, and patch application.', 'warning');
  }

  function renderRepairState() {
    const task = app.task;
    if (!task) {
      els.repairState.textContent = 'Idle';
      els.repairState.className = 'state-pill idle';
      els.progressShell.classList.add('hidden');
      els.cancelRepair.disabled = true;
      return;
    }
    const terminal = ['completed', 'failed', 'cancelled', 'rejected'].includes(String(task.status));
    els.repairState.textContent = statusText(task.outcome || task.phase || task.status);
    els.repairState.className = 'state-pill ' + stateClass(task.outcome || task.status);
    els.cancelRepair.disabled = terminal;
    els.repairButton.disabled = !terminal || app.busy.repair || !app.trust;
    const progress = terminal ? 100 : Number(task.progress || 0);
    els.progressShell.classList.remove('hidden');
    els.progressBar.style.width = progress + '%';
    els.progressLabel.textContent = task.message || statusText(task.phase || task.status);
    els.progressValue.textContent = progress + '%';
  }

  function renderRepair() {
    renderRepairState();
    const task = app.task;
    if (!task) {
      els.repairOutput.innerHTML = '<div class="empty-state compact"><span class="empty-mark">IR</span><h2>Adaptive repair</h2><p>CodeIR uses deduplicated function evidence, concise test feedback and an isolated workspace. It retrieves again only when a failure provides a strong missing-evidence signal.</p></div>';
      return;
    }
    const attempts = (task.attempts || []).map(attempt => renderAttempt(task, attempt)).join('');
    const eventHtml = renderEvents();
    const patchHtml = renderPatch(task);
    const timing = task.timing || {};
    els.repairOutput.innerHTML = '<div class="task-header"><div class="task-title"><h3>' + esc(task.request && task.request.issue ? task.request.issue : 'Repair task') + '</h3><p>Task ' + esc(String(task.task_id || '').slice(0, 10)) + ' · ' + esc(revisionLabel(app.project, task.request && task.request.revision)) + ' · ' + esc(fmtTime(task.created_at)) + '</p></div><span class="state-pill ' + stateClass(task.outcome || task.status) + '">' + esc(statusText(task.outcome || task.status)) + '</span></div>' +
      '<div class="metric-row"><div class="metric"><span>Total</span><strong>' + esc(formatSeconds(timing.total_seconds)) + '</strong></div><div class="metric"><span>Retrieval</span><strong>' + esc(formatSeconds(timing.retrieval_seconds)) + '</strong></div><div class="metric"><span>Codex</span><strong>' + esc(formatSeconds(timing.codex_seconds)) + '</strong></div><div class="metric"><span>Tests</span><strong>' + esc(formatSeconds(timing.test_seconds)) + '</strong></div><div class="metric"><span>API equivalent</span><strong>' + esc(timing.cost && timing.cost.usd != null ? '$' + Number(timing.cost.usd).toFixed(4) : 'Not reported') + '</strong></div><div class="metric"><span>Retrievals</span><strong>' + esc(timing.retrieval_count != null ? timing.retrieval_count : '—') + '</strong></div><div class="metric"><span>Rounds</span><strong>' + esc((task.attempts || []).length || 0) + '</strong></div></div>' +
      (attempts || '<div class="empty-state compact"><p>Task is queued. Observable execution events will appear below.</p></div>') +
      '<div class="card card-pad"><div class="index-card-head"><h3>Execution timeline</h3><span class="hint">' + esc(app.events.length) + ' observable events</span></div>' + eventHtml + '</div>' + patchHtml;
  }

  function renderAttempt(task, attempt) {
    const usage = attempt.usage || {};
    const decision = attempt.decision || {};
    const attribution = attempt.attribution || {};
    const status = attempt.test_status || 'not run';
    const files = (attempt.patch_files || []).map(p => '<code>' + esc(p) + '</code>').join('<br>') || '<span class="hint">No patch files</span>';
    return '<div class="attempt-card"><div class="attempt-head"><div><h3>Attempt ' + esc(attempt.attempt) + '</h3><p class="hint">Codex: ' + esc(statusText(attempt.codex_status)) + ' · Tests: ' + esc(statusText(status)) + '</p></div><span class="state-pill ' + stateClass(attempt.outcome || status) + '">' + esc(statusText(attempt.outcome || status)) + '</span></div><div class="attempt-body"><div class="metric-row"><div class="metric"><span>Codex</span><strong>' + esc(formatSeconds(attempt.codex_seconds)) + '</strong></div><div class="metric"><span>Tests</span><strong>' + esc(formatSeconds(attempt.test_seconds)) + '</strong></div><div class="metric"><span>Patch</span><strong>' + esc(attempt.patch_lines || 0) + ' lines</strong></div></div>' + renderUsage(usage, attempt.cost) + '<div class="attribution-box"><strong>' + (attribution.category ? 'Failure attribution' : 'Verification') + '</strong><br>' + (attribution.category ? esc(attribution.category + ' · ' + Math.round(Number(attribution.confidence || 0) * 100) + '% · ' + (attribution.suggested_action || '')) : esc(task.outcome === 'repaired' ? 'Configured tests confirmed the generated patch.' : 'No failure attribution was needed.')) + '</div>' + (decision.reason ? '<div class="decision-box"><strong>Decision:</strong> ' + esc(decision.action || '') + '<br>' + esc(decision.reason) + '</div>' : '') + '<div><p class="hint">Changed files</p><div class="hint mono">' + files + '</div></div><div class="button-row"><button class="ghost small" data-action="openTestLog" data-task-id="' + attr(task.task_id) + '" data-attempt="' + attr(attempt.attempt) + '">View test log</button>' + (attempt.patch_files && attempt.patch_files.length ? '<button class="ghost small" data-action="openDiff" data-task-id="' + attr(task.task_id) + '" data-file="' + attr(attempt.patch_files[0]) + '">Open diff</button>' : '') + '</div></div></div>';
  }

  function renderUsage(usage, cost) {
    const kind = usage.token_value_kind || 'missing';
    if (kind === 'missing') {
      return '<div class="warning-box">Token usage: 未获取完整用量. No zero or estimate is substituted.</div>';
    }
    const label = kind === 'exact' ? 'Exact usage' : 'Lower-bound usage';
    return '<div class="metric-row"><div class="metric"><span>' + label + ' · input</span><strong>' + esc(formatNumber(usage.input_tokens)) + '</strong></div><div class="metric"><span>Cached input</span><strong>' + esc(formatNumber(usage.cached_input_tokens)) + '</strong></div><div class="metric"><span>Output</span><strong>' + esc(formatNumber(usage.output_tokens)) + '</strong></div><div class="metric"><span>API equivalent</span><strong>' + esc(cost && cost.usd != null ? '$' + Number(cost.usd).toFixed(4) : 'Not reported') + '</strong></div></div>';
  }

  function formatNumber(value) { return value == null ? 'Not reported' : String(value); }
  function formatSeconds(value) {
    const n = Number(value || 0);
    return n < 1 ? Math.round(n * 1000) + ' ms' : n.toFixed(n < 10 ? 1 : 0) + ' s';
  }

  function renderEvents() {
    if (!app.events.length) return '<div class="empty-state compact"><p>Waiting for the first observable task event.</p></div>';
    return '<div class="event-list">' + app.events.slice(-90).map(event => {
      const payload = event.payload || {};
      const tone = event.type.indexOf('failed') >= 0 || event.type.indexOf('cancel') >= 0 ? 'danger' : event.type.indexOf('completed') >= 0 || event.type.indexOf('finished') >= 0 ? 'success' : event.type.indexOf('timeout') >= 0 || event.type.indexOf('decision') >= 0 ? 'warning' : 'info';
      const time = event.timestamp ? new Date(event.timestamp).toLocaleTimeString() : '';
      const message = payload.message || eventMessage(event.type, payload);
      const detail = eventDetail(event.type, payload);
      return '<div class="event" data-tone="' + tone + '"><span class="event-time">' + esc(time) + '</span><span class="event-dot"></span><span class="event-message">' + esc(message) + (detail ? '<span class="event-detail">' + esc(detail) + '</span>' : '') + '</span></div>';
    }).join('') + '</div>';
  }
  function eventMessage(type, payload) {
    const labels = {
      'task.created': 'Task created', 'repair.preparing': 'Preparing project and revision', 'repair.index.progress': 'Indexing revision',
      'repair.retrieval.finished': 'Initial retrieval completed', 'repair.workspace.ready': 'Isolated workspace ready',
      'repair.codex.finished': 'Codex attempt finished', 'repair.codex.soft_timeout': 'Codex soft time limit reached',
      'repair.test_preflight': 'Python test environment checked', 'repair.tests.finished': 'Test run finished',
      'repair.tests.retry_requested': 'Retry tests requested', 'repair.tests.retry_finished': 'Retry tests finished',
      'repair.tests.retry_failed': 'Retry tests could not start', 'repair.decision': 'Failure-aware retry decision',
      'repair.retrieval.supplemental': 'Supplemental retrieval added', 'task.completed': 'Task completed',
      'task.failed': 'Task failed', 'task.cancelled': 'Task cancelled', 'task.cancel_requested': 'Cancellation requested'
    };
    if (labels[type]) return labels[type];
    return type.replace(/^repair\./, '').replace(/\./g, ' ');
  }
  function eventDetail(type, payload) {
    if (payload.attempt != null) return 'Attempt ' + payload.attempt + (payload.status ? ' · ' + statusText(payload.status) : '');
    if (payload.functions != null) return payload.files + ' files · ' + payload.functions + ' functions';
    if (payload.tests_total != null) return payload.tests_total + ' tests · ' + payload.tests_passed + ' passed · ' + payload.tests_failed + ' failed';
    if (payload.decision && payload.decision.action) return payload.decision.action + ' · ' + (payload.decision.reason || '');
    if (payload.outcome) return statusText(payload.outcome);
    return '';
  }

  function renderPatch(task) {
    if (!task.final_patch || !task.final_patch.present) return '';
    const patch = app.patch || {};
    const applied = task.apply && task.apply.status === 'applied';
    const rolled = task.apply && task.apply.status === 'rolled_back';
    const rejected = task.patch_decision && task.patch_decision.decision === 'rejected';
    const files = (task.final_patch.files || []).map(file => '<div class="patch-file"><code>' + esc(file) + '</code><button class="ghost small" data-action="openDiff" data-task-id="' + attr(task.task_id) + '" data-file="' + attr(file) + '">Diff</button></div>').join('');
    const retrying = Boolean(task.retry_requested_at);
    const retryTests = '<button class="ghost small" data-action="retryTests" data-task-id="' + attr(task.task_id) + '"' + (retrying ? ' disabled' : '') + '>Retry tests</button>';
    const actions = applied ? '<button class="danger small" data-action="rollbackPatch" data-task-id="' + attr(task.task_id) + '">Safe undo</button>' + retryTests : rejected ? '<span class="hint">Patch rejected. Diff retained in history.</span>' + retryTests : '<button class="primary small" data-action="applyPatch" data-task-id="' + attr(task.task_id) + '">Apply patch</button><button class="ghost small" data-action="rejectPatch" data-task-id="' + attr(task.task_id) + '">Reject</button>' + retryTests;
    return '<div class="patch-panel"><div class="patch-head"><div><h3>Final patch</h3><p class="hint">' + esc(task.final_patch.lines || 0) + ' lines · ' + esc(task.final_patch.files ? task.final_patch.files.length : 0) + ' files' + (applied ? ' · applied with backup' : rolled ? ' · rolled back' : '') + '</p></div><span class="state-pill ' + (applied ? 'success' : rolled ? 'idle' : rejected ? 'failed' : '') + '">' + esc(applied ? 'Applied' : rolled ? 'Rolled back' : rejected ? 'Rejected' : 'Awaiting review') + '</span></div><div class="patch-file-list">' + files + '</div><div class="patch-actions">' + actions + '</div>' + renderTestRetries(task) + renderDiff(patch.diff || '') + '</div>';
  }

  function renderTestRetries(task) {
    const retries = (task.test_retries || []).slice().reverse();
    if (!retries.length) return '';
    return '<div class="retry-tests"><div class="retry-tests-head"><strong>Test retries</strong><span class="hint">Existing patch reused; Codex was not invoked.</span></div>' + retries.map(item => {
      const result = item.test_result || {};
      const count = result.tests_total == null ? '' : String(result.tests_total) + ' tests · ' + String(result.tests_passed || 0) + ' passed · ' + String(result.tests_failed || 0) + ' failed';
      return '<div class="retry-row"><span class="state-pill ' + stateClass(item.status || result.status) + '">' + esc(statusText(item.status || result.status)) + '</span><div><code>' + esc(item.python_path || 'automatic Python') + '</code><p class="hint">' + esc(count || item.error || item.test_command || '') + '</p></div><span class="hint">' + esc(fmtTime(item.created_at)) + '</span></div>';
    }).join('') + '</div>';
  }
  function renderDiff(diff) {
    if (!diff) return '';
    const lines = diff.split('\n').slice(0, 700).map(line => {
      let cls = 'diff-line';
      if (line.startsWith('+++') || line.startsWith('---') || line.startsWith('diff --git') || line.startsWith('index ')) cls += '';
      else if (line.startsWith('@@')) cls += ' hunk'; else if (line.startsWith('+')) cls += ' add'; else if (line.startsWith('-')) cls += ' del';
      return '<span class="' + cls + '">' + esc(line || ' ') + '</span>';
    }).join('');
    return '<pre class="diff-preview">' + lines + '</pre>';
  }

  function renderHistory() {
    if (!app.history.length) {
      els.history.innerHTML = '<div class="empty-state compact"><p>Persistent search and repair records will appear here.</p></div>';
      return;
    }
    els.history.innerHTML = app.history.map(item => {
      const isRepair = item.type === 'repair';
      const title = isRepair ? (item.request && item.request.issue || 'Repair task') : (item.query || 'Search');
      const outcome = isRepair ? (item.outcome || item.status || 'unknown') : item.method + ' · ' + item.file_count + ' files';
      const action = isRepair ? 'loadTask' : 'rerunSearch';
      const meta = isRepair ? historyRepairMeta(item) : historySearchMeta(item);
      return '<button class="history-item" data-action="' + action + '" data-task-id="' + attr(item.task_id || '') + '" data-query="' + attr(item.query || '') + '" data-method="' + attr(item.method || 'D+') + '" data-revision="' + attr(item.revision || 'HEAD') + '"><div class="history-item-head"><div style="min-width:0"><div class="history-item-title">' + esc(title) + '</div><div class="history-meta">' + esc(meta) + '</div></div><span class="history-outcome">' + esc(statusText(outcome)) + '</span></div><div class="history-stats">' + historyStats(item) + '</div></button>';
    }).join('');
  }

  function historyRepairMeta(item) {
    const parts = ['Repair', item.revision ? 'Revision ' + revisionLabel(app.project, item.revision) : '', fmtTime(item.created_at)];
    return parts.filter(Boolean).join(' · ');
  }
  function historySearchMeta(item) {
    const parts = ['Search', item.revision ? 'Revision ' + revisionLabel(app.project, item.revision) : '', fmtTime(item.created_at)];
    return parts.filter(Boolean).join(' · ');
  }
  function historyStats(item) {
    if (item.type !== 'repair') {
      const timing = item.timing || {};
      return '<span class="history-stat">' + esc(item.file_count || 0) + ' files</span><span class="history-stat">' + esc(item.function_count || 0) + ' functions</span>' + (timing.total_ms != null ? '<span class="history-stat">' + esc(Number(timing.total_ms).toFixed(0)) + ' ms</span>' : '');
    }
    const timing = item.timing || {};
    const stats = [];
    if (item.retrieval_count != null) stats.push('<span class="history-stat">' + esc(item.retrieval_count) + ' retrieval' + (Number(item.retrieval_count) === 1 ? '' : 's') + '</span>');
    if (item.attempt_count != null) stats.push('<span class="history-stat">' + esc(item.attempt_count) + ' round' + (Number(item.attempt_count) === 1 ? '' : 's') + '</span>');
    if (timing.total_seconds != null) stats.push('<span class="history-stat">' + esc(formatSeconds(timing.total_seconds)) + '</span>');
    stats.push(historyUsageStat(item));
    return stats.join('');
  }
  function historyUsageStat(item) {
    const attempts = item.attempts || [];
    const usages = attempts.map(attempt => attempt.usage || {});
    if (!usages.length) return '<span class="history-stat muted">Usage unavailable</span>';
    if (usages.some(usage => (usage.token_value_kind || 'missing') === 'missing')) {
      return '<span class="history-stat muted">未获取完整用量</span>';
    }
    const total = usages.reduce((sum, usage) => sum + (Number(usage.total_tokens) || 0), 0);
    const exact = usages.every(usage => usage.token_value_kind === 'exact');
    return '<span class="history-stat">' + esc(formatNumber(total)) + ' tokens' + (exact ? '' : ' · lower bound') + '</span>';
  }

  function collectSearch() {
    return {
      type: 'search', query: $('search-query').value.trim(), method: 'D+',
      revision: $('search-revision').value, topK: Number($('search-topk').value)
    };
  }
  function collectRepair() {
    return {
      type: 'repair', issue: $('repair-issue').value.trim(), method: 'D+',
      revision: $('repair-revision').value, testCommand: $('repair-test-command').value,
      testPythonPath: $('repair-test-python').value,
      targetTests: $('repair-target-tests').value, regressionTests: $('repair-regression-tests').value,
      maxAttempts: Number($('repair-attempts').value), codexTimeout: Number($('repair-codex-timeout').value),
      testTimeout: Number($('repair-test-timeout').value), contextBudgetTokens: Number($('repair-context-budget').value),
      topK: Number($('repair-topk').value)
    };
  }
  function fillRepairForm(request) {
    if (!request) return;
    if (request.issue) $('repair-issue').value = request.issue;
    $('repair-revision').value = String(request.revision || 'HEAD').toUpperCase() === 'WORKTREE' ? 'WORKTREE' : 'HEAD';
    $('repair-test-command').value = request.test_command || '';
    $('repair-test-python').value = request.test_python_path || '';
    $('repair-target-tests').value = (request.target_tests || []).join('\n');
    $('repair-regression-tests').value = (request.regression_tests || []).join('\n');
    if (request.test_timeout_seconds) $('repair-test-timeout').value = String(request.test_timeout_seconds);
  }

  document.querySelectorAll('.tab').forEach(node => node.addEventListener('click', () => setTab(node.dataset.tab)));
  document.addEventListener('click', event => {
    const target = event.target.closest('[data-action]');
    if (!target) return;
    const action = target.dataset.action;
    if (action === 'connect') { app.busy.connect = true; renderBackend(); post('connect'); return; }
    if (action === 'installRuntime') { app.busy.install = true; app.busy.connect = true; renderRuntime(); renderBackend(); post('installRuntime'); return; }
    if (action === 'index') { post('index', { revision: target.dataset.revision || 'HEAD', includeDense: target.dataset.dense !== 'false' }); return; }
    if (action === 'indexSelected') { const select = $('workspace-revision'); post('index', { revision: select ? select.value : 'HEAD', includeDense: true }); return; }
    if (action === 'refreshHistory') { post('refreshHistory'); return; }
    if (action === 'openSettings') { post('openSettings'); return; }
    if (action === 'showLogs') { post('showLogs'); return; }
    if (action === 'reloadWindow') { post('reloadWindow'); return; }
    if (action === 'restartBackend') { post('restartBackend'); return; }
    if (action === 'openLocation') { post('openLocation', { path: target.dataset.path, line: target.dataset.line, endLine: target.dataset.endLine, revision: target.dataset.revision, sourceKind: target.dataset.sourceKind }); return; }
    if (action === 'openDiff') { post('openDiff', { taskId: target.dataset.taskId, file: target.dataset.file }); return; }
    if (action === 'applyPatch') { post('applyPatch', { taskId: target.dataset.taskId }); return; }
    if (action === 'rollbackPatch') { post('rollbackPatch', { taskId: target.dataset.taskId }); return; }
    if (action === 'rejectPatch') { post('rejectPatch', { taskId: target.dataset.taskId }); return; }
    if (action === 'openTestLog') { post('openTestLog', { taskId: target.dataset.taskId, attempt: Number(target.dataset.attempt || 1) }); return; }
    if (action === 'retryTests') {
      const config = collectRepair();
      post('retryTests', {
        taskId: target.dataset.taskId,
        testCommand: config.testCommand, testPythonPath: config.testPythonPath,
        targetTests: config.targetTests, regressionTests: config.regressionTests,
        testTimeout: config.testTimeout,
      });
      return;
    }
    if (action === 'loadTask') { post('loadTask', { taskId: target.dataset.taskId }); setTab('repair'); return; }
    if (action === 'rerunSearch') { $('search-query').value = target.dataset.query || ''; $('search-revision').value = target.dataset.revision || 'HEAD'; setTab('search'); app.searchLoading = true; renderSearch(); post('search', collectSearch()); return; }
  });

  $('search-form').addEventListener('submit', event => {
    event.preventDefault();
    if (!app.project) { toast('Connect a Git project first.', 'error'); return; }
    const request = collectSearch();
    if (!request.query) { toast('Enter a natural-language issue.', 'error'); return; }
    app.searchLoading = true; renderSearch(); post('search', request);
  });
  $('repair-form').addEventListener('submit', event => {
    event.preventDefault();
    if (!app.project) { toast('Connect a Git project first.', 'error'); return; }
    if (!app.trust) { toast('Grant VS Code workspace trust before running repair.', 'error'); return; }
    const request = collectRepair();
    if (request.issue.length < 5) { toast('Describe the bug in at least a few words.', 'error'); return; }
    app.busy.repair = true; app.events = []; app.patch = null; app.tests = []; renderRepair(); post('repair', request);
  });
  els.cancelRepair.addEventListener('click', () => { if (app.task) post('cancelRepair', { taskId: app.task.task_id }); });

  window.addEventListener('message', event => {
    const message = event.data || {};
    switch (message.type) {
      case 'init':
        if (message.data) {
          app.backend = message.data.backend || app.backend;
          app.project = message.data.project || app.project;
          app.commits = message.data.commits || app.commits;
          app.trust = Boolean(message.data.trust);
          app.defaults = { method: message.data.defaultMethod || 'D+', testCommand: message.data.defaultTestCommand || '' };
          if (!$('repair-test-command').value) $('repair-test-command').value = app.defaults.testCommand;
          renderAll();
        }
        break;
      case 'backend': app.backend = message.data || app.backend; app.busy.connect = false; app.busy.install = false; renderBackend(); renderWorkspace(); save(); break;
      case 'workspace': app.project = message.data.project; app.commits = message.data.commits || []; app.history = message.data.history || []; app.meta = message.data.meta || null; app.liveIndex = null; renderWorkspace(); renderHistory(); save(); break;
      case 'indexStatus': app.liveIndex = message.data; renderWorkspace(); save(); break;
      case 'trust': app.trust = Boolean(message.trusted); renderTrust(); save(); break;
      case 'searchLoading': app.searchLoading = Boolean(message.loading); els.searchButton.disabled = app.searchLoading; renderSearch(); break;
      case 'searchResults': app.search = message.data; app.searchLoading = false; els.searchButton.disabled = false; renderSearch(); save(); break;
      case 'task':
        app.task = message.data; app.events = message.events || []; app.patch = message.patch || null; app.tests = message.tests || []; app.testRetries = message.testRetries || []; app.busy.repair = false;
        if (message.syncForm && message.request) fillRepairForm(message.request);
        renderRepair(); save(); break;
      case 'taskEvent': if (!app.task || app.task.task_id === message.taskId) { app.events.push(message.event); app.events = app.events.slice(-220); renderRepair(); save(); } break;
      case 'history': app.history = message.data || []; renderHistory(); save(); break;
      case 'patchApplied': if (app.task) { app.task.apply = message.data; renderRepair(); save(); } toast('Patch applied. A rollback backup was recorded.', 'success'); break;
      case 'patchRolledBack': if (app.task) { app.task.apply = message.data; renderRepair(); save(); } toast('CodeIR patch rolled back safely.', 'success'); break;
      case 'patchRejected': toast('Patch rejected. The diff remains in task history.', 'success'); break;
      case 'notice': toast(message.message || '', message.level || 'info'); break;
      case 'error': app.busy.connect = false; app.busy.install = false; app.busy.search = false; app.searchLoading = false; app.busy.repair = false; renderAll(); showBanner(message.message || 'CodeIR operation failed.', 'error'); toast(message.message || 'Operation failed.', 'error'); save(); break;
      default: break;
    }
  });

  function renderAll() { renderBackend(); renderWorkspace(); renderSearch(); renderTrust(); renderRepair(); renderHistory(); syncRevisionSelects(); }
  setInterval(() => {
    if (app.task && !['completed', 'failed', 'cancelled', 'rejected'].includes(String(app.task.status))) post('pollTask', { taskId: app.task.task_id });
  }, 1600);

  renderAll();
  post('ready');
}());
