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
exports.RevisionFileProvider = void 0;
exports.openCodeLocation = openCodeLocation;
const vscode = __importStar(require("vscode"));
class RevisionFileProvider {
    api;
    static scheme = 'codeir-revision';
    changed = new vscode.EventEmitter();
    onDidChange = this.changed.event;
    constructor(api) {
        this.api = api;
    }
    async provideTextDocumentContent(uri) {
        const query = JSON.parse(uri.query);
        const response = await this.api.get(`/api/projects/${encodeURIComponent(query.projectId)}/file?revision=${encodeURIComponent(query.revision)}&path=${encodeURIComponent(query.path)}`);
        return response.content;
    }
    uri(projectId, revision, path) {
        return vscode.Uri.from({
            scheme: RevisionFileProvider.scheme,
            path: `/${path}`,
            query: JSON.stringify({ projectId, revision, path }),
        });
    }
    refresh() { this.changed.fire(vscode.Uri.parse(`${RevisionFileProvider.scheme}:/refresh`)); }
}
exports.RevisionFileProvider = RevisionFileProvider;
async function openCodeLocation(provider, location) {
    let uri = provider.uri(location.projectId || '', location.revision, location.path);
    if (location.sourceKind === 'worktree') {
        const folder = vscode.workspace.workspaceFolders?.[0];
        if (!folder) {
            throw new Error('No workspace folder is open.');
        }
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
//# sourceMappingURL=fileProvider.js.map