import assert from "node:assert/strict";
import * as fs from "node:fs";
import * as path from "node:path";
import { test } from "node:test";

const source = fs.readFileSync(path.join(process.cwd(), "src", "chatPanel.ts"), "utf-8");

/** Return one bounded source section so unrelated pickers cannot satisfy the contract. */
function section(start: string, end: string): string {
  const first = source.indexOf(start);
  const last = source.indexOf(end, first + start.length);
  assert.ok(first >= 0 && last > first, `missing source section: ${start}`);
  return source.slice(first, last);
}

test("File action stages workspace files directly and explicitly imports any selected external path", () => {
  const picker = section("const pickFile", "const pickSelection");
  assert.match(picker, /vscode\.window\.showOpenDialog\(\{/);
  assert.match(picker, /canSelectFiles: true/);
  assert.match(picker, /canSelectFolders: false/);
  assert.match(picker, /canSelectMany: false/);
  assert.match(picker, /defaultUri: vscode\.Uri\.file\(workspaceRoot\)/);
  assert.match(picker, /const uri = selected\?\.\[0\]/);
  assert.match(picker, /if \(!uri\) return undefined/);
  assert.match(picker, /uri\.scheme !== "file"/);
  assert.match(picker, /stager\.isWorkspacePath\(uri\.fsPath\)[\s\S]*return stager\.file\(contextId, uri\.fsPath\)/);
  assert.match(picker, /vscode\.window\.showWarningMessage\([\s\S]*\{ modal: true \}[\s\S]*importAction/);
  assert.match(picker, /if \(choice !== importAction\) return undefined/);
  assert.match(picker, /vscode\.window\.showSaveDialog\(\{/);
  assert.match(picker, /defaultUri: vscode\.Uri\.file\(await stager\.suggestImportDestination\(uri\.fsPath\)\)/);
  assert.match(picker, /return stager\.importFile\(contextId, uri\.fsPath, destination\.fsPath\)/);
  assert.doesNotMatch(picker, /Downloads|^[A-Za-z]:\\/m, "the flow contains no path-specific allowlist or drive special case");
  assert.doesNotMatch(picker, /showQuickPick|mentions\.search|stageRelative/);
});

test("mention autocomplete keeps its independent workspace index and staging path", () => {
  const mentions = section("const mentions", "this.lastTextEditor");
  const dependencies = section("const dependencies", "pickSelection,");
  assert.match(mentions, /vscode\.workspace\.findFiles\("\*\*\/\*", undefined, 50\)/);
  assert.match(dependencies, /findMentions: \(query: string\) => mentions\.search\(query\)/);
  assert.match(dependencies, /stageMention: stageRelative/);
});
