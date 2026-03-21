/**
 * Sandboxie configuration helper — uses SbieIni.exe CLI.
 *
 * Instead of directly reading/writing C:\Windows\Sandboxie.ini, this module
 * invokes `SbieIni.exe` (shipped with Sandboxie / Sandboxie-Plus) which
 * communicates with SbieSvc over LPC.  Benefits:
 *   - No need for elevated file-system permissions on Sandboxie.ini
 *   - Handles UTF-16 LE encoding automatically
 *   - SbieSvc reloads the config after every write
 *   - Race-condition-safe (serialised via the service)
 *
 * CLI reference (from Sandboxie source — apps/ini/):
 *   SbieIni query   <section> <setting>          → stdout per value per line
 *   SbieIni query   <section> *                   → list all setting names
 *   SbieIni set     <section> <setting> [value]   → replace (omit value = delete)
 *   SbieIni append  <section> <setting> <value>   → add to end
 *   SbieIni insert  <section> <setting> <value>   → add to beginning
 *   SbieIni delete  <section> <setting> <value>   → remove one value
 */

import * as path from "path";
import * as fs from "fs";
import { execFileSync } from "child_process";

// ── Types ──────────────────────────────────────────────────────────────────
export type AccessLevel = "rw" | "r" | "deny";

export interface DirectoryRule {
  /** Absolute directory path */
  path: string;
  /** r = ReadFilePath, rw = OpenFilePath, deny = ClosedFilePath */
  access: AccessLevel;
}

// Map our simplified access levels to the Sandboxie INI setting names.
const ACCESS_TO_KEY: Record<AccessLevel, string> = {
  rw: "OpenFilePath",
  r: "ReadFilePath",
  deny: "ClosedFilePath",
};

const KEY_TO_ACCESS: Record<string, AccessLevel> = {
  OpenFilePath: "rw",
  ReadFilePath: "r",
  ClosedFilePath: "deny",
};

const ALL_ACCESS_KEYS = Object.values(ACCESS_TO_KEY);

/** Standard path to the Sandboxie configuration file (used only for install check). */
const SANDBOXIE_INI_PATH = "C:\\Windows\\Sandboxie.ini";

/**
 * Paths that the permissions manager must keep but should NOT show to the
 * user.  The OpenFilePath=C:\Windows\Sandboxie.ini entry is required for
 * the MicroClaw app inside the sandbox to read the INI.
 */
const HIDDEN_PATHS = new Set([SANDBOXIE_INI_PATH.toLowerCase()]);

/**
 * Ancestor directories of Sandboxie.ini.  Setting any of these to
 * ReadFilePath or ClosedFilePath would block our ability to write back
 * config changes, so we must prevent that.
 */
const INI_ANCESTOR_DIRS = [
  "c:\\",
  "c:\\windows",
  "c:\\windows\\",
].map((p) => p.toLowerCase());

function isAncestorOfIni(dirPath: string): boolean {
  const norm = dirPath.replace(/\//g, "\\").replace(/\\+$/, "").toLowerCase();
  return INI_ANCESTOR_DIRS.includes(norm) || INI_ANCESTOR_DIRS.includes(norm + "\\");
}

/**
 * Validate a rule.  Returns an error message string if the rule is
 * dangerous (would lock out config access), or null if it's safe.
 */
export function validateRule(rule: DirectoryRule): string | null {
  if (rule.access !== "rw" && isAncestorOfIni(rule.path)) {
    return `不能将 ${rule.path} 设为只读或拒绝访问，否则将无法修改沙盒配置`;
  }
  return null;
}

// ── Sandboxie install locator ─────────────────────────────────────────────

function findSandboxieDir(): string | null {
  const candidates: string[] = [];

  const progFiles = process.env["ProgramFiles"] ?? "C:\\Program Files";
  candidates.push(path.join(progFiles, "Sandboxie-Plus"));

  const progFilesx86 = process.env["ProgramFiles(x86)"] ?? "";
  if (progFilesx86) {
    candidates.push(path.join(progFilesx86, "Sandboxie-Plus"));
  }

  candidates.push(path.join(progFiles, "Sandboxie"));

  for (const p of candidates) {
    if (fs.existsSync(path.join(p, "SbieIni.exe"))) return p;
  }
  return null;
}

// ── SbieIni.exe wrapper ───────────────────────────────────────────────────

let _sbieIniExe: string | null | undefined; // undefined = not yet searched

function getSbieIniExe(): string | null {
  if (_sbieIniExe !== undefined) return _sbieIniExe;
  const dir = findSandboxieDir();
  _sbieIniExe = dir ? path.join(dir, "SbieIni.exe") : null;
  return _sbieIniExe;
}

/**
 * Run SbieIni.exe and return stdout lines (trimmed, non-empty).
 * Throws on non-zero exit code with an understandable message.
 */
function runSbieIni(args: string[]): string[] {
  const exe = getSbieIniExe();
  if (!exe) throw new Error("找不到 SbieIni.exe — Sandboxie 未安装或路径异常");

  const out = execFileSync(exe, args, {
    encoding: "utf-8",
    timeout: 10_000,
    windowsHide: true,
  });

  return out
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter(Boolean);
}

// ── Query ─────────────────────────────────────────────────────────────────

/**
 * Query all values for a specific setting in a sandbox section.
 *   SbieIni query <box> <setting>
 * Returns one value per line from stdout.
 */
function querySettingValues(boxName: string, settingKey: string): string[] {
  try {
    return runSbieIni(["query", boxName, settingKey]);
  } catch {
    return [];
  }
}

/**
 * Parse directory rules by querying SbieIni for all three access-key types.
 */
function queryRules(boxName: string): DirectoryRule[] {
  const rules: DirectoryRule[] = [];

  for (const [access, key] of Object.entries(ACCESS_TO_KEY) as [AccessLevel, string][]) {
    const values = querySettingValues(boxName, key);
    for (const v of values) {
      // Skip program-specific rules (e.g. "program.exe,C:\path")
      if (v.includes(",")) continue;
      // Hide internal paths
      if (HIDDEN_PATHS.has(v.toLowerCase())) continue;
      rules.push({ path: v, access });
    }
  }

  return rules;
}

// ── Mutations ─────────────────────────────────────────────────────────────

/**
 * Delete one specific value from a setting.
 *   SbieIni delete <box> <setting> <value>
 */
function deleteSetting(boxName: string, key: string, value: string): void {
  runSbieIni(["delete", boxName, key, value]);
}

/**
 * Append a value to a setting.
 *   SbieIni append <box> <setting> <value>
 */
function appendSetting(boxName: string, key: string, value: string): void {
  runSbieIni(["append", boxName, key, value]);
}

/**
 * Remove ALL user-visible directory-access values (i.e. non-hidden,
 * non-program-specific) from all three key types.
 */
function clearUserRules(boxName: string): void {
  for (const key of ALL_ACCESS_KEYS) {
    const values = querySettingValues(boxName, key);
    for (const v of values) {
      if (v.includes(",")) continue;          // keep program-specific
      if (HIDDEN_PATHS.has(v.toLowerCase())) continue;  // keep internal
      deleteSetting(boxName, key, v);
    }
  }
}

// ── Public API ────────────────────────────────────────────────────────────

const DEFAULT_BOX = "MicroClaw";

export async function queryDirectoryRules(
  boxName = DEFAULT_BOX
): Promise<DirectoryRule[]> {
  return queryRules(boxName);
}

export async function setDirectoryRules(
  rules: DirectoryRule[],
  boxName = DEFAULT_BOX
): Promise<void> {
  for (const rule of rules) {
    const err = validateRule(rule);
    if (err) throw new Error(err);
  }
  // Remove all existing user rules, then add new ones
  clearUserRules(boxName);
  for (const rule of rules) {
    appendSetting(boxName, ACCESS_TO_KEY[rule.access], rule.path);
  }
}

export async function addDirectoryRule(
  rule: DirectoryRule,
  boxName = DEFAULT_BOX
): Promise<void> {
  const err = validateRule(rule);
  if (err) throw new Error(err);

  const existing = queryRules(boxName);
  // Already exists with same access? No-op
  if (existing.some((r) => r.path === rule.path && r.access === rule.access)) return;

  // Remove any existing rule for this path (different access level)
  for (const r of existing.filter((r) => r.path === rule.path)) {
    deleteSetting(boxName, ACCESS_TO_KEY[r.access], r.path);
  }
  appendSetting(boxName, ACCESS_TO_KEY[rule.access], rule.path);
}

export async function removeDirectoryRule(
  rulePath: string,
  boxName = DEFAULT_BOX
): Promise<void> {
  const existing = queryRules(boxName);
  for (const r of existing.filter((r) => r.path === rulePath)) {
    deleteSetting(boxName, ACCESS_TO_KEY[r.access], r.path);
  }
}

export function isSandboxieInstalled(): boolean {
  return getSbieIniExe() !== null;
}

export function getSbieIniPath(): string | null {
  return findSandboxieDir();
}

export function getDefaultDirectories(): DirectoryRule[] {
  const userProfile = process.env.USERPROFILE || "C:\\Users\\Default";
  return [
    { path: path.join(userProfile, "Downloads"), access: "rw" },
    { path: path.join(userProfile, "Desktop"), access: "rw" },
  ];
}
