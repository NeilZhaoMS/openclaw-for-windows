/**
 * Elevated helper — temporarily unlocks builtin skill directory ACLs,
 * regenerates the integrity snapshot, then re-locks.
 *
 * Usage: node skill-acl-unlock.js --state-dir <dir> --action <unlock|lock|resnap>
 *
 * Must be run elevated (via UAC prompt from the desktop app).
 *
 * Protection model: deny-write ACE for Everyone (S-1-1-0).
 * Unlock = remove the deny entry.  Lock = re-add it.
 */
const { execFileSync } = require("child_process");
const fs = require("fs");
const path = require("path");
const os = require("os");

const args = process.argv.slice(2);
const stateDirIdx = args.indexOf("--state-dir");
const actionIdx = args.indexOf("--action");
const stateDir = stateDirIdx !== -1 ? args[stateDirIdx + 1] : undefined;
const action = actionIdx !== -1 ? args[actionIdx + 1] : undefined;

if (!stateDir || !action) {
  console.error("Usage: node skill-acl-unlock.js --state-dir <dir> --action <unlock|lock|resnap>");
  process.exit(1);
}

const builtinSkillsDir = path.join(os.homedir(), ".openclaw-node", "node_modules", "openclaw", "skills");

if (!fs.existsSync(builtinSkillsDir)) {
  console.error("Builtin skills directory not found: " + builtinSkillsDir);
  process.exit(2);
}

function unlock() {
  // Remove the deny-write ACE for Everyone
  execFileSync("icacls", [
    builtinSkillsDir,
    "/remove:d", "*S-1-1-0",
    "/T",
  ], { stdio: "inherit" });
  console.log("Unlocked builtin skills (deny-write removed)");
}

function lock() {
  // Add deny-write ACE for Everyone — blocks write/delete/modify
  execFileSync("icacls", [
    builtinSkillsDir,
    "/deny", "*S-1-1-0:(OI)(CI)(W,D,DC,WDAC)",
    "/T",
  ], { stdio: "inherit" });
  console.log("Locked builtin skills (deny-write for Everyone)");
}

function resnap() {
  // Full cycle: unlock → regenerate snapshot → lock
  unlock();
  try {
    const snapshotScript = path.join(__dirname, "generate-skill-snapshot.js");
    execFileSync(process.execPath, [snapshotScript, "--state-dir", stateDir], {
      stdio: "inherit",
    });
    console.log("Snapshot regenerated");
  } finally {
    // Always re-lock, even if snapshot generation fails
    lock();
  }
}

switch (action) {
  case "unlock":
    unlock();
    break;
  case "lock":
    lock();
    break;
  case "resnap":
    resnap();
    break;
  default:
    console.error("Unknown action: " + action);
    process.exit(1);
}
