"use strict";
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function(o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function(o, v) {
    o["default"] = v;
});
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function(o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o) if (Object.prototype.hasOwnProperty.call(o, k)) ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule) return mod;
        var result = {};
        if (mod != null) for (var k = ownKeys(mod), i = 0; i < k.length; i++) if (k[i] !== "default") __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
Object.defineProperty(exports, "__esModule", { value: true });
exports.WorkbenchViewProvider = void 0;
const vscode = __importStar(require("vscode"));
class WorkbenchViewProvider {
    extensionUri;
    onMessage;
    onReady;
    static viewId = 'codeir.workbench';
    view;
    constructor(extensionUri, onMessage, onReady) {
        this.extensionUri = extensionUri;
        this.onMessage = onMessage;
        this.onReady = onReady;
    }
    resolveWebviewView(view) {
        this.view = view;
        view.webview.options = {
            enableScripts: true,
            localResourceRoots: [vscode.Uri.joinPath(this.extensionUri, 'media')],
        };
        view.webview.html = this.html(view.webview);
        view.webview.onDidReceiveMessage(async (message) => {
            try {
                await this.onMessage(message);
            }
            catch (error) {
                await this.post({ type: 'error', message: error instanceof Error ? error.message : String(error) });
            }
        });
        void this.onReady();
    }
    async post(message) {
        await this.view?.webview.postMessage(message);
    }
    reveal() { this.view?.show?.(true); }
    html(webview) {
        const nonce = getNonce();
        const script = webview.asWebviewUri(vscode.Uri.joinPath(this.extensionUri, 'media', 'main.js'));
        const style = webview.asWebviewUri(vscode.Uri.joinPath(this.extensionUri, 'media', 'main.css'));
        const icon = webview.asWebviewUri(vscode.Uri.joinPath(this.extensionUri, 'media', 'icon.svg'));
        return `<!doctype html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src ${webview.cspSource}; style-src ${webview.cspSource}; script-src 'nonce-${nonce}';">
  <link rel="stylesheet" href="${style}">
  <title>CodeIR</title>
</head>
<body>
  <div class="app-shell">
    <header class="topbar">
      <div class="brand"><img src="${icon}" alt=""><div><strong>CodeIR</strong><span>Intelligent Retrieval &amp; Repair</span></div></div>
      <button id="connection-pill" class="connection-pill" data-action="connect" title="Connect or start backend"><span class="status-dot"></span><span id="connection-label">Connecting</span></button>
    </header>
    <nav class="tabs" aria-label="CodeIR views">
      <button class="tab active" data-tab="workspace">Workspace</button>
      <button class="tab" data-tab="search">Search</button>
      <button class="tab" data-tab="repair">Repair</button>
      <button class="tab" data-tab="history">History</button>
    </nav>
    <div id="global-banner" class="banner hidden"></div>
    <main>
      <section id="panel-workspace" class="panel active">
        <div class="section-heading"><div><p class="eyebrow">Workspace</p><h1 id="project-name">No project connected</h1></div><button class="ghost small" data-action="openSettings">Settings</button></div>
        <div id="workspace-content" class="stack"><div class="empty-state"><span class="empty-mark">IR</span><h2>Open a Python Git project</h2><p>CodeIR will inspect the selected revision, build a version-keyed index, and keep committed code separate from your working tree.</p><button class="primary" data-action="connect">Connect workspace</button></div></div>
      </section>
      <section id="panel-search" class="panel">
        <div class="section-heading"><div><p class="eyebrow">Search</p><h1>Find the code behind a bug</h1></div><span id="search-scope" class="micro-badge">No revision</span></div>
        <form id="search-form" class="composer">
          <label class="field-label" for="search-query">Natural-language issue</label>
          <textarea id="search-query" rows="5" placeholder="Describe the behavior, include traceback text or symbol names if available…"></textarea>
          <div class="control-grid">
            <label>Strategy<select id="search-method"><option value="D+" selected>D+ · Selective adaptive</option><option value="D">D · Adaptive</option><option value="B">B · File hybrid</option><option value="C">C · File + function</option><option value="E">E · Feedback retry</option><option value="A">A · Native Codex</option></select></label>
            <label>Revision<select id="search-revision"><option value="HEAD">Committed HEAD</option><option value="WORKTREE">Working tree</option></select></label>
            <label>Results<select id="search-topk"><option>8</option><option selected>12</option><option>20</option></select></label>
          </div>
          <div class="form-footer"><span id="search-hint" class="hint">Evidence stays within one Git revision.</span><button class="primary" type="submit" id="search-button">Search code</button></div>
        </form>
        <div id="search-results" class="stack results-stack"><div class="empty-state compact"><p>Results will appear here with file, function, line, score, and retrieval source.</p></div></div>
      </section>
      <section id="panel-repair" class="panel">
        <div class="section-heading"><div><p class="eyebrow">Repair</p><h1>Repair, test, and review</h1></div><span id="repair-state" class="state-pill idle">Idle</span></div>
        <form id="repair-form" class="composer repair-composer">
          <label class="field-label" for="repair-issue">Bug description</label>
          <textarea id="repair-issue" rows="6" placeholder="What should happen? What currently happens? Include errors and symbols."></textarea>
          <div class="control-grid two">
            <label>Strategy<select id="repair-method"><option value="D+" selected>D+ · Selective adaptive</option><option value="D">D · Adaptive</option><option value="A">A · Native Codex</option><option value="B">B · File retrieval</option><option value="C">C · File + function</option><option value="E">E · Feedback retry</option></select></label>
            <label>Revision<select id="repair-revision"><option value="HEAD">Committed HEAD</option><option value="WORKTREE">Working tree</option></select></label>
            <label class="wide">Test command<input id="repair-test-command" placeholder="{python} -m pytest -q {targets} {regression}" title="Runs in the isolated workspace. {python} resolves to the validated project or backend interpreter; {targets} and {regression} expand to the selectors below."></label>
            <label class="wide">Python path<input id="repair-test-python" placeholder="Project or backend interpreter; leave empty for automatic selection" title="Accepts Windows, WSL, relative project, or command paths. CodeIR validates Python and pytest before invoking Codex."></label>
            <label>Target tests<input id="repair-target-tests" placeholder="tests/test_x.py::test_bug" title="One pytest selector per line or comma. Required for the conservative target verification label."></label>
            <label>Regression tests<input id="repair-regression-tests" placeholder="tests/test_x.py::test_existing" title="One pytest selector per line or comma. Use normal business tests that must keep passing."></label>
            <label>Attempts<select id="repair-attempts"><option>1</option><option selected>2</option><option>3</option></select></label>
          </div>
          <details class="advanced"><summary>Timeouts and context</summary><div class="control-grid two"><label>Codex hard limit (s)<input id="repair-codex-timeout" type="number" value="600" min="30" max="3600"></label><label>Test timeout (s)<input id="repair-test-timeout" type="number" value="1200" min="10" max="7200"></label><label>Evidence token budget<input id="repair-context-budget" type="number" value="5000" min="500" max="50000"></label><label>Top K<input id="repair-topk" type="number" value="10" min="1" max="50"></label></div></details>
          <div class="form-footer"><span id="trust-hint" class="hint"></span><div class="button-row"><button type="button" class="ghost" id="cancel-repair" data-action="cancelRepair" disabled>Cancel</button><button class="primary" type="submit" id="repair-button">Start repair</button></div></div>
        </form>
        <div id="repair-progress" class="progress-shell hidden"><div class="progress-meta"><span id="progress-label">Preparing</span><strong id="progress-value">0%</strong></div><div class="progress-track"><div id="progress-bar"></div></div></div>
        <div id="repair-output" class="stack"></div>
      </section>
      <section id="panel-history" class="panel">
        <div class="section-heading"><div><p class="eyebrow">History</p><h1>Search and repair activity</h1></div><button class="ghost small" data-action="refreshHistory">Refresh</button></div>
        <div id="history-list" class="stack"><div class="empty-state compact"><p>Persistent search and repair records will appear here.</p></div></div>
      </section>
    </main>
    <div id="toast" class="toast hidden"></div>
  </div>
  <script nonce="${nonce}" src="${script}"></script>
</body>
</html>`;
    }
}
exports.WorkbenchViewProvider = WorkbenchViewProvider;
function getNonce() {
    const chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789';
    let text = '';
    for (let i = 0; i < 32; i++) {
        text += chars.charAt(Math.floor(Math.random() * chars.length));
    }
    return text;
}
//# sourceMappingURL=webview.js.map