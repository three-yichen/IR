import { ChildProcessWithoutNullStreams, spawn } from 'child_process';
import * as fs from 'fs';
import * as os from 'os';
import * as path from 'path';
import * as vscode from 'vscode';
import { ApiClient } from './api';

type Json = Record<string, unknown>;
type Transport = 'direct' | 'wsl';

export interface BackendRuntime {
  backendRoot?: string;
  bundled: boolean;
  transport: Transport;
  python?: string;
  runtimeReady: boolean;
  installDenseDependencies: boolean;
}

export interface BackendState {
  connected: boolean;
  url: string;
  startedByExtension: boolean;
  message: string;
  version?: string;
  diagnostics?: Json;
  runtime?: BackendRuntime;
}

interface ProcessResult {
  code: number | null;
  stdout: string;
  stderr: string;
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
      this.lastState = {
        ...this.lastState,
        connected: false,
        message: `Backend is unavailable at ${this.api.baseUrl}. Start it or enable auto-start.`,
      };
      return this.lastState;
    }
    await this.start();
    return this.waitForHealth(45_000);
  }

  async check(): Promise<BackendState> {
    const runtime = await this.describeRuntime();
    try {
      const health = await this.api.health();
      let diagnostics: Json | undefined;
      try { diagnostics = await this.api.get<Json>('/api/diagnostics'); } catch { diagnostics = undefined; }
      this.lastState = {
        connected: true,
        url: this.api.baseUrl,
        startedByExtension: this.startedByExtension,
        message: 'Backend connected.',
        version: String(health.version ?? ''),
        diagnostics,
        runtime,
      };
    } catch (error) {
      this.lastState = {
        connected: false,
        url: this.api.baseUrl,
        startedByExtension: this.startedByExtension,
        message: error instanceof Error ? error.message : String(error),
        runtime,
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

  async installRuntime(): Promise<BackendState> {
    const config = vscode.workspace.getConfiguration('codeir');
    const transport = resolveTransport();
    const backendRoot = discoverBackendRoot(config.get<string>('backend.cwd', '').trim());
    if (!backendRoot) {
      throw new Error('CodeIR backend files were not found in this extension or the open workspace.');
    }
    const installDense = config.get<boolean>('runtime.installDenseDependencies', true);
    const bootstrapScript = path.join(backendRoot, 'codeir', 'bootstrap.py');
    if (!fs.existsSync(bootstrapScript)) {
      throw new Error(`Missing runtime bootstrap script: ${bootstrapScript}`);
    }

    this.output.show(true);
    this.output.info('Preparing an isolated CodeIR runtime. Dependency installation can take several minutes.');
    if (transport === 'wsl') {
      const home = await wslHome();
      const configured = config.get<string>('backend.pythonPath', '').trim();
      const python = configured ? maybeToWslPath(configured) : 'python3';
      const args = [
        toWslPath(bootstrapScript), '--install', '--backend-dir', toWslPath(backendRoot),
        '--runtime-dir', `${home}/.codeir/runtime`,
      ];
      if (!installDense) { args.push('--core-only'); }
      const command = [python, ...args].map(shellQuote).join(' ');
      const result = await this.runCapture('wsl.exe', ['--', 'bash', '-lc', command], 1_800_000);
      if (result.code !== 0) {
        throw new Error(`Runtime installation failed: ${lastLine(result.stderr || result.stdout)}`);
      }
    } else {
      const python = await findSystemPython(config);
      const runtimeDir = path.join(os.homedir(), '.codeir', 'runtime');
      const args = [bootstrapScript, '--install', '--backend-dir', backendRoot, '--runtime-dir', runtimeDir];
      if (!installDense) { args.push('--core-only'); }
      const result = await this.runCapture(python, args, 1_800_000);
      if (result.code !== 0) {
        throw new Error(`Runtime installation failed: ${lastLine(result.stderr || result.stdout)}`);
      }
    }
    this.output.info('CodeIR runtime dependencies installed. Starting the local backend.');
    return this.ensure();
  }

  async start(): Promise<void> {
    const existing = await this.check();
    if (existing.connected || this.child) { return; }
    const config = vscode.workspace.getConfiguration('codeir');
    const transport = resolveTransport();
    const backendRoot = discoverBackendRoot(config.get<string>('backend.cwd', '').trim());
    if (!backendRoot) {
      this.lastState = {
        ...this.lastState,
        message: 'Cannot auto-start: bundled backend files and codeir.backend.cwd are unavailable.',
      };
      this.output.warn(this.lastState.message);
      return;
    }

    const customCommand = config.get<string>('backend.command', '').trim();
    const url = new URL(this.api.baseUrl);
    const host = url.hostname.replace(/^\[|\]$/g, '');
    const port = url.port || '8765';
    if (customCommand) {
      this.output.info(`Starting custom backend command: ${sanitizeCommand(customCommand)}`);
      this.child = transport === 'wsl'
        ? spawn('wsl.exe', ['--', 'bash', '-lc', customCommand], { env: process.env, windowsHide: true })
        : spawn(customCommand, { shell: true, env: process.env, windowsHide: true });
    } else if (transport === 'wsl') {
      const home = await wslHome();
      const configuredPython = config.get<string>('backend.pythonPath', '').trim();
      const runtimePython = `${home}/.codeir/runtime/venv/bin/python`;
      let python = configuredPython ? maybeToWslPath(configuredPython) : 'python3';
      if (!configuredPython && await this.wslRuntimeReady(runtimePython)) { python = runtimePython; }
      const envExports = buildWslEnvironment(config, transport);
      const serverCommand = `cd ${shellQuote(toWslPath(backendRoot))} && ${shellQuote(python)} -m codeir.server --host ${shellQuote(host)} --port ${shellQuote(port)}`;
      const command = envExports ? `${envExports}; ${serverCommand}` : serverCommand;
      this.output.info(`Starting backend in WSL: ${sanitizeCommand(command)}`);
      this.child = spawn('wsl.exe', ['--', 'bash', '-lc', command], { env: process.env, windowsHide: true });
    } else {
      const python = await this.findDirectPython(config);
      const env = buildDirectEnvironment(config, transport);
      this.output.info(`Starting backend with ${python} in ${backendRoot}`);
      this.child = spawn(python, ['-m', 'codeir.server', '--host', host, '--port', port], {
        cwd: backendRoot,
        env: { ...process.env, ...env },
        windowsHide: true,
      });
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
    if (style === 'wsl' || (style === 'auto' && resolveTransport() === 'wsl')) { return toWslPath(fsPath); }
    return fsPath;
  }

  dispose(): void { this.stopOwnedProcess(); this.output.dispose(); }

  private async describeRuntime(): Promise<BackendRuntime> {
    const config = vscode.workspace.getConfiguration('codeir');
    const transport = resolveTransport();
    const root = discoverBackendRoot(config.get<string>('backend.cwd', '').trim());
    const bundledRoot = bundledBackendRoot();
    const bundled = Boolean(root && bundledRoot && path.resolve(root) === path.resolve(bundledRoot));
    let python: string | undefined;
    let runtimeReady = false;
    if (transport === 'wsl') {
      const home = await wslHome().catch(() => '');
      python = home ? `${home}/.codeir/runtime/venv/bin/python` : undefined;
      runtimeReady = Boolean(python && await this.wslRuntimeReady(python));
    } else {
      python = defaultRuntimePython();
      runtimeReady = fs.existsSync(python);
    }
    return {
      backendRoot: root,
      bundled,
      transport,
      python,
      runtimeReady,
      installDenseDependencies: config.get<boolean>('runtime.installDenseDependencies', true),
    };
  }

  private async findDirectPython(config: vscode.WorkspaceConfiguration): Promise<string> {
    const configured = config.get<string>('backend.pythonPath', '').trim();
    if (configured) { return configured; }
    const runtimePython = defaultRuntimePython();
    if (fs.existsSync(runtimePython)) { return runtimePython; }
    return process.platform === 'win32' ? 'python' : 'python3';
  }

  private async wslRuntimeReady(runtimePython: string): Promise<boolean> {
    const result = await this.runCapture('wsl.exe', ['--', 'bash', '-lc', `test -x ${shellQuote(runtimePython)}`], 10_000, false);
    return result.code === 0;
  }

  private runCapture(command: string, args: string[], timeoutMs: number, log = true): Promise<ProcessResult> {
    return new Promise((resolve, reject) => {
      const child = spawn(command, args, { env: process.env, windowsHide: true });
      let stdout = '';
      let stderr = '';
      const timer = setTimeout(() => {
        child.kill();
        reject(new Error(`Command timed out after ${Math.round(timeoutMs / 1000)} seconds.`));
      }, timeoutMs);
      child.stdout.on('data', chunk => {
        const text = chunk.toString(); stdout += text; if (log) { this.output.append(text); }
      });
      child.stderr.on('data', chunk => {
        const text = chunk.toString(); stderr += text; if (log) { this.output.append(text); }
      });
      child.on('error', error => { clearTimeout(timer); reject(error); });
      child.on('close', code => { clearTimeout(timer); resolve({ code, stdout, stderr }); });
    });
  }

  private stopOwnedProcess(): void {
    if (!this.child || !this.startedByExtension) { return; }
    this.output.info('Stopping CodeIR backend process started by this extension window.');
    this.child.kill();
    this.child = undefined;
    this.startedByExtension = false;
  }
}

function resolveTransport(): Transport {
  const value = vscode.workspace.getConfiguration('codeir').get<string>('backend.transport', 'auto');
  return value === 'wsl' ? 'wsl' : 'direct';
}

function bundledBackendRoot(): string | undefined {
  const extensionRoot = vscode.extensions.getExtension('codeir.codeir-intelligent-code-retrieval-repair')?.extensionPath;
  return extensionRoot ? path.join(extensionRoot, 'resources', 'backend') : undefined;
}

function discoverBackendRoot(configured: string): string | undefined {
  const candidates = [
    configured,
    bundledBackendRoot(),
    ...(vscode.workspace.workspaceFolders?.map(folder => folder.uri.fsPath) ?? []),
  ].filter(Boolean) as string[];
  for (const candidate of candidates) {
    let current = path.resolve(candidate);
    for (let i = 0; i < 7; i++) {
      if (fs.existsSync(path.join(current, 'codeir', 'server.py'))) { return current; }
      const parent = path.dirname(current);
      if (parent === current) { break; }
      current = parent;
    }
  }
  return undefined;
}

function defaultRuntimePython(): string {
  return process.platform === 'win32'
    ? path.join(os.homedir(), '.codeir', 'runtime', 'venv', 'Scripts', 'python.exe')
    : path.join(os.homedir(), '.codeir', 'runtime', 'venv', 'bin', 'python');
}

async function findSystemPython(config: vscode.WorkspaceConfiguration): Promise<string> {
  const configured = config.get<string>('backend.pythonPath', '').trim();
  const candidates = [configured, process.platform === 'win32' ? 'python' : 'python3', 'python3', 'python']
    .filter(Boolean) as string[];
  for (const candidate of new Set(candidates)) {
    const result = await probe(candidate, ['-c', 'import sys; print(sys.version_info[0]*100+sys.version_info[1])'], 10_000);
    const version = Number.parseInt(result.stdout.trim(), 10);
    if (result.code === 0 && version >= 311) { return candidate; }
  }
  throw new Error('Python 3.11 or newer was not found. Install Python and add it to PATH, or set codeir.backend.pythonPath to a Python 3.11+ executable.');
}

function probe(command: string, args: string[], timeoutMs: number): Promise<ProcessResult> {
  return new Promise(resolve => {
    const child = spawn(command, args, { env: process.env, windowsHide: true });
    let stdout = '';
    let stderr = '';
    const timer = setTimeout(() => child.kill(), timeoutMs);
    child.stdout.on('data', chunk => { stdout += chunk.toString(); });
    child.stderr.on('data', chunk => { stderr += chunk.toString(); });
    child.on('error', error => { clearTimeout(timer); resolve({ code: -1, stdout, stderr: error.message }); });
    child.on('close', code => { clearTimeout(timer); resolve({ code, stdout, stderr }); });
  });
}

async function wslHome(): Promise<string> {
  const result = await probe('wsl.exe', ['--', 'bash', '-lc', 'printf %s "$HOME"'], 10_000);
  const value = result.stdout.trim();
  if (result.code !== 0 || !value.startsWith('/')) {
    throw new Error('WSL is not available or did not report a Linux home directory.');
  }
  return value;
}

function buildDirectEnvironment(config: vscode.WorkspaceConfiguration, transport: Transport): NodeJS.ProcessEnv {
  const env: NodeJS.ProcessEnv = {};
  const token = config.get<string>('backend.apiToken', '').trim();
  const dataDir = config.get<string>('backend.dataDir', '').trim();
  const codex = config.get<string>('codex.path', '').trim();
  const backendPython = config.get<string>('backend.pythonPath', '').trim();
  const testPython = config.get<string>('test.pythonPath', '').trim() || backendPython;
  const model = config.get<string>('codex.model', '').trim();
  const dense = config.get<string>('dense.model', '').trim();
  if (token) { env.CODEIR_API_TOKEN = token; }
  if (dataDir) { env.CODEIR_DATA_DIR = transport === 'wsl' ? toWslPath(dataDir) : dataDir; }
  if (codex) { env.CODEIR_CODEX = transport === 'wsl' ? maybeToWslPath(codex) : codex; }
  if (backendPython) { env.CODEIR_PYTHON = transport === 'wsl' ? maybeToWslPath(backendPython) : backendPython; }
  if (testPython) { env.CODEIR_TEST_PYTHON = transport === 'wsl' ? maybeToWslPath(testPython) : testPython; }
  if (model) { env.CODEIR_CODEX_MODEL = model; }
  if (dense) { env.CODEIR_DENSE_MODEL = transport === 'wsl' ? maybeToWslPath(dense) : dense; }
  return env;
}

function buildWslEnvironment(config: vscode.WorkspaceConfiguration, transport: Transport): string {
  return Object.entries(buildDirectEnvironment(config, transport))
    .map(([key, value]) => `export ${key}=${shellQuote(String(value))}`)
    .join('; ');
}

export function toWslPath(value: string): string {
  if (!value) { return value; }
  if (value.startsWith('/')) { return value; }
  const normalized = value.replace(/\\/g, '/');
  const match = /^([A-Za-z]):\/(.*)$/.exec(normalized);
  if (!match) { throw new Error(`Cannot convert Windows path to WSL: ${value}`); }
  return `/mnt/${match[1].toLowerCase()}/${match[2]}`;
}

function maybeToWslPath(value: string): string {
  return /^[A-Za-z]:[\\/]/.test(value) ? toWslPath(value) : value;
}

function shellQuote(value: string): string {
  return `'${value.replace(/'/g, `'"'"'`)}'`;
}

function sanitizeCommand(command: string): string {
  return command.replace(/CODEIR_API_TOKEN=(['"]).*?\1/g, 'CODEIR_API_TOKEN=[redacted]');
}

function lastLine(value: string): string {
  const lines = value.trim().split(/\r?\n/).filter(Boolean);
  return lines[lines.length - 1] || 'unknown error';
}

function sleep(ms: number): Promise<void> { return new Promise(resolve => setTimeout(resolve, ms)); }
