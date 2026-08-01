/** Safe, activation-free discovery of allowlisted provider executables bundled by VS Code extensions. */

import { createHash } from "node:crypto";
import * as fs from "node:fs";
import * as path from "node:path";

export interface InstalledExtensionDescriptor {
  id: string;
  extensionPath: string;
  version?: unknown;
}

export interface ExtensionRuntimeRegistration {
  provider_id: "codex" | "claude";
  transport_id: "codex-vscode" | "claude-vscode";
  extension_id: "openai.chatgpt" | "anthropic.claude-code";
  extension_version: string;
  extension_root: string;
  executable_relative_path: "bin/windows-x86_64/codex.exe" | "resources/native-binary/claude.exe";
  executable_sha256: string;
}

interface RegistrationSpec {
  provider_id: ExtensionRuntimeRegistration["provider_id"];
  transport_id: ExtensionRuntimeRegistration["transport_id"];
  extension_id: ExtensionRuntimeRegistration["extension_id"];
  executable_relative_path: ExtensionRuntimeRegistration["executable_relative_path"];
}

const REGISTRATION_SPECS: readonly RegistrationSpec[] = [
  {
    provider_id: "codex",
    transport_id: "codex-vscode",
    extension_id: "openai.chatgpt",
    executable_relative_path: "bin/windows-x86_64/codex.exe",
  },
  {
    provider_id: "claude",
    transport_id: "claude-vscode",
    extension_id: "anthropic.claude-code",
    executable_relative_path: "resources/native-binary/claude.exe",
  },
];

/** Return only validated Windows extension executables, in stable provider order, without activating either extension. */
export async function discoverExtensionRuntimeRegistrations(
  installed: readonly InstalledExtensionDescriptor[],
  platform: NodeJS.Platform = process.platform,
): Promise<ExtensionRuntimeRegistration[]> {
  if (platform !== "win32") return [];
  const byId = new Map(installed.map((extension) => [extension.id.toLowerCase(), extension]));
  const registrations: ExtensionRuntimeRegistration[] = [];
  for (const spec of REGISTRATION_SPECS) {
    const extension = byId.get(spec.extension_id);
    if (!extension) continue;
    const registration = await registrationFor(extension, spec);
    if (registration) registrations.push(registration);
  }
  return registrations;
}

async function registrationFor(
  extension: InstalledExtensionDescriptor,
  spec: RegistrationSpec,
): Promise<ExtensionRuntimeRegistration | undefined> {
  const version = boundedText(extension.version, 128);
  if (!version || !path.isAbsolute(extension.extensionPath)) return undefined;
  try {
    const rootStat = await fs.promises.lstat(extension.extensionPath);
    if (!rootStat.isDirectory() || rootStat.isSymbolicLink()) return undefined;
    const physicalRoot = await fs.promises.realpath(extension.extensionPath);
    const candidate = path.join(physicalRoot, ...spec.executable_relative_path.split("/"));
    const candidateStat = await fs.promises.lstat(candidate);
    if (!candidateStat.isFile() || candidateStat.isSymbolicLink()) return undefined;
    const physicalExecutable = await fs.promises.realpath(candidate);
    if (!isStrictDescendant(physicalRoot, physicalExecutable)) return undefined;
    return {
      provider_id: spec.provider_id,
      transport_id: spec.transport_id,
      extension_id: spec.extension_id,
      extension_version: version,
      extension_root: physicalRoot,
      executable_relative_path: spec.executable_relative_path,
      executable_sha256: await sha256File(physicalExecutable),
    };
  } catch {
    return undefined;
  }
}

/** Reject equality, upward escapes, and cross-volume paths after physical resolution. */
function isStrictDescendant(root: string, candidate: string): boolean {
  const relative = path.relative(root, candidate);
  return relative !== "" && relative !== ".." && !relative.startsWith(`..${path.sep}`) && !path.isAbsolute(relative);
}

function sha256File(file: string): Promise<string> {
  return new Promise((resolve, reject) => {
    const hash = createHash("sha256");
    const input = fs.createReadStream(file);
    input.on("error", reject);
    input.on("data", (chunk) => hash.update(chunk));
    input.on("end", () => resolve(hash.digest("hex")));
  });
}

function boundedText(value: unknown, limit: number): string | undefined {
  if (typeof value !== "string") return undefined;
  const text = value.trim();
  return text && text.length <= limit && !/[\u0000-\u001f\u007f]/.test(text) ? text : undefined;
}
