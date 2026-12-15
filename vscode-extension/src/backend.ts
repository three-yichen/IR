import { ChildProcessWithoutNullStreams, spawn } from 'child_process';
import * as fs from 'fs';
import * as path from 'path';
import * as vscode from 'vscode';
import { ApiClient } from './api';

export interface BackendState {
  connected: boolean;
  url: string;
  startedByExtension: boolean;
  message: string;
  version?: string;
}

export class BackendManager implements vscode.Disposable {
  private child: ChildProcessWithoutNullStreams | undefined;
  private startedByExtension = false;
  private lastState: BackendState;
  private readonly output = vscode.window.createOutputChannel('CodeIR Backend', { log: true });

  constructor(private readonly api: ApiClient) {
    this.lastState = {
      connected: false,
      url: api.baseUrl,
      startedByExtension: false,
      message: 'Backend is not connected.',
    };
  }

  get state(): BackendState { return this.lastState; }

  async ensure(): Promise<BackendState> {
    const healthy = await this.check();
    if (healthy.connected) { return healthy; }
    const config = vscode.workspace.getConfiguration('codeir');
    if (!config.get<boolean>('backend.autoStart', true)) {
      this.lastState = { ...this.lastState, connected: false, message: `Backend is unavailable at ${this.api.baseUrl}. Start it or enable auto-start.` };
      return this.lastState;
    }
    await this.start();
    return this.waitForHealth(45_000);
  }

  async check(): Promise<BackendState> {
    try {
      const health = await this.api.health();
      this.lastState = {
        connected: true,
        url: this.api.baseUrl,
        startedByExtension: this.startedByExtension,
        message: 'Backend connected.',
        version: String(health.version ?? ''),
      };
    } catch (error) {
      this.lastState = {
        connected: false,
        url: this.api.baseUrl,
        startedByExtension: this.startedByExtension,
        message: error instanceof Error ? error.message : String(error),
      };
    }
    return this.lastState;
  }

  async waitForHealth(timeoutMs: number): Promise<BackendState> {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      const state = await this.check();
      if (state.connected) { return state; }
      await sleep(700);
    }
    this.lastState = {
      ...this.lastState,
      message: `Backend did not become healthy. See CodeIR Backend logs. ${this.lastState.message}`,
    };
    return this.lastState;
  }

  async start(): Promise<void> {
    const existing = await this.check();
    if (existing.connected || this.child) { return; }
    const config = vscode.workspace.getConfiguration('codeir');
    const transport = resolveTransport(config.get<string>('backend.transport', 'auto'));
    const workspaceRoot = firstWorkspacePath();
    const configuredCwd = config.get<string>('backend.cwd', '').trim();
    const backendCwd = configuredCwd || workspaceRoot || '';
    const backendCwdOnHost = transport === 'wsl' ? toWslPath(backendCwd) : backendCwd;
    let command = config.get<string>('backend.command', '').trim();
    if (!command) {
      const discoveredRoot = discoverBackendRoot(backendCwd);
      if (!discoveredRoot) {
        this.lastState = {
          ...this.lastState,
          message: 'Cannot auto-start: set codeir.backend.cwd or codeir.backend.command to the CodeIR backend checkout.',
        };
        this.output.warn(this.lastState.message);
        return;
      }
      const cwdForCommand = transport === 'wsl' ? toWslPath(discoveredRoot) : discoveredRoot;
      const python = config.get<string>('backend.pythonPath', '').trim() || (transport === 'wsl' ? 'python3' : 'python');
      const url = new URL(this.api.baseUrl);
      command = `cd ${shellQuote(cwdForCommand)} && ${shellQuote(python)} -m codeir.server --host ${shellQuote(url.hostname.replace(/^\[|\]$/g, ''))} --port ${url.port || '8765'}`;
    }
    const envExports = buildBackendEnvironment(config, transport);
    const fullCommand = envExports ? `${envExports}; ${command}` : command;
    this.output.info(`Starting backend (${transport}): ${sanitizeCommand(fullCommand)}`);
    if (transport === 'wsl') {
      this.child = spawn('wsl.exe', ['-e', 'bash', '-lc', fullCommand], {
        cwd: workspaceRoot && fs.existsSync(workspaceRoot) ? workspaceRoot : undefined,
        env: process.env,
        windowsHide: true,
      });
    } else if (vscode.env.remoteName === 'wsl') {
      this.child = spawn('bash', ['-lc', fullCommand], { env: process.env, windowsHide: true });
    } else {
      this.child = spawn(fullCommand, { shell: true, env: process.env, windowsHide: true });
    }
    this.startedByExtension = true;
    this.child.stdout.on('data', chunk => this.output.append(chunk.toString()));
    this.child.stderr.on('data', chunk => this.output.append(chunk.toString()));
    this.child.on('error', error => this.output.error(`Backend process error: ${error.message}`));
    this.child.on('exit', (code, signal) => {
      this.output.warn(`Backend process exited (code=${code ?? 'null'}, signal=${signal ?? 'null'}).`);
      this.child = undefined;
      this.startedByExtension = false;
      void this.check();
    });
  }

  async restart(): Promise<BackendState> {
    this.stopOwnedProcess();
    await sleep(700);
    return this.ensure();
  }

  showLogs(): void { this.output.show(true); }

  toBackendPath(fsPath: string): string {
    const style = vscode.workspace.getConfiguration('codeir').get<string>('backend.pathStyle', 'auto');
    if (style === 'windows') { return fsPath; }
    if (style === 'wsl' || (style === 'auto' && vscode.env.remoteName !== 'wsl' && process.platform === 'win32')) {
      return toWslPath(fsPath);
    }
    return fsPath;
  }

  dispose(): void { this.stopOwnedProcess(); this.output.dispose(); }

  private stopOwnedProcess(): void {
    if (!this.child || !this.startedByExtension) { return; }
    this.output.info('Stopping CodeIR backend process started by this extension window.');
    this.child.kill();
    this.child = undefined;
    this.startedByExtension = false;
  }
}

function resolveTransport(value: string): 'wsl' | 'direct' {
  if (value === 'wsl') { return 'wsl'; }
  if (value === 'direct') { return 'direct'; }
  return vscode.env.remoteName === 'wsl' ? 'direct' : process.platform === 'win32' ? 'wsl' : 'direct';
}

function firstWorkspacePath(): string | undefined {
  return vscode.workspace.workspaceFolders?.[0]?.uri.fsPath;
}

function discoverBackendRoot(candidate: string): string | undefined {
  const visited: string[] = [];
  for (const start of [candidate, firstWorkspacePath(), vscode.extensions.getExtension('codeir.codeir-intelligent-code-retrieval-repair')?.extensionPath].filter(Boolean) as string[]) {
    let current = start;
    for (let i = 0; i < 6; i++) {
      visited.push(current);
      if (fs.existsSync(path.join(current, 'codeir', 'server.py'))) { return current; }
      const parent = path.dirname(current);
      if (parent === current) { break; }
      current = parent;
    }
  }
  return undefined;
}

export function toWslPath(value: string): string {
  if (!value) { return value; }
  if (value.startsWith('/')) { return value; }
  const normalized = value.replace(/\\/g, '/');
  const match = /^([A-Za-z]):\/(.*)$/.exec(normalized);
  if (!match) { throw new Error(`Cannot convert Windows path to WSL: ${value}`); }
  return `/mnt/${match[1].toLowerCase()}/${match[2]}`;
}

function buildBackendEnvironment(config: vscode.WorkspaceConfiguration, transport: 'wsl' | 'direct'): string {
  const entries: Array<[string, string]> = [];
  const token = config.get<string>('backend.apiToken', '').trim();
  const dataDir = config.get<string>('backend.dataDir', '').trim();
  const codex = config.get<string>('codex.path', '').trim();
  const backendPython = config.get<string>('backend.pythonPath', '').trim();
  const testPython = config.get<string>('test.pythonPath', '').trim() || backendPython;
  const model = config.get<string>('codex.model', '').trim();
  const dense = config.get<string>('dense.model', '').trim();
  if (token) { entries.push(['CODEIR_API_TOKEN', token]); }
  if (dataDir) { entries.push(['CODEIR_DATA_DIR', transport === 'wsl' ? toWslPath(dataDir) : dataDir]); }
  if (codex) { entries.push(['CODEIR_CODEX', transport === 'wsl' ? toWslPath(codex) : codex]); }
  if (backendPython) { entries.push(['CODEIR_PYTHON', transport === 'wsl' ? toWslPath(backendPython) : backendPython]); }
  if (testPython) { entries.push(['CODEIR_TEST_PYTHON', transport === 'wsl' ? toWslPath(testPython) : testPython]); }
  if (model) { entries.push(['CODEIR_CODEX_MODEL', model]); }
  if (dense) { entries.push(['CODEIR_DENSE_MODEL', transport === 'wsl' ? toWslPath(dense) : dense]); }
  return entries.map(([key, value]) => `export ${key}=${shellQuote(value)}`).join('; ');
}

function shellQuote(value: string): string {
  return `'${value.replace(/'/g, `'"'"'`)}'`;
}

function sanitizeCommand(command: string): string {
  return command.replace(/(CODEIR_API_TOKEN=)'[^']*'/g, '$1\'[redacted]\'');
}

function sleep(ms: number): Promise<void> { return new Promise(resolve => setTimeout(resolve, ms)); }
