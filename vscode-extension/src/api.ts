import * as vscode from 'vscode';

export interface ApiErrorPayload {
  detail?: string;
  [key: string]: unknown;
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly payload: unknown) {
    super(message);
  }
}

export class ApiClient {
  readonly baseUrl: string;
  private readonly token: string;

  constructor() {
    const config = vscode.workspace.getConfiguration('codeir');
    this.baseUrl = normalizeBaseUrl(config.get<string>('backend.url', 'http://127.0.0.1:8765'));
    this.token = config.get<string>('backend.apiToken', '').trim();
  }

  async health(timeoutMs = 1800): Promise<Record<string, unknown>> {
    return this.request('/api/health', { method: 'GET' }, timeoutMs);
  }

  async get<T = unknown>(path: string): Promise<T> {
    return this.request<T>(path, { method: 'GET' });
  }

  async post<T = unknown>(path: string, body?: unknown): Promise<T> {
    return this.request<T>(path, {
      method: 'POST',
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  }

  async request<T = unknown>(path: string, init: RequestInit = {}, timeoutMs = 60000): Promise<T> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    const headers: Record<string, string> = {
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
      let payload: unknown = undefined;
      if (text) {
        try { payload = JSON.parse(text); } catch { payload = text; }
      }
      if (!response.ok) {
        const object = payload as ApiErrorPayload | undefined;
        throw new ApiError(object?.detail || `CodeIR backend returned HTTP ${response.status}`, response.status, payload);
      }
      return payload as T;
    } catch (error) {
      if (error instanceof ApiError) { throw error; }
      if (error instanceof Error && error.name === 'AbortError') {
        throw new Error(`CodeIR backend request timed out: ${path}`);
      }
      throw new Error(`Cannot reach CodeIR backend at ${this.baseUrl}: ${error instanceof Error ? error.message : String(error)}`);
    } finally {
      clearTimeout(timer);
    }
  }

  async streamEvents(
    taskId: string,
    after: number,
    onEvent: (event: Record<string, unknown>) => void,
    signal: AbortSignal,
  ): Promise<void> {
    const headers: Record<string, string> = { Accept: 'text/event-stream' };
    if (this.token) { headers['X-CodeIR-Token'] = this.token; }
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
      if (done) { break; }
      buffer += decoder.decode(value, { stream: true });
      let split = buffer.indexOf('\n\n');
      while (split >= 0) {
        const chunk = buffer.slice(0, split);
        buffer = buffer.slice(split + 2);
        const dataLines = chunk.split('\n').filter(line => line.startsWith('data:'));
        const data = dataLines.map(line => line.slice(5).trim()).join('\n');
        if (data) {
          try { onEvent(JSON.parse(data)); } catch { /* Ignore malformed event frames. */ }
        }
        split = buffer.indexOf('\n\n');
      }
    }
  }
}

export function normalizeBaseUrl(value: string): string {
  const trimmed = value.trim().replace(/\/+$/, '');
  if (!/^https?:\/\/(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$/i.test(trimmed)) {
    throw new Error('CodeIR only connects to a local backend by default (127.0.0.1, localhost, or [::1]).');
  }
  return trimmed;
}
