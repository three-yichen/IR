'use strict';

// Loads the compiled VS Code extension with a minimal host stub. This verifies
// that the packaged activation path resolves its modules and registers the
// expected commands without launching an editor window or a paid model task.
const assert = require('assert');
const path = require('path');
const Module = require('module');

const extensionDir = path.resolve(process.argv[2] || path.join(__dirname, '..', 'vscode-extension'));
const commandNames = new Map();
const disposable = { dispose() {} };
const configuration = { get: (_key, fallback) => fallback };
const output = {
  append() {}, info() {}, warn() {}, error() {}, show() {}, dispose() {},
};
const vscodeMock = {
  EventEmitter: class {
    constructor() { this.event = () => disposable; }
    fire() {}
    dispose() {}
  },
  window: {
    createOutputChannel: () => output,
    registerWebviewViewProvider: () => disposable,
  },
  workspace: {
    getConfiguration: () => configuration,
    registerTextDocumentContentProvider: () => disposable,
    onDidChangeWorkspaceFolders: () => disposable,
    onDidChangeConfiguration: () => disposable,
  },
  commands: {
    registerCommand(name, callback) {
      commandNames.set(name, callback);
      return disposable;
    },
  },
  extensions: { getExtension: () => undefined },
  env: {},
};

const originalLoad = Module._load;
Module._load = function load(request, parent, isMain) {
  if (request === 'vscode') return vscodeMock;
  return originalLoad.call(this, request, parent, isMain);
};

const extension = require(path.join(extensionDir, 'dist', 'extension.js'));
const context = {
  subscriptions: [],
  extensionUri: { fsPath: extensionDir },
  globalStorageUri: { fsPath: path.join(extensionDir, '.test-storage') },
};
extension.activate(context);

const required = [
  'codeir.openWorkbench',
  'codeir.connectBackend',
  'codeir.installRuntime',
  'codeir.restartBackend',
  'codeir.indexCurrentRevision',
  'codeir.showBackendLogs',
  'codeir.openSettings',
];
for (const name of required) assert(commandNames.has(name), `missing command: ${name}`);
assert(context.subscriptions.length >= required.length, 'activation did not register subscriptions');

console.log(JSON.stringify({
  activated: true,
  commands: [...commandNames.keys()].sort(),
  subscriptions: context.subscriptions.length,
}));
