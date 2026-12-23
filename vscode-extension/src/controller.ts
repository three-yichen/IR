import * as path from 'path';
import * as vscode from 'vscode';
import { ApiClient, ApiError } from './api';
import { BackendManager } from './backend';
import { DiffService } from './diff';
import { RevisionFileProvider, openCodeLocation } from './fileProvider';
import { WorkbenchViewProvider } from './webview';

type Json = Record<string, unknown>;

export class WorkbenchController implements vscode.Disposable {
  private provider: WorkbenchViewProvider | undefined;
  private project: Json | undefined;
  private commits: Json[] = [];
  private currentSearch: Json | undefined;
  private currentTask: Json | undefined;
  private eventCursor = 0;
  private streamController: AbortController | undefined;
  private indexTimer: NodeJS.Timeout | undefined;
  private indexRevision = 'HEAD';
  private readonly diff: DiffService;
  private readonly fileProvider: RevisionFileProvider;

  constructor(
    private readonly api: ApiClient,
    private readonly backend: BackendManager,
    private readonly context: vscode.ExtensionContext,
  ) {
    this.diff = new DiffService(api, context.globalStorageUri);
    this.fileProvider = new RevisionFileProvider(api);
    context.subscriptions.push(vscode.workspace.registerTextDocumentContentProvider(RevisionFileProvider.scheme, this.fileProvider));
    context.subscriptions.push(vscode.workspace.onDidChangeWorkspaceFolders(() => void this.refresh()));
    context.subscriptions.push(vscode.workspace.onDidChangeConfiguration(event => {
      if (event.affectsConfiguration('codeir.backend.url') || event.affectsConfiguration('codeir.backend.apiToken')) {
        void this.post({ type: 'notice', level: 'warning', message: 'Backend connection settings changed. Reload the window to use the new URL or token.' });
      }
    }));
  }

  createProvider(): WorkbenchViewProvider {
    this.provider = new WorkbenchViewProvider(
      this.context.extensionUri,
      message => this.handleMessage(message),
      () => this.onReady(),
    );
    return this.provider;
  }

  reveal(): void { this.provider?.reveal(); }

  async connect(): Promise<void> {
    await this.post({ type: 'backend', data: { connected: false, message: 'Connecting to CodeIR backend…' } });
    const state = await this.backend.ensure();
    await this.post({ type: 'backend', data: state });
    if (state.connected) {
      await this.refresh();
    } else {
      await this.post({ type: 'error', message: state.message });
    }
  }

  async installRuntime(): Promise<void> {
    await this.post({ type: 'notice', level: 'info', message: 'Installing the isolated CodeIR runtime. This can take several minutes.' });
    const state = await this.backend.installRuntime();
    await this.post({ type: 'backend', data: state });
    if (state.connected) {
      await this.refresh();
    } else {
      await this.post({ type: 'error', message: state.message });
    }
  }

  async indexCurrentRevision(): Promise<void> {
    const revision = this.indexRevision || 'HEAD';
    await this.startIndex(revision, true, false);
    this.reveal();
  }

  dispose(): void {
    this.streamController?.abort();
    if (this.indexTimer) { clearInterval(this.indexTimer); }
  }

  private async onReady(): Promise<void> {
    await this.post({ type: 'init', data: {
      backend: this.backend.state,
      project: this.project,
      commits: this.commits,
      trust: vscode.workspace.isTrusted,
      defaultMethod: 'D+',
      defaultTestCommand: defaultTestCommand(),
    }});
    void this.connect();
  }

  private async refresh(): Promise<void> {
    const state = await this.backend.check();
    await this.post({ type: 'backend', data: state });
    if (!state.connected) { return; }
    try {
      const project = await this.resolveProject();
      this.project = project;
      this.commits = await this.api.get<Json[]>(`/api/projects/${encodeURIComponent(String(project.project_id))}/commits?limit=120`);
      const [history, meta] = await Promise.all([
        this.api.get<Json[]>(`/api/history?project_id=${encodeURIComponent(String(project.project_id))}&limit=60`),
        this.api.get<Json>('/api/meta'),
      ]);
      await this.post({ type: 'workspace', data: { project, commits: this.commits, history, meta } });
      await this.post({ type: 'trust', trusted: vscode.workspace.isTrusted });
    } catch (error) {
      await this.post({ type: 'error', message: error instanceof Error ? error.message : String(error) });
    }
  }

  private async resolveProject(): Promise<Json> {
    const folder = vscode.workspace.workspaceFolders?.[0];
    if (!folder) { throw new Error('Open a Python Git project folder before using CodeIR.'); }
    const backendPath = this.backend.toBackendPath(folder.uri.fsPath);
    return this.api.post<Json>('/api/projects/register', { path: backendPath });
  }

  private async handleMessage(message: Json): Promise<void> {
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
          if (state.connected) { await this.refresh(); }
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
          if (this.currentTask) { await this.api.post(`/api/tasks/${encodeURIComponent(String(this.currentTask.task_id))}/cancel`); }
          break;
        case 'retryTests':
          await this.retryTests(String(message.taskId || this.currentTask?.task_id || ''), message);
          break;
        case 'pollTask':
          if (message.taskId) { await this.loadTask(String(message.taskId)); }
          else if (this.currentTask) { await this.loadTask(String(this.currentTask.task_id)); }
          break;
        case 'loadTask':
          await this.loadTask(String(message.taskId), true);
          break;
        case 'openLocation':
          await openCodeLocation(this.fileProvider, {
            projectId: this.project ? String(this.project.project_id) : undefined,
            revision: String(message.revision || (this.project?.head as string) || 'HEAD'),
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
    } catch (error) {
      await this.post({ type: 'error', message: error instanceof Error ? error.message : String(error) });
    }
  }

  private async startIndex(revision: string, includeDense: boolean, force: boolean): Promise<void> {
    if (!this.project) { await this.refresh(); }
    if (!this.project) { throw new Error('No registered CodeIR project.'); }
    this.indexRevision = revision;
    const projectId = String(this.project.project_id);
    const status = await this.api.post<Json>(`/api/projects/${encodeURIComponent(projectId)}/index`, {
      revision, include_dense: includeDense, force,
    });
    await this.post({ type: 'indexStatus', data: status });
    if (this.indexTimer) { clearInterval(this.indexTimer); }
    this.indexTimer = setInterval(async () => {
      try {
        const fresh = await this.api.get<Json>(`/api/projects/${encodeURIComponent(projectId)}/index/status?revision=${encodeURIComponent(revision)}`);
        await this.post({ type: 'indexStatus', data: fresh });
        if (['ready', 'stale', 'error', 'missing'].includes(String(fresh.status))) {
          if (this.indexTimer) { clearInterval(this.indexTimer); this.indexTimer = undefined; }
          await this.refresh();
        }
      } catch (error) {
        if (this.indexTimer) { clearInterval(this.indexTimer); this.indexTimer = undefined; }
        await this.post({ type: 'error', message: error instanceof Error ? error.message : String(error) });
      }
    }, 900);
  }

  private async runSearch(message: Json): Promise<void> {
    if (!this.project) { throw new Error('No registered CodeIR project.'); }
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
      const result = await this.api.post<Json>('/api/search', body);
      this.currentSearch = result;
      await this.post({ type: 'searchResults', data: result });
      await this.refreshHistory();
    } finally {
      await this.post({ type: 'searchLoading', loading: false });
    }
  }

  private async createRepair(message: Json): Promise<void> {
    if (!this.project) { throw new Error('No registered CodeIR project.'); }
    if (!vscode.workspace.isTrusted) {
      throw new Error('VS Code workspace trust is required before CodeIR can run Codex or tests.');
    }
    const split = (value: unknown): string[] => String(value || '').split(/[\n,]/).map(item => item.trim()).filter(Boolean);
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
    const task = await this.api.post<Json>(`/api/projects/${encodeURIComponent(String(this.project.project_id))}/repair`, body);
    await this.attachTask(task);
  }

  private async loadTask(taskId: string, syncForm = false): Promise<void> {
    const task = await this.api.get<Json>(`/api/tasks/${encodeURIComponent(taskId)}`);
    const events = await this.api.get<Json[]>(`/api/tasks/${encodeURIComponent(taskId)}/events/history`);
    let patch: Json | undefined;
    if ((task.final_patch as Json | undefined)?.present || task.status === 'completed') {
      try { patch = await this.api.get<Json>(`/api/tasks/${encodeURIComponent(taskId)}/patch`); } catch { patch = undefined; }
    }
    const tests: Json[] = [];
    for (const attempt of (task.attempts as Json[] | undefined) ?? []) {
      try {
        tests.push(await this.api.get<Json>(`/api/tasks/${encodeURIComponent(taskId)}/tests?attempt=${Number(attempt.attempt)}`));
      } catch { /* Test result is optional for cancelled or unavailable attempts. */ }
    }
    const testRetries: Json[] = [];
    for (const retry of (task.test_retries as Json[] | undefined) ?? []) {
      const result = retry.test_result as Json | undefined;
      if (result) { testRetries.push(result); }
    }
    this.currentTask = task;
    this.eventCursor = events.reduce((max, event) => Math.max(max, Number(event.seq || 0)), 0);
    await this.post({ type: 'task', data: task, events, patch, tests, testRetries, request: task.request, syncForm });
    if (!['completed', 'failed', 'cancelled', 'rejected'].includes(String(task.status))) {
      this.startStream(taskId);
    }
  }

  private async attachTask(task: Json): Promise<void> {
    this.currentTask = task;
    this.eventCursor = 0;
    await this.post({ type: 'task', data: task, events: [] });
    this.startStream(String(task.task_id));
  }

  private startStream(taskId: string): void {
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
        } catch (error) {
          if (controller.signal.aborted) { break; }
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

  private async retryTests(taskId: string, message: Json): Promise<void> {
    if (!taskId) { throw new Error('Load a repair task before retrying tests.'); }
    if (!vscode.workspace.isTrusted) { throw new Error('Workspace trust is required to run tests.'); }
    const split = (value: unknown): string[] => String(value || '').split(/[\n,]/).map(item => item.trim()).filter(Boolean);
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

  private async applyPatch(taskId: string): Promise<void> {
    if (!vscode.workspace.isTrusted) { throw new Error('Workspace trust is required to apply patches.'); }
    const patch = await this.api.get<Json>(`/api/tasks/${encodeURIComponent(taskId)}/patch`);
    const files = (patch.files as string[] | undefined) ?? [];
    if (!files.length) { throw new Error('This task has no applicable patch.'); }
    const project = this.project ? await this.api.get<Json>(`/api/projects/${encodeURIComponent(String(this.project.project_id))}`) : undefined;
    const head = project?.head ? String(project.head) : undefined;
    const confirm = await vscode.window.showWarningMessage(
      `Apply this patch to ${files.length} file${files.length === 1 ? '' : 's'}? Your current worktree will be modified.`,
      { modal: true, detail: files.join('\n') },
      'Apply patch',
    );
    if (confirm !== 'Apply patch') { return; }
    try {
      const applied = await this.api.post<Json>(`/api/tasks/${encodeURIComponent(taskId)}/patch/apply`, {
        expected_head: head, allow_same_files_dirty: false,
      });
      await this.post({ type: 'patchApplied', data: applied });
    } catch (error) {
      if (error instanceof ApiError && error.status === 409 && error.payload && typeof error.payload === 'object') {
        const payload = error.payload as Json;
        const dirty = (payload.dirty_files as string[] | undefined) ?? [];
        if (dirty.length) {
          const override = await vscode.window.showWarningMessage(
            'The patch touches files with uncommitted changes. CodeIR will first verify the patch context, then back up every affected file for safe rollback.',
            { modal: true, detail: dirty.join('\n') },
            'Apply with backup',
          );
          if (override === 'Apply with backup') {
            const applied = await this.api.post<Json>(`/api/tasks/${encodeURIComponent(taskId)}/patch/apply`, {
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

  private async rollbackPatch(taskId: string): Promise<void> {
    const confirm = await vscode.window.showWarningMessage(
      'Restore every file changed by this CodeIR patch?', { modal: true }, 'Undo CodeIR patch',
    );
    if (confirm !== 'Undo CodeIR patch') { return; }
    const task = await this.api.get<Json>(`/api/tasks/${encodeURIComponent(taskId)}`);
    const head = String((task.apply as Json | undefined)?.head || (task.revision as Json | undefined)?.commit || '');
    const rolled = await this.api.post<Json>(`/api/tasks/${encodeURIComponent(taskId)}/patch/rollback`, { expected_head: head });
    await this.post({ type: 'patchRolledBack', data: rolled });
    this.fileProvider.refresh();
  }

  private async rejectPatch(taskId: string): Promise<void> {
    const confirm = await vscode.window.showWarningMessage(
      'Reject this patch? The task and diff remain in history.', { modal: true }, 'Reject patch',
    );
    if (confirm !== 'Reject patch') { return; }
    const data = await this.api.post<Json>(`/api/tasks/${encodeURIComponent(taskId)}/patch/reject`);
    await this.post({ type: 'patchRejected', data });
    await this.loadTask(taskId);
  }

  private async refreshHistory(): Promise<void> {
    if (!this.project) { return; }
    const history = await this.api.get<Json[]>(`/api/history?project_id=${encodeURIComponent(String(this.project.project_id))}&limit=80`);
    await this.post({ type: 'history', data: history });
  }

  private async openTestLog(taskId: string, attempt: number): Promise<void> {
    const tests = await this.api.get<Json>(`/api/tasks/${encodeURIComponent(taskId)}/tests?attempt=${attempt}`);
    const document = await vscode.workspace.openTextDocument({ language: 'log', content: String(tests.output || tests.reason || 'No test log available.') });
    await vscode.window.showTextDocument(document, { preview: true });
  }

  private async post(message: Json): Promise<void> { await this.provider?.post(message); }
}

function defaultTestCommand(): string {
  const configured = vscode.workspace.getConfiguration('codeir').get<string>('test.command', '').trim();
  if (configured) { return configured; }
  // A plain pytest invocation works for most Python projects opened as a folder.
  return '{python} -m pytest -q {targets} {regression}';
}

function sleep(ms: number): Promise<void> { return new Promise(resolve => setTimeout(resolve, ms)); }
