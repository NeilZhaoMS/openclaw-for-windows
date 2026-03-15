/**
 * Elevated helper — temporarily unlocks builtin skill directory ACLs,
 * regenerates the integrity snapshot, then re-locks.
 *
 * Usage: node skill-acl-unlock.js --state-dir <dir> --action <unlock|lock|resnap>
 *
 * Must be run elevated (via UAC prompt from the desktop app).
 */
const { execFileSync } = require("child_process");
const fs = require("fs");
const path = require("path");
const os = require("os");

const args = process.argv.slice(2);
const stateDir = args[args.indexOf("--state-dir") + 1];
const action = args[args.indexOf("--action") + 1];

if (!stateDir || !action) {
  console.error("Usage: node skill-acl-unlock.js --state-dir <dir> --action <unlock|lock|resnap>");
  process.exit(1);
}

const builtinSkillsDir = path.join(os.homedir(), ".openclaw-node", "node_modules", "openclaw", "skills");
const username = process.env.USERNAME || "";
const userdomain = process.env.USERDOMAIN || "";
const userPrincipal = userdomain ? `${userdomain}\\${username}` : username;

if (!username) {
  console.error("Cannot determine current user (USERNAME env var is empty)");
  process.exit(2);
}

if (!fs.existsSync(builtinSkillsDir)) {
  console.error("Builtin skills directory not found: " + builtinSkillsDir);
  process.exit(2);
}

function unlock() {
  // Grant current user full control temporarily
  execFileSync("icacls", [
    builtinSkillsDir,
    "/grant:r", `${userPrincipal}:(OI)(CI)F`,
    "/T",
  ], { stdio: "inherit" });
  console.log("Unlocked builtin skills for " + userPrincipal);
}

function lock() {
  // Reset to read-only for current user
  execFileSync("icacls", [
    builtinSkillsDir,
    "/inheritance:r",
    "/grant:r", "*S-1-5-18:(OI)(CI)F",
    "/grant:r", "*S-1-5-32-544:(OI)(CI)F",
    "/grant:r", `${userPrincipal}:(OI)(CI)RX`,
    "/T",
  ], { stdio: "inherit" });
  console.log("Locked builtin skills (read-only for " + userPrincipal + ")");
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
