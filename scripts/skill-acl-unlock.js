/**
 * Elevated helper — temporarily unlocks builtin skill files,
 * regenerates the integrity snapshot, then re-locks.
 *
 * Usage: node skill-acl-unlock.js --state-dir <dir> --action <unlock|lock|resnap>
 *
 * Must be run elevated (via UAC prompt from the desktop app).
 *
 * Protection model: read-only file attribute via attrib +R/-R.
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
  // Remove read-only attribute from all files
  execFileSync("attrib", ["-R", path.join(builtinSkillsDir, "*"), "/S", "/D"], {
    stdio: "inherit",
  });
  console.log("Unlocked builtin skills (read-only attribute removed)");
}

function lock() {
  // Set read-only attribute on all files
  execFileSync("attrib", ["+R", path.join(builtinSkillsDir, "*"), "/S", "/D"], {
    stdio: "inherit",
  });
  console.log("Locked builtin skills (read-only attribute set)");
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
