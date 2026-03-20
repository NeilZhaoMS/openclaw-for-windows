/**
 * Sandboxie INI configuration helper.
 *
 * Both read and write operate directly on C:\Windows\Sandboxie.ini via
 * Node.js fs.  This requires the sandbox to have:
 *   OpenFilePath=C:\Windows\Sandboxie.ini
 *
 * After writing, SbieSvc detects the file change and reloads config
 * automatically.
 *
 * Key reference (from Sandboxie docs / source):
 *   OpenFilePath   = full read+write access outside the sandbox
 *   ReadFilePath   = read-only access
 *   ClosedFilePath = deny all access
 *   NormalFilePath = default copy-on-write behaviour
 *   WriteFilePath  = "box only" — hide host files, show only sandboxed copies
 */

import * as path from "path";
import * as fs from "fs";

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

/** Standard path to the Sandboxie configuration file. */
const SANDBOXIE_INI_PATH = "C:\\Windows\\Sandboxie.ini";

/** Internal paths that must remain in the INI but are hidden from the UI. */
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

/** Sandboxie.ini uses UTF-16 LE with BOM. */
function readIniFile(): string {
  const buf = fs.readFileSync(SANDBOXIE_INI_PATH);
  // Strip UTF-16 LE BOM (FF FE) if present
  if (buf.length >= 2 && buf[0] === 0xff && buf[1] === 0xfe) {
    return buf.slice(2).toString("utf16le");
  }
  return buf.toString("utf16le");
}

function writeIniFile(content: string): void {
  // Write with UTF-16 LE BOM (FF FE)
  const bom = Buffer.from([0xff, 0xfe]);
  const body = Buffer.from(content, "utf16le");
  fs.writeFileSync(SANDBOXIE_INI_PATH, Buffer.concat([bom, body]));
}

// ── Sandboxie install locator (for isSandboxieInstalled) ──────────────────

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

// ── INI helpers ───────────────────────────────────────────────────────────

function escapeRegExp(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/**
 * Locate the start and end offsets of a [section] in the INI content.
 * Returns { headerStart, bodyStart, bodyEnd } or null if not found.
 *   - headerStart: index of the '[' character
 *   - bodyStart:   index of the first character after the header line
 *   - bodyEnd:     index of the next section header (or end of string)
 */
function findSection(content: string, sectionName: string) {
  const re = new RegExp(
    `^(\\[${escapeRegExp(sectionName)}\\])[^\\S\\n]*$`,
    "im"
  );
  const m = re.exec(content);
  if (!m) return null;

  const headerStart = m.index;
  // bodyStart = just after the header line (including its line ending)
  const afterHeader = content.indexOf("\n", headerStart);
  const bodyStart = afterHeader === -1 ? content.length : afterHeader + 1;

  // bodyEnd = start of the next section header, or end of string
  const nextSection = /^\[/m.exec(content.slice(bodyStart));
  const bodyEnd = nextSection ? bodyStart + nextSection.index : content.length;

  return { headerStart, bodyStart, bodyEnd };
}

/**
 * Parse directory rules from the INI for a given sandbox section.
 */
function parseRulesFromIni(boxName: string): DirectoryRule[] {
  const content = readIniFile();
  const rules: DirectoryRule[] = [];

  const sec = findSection(content, boxName);
  if (!sec) return rules;

  const body = content.slice(sec.bodyStart, sec.bodyEnd);
  for (const line of body.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("#") || trimmed.startsWith(";")) continue;

    const eqIdx = trimmed.indexOf("=");
    if (eqIdx === -1) continue;

    const key = trimmed.slice(0, eqIdx).trim();
    const value = trimmed.slice(eqIdx + 1).trim();

    const access = KEY_TO_ACCESS[key];
    if (!access || !value) continue;
    // Skip program-specific rules (e.g. "program.exe,C:\path")
    if (value.includes(",")) continue;
    // Hide internal paths required for our own operation
    if (HIDDEN_PATHS.has(value.toLowerCase())) continue;

    rules.push({ path: value, access });
  }
  return rules;
}

/**
 * Remove all directory-access lines (OpenFilePath / ReadFilePath /
 * ClosedFilePath) for non-program-specific rules from a section body,
 * and append the new rules.  Preserves all other settings.
 */
function writeRulesToIni(boxName: string, rules: DirectoryRule[]): void {
  let content = readIniFile();
  const eol = content.includes("\r\n") ? "\r\n" : "\n";

  const sec = findSection(content, boxName);
  if (!sec) {
    // Section doesn't exist yet — create it at the end
    const newLines: string[] = [`[${boxName}]`];
    for (const rule of rules) {
      newLines.push(`${ACCESS_TO_KEY[rule.access]}=${rule.path}`);
    }
    content = content.trimEnd() + eol + eol + newLines.join(eol) + eol;
    writeIniFile(content);
    return;
  }

  // Split the section body into kept lines + will-be-replaced lines
  const body = content.slice(sec.bodyStart, sec.bodyEnd);
  const keptLines: string[] = [];

  for (const line of body.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed) {
      keptLines.push(line);
      continue;
    }

    const eqIdx = trimmed.indexOf("=");
    if (eqIdx === -1) {
      keptLines.push(line);
      continue;
    }

    const key = trimmed.slice(0, eqIdx).trim();
    const value = trimmed.slice(eqIdx + 1).trim();

    // Keep the line if it's NOT one of our managed access keys,
    // OR if it's a program-specific rule (contains comma),
    // OR if it's a hidden internal path we must preserve
    if (!ALL_ACCESS_KEYS.includes(key) || value.includes(",") || HIDDEN_PATHS.has(value.toLowerCase())) {
      keptLines.push(line);
    }
    // else: drop it — we'll re-add from `rules`
  }

  // Remove trailing blank lines from kept section body
  while (keptLines.length > 0 && keptLines[keptLines.length - 1].trim() === "") {
    keptLines.pop();
  }

  // Build new rule lines
  const newRuleLines: string[] = [];
  for (const rule of rules) {
    newRuleLines.push(`${ACCESS_TO_KEY[rule.access]}=${rule.path}`);
  }

  const newBody = [...keptLines, ...newRuleLines].join(eol) + eol;

  // Splice back into the full content
  content = content.slice(0, sec.bodyStart) + newBody + content.slice(sec.bodyEnd);
  writeIniFile(content);
}

// ── Public API ────────────────────────────────────────────────────────────

/** Default sandbox name used by MicroClaw. */
const DEFAULT_BOX = "MicroClaw";

/**
 * Query all file-access directory rules for the given sandbox.
 */
export async function queryDirectoryRules(
  boxName = DEFAULT_BOX
): Promise<DirectoryRule[]> {
  return parseRulesFromIni(boxName);
}

/**
 * Replace all file-access directory rules with the supplied list.
 * Directly rewrites Sandboxie.ini — SbieSvc auto-reloads on file change.
 */
export async function setDirectoryRules(
  rules: DirectoryRule[],
  boxName = DEFAULT_BOX
): Promise<void> {
  for (const rule of rules) {
    const err = validateRule(rule);
    if (err) throw new Error(err);
  }
  writeRulesToIni(boxName, rules);
}

/**
 * Append a single directory rule without removing existing ones.
 */
export async function addDirectoryRule(
  rule: DirectoryRule,
  boxName = DEFAULT_BOX
): Promise<void> {
  const err = validateRule(rule);
  if (err) throw new Error(err);
  const existing = parseRulesFromIni(boxName);
  // Avoid duplicates
  if (existing.some((r) => r.path === rule.path && r.access === rule.access)) return;
  // Remove any existing rule for the same path (different access level)
  const filtered = existing.filter((r) => r.path !== rule.path);
  filtered.push(rule);
  writeRulesToIni(boxName, filtered);
}

/**
 * Remove a single directory rule.
 */
export async function removeDirectoryRule(
  rulePath: string,
  boxName = DEFAULT_BOX
): Promise<void> {
  const existing = parseRulesFromIni(boxName);
  const filtered = existing.filter((r) => r.path !== rulePath);
  writeRulesToIni(boxName, filtered);
}

/**
 * Check if Sandboxie is installed and the INI file exists.
 */
export function isSandboxieInstalled(): boolean {
  return findSandboxieDir() !== null && fs.existsSync(SANDBOXIE_INI_PATH);
}

/**
 * Return the Sandboxie installation directory (for diagnostics).
 */
export function getSbieIniPath(): string | null {
  return findSandboxieDir();
}

/**
 * Get the default recommended directories for a new sandbox.
 */
export function getDefaultDirectories(): DirectoryRule[] {
  const userProfile = process.env.USERPROFILE || "C:\\Users\\Default";
  return [
    { path: path.join(userProfile, "Downloads"), access: "rw" },
    { path: path.join(userProfile, "Desktop"), access: "rw" },
  ];
}
