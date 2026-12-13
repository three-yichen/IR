import * as vscode from 'vscode';
import { ApiClient } from './api';

interface RevisionFileQuery {
  projectId: string;
  revision: string;
  path: string;
}

export class RevisionFileProvider implements vscode.TextDocumentContentProvider {
  static readonly scheme = 'codeir-revision';
  private readonly changed = new vscode.EventEmitter<vscode.Uri>();
  readonly onDidChange = this.changed.event;

  constructor(private readonly api: ApiClient) {}

  async provideTextDocumentContent(uri: vscode.Uri): Promise<string> {
    const query = JSON.parse(uri.query) as RevisionFileQuery;
    const response = await this.api.get<{ content: string }>(
      `/api/projects/${encodeURIComponent(query.projectId)}/file?revision=${encodeURIComponent(query.revision)}&path=${encodeURIComponent(query.path)}`,
    );
    return response.content;
  }

  uri(projectId: string, revision: string, path: string): vscode.Uri {
    return vscode.Uri.from({
      scheme: RevisionFileProvider.scheme,
      path: `/${path}`,
      query: JSON.stringify({ projectId, revision, path } satisfies RevisionFileQuery),
    });
  }

  refresh(): void { this.changed.fire(vscode.Uri.parse(`${RevisionFileProvider.scheme}:/refresh`)); }
}

export async function openCodeLocation(
  provider: RevisionFileProvider,
  location: { projectId?: string; revision: string; sourceKind?: string; path: string; line?: number; endLine?: number },
): Promise<void> {
  let uri = provider.uri(location.projectId || '', location.revision, location.path);
  if (location.sourceKind === 'worktree') {
    const folder = vscode.workspace.workspaceFolders?.[0];
    if (!folder) { throw new Error('No workspace folder is open.'); }
    uri = vscode.Uri.joinPath(folder.uri, ...location.path.split('/'));
  }
  const document = await vscode.workspace.openTextDocument(uri);
  const editor = await vscode.window.showTextDocument(document, {
    preview: true,
    preserveFocus: false,
    viewColumn: vscode.ViewColumn.Active,
  });
  const startLine = Math.max(0, (location.line ?? 1) - 1);
  const endLine = Math.max(startLine, (location.endLine ?? location.line ?? 1) - 1);
  const start = new vscode.Position(Math.min(startLine, document.lineCount - 1), 0);
  const end = new vscode.Position(Math.min(endLine, document.lineCount - 1), document.lineAt(Math.min(endLine, document.lineCount - 1)).text.length);
  editor.selection = new vscode.Selection(start, end);
  editor.revealRange(new vscode.Range(start, end), vscode.TextEditorRevealType.InCenterIfOutsideViewport);
}
