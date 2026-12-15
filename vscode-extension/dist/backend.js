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
            this.lastState = { ...this.lastState, connected: false, message: `Backend is unavailable at ${this.api.baseUrl}. Start it or enable auto-start.` };
            return this.lastState;
        }
        await this.start();
        return this.waitForHealth(45_000);
    }
    async check() {
        try {
            const health = await this.api.health();
            this.lastState = {
                connected: true,
                url: this.api.baseUrl,
                startedByExtension: this.startedByExtension,
                message: 'Backend connected.',
                version: String(health.version ?? ''),
            };
        }
        catch (error) {
            this.lastState = {
                connected: false,
                url: this.api.baseUrl,
                startedByExtension: this.startedByExtension,
                message: error instanceof Error ? error.message : String(error),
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
    async start() {
        const existing = await this.check();
        if (existing.connected || this.child) {
            return;
        }
        const config = vscode.workspace.getConfiguration('codeir');
        const transport = resolveTransport(config.get('backend.transport', 'auto'));
        const workspaceRoot = firstWorkspacePath();
        const configuredCwd = config.get('backend.cwd', '').trim();
        const backendCwd = configuredCwd || workspaceRoot || '';
        const backendCwdOnHost = transport === 'wsl' ? toWslPath(backendCwd) : backendCwd;
        let command = config.get('backend.command', '').trim();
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
            const python = config.get('backend.pythonPath', '').trim() || (transport === 'wsl' ? 'python3' : 'python');
            const url = new URL(this.api.baseUrl);
            command = `cd ${shellQuote(cwdForCommand)} && ${shellQuote(python)} -m codeir.server --host ${shellQuote(url.hostname.replace(/^\[|\]$/g, ''))} --port ${url.port || '8765'}`;
        }
        const envExports = buildBackendEnvironment(config, transport);
        const fullCommand = envExports ? `${envExports}; ${command}` : command;
        this.output.info(`Starting backend (${transport}): ${sanitizeCommand(fullCommand)}`);
        if (transport === 'wsl') {
            this.child = (0, child_process_1.spawn)('wsl.exe', ['-e', 'bash', '-lc', fullCommand], {
                cwd: workspaceRoot && fs.existsSync(workspaceRoot) ? workspaceRoot : undefined,
                env: process.env,
                windowsHide: true,
            });
        }
        else if (vscode.env.remoteName === 'wsl') {
            this.child = (0, child_process_1.spawn)('bash', ['-lc', fullCommand], { env: process.env, windowsHide: true });
        }
        else {
            this.child = (0, child_process_1.spawn)(fullCommand, { shell: true, env: process.env, windowsHide: true });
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
        if (style === 'wsl' || (style === 'auto' && vscode.env.remoteName !== 'wsl' && process.platform === 'win32')) {
            return toWslPath(fsPath);
        }
        return fsPath;
    }
    dispose() { this.stopOwnedProcess(); this.output.dispose(); }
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
function resolveTransport(value) {
    if (value === 'wsl') {
        return 'wsl';
    }
    if (value === 'direct') {
        return 'direct';
    }
    return vscode.env.remoteName === 'wsl' ? 'direct' : process.platform === 'win32' ? 'wsl' : 'direct';
}
function firstWorkspacePath() {
    return vscode.workspace.workspaceFolders?.[0]?.uri.fsPath;
}
function discoverBackendRoot(candidate) {
    const visited = [];
    for (const start of [candidate, firstWorkspacePath(), vscode.extensions.getExtension('codeir.codeir-intelligent-code-retrieval-repair')?.extensionPath].filter(Boolean)) {
        let current = start;
        for (let i = 0; i < 6; i++) {
            visited.push(current);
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
function buildBackendEnvironment(config, transport) {
    const entries = [];
    const token = config.get('backend.apiToken', '').trim();
    const dataDir = config.get('backend.dataDir', '').trim();
    const codex = config.get('codex.path', '').trim();
    const backendPython = config.get('backend.pythonPath', '').trim();
    const testPython = config.get('test.pythonPath', '').trim() || backendPython;
    const model = config.get('codex.model', '').trim();
    const dense = config.get('dense.model', '').trim();
    if (token) {
        entries.push(['CODEIR_API_TOKEN', token]);
    }
    if (dataDir) {
        entries.push(['CODEIR_DATA_DIR', transport === 'wsl' ? toWslPath(dataDir) : dataDir]);
    }
    if (codex) {
        entries.push(['CODEIR_CODEX', transport === 'wsl' ? toWslPath(codex) : codex]);
    }
    if (backendPython) {
        entries.push(['CODEIR_PYTHON', transport === 'wsl' ? toWslPath(backendPython) : backendPython]);
    }
    if (testPython) {
        entries.push(['CODEIR_TEST_PYTHON', transport === 'wsl' ? toWslPath(testPython) : testPython]);
    }
    if (model) {
        entries.push(['CODEIR_CODEX_MODEL', model]);
    }
    if (dense) {
        entries.push(['CODEIR_DENSE_MODEL', transport === 'wsl' ? toWslPath(dense) : dense]);
    }
    return entries.map(([key, value]) => `export ${key}=${shellQuote(value)}`).join('; ');
}
function shellQuote(value) {
    return `'${value.replace(/'/g, `'"'"'`)}'`;
}
function sanitizeCommand(command) {
    return command.replace(/(CODEIR_API_TOKEN=)'[^']*'/g, '$1\'[redacted]\'');
}
function sleep(ms) { return new Promise(resolve => setTimeout(resolve, ms)); }
//# sourceMappingURL=backend.js.map