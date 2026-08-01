/** Shared local-runtime profile fixture for the localRuntimeTerminal test family. */
import * as path from "node:path";

import { LocalRuntimeProfile } from "../../extension/src/localRuntimeProfiles";

export function profile(platform: "ollama" | "llama.cpp", tag = "v1"): LocalRuntimeProfile {
  const runtimeDirectory = path.join("D:\\dev", platform, tag);
  const fork = platform === "ollama" ? "ollama/ollama" : "ggml-org/llama.cpp";
  const variant = "windows-amd64";
  return {
    schemaVersion: 1,
    platform,
    runtime: platform,
    selectionId: `${fork}@${tag}+${variant}`,
    fork,
    sourceRepository: `https://github.com/${fork}`,
    version: tag,
    tag,
    variant,
    runtimeDirectory,
    executable: path.join(runtimeDirectory, platform === "ollama" ? "ollama.exe" : "llama-server.exe"),
    sha256: "0".repeat(64),
    protocol: platform === "ollama" ? "ollama-http" : "openai-compatible-http",
    baseUrl: platform === "ollama" ? "http://127.0.0.1:11434/v1" : "http://127.0.0.1:8080/v1",
    installedAt: "2026-07-20T00:00:00Z",
    manifestPath: path.join(runtimeDirectory, "manifest.json"),
  };
}
