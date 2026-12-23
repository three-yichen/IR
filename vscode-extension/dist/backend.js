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
exports.BackendManager = void 0;
exports.toWslPath = toWslPath;
const child_process_1 = require("child_process");
const fs = __importStar(require("fs"));
const os = __importStar(require("os"));
const path = __importStar(require("path"));
const vscode = __importStar(require("vscode"));
class BackendManager {
    api;
    child;
    startedByExtension = false;
    lastState;
    output = vscode.window.createOutputChannel('CodeIR Backend', { log: true });
    constructor(api) {
        this.api = api;
        this.lastState = {
            connected: false,
            url: api.baseUrl,
            startedByExtension: false,
            message: 'Backend is not connected.',
        };
    }
    get state() { return this.lastState; }
    async ensure() {
        const healthy = await this.check();
        if (healthy.connected) {
            return healthy;
        }
        const config = vscode.workspace.getConfiguration('codeir');
        if (!config.get('backend.autoStart', true)) {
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
    async check() {
        const runtime = await this.describeRuntime();
        try {
            const health = await this.api.health();
            let diagnostics;
            try {
                diagnostics = await this.api.get('/api/diagnostics');
            }
            catch {
                diagnostics = undefined;
            }
            this.lastState = {
                connected: true,
                url: this.api.baseUrl,
                startedByExtension: this.startedByExtension,
                message: 'Backend connected.',
                version: String(health.version ?? ''),
                diagnostics,
                runtime,
            };
        }
        catch (error) {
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
    async waitForHealth(timeoutMs) {
        const deadline = Date.now() + timeoutMs;
        while (Date.now() < deadline) {
            const state = await this.check();
            if (state.connected) {
                return state;
            }
            await sleep(700);
        }
        this.lastState = {
            ...this.lastState,
            message: `Backend did not become healthy. See CodeIR Backend logs. ${this.lastState.message}`,
        };
        return this.lastState;
    }
    async installRuntime() {
        const config = vscode.workspace.getConfiguration('codeir');
        const transport = resolveTransport();
        const backendRoot = discoverBackendRoot(config.get('backend.cwd', '').trim());
        if (!backendRoot) {
            throw new Error('CodeIR backend files were not found in this extension or the open workspace.');
        }
        const installDense = config.get('runtime.installDenseDependencies', true);
        const bootstrapScript = path.join(backendRoot, 'codeir', 'bootstrap.py');
        if (!fs.existsSync(bootstrapScript)) {
            throw new Error(`Missing runtime bootstrap script: ${bootstrapScript}`);
        }
        this.output.show(true);
        this.output.info('Preparing an isolated CodeIR runtime. Dependency installation can take several minutes.');
        if (transport === 'wsl') {
            const home = await wslHome();
            const configured = config.get('backend.pythonPath', '').trim();
            const python = configured ? maybeToWslPath(configured) : 'python3';
            const args = [
                toWslPath(bootstrapScript), '--install', '--backend-dir', toWslPath(backendRoot),
                '--runtime-dir', `${home}/.codeir/runtime`,
            ];
            if (!installDense) {
                args.push('--core-only');
            }
            const command = [python, ...args].map(shellQuote).join(' ');
            const result = await this.runCapture('wsl.exe', ['--', 'bash', '-lc', command], 1_800_000);
            if (result.code !== 0) {
                throw new Error(`Runtime installation failed: ${lastLine(result.stderr || result.stdout)}`);
            }
        }
        else {
            const python = await findSystemPython(config);
            const runtimeDir = path.join(os.homedir(), '.codeir', 'runtime');
            const args = [bootstrapScript, '--install', '--backend-dir', backendRoot, '--runtime-dir', runtimeDir];
            if (!installDense) {
                args.push('--core-only');
            }
            const result = await this.runCapture(python, args, 1_800_000);
            if (result.code !== 0) {
                throw new Error(`Runtime installation failed: ${lastLine(result.stderr || result.stdout)}`);
            }
        }
        this.output.info('CodeIR runtime dependencies installed. Starting the local backend.');
        return this.ensure();
    }
    async start() {
        const existing = await this.check();
        if (existing.connected || this.child) {
            return;
        }
        const config = vscode.workspace.getConfiguration('codeir');
        const transport = resolveTransport();
        const backendRoot = discoverBackendRoot(config.get('backend.cwd', '').trim());
        if (!backendRoot) {
            this.lastState = {
                ...this.lastState,
                message: 'Cannot auto-start: bundled backend files and codeir.backend.cwd are unavailable.',
            };
            this.output.warn(this.lastState.message);
            return;
        }
        const customCommand = config.get('backend.command', '').trim();
        const url = new URL(this.api.baseUrl);
        const host = url.hostname.replace(/^\[|\]$/g, '');
        const port = url.port || '8765';
        if (customCommand) {
            this.output.info(`Starting custom backend command: ${sanitizeCommand(customCommand)}`);
            this.child = transport === 'wsl'
                ? (0, child_process_1.spawn)('wsl.exe', ['--', 'bash', '-lc', customCommand], { env: process.env, windowsHide: true })
                : (0, child_process_1.spawn)(customCommand, { shell: true, env: process.env, windowsHide: true });
        }
        else if (transport === 'wsl') {
            const home = await wslHome();
            const configuredPython = config.get('backend.pythonPath', '').trim();
            const runtimePython = `${home}/.codeir/runtime/venv/bin/python`;
            let python = configuredPython ? maybeToWslPath(configuredPython) : 'python3';
            if (!configuredPython && await this.wslRuntimeReady(runtimePython)) {
                python = runtimePython;
            }
            const envExports = buildWslEnvironment(config, transport);
            const serverCommand = `cd ${shellQuote(toWslPath(backendRoot))} && ${shellQuote(python)} -m codeir.server --host ${shellQuote(host)} --port ${shellQuote(port)}`;
            const command = envExports ? `${envExports}; ${serverCommand}` : serverCommand;
            this.output.info(`Starting backend in WSL: ${sanitizeCommand(command)}`);
            this.child = (0, child_process_1.spawn)('wsl.exe', ['--', 'bash', '-lc', command], { env: process.env, windowsHide: true });
        }
        else {
            const python = await this.findDirectPython(config);
            const env = buildDirectEnvironment(config, transport);
            this.output.info(`Starting backend with ${python} in ${backendRoot}`);
            this.child = (0, child_process_1.spawn)(python, ['-m', 'codeir.server', '--host', host, '--port', port], {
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
    async restart() {
        this.stopOwnedProcess();
        await sleep(700);
        return this.ensure();
    }
    showLogs() { this.output.show(true); }
    toBackendPath(fsPath) {
        const style = vscode.workspace.getConfiguration('codeir').get('backend.pathStyle', 'auto');
        if (style === 'windows') {
            return fsPath;
        }
        if (style === 'wsl' || (style === 'auto' && resolveTransport() === 'wsl')) {
            return toWslPath(fsPath);
        }
        return fsPath;
    }
    dispose() { this.stopOwnedProcess(); this.output.dispose(); }
    async describeRuntime() {
        const config = vscode.workspace.getConfiguration('codeir');
        const transport = resolveTransport();
        const root = discoverBackendRoot(config.get('backend.cwd', '').trim());
        const bundledRoot = bundledBackendRoot();
        const bundled = Boolean(root && bundledRoot && path.resolve(root) === path.resolve(bundledRoot));
        let python;
        let runtimeReady = false;
        if (transport === 'wsl') {
            const home = await wslHome().catch(() => '');
            python = home ? `${home}/.codeir/runtime/venv/bin/python` : undefined;
            runtimeReady = Boolean(python && await this.wslRuntimeReady(python));
        }
        else {
            python = defaultRuntimePython();
            runtimeReady = fs.existsSync(python);
        }
        return {
            backendRoot: root,
            bundled,
            transport,
            python,
            runtimeReady,
            installDenseDependencies: config.get('runtime.installDenseDependencies', true),
        };
    }
    async findDirectPython(config) {
        const configured = config.get('backend.pythonPath', '').trim();
        if (configured) {
            return configured;
        }
        const runtimePython = defaultRuntimePython();
        if (fs.existsSync(runtimePython)) {
            return runtimePython;
        }
        return process.platform === 'win32' ? 'python' : 'python3';
    }
    async wslRuntimeReady(runtimePython) {
        const result = await this.runCapture('wsl.exe', ['--', 'bash', '-lc', `test -x ${shellQuote(runtimePython)}`], 10_000, false);
        return result.code === 0;
    }
    runCapture(command, args, timeoutMs, log = true) {
        return new Promise((resolve, reject) => {
            const child = (0, child_process_1.spawn)(command, args, { env: process.env, windowsHide: true });
            let stdout = '';
            let stderr = '';
            const timer = setTimeout(() => {
                child.kill();
                reject(new Error(`Command timed out after ${Math.round(timeoutMs / 1000)} seconds.`));
            }, timeoutMs);
            child.stdout.on('data', chunk => {
                const text = chunk.toString();
                stdout += text;
                if (log) {
                    this.output.append(text);
                }
            });
            child.stderr.on('data', chunk => {
                const text = chunk.toString();
                stderr += text;
                if (log) {
                    this.output.append(text);
                }
            });
            child.on('error', error => { clearTimeout(timer); reject(error); });
            child.on('close', code => { clearTimeout(timer); resolve({ code, stdout, stderr }); });
        });
    }
    stopOwnedProcess() {
        if (!this.child || !this.startedByExtension) {
            return;
        }
        this.output.info('Stopping CodeIR backend process started by this extension window.');
        this.child.kill();
        this.child = undefined;
        this.startedByExtension = false;
    }
}
exports.BackendManager = BackendManager;
function resolveTransport() {
    const value = vscode.workspace.getConfiguration('codeir').get('backend.transport', 'auto');
    return value === 'wsl' ? 'wsl' : 'direct';
}
function bundledBackendRoot() {
    const extensionRoot = vscode.extensions.getExtension('codeir.codeir-intelligent-code-retrieval-repair')?.extensionPath;
    return extensionRoot ? path.join(extensionRoot, 'resources', 'backend') : undefined;
}
function discoverBackendRoot(configured) {
    const candidates = [
        configured,
        bundledBackendRoot(),
        ...(vscode.workspace.workspaceFolders?.map(folder => folder.uri.fsPath) ?? []),
    ].filter(Boolean);
    for (const candidate of candidates) {
        let current = path.resolve(candidate);
        for (let i = 0; i < 7; i++) {
            if (fs.existsSync(path.join(current, 'codeir', 'server.py'))) {
                return current;
            }
            const parent = path.dirname(current);
            if (parent === current) {
                break;
            }
            current = parent;
        }
    }
    return undefined;
}
function defaultRuntimePython() {
    return process.platform === 'win32'
        ? path.join(os.homedir(), '.codeir', 'runtime', 'venv', 'Scripts', 'python.exe')
        : path.join(os.homedir(), '.codeir', 'runtime', 'venv', 'bin', 'python');
}
async function findSystemPython(config) {
    const configured = config.get('backend.pythonPath', '').trim();
    const candidates = [configured, process.platform === 'win32' ? 'python' : 'python3', 'python3', 'python']
        .filter(Boolean);
    for (const candidate of new Set(candidates)) {
        const result = await probe(candidate, ['-c', 'import sys; print(sys.version_info[0]*100+sys.version_info[1])'], 10_000);
        const version = Number.parseInt(result.stdout.trim(), 10);
        if (result.code === 0 && version >= 311) {
            return candidate;
        }
    }
    throw new Error('Python 3.11 or newer was not found. Install Python and add it to PATH, or set codeir.backend.pythonPath to a Python 3.11+ executable.');
}
function probe(command, args, timeoutMs) {
    return new Promise(resolve => {
        const child = (0, child_process_1.spawn)(command, args, { env: process.env, windowsHide: true });
        let stdout = '';
        let stderr = '';
        const timer = setTimeout(() => child.kill(), timeoutMs);
        child.stdout.on('data', chunk => { stdout += chunk.toString(); });
        child.stderr.on('data', chunk => { stderr += chunk.toString(); });
        child.on('error', error => { clearTimeout(timer); resolve({ code: -1, stdout, stderr: error.message }); });
        child.on('close', code => { clearTimeout(timer); resolve({ code, stdout, stderr }); });
    });
}
async function wslHome() {
    const result = await probe('wsl.exe', ['--', 'bash', '-lc', 'printf %s "$HOME"'], 10_000);
    const value = result.stdout.trim();
    if (result.code !== 0 || !value.startsWith('/')) {
        throw new Error('WSL is not available or did not report a Linux home directory.');
    }
    return value;
}
function buildDirectEnvironment(config, transport) {
    const env = {};
    const token = config.get('backend.apiToken', '').trim();
    const dataDir = config.get('backend.dataDir', '').trim();
    const codex = config.get('codex.path', '').trim();
    const backendPython = config.get('backend.pythonPath', '').trim();
    const testPython = config.get('test.pythonPath', '').trim() || backendPython;
    const model = config.get('codex.model', '').trim();
    const dense = config.get('dense.model', '').trim();
    if (token) {
        env.CODEIR_API_TOKEN = token;
    }
    if (dataDir) {
        env.CODEIR_DATA_DIR = transport === 'wsl' ? toWslPath(dataDir) : dataDir;
    }
    if (codex) {
        env.CODEIR_CODEX = transport === 'wsl' ? maybeToWslPath(codex) : codex;
    }
    if (backendPython) {
        env.CODEIR_PYTHON = transport === 'wsl' ? maybeToWslPath(backendPython) : backendPython;
    }
    if (testPython) {
        env.CODEIR_TEST_PYTHON = transport === 'wsl' ? maybeToWslPath(testPython) : testPython;
    }
    if (model) {
        env.CODEIR_CODEX_MODEL = model;
    }
    if (dense) {
        env.CODEIR_DENSE_MODEL = transport === 'wsl' ? maybeToWslPath(dense) : dense;
    }
    return env;
}
function buildWslEnvironment(config, transport) {
    return Object.entries(buildDirectEnvironment(config, transport))
        .map(([key, value]) => `export ${key}=${shellQuote(String(value))}`)
        .join('; ');
}
function toWslPath(value) {
    if (!value) {
        return value;
    }
    if (value.startsWith('/')) {
        return value;
    }
    const normalized = value.replace(/\\/g, '/');
    const match = /^([A-Za-z]):\/(.*)$/.exec(normalized);
    if (!match) {
        throw new Error(`Cannot convert Windows path to WSL: ${value}`);
    }
    return `/mnt/${match[1].toLowerCase()}/${match[2]}`;
}
function maybeToWslPath(value) {
    return /^[A-Za-z]:[\\/]/.test(value) ? toWslPath(value) : value;
}
function shellQuote(value) {
    return `'${value.replace(/'/g, `'"'"'`)}'`;
}
function sanitizeCommand(command) {
    return command.replace(/CODEIR_API_TOKEN=(['"]).*?\1/g, 'CODEIR_API_TOKEN=[redacted]');
}
function lastLine(value) {
    const lines = value.trim().split(/\r?\n/).filter(Boolean);
    return lines[lines.length - 1] || 'unknown error';
}
function sleep(ms) { return new Promise(resolve => setTimeout(resolve, ms)); }
//# sourceMappingURL=backend.js.map