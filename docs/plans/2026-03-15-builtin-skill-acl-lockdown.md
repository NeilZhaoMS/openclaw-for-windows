# Builtin Skill ACL Lockdown — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Lock builtin skill directories to read-only for the current user via NTFS ACLs at install time, so that unauthorized modifications are blocked by the OS rather than just detected after the fact. Managed/workspace skills remain writable with watcher-based alerting.

**Architecture:** The deployer (which runs elevated) applies `icacls` after deploying skills and generating the integrity snapshot. Builtin skills get `RX` (Read & Execute) for the current user, `F` (Full Control) for Administrators and SYSTEM. The desktop app's integrity alert dialog distinguishes between builtin changes (critical — ACL bypass) and managed changes (warning — expected user modifications). A small elevated helper script handles the "Trust & Continue" flow for builtin skills that need re-signing after an authorized update.

**Tech Stack:** Python (`subprocess` + `icacls`), TypeScript/Node (`child_process.execFile` for elevated helper), existing Vue alert dialog

---

## Two-Tier Protection Model

| Tier | Skills | Write ACL | Protection |
|------|--------|-----------|------------|
| **Locked** | Builtin (`~/.openclaw-node/.../skills/`) | Admins + SYSTEM only; current user gets RX | OS blocks writes; any change = critical alert |
| **Watched** | Managed (`~/.openclaw/skills/`) + Workspace | Current user has full control | Watcher detects changes; warning alert |

---

## Task 1: Deployer — Lock builtin skill directories after snapshot

**Files:**
- Modify: `deployer/windows_setup.py:955` (after `_generate_skill_snapshot`)
- Modify: `deployer/windows_setup.py` (add `_lock_builtin_skills` method)

**Step 1: Add `_lock_builtin_skills` method to `MicroClawSetup`**

Add this method after `_generate_skill_snapshot` (around line 1010):

```python
def _lock_builtin_skills(self) -> None:
    """Lock builtin skill directories to read-only for current user via NTFS ACLs.

    Sets: Administrators=Full, SYSTEM=Full, current user=ReadAndExecute.
    Must run elevated (deployer always runs elevated).
    """
    builtin_skills_dir = self.node_dir / "node_modules" / "openclaw" / "skills"
    if not builtin_skills_dir.exists():
        self.log.warn("Builtin skills directory not found — skipping ACL lockdown")
        return

    username = os.environ.get("USERNAME", "")
    userdomain = os.environ.get("USERDOMAIN", "")
    user_principal = f"{userdomain}\\{username}" if userdomain else username

    if not user_principal:
        self.log.warn("Cannot determine current user — skipping ACL lockdown")
        return

    try:
        result = subprocess.run(
            [
                "icacls", str(builtin_skills_dir),
                "/inheritance:r",
                "/grant:r", f"*S-1-5-18:(OI)(CI)F",        # SYSTEM
                "/grant:r", f"*S-1-5-32-544:(OI)(CI)F",    # Administrators
                "/grant:r", f"{user_principal}:(OI)(CI)RX", # Current user: read+execute
                "/T",                                        # Apply recursively
            ],
            capture_output=True, text=True, timeout=60,
        )
        if result.returncode == 0:
            self.log.success(f"Builtin skills locked (read-only for {user_principal})")
        else:
            self.log.warn(f"ACL lockdown failed: {result.stderr.strip()}")
    except Exception as e:
        self.log.warn(f"ACL lockdown failed (non-fatal): {e}")
```

**Step 2: Call `_lock_builtin_skills` in `write_config` after snapshot generation**

In `write_config` (around line 955), add the call:

```python
        # ── Skill integrity snapshot (SHA-256 hashes + Ed25519 signature) ──
        # Must run AFTER deploying managed skills so the snapshot includes them.
        self._generate_skill_snapshot(openclaw_dir)

        # ── Lock builtin skills to read-only via NTFS ACLs ──
        self._lock_builtin_skills()
```

**Step 3: Test manually**

Run the deployer, then verify:
```bash
icacls "%USERPROFILE%\.openclaw-node\node_modules\openclaw\skills" /T
```
Expected: current user has `(RX)` only, Administrators and SYSTEM have `(F)`.

Try editing a builtin skill file:
```bash
echo "injected" >> "%USERPROFILE%\.openclaw-node\node_modules\openclaw\skills\tmux\SKILL.md"
```
Expected: `Access is denied.`

**Step 4: Commit**

```bash
git add deployer/windows_setup.py
git commit -m "feat: lock builtin skill directories to read-only via NTFS ACLs"
```

---

## Task 2: Deployer — Add rollback for ACL lockdown

**Files:**
- Modify: `deployer/windows_setup.py` (in `_lock_builtin_skills`)

**Step 1: Register ACL reset as a rollback action**

Add to the end of the `_lock_builtin_skills` method, inside the `try` block after the success log:

```python
        # Register rollback — restore full control for user
        def _rollback_acl(d=str(builtin_skills_dir), up=user_principal):
            try:
                subprocess.run(
                    ["icacls", d, "/inheritance:r",
                     "/grant:r", f"*S-1-5-18:(OI)(CI)F",
                     "/grant:r", f"*S-1-5-32-544:(OI)(CI)F",
                     "/grant:r", f"{up}:(OI)(CI)F",
                     "/T"],
                    capture_output=True, timeout=60,
                )
            except Exception:
                pass
        self._register_rollback("还原技能目录权限", _rollback_acl)
```

**Step 2: Commit**

```bash
git add deployer/windows_setup.py
git commit -m "feat: add rollback for builtin skill ACL lockdown"
```

---

## Task 3: Desktop — Classify integrity alerts by severity

**Files:**
- Modify: `desktop/src/skill-integrity.ts:26-33` (add severity to `IntegrityChange`)
- Modify: `desktop/renderer/env.d.ts:35-42` (mirror type change)

**Step 1: Add `severity` field to `IntegrityChange`**

In `desktop/src/skill-integrity.ts`, update the `IntegrityChange` interface:

```typescript
export interface IntegrityChange {
  skill: string;
  source: string;
  file: string;
  type: "modified" | "added" | "removed";
  severity: "critical" | "warning";
  expected?: string;
  actual?: string;
}
```

**Step 2: Populate severity based on source in `verifySkillIntegrity`**

Every place in `verifySkillIntegrity()` that pushes to `changes`, add the severity field. The rule is simple:

```typescript
severity: sourceName === "builtin" ? "critical" : "warning",
```

There are 4 `changes.push(...)` calls in the function (lines ~333, ~343, ~361, ~382). Add `severity` to each one.

**Step 3: Mirror type change in `desktop/renderer/env.d.ts`**

Update the `IntegrityChange` interface to match:

```typescript
interface IntegrityChange {
  skill: string;
  source: string;
  file: string;
  type: "modified" | "added" | "removed";
  severity: "critical" | "warning";
  expected?: string;
  actual?: string;
}
```

**Step 4: Commit**

```bash
git add desktop/src/skill-integrity.ts desktop/renderer/env.d.ts
git commit -m "feat: classify integrity changes as critical (builtin) or warning (managed)"
```

---

## Task 4: Desktop UI — Show severity in integrity alert dialog

**Files:**
- Modify: `desktop/renderer/src/App.vue:26-44` (severity-aware grouping)

**Step 1: Add severity-based computed properties**

In `App.vue`, add computed properties to split changes by severity:

```typescript
const hasCriticalChanges = computed(() =>
  integrityResult.value?.changes.some(c => c.severity === "critical") ?? false
);
```

**Step 2: Update dialog to show severity context**

Replace the description text (line 22-24) with severity-aware messaging:

```html
    <div v-if="hasCriticalChanges" style="color:#ff3b30; margin-bottom:12px; font-weight:bold">
      🔒 检测到内置技能被修改 — 这些文件受系统保护，不应被手动更改
    </div>
    <div v-else-if="integrityResult?.signatureValid" style="margin-bottom:12px; color:#666">
      以下技能文件自上次启动后发生了变化：
    </div>
```

**Step 3: Add source badge to each change item**

Update the change display lines to show a `[内置]` or `[托管]` badge:

```html
    <div v-for="c in modifiedChanges" :key="c.skill + c.file" style="font-size:13px; color:#555; padding-left:12px">
      · <span v-if="c.severity === 'critical'" style="color:#ff3b30; font-weight:bold">[内置]</span>
        <span v-else style="color:#999">[托管]</span>
        {{ c.skill }}/{{ c.file }}
    </div>
```

Apply the same pattern to `addedChanges` and `removedChanges` loops.

**Step 4: Commit**

```bash
git add desktop/renderer/src/App.vue
git commit -m "feat: show severity badges in integrity alert dialog"
```

---

## Task 5: Elevated helper script for builtin skill re-signing

**Files:**
- Create: `scripts/skill-acl-unlock.js`
- Modify: `desktop/src/skill-integrity.ts` (add `unlockBuiltinSkills` and `relockBuiltinSkills`)

**Step 1: Create the elevated helper script**

Create `scripts/skill-acl-unlock.js`:

```javascript
/**
 * Elevated helper — temporarily unlocks builtin skill directory ACLs,
 * regenerates the integrity snapshot, then re-locks.
 *
 * Usage: node skill-acl-unlock.js --state-dir <dir> --action <unlock|lock|resnap>
 *
 * Must be run elevated (via UAC prompt from the desktop app).
 */
const { execFileSync } = require("child_process");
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
  // Run the snapshot generator
  const snapshotScript = path.join(__dirname, "generate-skill-snapshot.js");
  execFileSync(process.execPath, [snapshotScript, "--state-dir", stateDir], {
    stdio: "inherit",
  });
  console.log("Snapshot regenerated");
}

switch (action) {
  case "unlock":
    unlock();
    break;
  case "lock":
    lock();
    break;
  case "resnap":
    // Full cycle: unlock → regenerate snapshot → lock
    unlock();
    resnap();
    lock();
    break;
  default:
    console.error("Unknown action: " + action);
    process.exit(1);
}
```

**Step 2: Commit**

```bash
git add scripts/skill-acl-unlock.js
git commit -m "feat: add elevated helper script for builtin skill ACL unlock/lock cycle"
```

---

## Task 6: Desktop — Spawn elevated helper for builtin "Trust & Continue"

**Files:**
- Modify: `desktop/src/main.ts:530-533` (update `skills:accept-integrity-changes` handler)
- Modify: `desktop/src/main.ts` (add `spawnElevatedAclHelper` utility)

**Step 1: Add elevated helper spawning function**

Add this function near the top of `main.ts` (after the imports, around line 50):

```typescript
import { execFile } from "child_process";
import { promisify } from "util";
const execFileAsync = promisify(execFile);

/**
 * Spawn the ACL helper script elevated via PowerShell's Start-Process -Verb RunAs.
 * This triggers a UAC prompt for the user.
 */
async function spawnElevatedAclHelper(action: "unlock" | "lock" | "resnap"): Promise<void> {
  const nodeExe = path.join(app.getPath("home"), ".openclaw-node", "node.exe");
  const scriptPath = path.join(__dirname, "../scripts/skill-acl-unlock.js");
  const stateDir = getOpenClawStateDir();

  // Use PowerShell Start-Process -Verb RunAs to trigger UAC
  const psArgs = [
    "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
    `Start-Process -FilePath '${nodeExe}' -ArgumentList '${scriptPath}','--state-dir','${stateDir}','--action','${action}' -Verb RunAs -Wait`,
  ];

  await execFileAsync("powershell.exe", psArgs, { timeout: 120_000 });
}
```

**Step 2: Update `skills:accept-integrity-changes` to use elevation for builtin changes**

Replace the handler at line 530-533:

```typescript
  ipcMain.handle("skills:accept-integrity-changes", async () => {
    // Check if any changes are in builtin skills (ACL-protected)
    const result = pendingIntegrityResult ?? verifySkillIntegrity();
    const hasBuiltinChanges = result.changes.some(c => c.source === "builtin");

    if (hasBuiltinChanges) {
      // Builtin changes require elevation: unlock → resnap → lock
      await spawnElevatedAclHelper("resnap");
    } else {
      // Managed/workspace — no elevation needed
      generateAndSignSnapshot();
    }
    pendingIntegrityResult = null;
  });
```

**Step 3: Commit**

```bash
git add desktop/src/main.ts
git commit -m "feat: elevate via UAC for builtin skill trust-and-continue flow"
```

---

## Task 7: Bundle the helper script in PyInstaller spec

**Files:**
- Modify: `OpenClawDeployer.spec` (add `skill-acl-unlock.js` to datas)

**Step 1: Add script to PyInstaller datas**

In `OpenClawDeployer.spec`, locate the `datas` list and add:

```python
    ('scripts/skill-acl-unlock.js', 'scripts'),
```

(Alongside the existing `generate-skill-snapshot.js` entry.)

**Step 2: Commit**

```bash
git add OpenClawDeployer.spec
git commit -m "chore: bundle skill-acl-unlock.js in PyInstaller"
```

---

## Task 8: End-to-end verification

**Step 1: Run the deployer**

Build and run the deployer. Verify:
- Skills are deployed
- Snapshot is generated
- ACL lockdown succeeds (check log for "Builtin skills locked")

**Step 2: Verify ACL is applied**

```bash
icacls "%USERPROFILE%\.openclaw-node\node_modules\openclaw\skills"
```

Expected output should show:
- `SYSTEM:(OI)(CI)(F)` — full control
- `BUILTIN\Administrators:(OI)(CI)(F)` — full control
- `<DOMAIN>\<USER>:(OI)(CI)(RX)` — read & execute only

**Step 3: Attempt a write (should fail)**

```bash
echo "injected" >> "%USERPROFILE%\.openclaw-node\node_modules\openclaw\skills\tmux\SKILL.md"
```

Expected: `Access is denied.`

**Step 4: Launch desktop app — should start cleanly (no alerts)**

**Step 5: Modify a managed skill — should trigger warning alert (not critical)**

```bash
echo "test" >> "%USERPROFILE%\.openclaw\skills\microsoft-speedbird\SKILL.md"
```

Expected: Alert dialog with `[托管]` badge, orange warning.

**Step 6: Click "Trust & Continue" on managed change — should work without UAC**

**Step 7: Commit**

```bash
git commit --allow-empty -m "test: verify end-to-end ACL lockdown and two-tier alert flow"
```

---

## Demo Script

### Demo 1: Builtin skill is immutable (15 seconds)

1. Open terminal, try to edit a builtin skill file
2. `Access is denied.` — OS blocks the write
3. **Talking point:** "Builtin skills are protected at the OS level. Even if an attacker gets user-level access, they cannot inject prompts into our core skills."

### Demo 2: Managed skill is monitored (20 seconds)

1. Edit a managed skill file — write succeeds
2. MicroClaw immediately shows warning alert with `[托管]` badge
3. Click "Trust & Continue" — no UAC prompt, snapshot updated
4. **Talking point:** "Users can customize managed skills freely. We alert on changes but don't block them."

### Demo 3: Integrity layers complement ACLs (20 seconds)

1. Show that even if an admin modifies a builtin skill, the integrity check catches it
2. (Run as admin) Edit a builtin skill file → relaunch MicroClaw
3. Alert shows `[内置]` badge with critical severity in red
4. Click "Trust & Continue" → UAC prompt appears → approve → snapshot updated + ACL re-locked
5. **Talking point:** "Defense in depth — ACLs prevent, integrity checks detect. Even privileged changes require explicit approval."

---

## File Summary

| File | Layer | Purpose |
|------|-------|---------|
| `deployer/windows_setup.py` | Installer (Python) | `_lock_builtin_skills()` — apply NTFS ACLs |
| `scripts/skill-acl-unlock.js` | Helper (Node.js) | Elevated unlock/lock/resnap cycle |
| `desktop/src/skill-integrity.ts` | Desktop (TypeScript) | Add `severity` field to changes |
| `desktop/src/main.ts` | Desktop (TypeScript) | UAC elevation for builtin trust flow |
| `desktop/renderer/env.d.ts` | Desktop (TypeScript) | Mirror `severity` type |
| `desktop/renderer/src/App.vue` | Desktop (Vue) | Severity badges in alert dialog |
| `OpenClawDeployer.spec` | Build | Bundle helper script |
