import * as path from 'path';
import * as vscode from 'vscode';
import { ApiClient } from './api';

export class DiffService {
  constructor(private readonly api: ApiClient, private readonly storage: vscode.Uri) {}

  async open(taskId: string, file: string, title?: string): Promise<void> {
    const encodedTask = encodeURIComponent(taskId);
    const encodedFile = encodeURIComponent(file);
    const [base, patched] = await Promise.all([
      this.api.get<PatchContent>(`/api/tasks/${encodedTask}/patch/file?path=${encodedFile}&side=base`),
      this.api.get<PatchContent>(`/api/tasks/${encodedTask}/patch/file?path=${encodedFile}&side=patched`),
    ]);
    const root = vscode.Uri.joinPath(this.storage, 'diffs', taskId, `${Date.now()}`);
    const relativeParts = file.split('/');
    const left = vscode.Uri.joinPath(root, 'before', ...relativeParts);
    const right = vscode.Uri.joinPath(root, 'after', ...relativeParts);
    await Promise.all([
      vscode.workspace.fs.createDirectory(vscode.Uri.joinPath(root, 'before', ...relativeParts.slice(0, -1))),
      vscode.workspace.fs.createDirectory(vscode.Uri.joinPath(root, 'after', ...relativeParts.slice(0, -1))),
    ]);
    await Promise.all([
      vscode.workspace.fs.writeFile(left, Buffer.from(base.content, 'utf8')),
      vscode.workspace.fs.writeFile(right, Buffer.from(patched.content, 'utf8')),
    ]);
    const label = title || `${path.basename(file)} — CodeIR patch`;
    await vscode.commands.executeCommand('vscode.diff', left, right, label, { preview: true });
  }
}

interface PatchContent {
  content: string;
  exists: boolean;
  label: string;
}
