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
exports.ApiClient = exports.ApiError = void 0;
exports.normalizeBaseUrl = normalizeBaseUrl;
const vscode = __importStar(require("vscode"));
class ApiError extends Error {
    status;
    payload;
    constructor(message, status, payload) {
        super(message);
        this.status = status;
        this.payload = payload;
    }
}
exports.ApiError = ApiError;
class ApiClient {
    baseUrl;
    token;
    constructor() {
        const config = vscode.workspace.getConfiguration('codeir');
        this.baseUrl = normalizeBaseUrl(config.get('backend.url', 'http://127.0.0.1:8765'));
        this.token = config.get('backend.apiToken', '').trim();
    }
    async health(timeoutMs = 1800) {
        return this.request('/api/health', { method: 'GET' }, timeoutMs);
    }
    async get(path) {
        return this.request(path, { method: 'GET' });
    }
    async post(path, body) {
        return this.request(path, {
            method: 'POST',
            body: body === undefined ? undefined : JSON.stringify(body),
        });
    }
    async request(path, init = {}, timeoutMs = 60000) {
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), timeoutMs);
        const headers = {
            Accept: 'application/json',
            'Content-Type': 'application/json',
            'X-CodeIR-Workspace-Trusted': String(vscode.workspace.isTrusted),
        };
        if (this.token) {
            headers['X-CodeIR-Token'] = this.token;
        }
        try {
            const response = await fetch(`${this.baseUrl}${path}`, {
                ...init,
                headers: { ...headers, ...(init.headers ?? {}) },
                signal: controller.signal,
            });
            const text = await response.text();
            let payload = undefined;
            if (text) {
                try {
                    payload = JSON.parse(text);
                }
                catch {
                    payload = text;
                }
            }
            if (!response.ok) {
                const object = payload;
                throw new ApiError(object?.detail || `CodeIR backend returned HTTP ${response.status}`, response.status, payload);
            }
            return payload;
        }
        catch (error) {
            if (error instanceof ApiError) {
                throw error;
            }
            if (error instanceof Error && error.name === 'AbortError') {
                throw new Error(`CodeIR backend request timed out: ${path}`);
            }
            throw new Error(`Cannot reach CodeIR backend at ${this.baseUrl}: ${error instanceof Error ? error.message : String(error)}`);
        }
        finally {
            clearTimeout(timer);
        }
    }
    async streamEvents(taskId, after, onEvent, signal) {
        const headers = { Accept: 'text/event-stream' };
        if (this.token) {
            headers['X-CodeIR-Token'] = this.token;
        }
        const response = await fetch(`${this.baseUrl}/api/tasks/${encodeURIComponent(taskId)}/events?after=${after}`, {
            headers,
            signal,
        });
        if (!response.ok || !response.body) {
            throw new Error(`Event stream failed: HTTP ${response.status}`);
        }
        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';
        while (!signal.aborted) {
            const { value, done } = await reader.read();
            if (done) {
                break;
            }
            buffer += decoder.decode(value, { stream: true });
            let split = buffer.indexOf('\n\n');
            while (split >= 0) {
                const chunk = buffer.slice(0, split);
                buffer = buffer.slice(split + 2);
                const dataLines = chunk.split('\n').filter(line => line.startsWith('data:'));
                const data = dataLines.map(line => line.slice(5).trim()).join('\n');
                if (data) {
                    try {
                        onEvent(JSON.parse(data));
                    }
                    catch { /* Ignore malformed event frames. */ }
                }
                split = buffer.indexOf('\n\n');
            }
        }
    }
}
exports.ApiClient = ApiClient;
function normalizeBaseUrl(value) {
    const trimmed = value.trim().replace(/\/+$/, '');
    if (!/^https?:\/\/(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$/i.test(trimmed)) {
        throw new Error('CodeIR only connects to a local backend by default (127.0.0.1, localhost, or [::1]).');
    }
    return trimmed;
}
//# sourceMappingURL=api.js.map