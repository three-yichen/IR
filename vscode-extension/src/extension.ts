import * as vscode from 'vscode';
import { ApiClient } from './api';
import { BackendManager } from './backend';
import { WorkbenchController } from './controller';

export function activate(context: vscode.ExtensionContext): void {
  const api = new ApiClient();
  const backend = new BackendManager(api);
  const controller = new WorkbenchController(api, backend, context);
  const provider = controller.createProvider();
  context.subscriptions.push(
    vscode.window.registerWebviewViewProvider('codeir.workbench', provider, {
      webviewOptions: { retainContextWhenHidden: true },
    }),
    backend,
    controller,
    vscode.commands.registerCommand('codeir.openWorkbench', () => controller.reveal()),
    vscode.commands.registerCommand('codeir.connectBackend', () => controller.connect()),
    vscode.commands.registerCommand('codeir.installRuntime', () => controller.installRuntime()),
    vscode.commands.registerCommand('codeir.restartBackend', async () => {
      const state = await backend.restart();
      void vscode.window.showInformationMessage(state.connected ? 'CodeIR backend reconnected.' : state.message);
    }),
    vscode.commands.registerCommand('codeir.indexCurrentRevision', () => controller.indexCurrentRevision()),
    vscode.commands.registerCommand('codeir.showBackendLogs', () => backend.showLogs()),
    vscode.commands.registerCommand('codeir.openSettings', () => vscode.commands.executeCommand('workbench.action.openSettings', '@ext:codeir.codeir-intelligent-code-retrieval-repair')),
  );
}

export function deactivate(): void {
  // Disposable subscriptions stop owned backend processes through BackendManager.dispose().
}
