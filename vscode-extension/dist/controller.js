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
exports.WorkbenchController = void 0;
const vscode = __importStar(require("vscode"));
const api_1 = require("./api");
const diff_1 = require("./diff");
const fileProvider_1 = require("./fileProvider");
const webview_1 = require("./webview");
class WorkbenchController {
    api;
    backend;
    context;
    provider;
    project;
    commits = [];
    currentSearch;
    currentTask;
    eventCursor = 0;
    streamController;
    indexTimer;
    indexRevision = 'HEAD';
    diff;
    fileProvider;
    constructor(api, backend, context) {
        this.api = api;
        this.backend = backend;
        this.context = context;
        this.diff = new diff_1.DiffService(api, context.globalStorageUri);
        this.fileProvider = new fileProvider_1.RevisionFileProvider(api);
        context.subscriptions.push(vscode.workspace.registerTextDocumentContentProvider(fileProvider_1.RevisionFileProvider.scheme, this.fileProvider));
        context.subscriptions.push(vscode.workspace.onDidChangeWorkspaceFolders(() => void this.refresh()));
        context.subscriptions.push(vscode.workspace.onDidChangeConfiguration(event => {
            if (event.affectsConfiguration('codeir.backend.url') || event.affectsConfiguration('codeir.backend.apiToken')) {
                void this.post({ type: 'notice', level: 'warning', message: 'Backend connection settings changed. Reload the window to use the new URL or token.' });
            }
        }));
    }
    createProvider() {
        this.provider = new webview_1.WorkbenchViewProvider(this.context.extensionUri, message => this.handleMessage(message), () => this.onReady());
        return this.provider;
    }
    reveal() { this.provider?.reveal(); }
    async connect() {
        await this.post({ type: 'backend', data: { connected: false, message: 'Connecting to CodeIR backend…' } });
        const state = await this.backend.ensure();
        await this.post({ type: 'backend', data: state });
        if (state.connected) {
            await this.refresh();
        }
        else {
            await this.post({ type: 'error', message: state.message });
        }
    }
    async installRuntime() {
        await this.post({ type: 'notice', level: 'info', message: 'Installing the isolated CodeIR runtime. This can take several minutes.' });
        const state = await this.backend.installRuntime();
        await this.post({ type: 'backend', data: state });
        if (state.connected) {
            await this.refresh();
        }
        else {
            await this.post({ type: 'error', message: state.message });
        }
    }
    async indexCurrentRevision() {
        const revision = this.indexRevision || 'HEAD';
        await this.startIndex(revision, true, false);
        this.reveal();
    }
    dispose() {
        this.streamController?.abort();
        if (this.indexTimer) {
            clearInterval(this.indexTimer);
        }
    }
    async onReady() {
        await this.post({ type: 'init', data: {
                backend: this.backend.state,
                project: this.project,
                commits: this.commits,
                trust: vscode.workspace.isTrusted,
                defaultMethod: 'D+',
                defaultTestCommand: defaultTestCommand(),
            } });
        void this.connect();
    }
    async refresh() {
        const state = await this.backend.check();
        await this.post({ type: 'backend', data: state });
        if (!state.connected) {
            return;
        }
        try {
            const project = await this.resolveProject();
            this.project = project;
            this.commits = await this.api.get(`/api/projects/${encodeURIComponent(String(project.project_id))}/commits?limit=120`);
            const [history, meta] = await Promise.all([
                this.api.get(`/api/history?project_id=${encodeURIComponent(String(project.project_id))}&limit=60`),
                this.api.get('/api/meta'),
            ]);
            await this.post({ type: 'workspace', data: { project, commits: this.commits, history, meta } });
            await this.post({ type: 'trust', trusted: vscode.workspace.isTrusted });
        }
        catch (error) {
            await this.post({ type: 'error', message: error instanceof Error ? error.message : String(error) });
        }
    }
    async resolveProject() {
        const folder = vscode.workspace.workspaceFolders?.[0];
        if (!folder) {
            throw new Error('Open a Python Git project folder before using CodeIR.');
        }
        const backendPath = this.backend.toBackendPath(folder.uri.fsPath);
        return this.api.post('/api/projects/register', { path: backendPath });
    }
    async handleMessage(message) {
        const type = String(message.type || '');
        try {
            switch (type) {
                case 'ready':
                    await this.onReady();
                    break;
                case 'refresh':
                case 'connect':
                    await this.connect();
                    break;
                case 'installRuntime':
                    await this.installRuntime();
                    break;
                case 'restartBackend': {
                    const state = await this.backend.restart();
                    await this.post({ type: 'backend', data: state });
                    if (state.connected) {
                        await this.refresh();
                    }
                    break;
                }
                case 'openSettings':
                    await vscode.commands.executeCommand('workbench.action.openSettings', '@ext:codeir.codeir-intelligent-code-retrieval-repair');
                    break;
                case 'index':
                    await this.startIndex(String(message.revision || 'HEAD'), Boolean(message.includeDense ?? true), Boolean(message.force ?? false));
                    break;
                case 'search':
                    await this.runSearch(message);
                    break;
                case 'repair':
                    await this.createRepair(message);
                    break;
                case 'cancelRepair':
                    if (this.currentTask) {
                        await this.api.post(`/api/tasks/${encodeURIComponent(String(this.currentTask.task_id))}/cancel`);
                    }
                    break;
                case 'retryTests':
                    await this.retryTests(String(message.taskId || this.currentTask?.task_id || ''), message);
                    break;
                case 'pollTask':
                    if (message.taskId) {
                        await this.loadTask(String(message.taskId));
                    }
                    else if (this.currentTask) {
                        await this.loadTask(String(this.currentTask.task_id));
                    }
                    break;
                case 'loadTask':
                    await this.loadTask(String(message.taskId), true);
                    break;
                case 'openLocation':
                    await (0, fileProvider_1.openCodeLocation)(this.fileProvider, {
                        projectId: this.project ? String(this.project.project_id) : undefined,
                        revision: String(message.revision || this.project?.head || 'HEAD'),
                        sourceKind: message.sourceKind ? String(message.sourceKind) : undefined,
                        path: String(message.path),
                        line: Number(message.line || 1),
                        endLine: Number(message.endLine || message.line || 1),
                    });
                    break;
                case 'openDiff':
                    await this.diff.open(String(message.taskId), String(message.file), message.title ? String(message.title) : undefined);
                    break;
                case 'applyPatch':
                    await this.applyPatch(String(message.taskId));
                    break;
                case 'rollbackPatch':
                    await this.rollbackPatch(String(message.taskId));
                    break;
                case 'rejectPatch':
                    await this.rejectPatch(String(message.taskId));
                    break;
                case 'refreshHistory':
                    await this.refreshHistory();
                    break;
                case 'showLogs':
                    this.backend.showLogs();
                    break;
                case 'openTestLog':
                    await this.openTestLog(String(message.taskId), Number(message.attempt || 1));
                    break;
                case 'reloadWindow':
                    await vscode.commands.executeCommand('workbench.action.reloadWindow');
                    break;
                default:
                    break;
            }
        }
        catch (error) {
            await this.post({ type: 'error', message: error instanceof Error ? error.message : String(error) });
        }
    }
    async startIndex(revision, includeDense, force) {
        if (!this.project) {
            await this.refresh();
        }
        if (!this.project) {
            throw new Error('No registered CodeIR project.');
        }
        this.indexRevision = revision;
        const projectId = String(this.project.project_id);
        const status = await this.api.post(`/api/projects/${encodeURIComponent(projectId)}/index`, {
            revision, include_dense: includeDense, force,
        });
        await this.post({ type: 'indexStatus', data: status });
        if (this.indexTimer) {
            clearInterval(this.indexTimer);
        }
        this.indexTimer = setInterval(async () => {
            try {
                const fresh = await this.api.get(`/api/projects/${encodeURIComponent(projectId)}/index/status?revision=${encodeURIComponent(revision)}`);
                await this.post({ type: 'indexStatus', data: fresh });
                if (['ready', 'stale', 'error', 'missing'].includes(String(fresh.status))) {
                    if (this.indexTimer) {
                        clearInterval(this.indexTimer);
                        this.indexTimer = undefined;
                    }
                    await this.refresh();
                }
            }
            catch (error) {
                if (this.indexTimer) {
                    clearInterval(this.indexTimer);
                    this.indexTimer = undefined;
                }
                await this.post({ type: 'error', message: error instanceof Error ? error.message : String(error) });
            }
        }, 900);
    }
    async runSearch(message) {
        if (!this.project) {
            throw new Error('No registered CodeIR project.');
        }
        const body = {
            project_id: this.project.project_id,
            query: String(message.query || ''),
            method: 'D+',
            revision: String(message.revision || 'HEAD'),
            top_k: Number(message.topK || 12),
            include_functions: true,
            context_budget_tokens: Number(message.contextBudgetTokens || 5000),
        };
        await this.post({ type: 'searchLoading', loading: true });
        try {
            const result = await this.api.post('/api/search', body);
            this.currentSearch = result;
            await this.post({ type: 'searchResults', data: result });
            await this.refreshHistory();
        }
        finally {
            await this.post({ type: 'searchLoading', loading: false });
        }
    }
    async createRepair(message) {
        if (!this.project) {
            throw new Error('No registered CodeIR project.');
        }
        if (!vscode.workspace.isTrusted) {
            throw new Error('VS Code workspace trust is required before CodeIR can run Codex or tests.');
        }
        const split = (value) => String(value || '').split(/[\n,]/).map(item => item.trim()).filter(Boolean);
        const body = {
            issue: String(message.issue || ''),
            method: 'D+',
            revision: String(message.revision || 'HEAD'),
            test_command: String(message.testCommand || '').trim() || null,
            test_python_path: String(message.testPythonPath || '').trim() || null,
            target_tests: split(message.targetTests),
            regression_tests: split(message.regressionTests),
            max_attempts: Number(message.maxAttempts || 2),
            codex_timeout_seconds: Number(message.codexTimeout || 600),
            test_timeout_seconds: Number(message.testTimeout || 1200),
            context_budget_tokens: Number(message.contextBudgetTokens || 5000),
            top_k: Number(message.topK || 10),
        };
        const task = await this.api.post(`/api/projects/${encodeURIComponent(String(this.project.project_id))}/repair`, body);
        await this.attachTask(task);
    }
    async loadTask(taskId, syncForm = false) {
        const task = await this.api.get(`/api/tasks/${encodeURIComponent(taskId)}`);
        const events = await this.api.get(`/api/tasks/${encodeURIComponent(taskId)}/events/history`);
        let patch;
        if (task.final_patch?.present || task.status === 'completed') {
            try {
                patch = await this.api.get(`/api/tasks/${encodeURIComponent(taskId)}/patch`);
            }
            catch {
                patch = undefined;
            }
        }
        const tests = [];
        for (const attempt of task.attempts ?? []) {
            try {
                tests.push(await this.api.get(`/api/tasks/${encodeURIComponent(taskId)}/tests?attempt=${Number(attempt.attempt)}`));
            }
            catch { /* Test result is optional for cancelled or unavailable attempts. */ }
        }
        const testRetries = [];
        for (const retry of task.test_retries ?? []) {
            const result = retry.test_result;
            if (result) {
                testRetries.push(result);
            }
        }
        this.currentTask = task;
        this.eventCursor = events.reduce((max, event) => Math.max(max, Number(event.seq || 0)), 0);
        await this.post({ type: 'task', data: task, events, patch, tests, testRetries, request: task.request, syncForm });
        if (!['completed', 'failed', 'cancelled', 'rejected'].includes(String(task.status))) {
            this.startStream(taskId);
        }
    }
    async attachTask(task) {
        this.currentTask = task;
        this.eventCursor = 0;
        await this.post({ type: 'task', data: task, events: [] });
        this.startStream(String(task.task_id));
    }
    startStream(taskId) {
        this.streamController?.abort();
        this.streamController = new AbortController();
        const controller = this.streamController;
        void (async () => {
            let retries = 0;
            while (!controller.signal.aborted) {
                try {
                    await this.api.streamEvents(taskId, this.eventCursor, event => {
                        this.eventCursor = Math.max(this.eventCursor, Number(event.seq || 0));
                        void this.post({ type: 'taskEvent', taskId, event });
                    }, controller.signal);
                    break;
                }
                catch (error) {
                    if (controller.signal.aborted) {
                        break;
                    }
                    retries += 1;
                    if (retries > 5) {
                        await this.post({ type: 'notice', level: 'warning', message: 'Live task stream disconnected; polling remains active.' });
                        break;
                    }
                    await sleep(800 * retries);
                }
            }
        })();
    }
    async retryTests(taskId, message) {
        if (!taskId) {
            throw new Error('Load a repair task before retrying tests.');
        }
        if (!vscode.workspace.isTrusted) {
            throw new Error('Workspace trust is required to run tests.');
        }
        const split = (value) => String(value || '').split(/[\n,]/).map(item => item.trim()).filter(Boolean);
        const body = {
            test_command: String(message.testCommand || '').trim() || null,
            test_python_path: String(message.testPythonPath || '').trim() || null,
            target_tests: split(message.targetTests),
            regression_tests: split(message.regressionTests),
            test_timeout_seconds: Number(message.testTimeout || 1200),
        };
        await this.api.post(`/api/tasks/${encodeURIComponent(taskId)}/tests/retry`, body);
        await this.loadTask(taskId);
    }
    async applyPatch(taskId) {
        if (!vscode.workspace.isTrusted) {
            throw new Error('Workspace trust is required to apply patches.');
        }
        const patch = await this.api.get(`/api/tasks/${encodeURIComponent(taskId)}/patch`);
        const files = patch.files ?? [];
        if (!files.length) {
            throw new Error('This task has no applicable patch.');
        }
        const project = this.project ? await this.api.get(`/api/projects/${encodeURIComponent(String(this.project.project_id))}`) : undefined;
        const head = project?.head ? String(project.head) : undefined;
        const confirm = await vscode.window.showWarningMessage(`Apply this patch to ${files.length} file${files.length === 1 ? '' : 's'}? Your current worktree will be modified.`, { modal: true, detail: files.join('\n') }, 'Apply patch');
        if (confirm !== 'Apply patch') {
            return;
        }
        try {
            const applied = await this.api.post(`/api/tasks/${encodeURIComponent(taskId)}/patch/apply`, {
                expected_head: head, allow_same_files_dirty: false,
            });
            await this.post({ type: 'patchApplied', data: applied });
        }
        catch (error) {
            if (error instanceof api_1.ApiError && error.status === 409 && error.payload && typeof error.payload === 'object') {
                const payload = error.payload;
                const dirty = payload.dirty_files ?? [];
                if (dirty.length) {
                    const override = await vscode.window.showWarningMessage('The patch touches files with uncommitted changes. CodeIR will first verify the patch context, then back up every affected file for safe rollback.', { modal: true, detail: dirty.join('\n') }, 'Apply with backup');
                    if (override === 'Apply with backup') {
                        const applied = await this.api.post(`/api/tasks/${encodeURIComponent(taskId)}/patch/apply`, {
                            expected_head: head, allow_same_files_dirty: true,
                        });
                        await this.post({ type: 'patchApplied', data: applied });
                        return;
                    }
                }
            }
            throw error;
        }
    }
    async rollbackPatch(taskId) {
        const confirm = await vscode.window.showWarningMessage('Restore every file changed by this CodeIR patch?', { modal: true }, 'Undo CodeIR patch');
        if (confirm !== 'Undo CodeIR patch') {
            return;
        }
        const task = await this.api.get(`/api/tasks/${encodeURIComponent(taskId)}`);
        const head = String(task.apply?.head || task.revision?.commit || '');
        const rolled = await this.api.post(`/api/tasks/${encodeURIComponent(taskId)}/patch/rollback`, { expected_head: head });
        await this.post({ type: 'patchRolledBack', data: rolled });
        this.fileProvider.refresh();
    }
    async rejectPatch(taskId) {
        const confirm = await vscode.window.showWarningMessage('Reject this patch? The task and diff remain in history.', { modal: true }, 'Reject patch');
        if (confirm !== 'Reject patch') {
            return;
        }
        const data = await this.api.post(`/api/tasks/${encodeURIComponent(taskId)}/patch/reject`);
        await this.post({ type: 'patchRejected', data });
        await this.loadTask(taskId);
    }
    async refreshHistory() {
        if (!this.project) {
            return;
        }
        const history = await this.api.get(`/api/history?project_id=${encodeURIComponent(String(this.project.project_id))}&limit=80`);
        await this.post({ type: 'history', data: history });
    }
    async openTestLog(taskId, attempt) {
        const tests = await this.api.get(`/api/tasks/${encodeURIComponent(taskId)}/tests?attempt=${attempt}`);
        const document = await vscode.workspace.openTextDocument({ language: 'log', content: String(tests.output || tests.reason || 'No test log available.') });
        await vscode.window.showTextDocument(document, { preview: true });
    }
    async post(message) { await this.provider?.post(message); }
}
exports.WorkbenchController = WorkbenchController;
function defaultTestCommand() {
    const configured = vscode.workspace.getConfiguration('codeir').get('test.command', '').trim();
    if (configured) {
        return configured;
    }
    // A plain pytest invocation works for most Python projects opened as a folder.
    return '{python} -m pytest -q {targets} {regression}';
}
function sleep(ms) { return new Promise(resolve => setTimeout(resolve, ms)); }
//# sourceMappingURL=controller.js.map