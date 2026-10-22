/* TypeScript extraction through the compiler's semantic API over one revision. Every tsconfig.json the revision carries
outside node_modules is read by the compiler's own configuration parser, with its include, exclude, files and extends,
over an in-memory host that serves the revision's files: every file under the root that is not in node_modules comes
from the revision's own content or does not exist, while node_modules and the compiler's lib files come from disk as
installed now, read for resolution only. A file several configurations match belongs to the nearest one, the matching
configuration in its deepest enclosing directory, and each configuration with files of its own becomes one program.
Definitions become symbols, imports resolve through the compiler's module resolution, calls bind through the checker to
their declarations, a declaration in a file another configuration owns included, and every call the checker cannot bind
to a repository definition keeps its reason. Every configuration is reported with its status, file count and failures.
No emit, no writes, no configuration changes.
Usage: node ts_extract.js <input.json> <output.json> */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const SITE_TEXT = 160;
const CALLEE_TEXT = 60;
const NO_INPUTS = 18003;
const NO_FILES = "no TypeScript file of the revision is matched by this configuration and owned by it rather than by a nearer one";
const NO_MATCHER = "the compiler exposes no file matcher, so the configuration's include and exclude cannot be read over the revision's files";

function main() {
  const [inputPath, outputPath] = process.argv.slice(2);
  const input = JSON.parse(fs.readFileSync(inputPath, "utf8"));
  const ts = require(path.resolve(input.typescript_dir));
  const sensitive = ts.sys.useCaseSensitiveFileNames;
  const key = (p) => { const n = path.resolve(p).replace(/\\/g, "/"); return sensitive ? n : n.toLowerCase(); };
  const root = path.resolve(input.root);
  const rootKey = key(root);
  const rootPrefix = rootKey.endsWith("/") ? rootKey : rootKey + "/";
  const libKey = key(path.join(input.typescript_dir, "lib"));
  const context = new Map();
  const listings = new Map();
  for (const [rel, text] of Object.entries(input.context)) {
    const abs = path.join(root, rel);
    context.set(key(abs), { name: abs.replace(/\\/g, "/"), rel, text });
    let child = abs;
    let side = "files";
    for (let dir = path.dirname(abs); key(dir).length >= rootKey.length; dir = path.dirname(dir)) {
      if (!listings.has(key(dir))) listings.set(key(dir), { files: new Set(), directories: new Set() });
      listings.get(key(dir))[side].add(path.basename(child));
      if (path.dirname(dir) === dir) break;
      side = "directories";
      child = dir;
    }
  }
  const revisionOwned = (k) => (k === rootKey || k.startsWith(rootPrefix)) && !k.includes("/node_modules/");
  const listing = (dir) => {
    const found = listings.get(key(dir));
    return found ? { files: [...found.files], directories: [...found.directories] } : { files: [], directories: [] };
  };
  const env = { ts, sensitive, key, root, libKey, context, listings, listing, revisionOwned };
  const out = { version: ts.version, symbols: [], calls: [], failures: [], handled: [], configurations: [] };
  const projects = input.configs.map((config) => readConfiguration(config, env));
  assignOwnership(projects, input.candidates, env);
  env.owned = new Set(projects.flatMap((p) => p.files.map((rel) => key(path.join(root, rel)))));
  for (const project of projects) {
    const failuresBefore = out.failures.length;
    for (const error of project.errors) out.failures.push([project.config, error]);
    if (project.failed) {
      out.configurations.push({ config: project.config, status: "failed", files: null, failures: out.failures.length - failuresBefore, reason: project.errors[0] });
      continue;
    }
    const handledBefore = out.handled.length;
    if (project.files.length) extractProject(project, env, out);
    const files = out.handled.length - handledBefore;
    out.configurations.push({ config: project.config, status: files ? "extracted" : "no files", files, failures: out.failures.length - failuresBefore, reason: files ? null : NO_FILES });
  }
  fs.writeFileSync(outputPath, JSON.stringify(out) + "\n");
}

function readConfiguration(config, env) {
  const { ts, sensitive, key, root, context, listing, revisionOwned } = env;
  const configPath = path.join(root, config.config).replace(/\\/g, "/");
  const basePath = path.join(root, config.dir).replace(/\\/g, "/");
  const project = { config: config.config, dir: config.dir, basePath, errors: [], failed: false, matched: new Set(), files: [], options: {} };
  const json = ts.parseConfigFileTextToJson(configPath, context.get(key(configPath)).text);
  if (json.error) return Object.assign(project, { failed: true, errors: ["tsconfig: " + ts.flattenDiagnosticMessageText(json.error.messageText, " ")] });
  if (typeof ts.matchFiles !== "function") return Object.assign(project, { failed: true, errors: [NO_MATCHER] });
  const host = {
    useCaseSensitiveFileNames: sensitive,
    readDirectory: (dir, extensions, excludes, includes, depth) => ts.matchFiles(dir, extensions, excludes, includes, sensitive, root, depth, listing, (p) => p),
    fileExists: (f) => { const k = key(f); return context.has(k) || (!revisionOwned(k) && ts.sys.fileExists(f)); },
    readFile: (f) => { const k = key(f); if (context.has(k)) return context.get(k).text; return revisionOwned(k) ? undefined : ts.sys.readFile(f); },
  };
  const parsed = ts.parseJsonConfigFileContent(json.config || {}, host, basePath, undefined, configPath);
  project.errors = parsed.errors.filter((d) => d.code !== NO_INPUTS).map((d) => "tsconfig: " + ts.flattenDiagnosticMessageText(d.messageText, " "));
  project.options = parsed.options;
  project.matched = new Set(parsed.fileNames.map(key));
  return project;
}

function assignOwnership(projects, candidates, env) {
  const { key, root } = env;
  for (const rel of candidates) {
    const k = key(path.join(root, rel));
    const matching = projects.filter((p) => !p.failed && p.matched.has(k));
    const enclosing = matching.filter((p) => p.dir === "" || rel.startsWith(p.dir + "/"));
    const owner = (enclosing.length ? enclosing : matching).reduce((best, p) => (best === null || p.dir.length > best.dir.length ? p : best), null);
    if (owner) owner.files.push(rel);
  }
}

function extractProject(project, env, out) {
  const { ts, key, root, libKey, context, listings, revisionOwned, owned } = env;
  const options = Object.assign({}, project.options, { noEmit: true, sourceMap: false, declaration: false, incremental: false, composite: false });
  delete options.tsBuildInfoFile;
  const host = ts.createCompilerHost(options, true);
  const base = { fileExists: host.fileExists, readFile: host.readFile, directoryExists: host.directoryExists, getSourceFile: host.getSourceFile };
  host.fileExists = (f) => { const k = key(f); if (context.has(k)) return true; if (revisionOwned(k)) return false; return base.fileExists(f); };
  host.readFile = (f) => { const k = key(f); if (context.has(k)) return context.get(k).text; if (revisionOwned(k)) return undefined; return base.readFile(f); };
  host.directoryExists = (d) => { const k = key(d); if (listings.has(k)) return true; if (revisionOwned(k)) return false; return base.directoryExists ? base.directoryExists(d) : ts.sys.directoryExists(d); };
  host.getSourceFile = (f, languageVersion, onError, shouldCreate) => {
    const k = key(f);
    if (context.has(k)) return ts.createSourceFile(context.get(k).name, context.get(k).text, languageVersion, true);
    if (revisionOwned(k)) return undefined;
    return base.getSourceFile(f, languageVersion, onError, shouldCreate);
  };
  host.writeFile = () => { throw new Error("no emit"); };
  host.getCurrentDirectory = () => project.basePath;
  const rootNames = project.files.map((rel) => context.get(key(path.join(root, rel))).name);
  const program = ts.createProgram({ rootNames, options, host });
  const checker = program.getTypeChecker();
  for (const d of program.getOptionsDiagnostics().concat(program.getGlobalDiagnostics())) out.failures.push([project.config, "program: " + ts.flattenDiagnosticMessageText(d.messageText, " ")]);
  const declToId = new Map();
  const files = [];
  for (const rel of project.files) {
    const entry = context.get(key(path.join(root, rel)));
    const sf = program.getSourceFile(entry.name);
    if (!sf) { out.failures.push([rel, "program did not load the file"]); continue; }
    const syntax = program.getSyntacticDiagnostics(sf);
    if (syntax.length) out.failures.push([rel, `${syntax.length} syntax diagnostics; first: ` + ts.flattenDiagnosticMessageText(syntax[0].messageText, " ").slice(0, 120)]);
    files.push({ rel, sf });
    out.handled.push(rel);
  }
  const tools = { ts, checker, program, options, host, key, context, libKey, declToId, out, root };
  for (const { rel, sf } of files) registerDefinitions(tools, rel, sf, true);
  const own = new Set(files.map(({ sf }) => key(sf.fileName)));
  for (const sf of program.getSourceFiles()) {
    const k = key(sf.fileName);
    if (owned.has(k) && !own.has(k)) registerDefinitions(tools, context.get(k).rel, sf, false);
  }
  for (const { rel, sf } of files) extractFile(tools, rel, sf);
}

function isFunctionLike(ts, node) {
  return node && (ts.isArrowFunction(node) || ts.isFunctionExpression(node));
}

function propName(ts, name) {
  if (!name) return null;
  if (ts.isIdentifier(name) || ts.isPrivateIdentifier(name) || ts.isStringLiteral(name) || ts.isNumericLiteral(name)) return name.text;
  return null;
}

function definitionName(ts, node) {
  if (ts.isFunctionDeclaration(node) || ts.isClassDeclaration(node)) return node.name ? node.name.text : "default";
  if (ts.isMethodDeclaration(node) || ts.isGetAccessor(node) || ts.isSetAccessor(node)) return propName(ts, node.name);
  if (ts.isConstructorDeclaration(node)) return "constructor";
  if (ts.isPropertyDeclaration(node) && isFunctionLike(ts, node.initializer)) return propName(ts, node.name);
  if (ts.isVariableDeclaration(node) && ts.isIdentifier(node.name) && isFunctionLike(ts, node.initializer)) return node.name.text;
  return null;
}

function ownerOf(tools, node, rel) {
  let current = node.parent;
  while (current) {
    if (tools.declToId.has(current)) return tools.declToId.get(current);
    current = current.parent;
  }
  return rel;
}

function lineOf(sf, node) {
  return sf.getLineAndCharacterOfPosition(node.getStart(sf)).line + 1;
}

function lineText(sf, line) {
  const text = sf.text.split(/\r?\n/)[line - 1] || "";
  return text.trim().slice(0, SITE_TEXT);
}

function docOf(ts, node) {
  const docs = node.jsDoc;
  if (!docs || !docs.length) return "";
  const comment = docs[docs.length - 1].comment;
  if (!comment) return "";
  return (typeof comment === "string" ? comment : ts.getTextOfJSDocComment(comment) || "").trim();
}

function namesOf(ts, node) {
  const names = new Set();
  const addPattern = (name) => {
    if (!name) return;
    if (ts.isIdentifier(name)) names.add(name.text);
    else if (ts.isObjectBindingPattern(name) || ts.isArrayBindingPattern(name)) for (const e of name.elements) if (ts.isBindingElement(e)) addPattern(e.name);
  };
  const fn = ts.isVariableDeclaration(node) || ts.isPropertyDeclaration(node) ? node.initializer : node;
  if (fn && fn.parameters) for (const p of fn.parameters) addPattern(p.name);
  const walk = (n) => {
    if (n !== fn && definitionName(ts, n) !== null) return;
    if (ts.isVariableDeclaration(n)) addPattern(n.name);
    if (ts.isBinaryExpression(n) && n.operatorToken.kind === ts.SyntaxKind.EqualsToken && ts.isPropertyAccessExpression(n.left) && n.left.expression.kind === ts.SyntaxKind.ThisKeyword) names.add(n.left.name.text);
    if (ts.isClassDeclaration(n) && n !== fn) return;
    ts.forEachChild(n, walk);
  };
  if (fn) ts.forEachChild(fn, walk);
  return Array.from(names).sort().join(" ");
}

function registerDefinitions(tools, rel, sf, emit) {
  const { ts, declToId, out } = tools;
  const visit = (node) => {
    const name = definitionName(ts, node);
    if (name !== null) {
      const parent = ownerOf(tools, node, rel);
      const id = parent + "::" + name;
      const kind = ts.isClassDeclaration(node) ? "class" : "function";
      declToId.set(node, id);
      if (emit) out.symbols.push([rel, name, kind, parent, lineOf(sf, node), docOf(ts, node), namesOf(ts, node)]);
    }
    ts.forEachChild(node, visit);
  };
  visit(sf);
}

function classify(tools, decl) {
  const { ts, key, context, libKey, declToId } = tools;
  const file = decl.getSourceFile();
  const fk = key(file.fileName);
  if (!context.has(fk)) return { reason: fk.startsWith(libKey) ? "builtin" : fk.includes("/@types/node/") ? "stdlib" : "third_party" };
  if (declToId.has(decl)) return { target: declToId.get(decl) };
  if (ts.isParameter(decl)) return { reason: "parameter" };
  if (ts.isVariableDeclaration(decl)) {
    let scope = decl.parent;
    while (scope && !ts.isSourceFile(scope) && !ts.isFunctionLike(scope)) scope = scope.parent;
    return { reason: scope && ts.isSourceFile(scope) ? "assignment_value" : "local" };
  }
  if (ts.isMethodSignature(decl) || ts.isPropertySignature(decl) || ts.isInterfaceDeclaration(decl) || ts.isTypeAliasDeclaration(decl)) return { reason: "interface_member" };
  if (ts.isMethodDeclaration(decl) && ts.getCombinedModifierFlags(decl) & ts.ModifierFlags.Abstract) return { reason: "interface_member" };
  if (ts.isPropertyDeclaration(decl) || ts.isPropertyAssignment(decl) || ts.isShorthandPropertyAssignment(decl)) return { reason: "property_value" };
  if (ts.isBindingElement(decl)) return { reason: "local" };
  if (ts.isEnumMember(decl) || ts.isEnumDeclaration(decl)) return { reason: "callee_form" };
  return { reason: "unbound" };
}

function resolveSymbol(tools, symbol) {
  const { ts, checker } = tools;
  if (symbol && symbol.flags & ts.SymbolFlags.Alias) {
    try { symbol = checker.getAliasedSymbol(symbol); } catch (e) { return null; }
  }
  return symbol || null;
}

function bindCall(tools, node, rel) {
  const { ts, checker } = tools;
  const callee = node.expression;
  let nameNode = null;
  if (ts.isIdentifier(callee) || callee.kind === ts.SyntaxKind.SuperKeyword) nameNode = callee;
  else if (ts.isPropertyAccessExpression(callee)) nameNode = callee.name;
  else if (ts.isElementAccessExpression(callee)) return { status: "unresolved", reason: "dynamic_member", targets: [] };
  else if (ts.isCallExpression(callee) || ts.isNewExpression(callee)) return { status: "unresolved", reason: "attribute_of_call", targets: [] };
  else if (ts.isParenthesizedExpression(callee) || ts.isNonNullExpression(callee) || ts.isAsExpression(callee)) return { status: "unresolved", reason: "callee_form", targets: [] };
  else return { status: "unresolved", reason: "callee_form", targets: [] };
  let symbol = null;
  try { symbol = resolveSymbol(tools, checker.getSymbolAtLocation(nameNode)); } catch (e) { symbol = null; }
  const decls = symbol && symbol.declarations ? symbol.declarations : [];
  const targets = new Set();
  const reasons = [];
  for (const decl of decls) {
    const c = classify(tools, decl);
    if (c.target) targets.add(c.target); else reasons.push(c.reason);
  }
  const rule = ts.isNewExpression(node) ? "constructor" : callee.kind === ts.SyntaxKind.SuperKeyword ? "super constructor" : "compiler binding";
  if (targets.size === 1 && !reasons.length) return { status: "resolved", targets: Array.from(targets), rule };
  if (targets.size >= 1) return { status: "candidate", targets: Array.from(targets).sort(), rule: reasons.length ? rule + ", mixed declarations" : rule + ", merged declarations" };
  if (!symbol) {
    let signature = null;
    try { signature = checker.getResolvedSignature(node); } catch (e) { signature = null; }
    const decl = signature && signature.declaration;
    if (decl && tools.declToId.has(decl)) return { status: "candidate", targets: [tools.declToId.get(decl)], rule: "resolved signature" };
    return { status: "unresolved", reason: "unbound", targets: [] };
  }
  return { status: "unresolved", reason: reasons[0] || "unbound", targets: [] };
}

function moduleSpecifierOf(ts, node) {
  if ((ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) && node.moduleSpecifier && ts.isStringLiteral(node.moduleSpecifier)) return { spec: node.moduleSpecifier.text, typeOnly: !!(node.importClause && node.importClause.isTypeOnly) || !!(node.isTypeOnly) };
  if (ts.isImportEqualsDeclaration(node) && ts.isExternalModuleReference(node.moduleReference) && ts.isStringLiteral(node.moduleReference.expression)) return { spec: node.moduleReference.expression.text, typeOnly: false };
  if (ts.isCallExpression(node) && (node.expression.kind === ts.SyntaxKind.ImportKeyword || (ts.isIdentifier(node.expression) && node.expression.text === "require")) && node.arguments.length && ts.isStringLiteral(node.arguments[0])) return { spec: node.arguments[0].text, typeOnly: false };
  return null;
}

function extractFile(tools, rel, sf) {
  const { ts, out } = tools;
  const visit = (node) => {
    const spec = moduleSpecifierOf(ts, node);
    if ((ts.isCallExpression(node) || ts.isNewExpression(node)) && !spec) {
      const line = lineOf(sf, node);
      const bound = bindCall(tools, node, rel);
      out.calls.push([ownerOf(tools, node, rel), bound.targets, bound.status, bound.reason || null, bound.rule || null, line, lineText(sf, line), node.expression.getText(sf).slice(0, CALLEE_TEXT)]);
    }
    ts.forEachChild(node, visit);
  };
  visit(sf);
}

try {
  main();
} catch (error) {
  process.stderr.write(String(error && error.stack || error) + "\n");
  process.exitCode = 1;
}
