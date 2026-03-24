import { app, BrowserWindow, ipcMain, Menu, shell, dialog } from "electron";
import * as path from "path";
import * as fs from "fs";
import * as http from "http";
import { ChildProcess, spawn } from "child_process";
import { GatewayClient, type ChatEventPayload } from "./gateway-client";
import { createTray, updateTrayMenu } from "./tray";
import Store from "electron-store";
import { verifySkillIntegrity, generateAndSignSnapshot, getSkillSourceDirs, type IntegrityResult } from "./skill-integrity";

// Disable GPU on RDP sessions / headless VMs where GPU DLLs are missing.
// On machines with a real GPU, hardware acceleration is used normally.
const isRemoteSession = process.env.SESSIONNAME?.startsWith("RDP-")
  || process.env.SESSIONNAME === "Console" && !process.env.DISPLAY;
if (isRemoteSession || process.env.ELECTRON_DISABLE_GPU === "1") {
  app.disableHardwareAcceleration();
  app.commandLine.appendSwitch("no-sandbox");
  app.commandLine.appendSwitch("disable-gpu");
}

// Handle EPIPE errors on stdout/stderr (happens when parent terminal closes)
process.on("uncaughtException", (err: NodeJS.ErrnoException) => {
  if (err.code === "EPIPE") {
    // Log to file instead of crashing — stdout/stderr pipe is broken
    const logPath = path.join(
      process.env.OPENCLAW_STATE_DIR || path.join(process.env.APPDATA || "", "openclaw"),
      "epipe.log"
    );
    try {
      fs.appendFileSync(logPath, `[${new Date().toISOString()}] EPIPE: ${err.stack}\n`);
    } catch { /* best-effort */ }
    return;
  }
  throw err;
});

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------
const store = new Store<{ windowBounds: Electron.Rectangle | null }>({
  defaults: { windowBounds: null },
});

const settingsStore = new Store<{
  language: string;
  autoStart: boolean;
  startMinimized: boolean;
  themeMode: string;
  accentColor: string;
}>({
  name: 'settings',
  defaults: {
    language: 'zh-CN',
    autoStart: false,
    startMinimized: false,
    themeMode: 'light',
    accentColor: '#4a90d9',
  },
});

let mainWindow: BrowserWindow | null = null;
let gatewayProcess: ChildProcess | null = null;
let gwClient: GatewayClient | null = null;
let gatewayPort = 0;
let gatewayToken = "";
let gatewayStatus = "stopped";
let weixinLoginProcess: ChildProcess | null = null;
let pendingIntegrityResult: IntegrityResult | null = null;
let healthCheckInterval: ReturnType<typeof setInterval> | null = null;
let gatewayRestarting = false;
/** True when we spawned the gateway ourselves (vs. connecting to an existing one). */
let gatewaySpawnedByUs = false;
/** Tracks whether the post-spawn channel kick has already fired. */
let postSpawnRestartDone = false;

// ---------------------------------------------------------------------------
// Skill file watcher — detects mid-session tampering
// ---------------------------------------------------------------------------
let skillWatchers: fs.FSWatcher[] = [];
let watcherDebounceTimer: ReturnType<typeof setTimeout> | null = null;

function startSkillFileWatcher(): void {
  // Clean up any existing watchers
  for (const w of skillWatchers) { try { w.close(); } catch {} }
  skillWatchers = [];

  for (const { baseDir } of getSkillSourceDirs()) {
    if (!fs.existsSync(baseDir)) continue;
    try {
      const watcher = fs.watch(baseDir, { recursive: true }, () => {
        // Debounce — multiple FS events fire for a single change
        if (watcherDebounceTimer) clearTimeout(watcherDebounceTimer);
        watcherDebounceTimer = setTimeout(() => {
          console.log("Skill file change detected — running integrity check...");
          const result = verifySkillIntegrity();
          if (!result.valid && mainWindow) {
            mainWindow.webContents.send("skills:integrity-alert", result);
          }
        }, 2000);
      });
      skillWatchers.push(watcher);
      console.log(`Watching skill directory: ${baseDir}`);
    } catch (err) {
      console.warn(`Failed to watch ${baseDir}:`, err);
    }
  }
}

// ---------------------------------------------------------------------------
// Path helpers
// ---------------------------------------------------------------------------
function getOpenClawStateDir(): string {
  if (process.env.OPENCLAW_STATE_DIR) {
    return process.env.OPENCLAW_STATE_DIR;
  }
  // Prefer ~/.openclaw (where the gateway actually reads from)
  const homeDir = path.join(app.getPath("home"), ".openclaw");
  if (fs.existsSync(path.join(homeDir, "openclaw.json"))) {
    return homeDir;
  }
  // Fallback to %APPDATA%/openclaw (deployer writes here)
  return path.join(app.getPath("appData"), "openclaw");
}

function getConfigPath(): string {
  return path.join(getOpenClawStateDir(), "openclaw.json");
}

/**
 * Read the .env file from the state directory and return key-value pairs.
 * These are injected into the gateway process environment so that
 * ${VAR} references in openclaw.json resolve correctly.
 */
function loadStateDirEnv(): Record<string, string> {
  const envPath = path.join(getOpenClawStateDir(), ".env");
  const result: Record<string, string> = {};
  try {
    const content = fs.readFileSync(envPath, "utf-8");
    for (const line of content.split(/\r?\n/)) {
      const trimmed = line.trim();
      if (!trimmed || trimmed.startsWith("#")) continue;
      const eqIdx = trimmed.indexOf("=");
      if (eqIdx < 1) continue;
      const key = trimmed.slice(0, eqIdx).trim();
      const value = trimmed.slice(eqIdx + 1).trim();
      if (key) result[key] = value;
    }
  } catch {
    // .env may not exist — not fatal
  }
  return result;
}

function readConfig(): any {
  try {
    return JSON.parse(fs.readFileSync(getConfigPath(), "utf-8"));
  } catch {
    return null;
  }
}

function isConfigured(): boolean {
  const config = readConfig();
  return !!(config?.gateway);
}

/**
 * Ensure any enabled plugin in plugins.entries is also listed in plugins.allow.
 * This makes the gateway load plugins synchronously at startup instead of
 * async auto-discovery, preventing the race where channels miss the initial sweep.
 */
function ensurePluginsAllow(): void {
  try {
    const config = readConfig();
    if (!config?.plugins?.entries) return;
    const entries = config.plugins.entries as Record<string, { enabled?: boolean }>;
    const enabledIds = Object.keys(entries).filter((id) => entries[id].enabled);
    if (enabledIds.length === 0) return;

    if (!config.plugins.allow) config.plugins.allow = [];
    let changed = false;
    for (const id of enabledIds) {
      if (!config.plugins.allow.includes(id)) {
        config.plugins.allow.push(id);
        changed = true;
      }
    }
    if (changed) {
      fs.writeFileSync(getConfigPath(), JSON.stringify(config, null, 2), "utf-8");
      console.log(`[config] Updated plugins.allow: ${config.plugins.allow.join(", ")}`);
    }
  } catch (err) {
    console.error("[config] Failed to update plugins.allow:", err);
  }
}

// ---------------------------------------------------------------------------
// Renderer URL (Vite dev server vs built files)
// ---------------------------------------------------------------------------
// Detect dev mode: if renderer/dist exists alongside us, use it; otherwise Vite dev server.
const builtRendererExists = fs.existsSync(path.join(__dirname, "../renderer/dist/index.html"));
const isDev = !builtRendererExists;
const VITE_DEV_URL = "http://localhost:5173";

function getRendererURL(): string {
  if (isDev) return VITE_DEV_URL;
  return `file://${path.join(__dirname, "../renderer/dist/index.html")}`;
}

// ---------------------------------------------------------------------------
// Window creation
// ---------------------------------------------------------------------------
function createMainWindow(): BrowserWindow {
  const savedBounds = store.get("windowBounds");
  const win = new BrowserWindow({
    width: savedBounds?.width || 1200,
    height: savedBounds?.height || 800,
    x: savedBounds?.x,
    y: savedBounds?.y,
    title: "MicroClawDesktop",
    icon: path.join(__dirname, "../assets/microclaw.png"),
    show: false,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  const saveBounds = () => {
    if (!win.isMinimized() && !win.isMaximized()) {
      store.set("windowBounds", win.getBounds());
    }
  };
  win.on("resize", saveBounds);
  win.on("move", saveBounds);

  // Minimize to tray instead of closing
  win.on("close", (e) => {
    if (!(app as any).isQuitting) {
      e.preventDefault();
      win.hide();
    }
  });

  Menu.setApplicationMenu(null);
  win.once("ready-to-show", () => {
    if (!settingsStore.get('startMinimized')) {
      win.show();
    }
  });

  // Open external links in the default browser instead of navigating the app
  win.webContents.on("will-navigate", (event, url) => {
    // Allow navigation to our own renderer pages (dev server or file://)
    if (url.startsWith("file://") || url.startsWith("http://localhost")) return;
    event.preventDefault();
    shell.openExternal(url);
  });
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith("http://") || url.startsWith("https://")) {
      shell.openExternal(url);
    }
    return { action: "deny" };
  });

  return win;
}

// ---------------------------------------------------------------------------
// Gateway management
// ---------------------------------------------------------------------------

/** Check if an existing gateway is running on the given port */
function checkExistingGateway(port: number): Promise<boolean> {
  return new Promise((resolve) => {
    const req = http.get(
      `http://127.0.0.1:${port}/health`,
      { timeout: 2000 },
      (res) => resolve(res.statusCode === 200)
    );
    req.on("error", () => resolve(false));
    req.on("timeout", () => { req.destroy(); resolve(false); });
  });
}

/** Resolve path to node.exe */
function resolveNodePath(): string {
  if (app.isPackaged) {
    const bundled = path.join(process.resourcesPath, "node.exe");
    if (fs.existsSync(bundled)) return bundled;
  }
  const candidates = [
    process.env.USERPROFILE
      ? path.join(process.env.USERPROFILE, ".openclaw-node", "node.exe")
      : "",
    "C:\\Program Files\\nodejs\\node.exe",
  ];
  for (const p of candidates) {
    if (p && fs.existsSync(p)) return p;
  }
  return "node";
}

/** Resolve path to openclaw entry */
function resolveOpenClawEntry(): string {
  if (app.isPackaged) {
    const bundled = path.join(process.resourcesPath, "openclaw", "openclaw.mjs");
    if (fs.existsSync(bundled)) return bundled;
  }
  const home = process.env.USERPROFILE || "";
  const appData = process.env.APPDATA || "";
  const candidates = [
    // npm prefix = ~/.openclaw-node (classic layout)
    home ? path.join(home, ".openclaw-node", "node_modules", "openclaw", "openclaw.mjs") : "",
    // npm prefix = ~/.openclaw-node (npm v10+ lib/ layout)
    home ? path.join(home, ".openclaw-node", "lib", "node_modules", "openclaw", "openclaw.mjs") : "",
    // fallback: dist/index.js (classic)
    home ? path.join(home, ".openclaw-node", "node_modules", "openclaw", "dist", "index.js") : "",
    // fallback: dist/index.js (lib/ layout)
    home ? path.join(home, ".openclaw-node", "lib", "node_modules", "openclaw", "dist", "index.js") : "",
    // npm global default location
    appData ? path.join(appData, "npm", "node_modules", "openclaw", "openclaw.mjs") : "",
    appData ? path.join(appData, "npm", "node_modules", "openclaw", "dist", "index.js") : "",
  ];
  for (const p of candidates) {
    if (p && fs.existsSync(p)) return p;
  }
  return candidates[0];
}

/** Wait for gateway health check to pass */
async function waitForGatewayReady(port: number, timeoutMs = 60000): Promise<boolean> {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    const ok = await checkExistingGateway(port);
    if (ok) return true;
    await new Promise((r) => setTimeout(r, 500));
  }
  return false;
}

/** Kill the gateway by finding the process listening on gatewayPort */
function stopGatewayProcess(): void {
  gatewayProcess = null;
  if (!gatewayPort) return;
  try {
    // Find PID listening on the gateway port and kill it
    const result = require("child_process").execSync(
      `netstat -ano | findstr "LISTENING" | findstr ":${gatewayPort} "`,
      { windowsHide: true, encoding: "utf-8", timeout: 5000 }
    );
    const pids = new Set<string>();
    for (const line of result.split("\n")) {
      const m = line.trim().match(/(\d+)\s*$/);
      if (m) pids.add(m[1]);
    }
    for (const pid of pids) {
      if (pid === "0") continue;
      console.log(`[gateway] killing process ${pid} on port ${gatewayPort}`);
      try {
        require("child_process").execSync(
          `taskkill /pid ${pid} /T /F`,
          { windowsHide: true, timeout: 10000, stdio: "ignore" }
        );
      } catch {}
    }
  } catch {
    // netstat may return empty if nothing is listening — that's fine
  }
}

/**
 * Send SIGUSR1 to the gateway process to trigger an in-process restart.
 * This preserves plugin registrations so channels (like weixin) start correctly.
 * Returns true if the signal was sent successfully.
 */
function signalGatewayRestart(): boolean {
  if (!gatewayProcess?.pid) {
    // No child process ref — try to find the gateway PID from the port
    try {
      const result = require("child_process").execSync(
        `netstat -ano | findstr "LISTENING" | findstr ":${gatewayPort} "`,
        { windowsHide: true, encoding: "utf-8", timeout: 5000 }
      );
      for (const line of result.split("\n")) {
        const m = line.trim().match(/(\d+)\s*$/);
        if (m && m[1] !== "0") {
          const pid = parseInt(m[1], 10);
          console.log(`[gateway] sending SIGUSR1 to PID ${pid} (found via port ${gatewayPort})`);
          process.kill(pid, "SIGUSR1");
          mainWindow?.webContents.send("gateway:log", "[restart] 已发送 SIGUSR1 信号 (in-process restart)");
          return true;
        }
      }
    } catch {}
    console.log("[gateway] no gateway process found for SIGUSR1");
    return false;
  }
  try {
    console.log(`[gateway] sending SIGUSR1 to gateway PID ${gatewayProcess.pid}`);
    process.kill(gatewayProcess.pid, "SIGUSR1");
    mainWindow?.webContents.send("gateway:log", "[restart] 已发送 SIGUSR1 信号 (in-process restart)");
    return true;
  } catch (err: any) {
    console.error(`[gateway] SIGUSR1 failed: ${err.message}`);
    return false;
  }
}

// ---------------------------------------------------------------------------
// Health monitor — auto-restart gateway if it goes down
// ---------------------------------------------------------------------------
function startHealthMonitor(): void {
  if (healthCheckInterval) clearInterval(healthCheckInterval);
  healthCheckInterval = setInterval(async () => {
    // Skip during startup / intentional restart
    if (gatewayStatus === "stopped" || gatewayStatus === "starting" || gatewayRestarting) return;
    if (!gatewayPort) return;

    const alive = await checkExistingGateway(gatewayPort);
    // Only auto-restart if gateway was confirmed running then went down.
    // Don't restart on "timeout" — the WS client is already retrying.
    if (!alive && gatewayStatus === "running") {
      console.log("[health-monitor] Gateway went down — auto-restarting...");
      gatewayRestarting = true;
      try {
        await startGateway();
      } finally {
        gatewayRestarting = false;
      }
    }
  }, 10_000); // check every 10 seconds
}

/** Check gateway health & reconnect if needed (called on window-show / focus) */
async function ensureGatewayConnected(): Promise<void> {
  if (gatewayRestarting || gatewayStatus === "starting") return;
  if (!gatewayPort) return;

  const alive = await checkExistingGateway(gatewayPort);
  if (alive) {
    // Gateway is up — if WS is not connected, reconnect
    if (!gwClient?.connected) {
      if (gatewayStatus !== "running") {
        gatewayStatus = "running";
        mainWindow?.webContents.send("gateway:status", "running");
      }
      connectGatewayWs();
    }
  } else {
    // Gateway is down — restart it
    console.log("[ensure-gateway] Gateway not reachable — restarting...");
    gatewayRestarting = true;
    try {
      await startGateway();
    } finally {
      gatewayRestarting = false;
    }
  }
}

let gatewayStartInProgress = false;

async function startGateway(): Promise<void> {
  // Prevent concurrent calls — only one startGateway at a time
  if (gatewayStartInProgress) {
    console.log("[gateway] startGateway() already in progress, skipping");
    return;
  }
  gatewayStartInProgress = true;
  try {
    await startGatewayInner();
  } finally {
    gatewayStartInProgress = false;
  }
}

async function startGatewayInner(): Promise<void> {
  // Read config to get token and configured port
  const config = readConfig();
  gatewayToken = config?.gateway?.auth?.token || "";
  const configuredPort = config?.gateway?.port || 18789;
  gatewayPort = configuredPort;

  // Ensure plugins.allow includes enabled plugins so they load synchronously
  // (avoids the race where auto-discovered plugins miss the channel-start sweep)
  ensurePluginsAllow();

  // If gateway is already healthy, just connect WS and return — no new terminal
  const alreadyRunning = await checkExistingGateway(configuredPort);
  if (alreadyRunning) {
    console.log(`[gateway] Already healthy on port ${configuredPort} — skipping spawn`);
    gatewaySpawnedByUs = false;
    gatewayStatus = "running";
    mainWindow?.webContents.send("gateway:status", "running");
    connectGatewayWs();
    startHealthMonitor();
    return;
  }

  const stateDir = getOpenClawStateDir();
  const nodePath = resolveNodePath();
  const entryPath = resolveOpenClawEntry();

  // Kill any old gateway on this port
  stopGatewayProcess();
  await new Promise((r) => setTimeout(r, 1000));

  // Clean stale gateway lock files (survive force-kill / uninstall-reinstall)
  try {
    const lockDir = path.join(process.env.LOCALAPPDATA || "", "Temp", "openclaw");
    if (fs.existsSync(lockDir)) {
      for (const f of fs.readdirSync(lockDir)) {
        if (f.startsWith("gateway.") && f.endsWith(".lock")) {
          fs.unlinkSync(path.join(lockDir, f));
          console.log(`Removed stale lock: ${f}`);
        }
      }
    }
  } catch {}


  if (!fs.existsSync(nodePath)) {
    const msg = `[error] node.exe not found at ${nodePath}`;
    console.error(msg);
    mainWindow?.webContents.send("gateway:log", msg);
    mainWindow?.webContents.send("gateway:log", "[hint] 请确认安装程序已完成，或手动检查 .openclaw-node 目录");
    gatewayStatus = "failed";
    mainWindow?.webContents.send("gateway:status", "failed");
    return;
  }
  if (!fs.existsSync(entryPath)) {
    const msg = `[error] openclaw entry not found at ${entryPath}`;
    console.error(msg);
    mainWindow?.webContents.send("gateway:log", msg);
    mainWindow?.webContents.send("gateway:log", "[hint] 请确认 openclaw 已正确安装到 .openclaw-node");
    gatewayStatus = "failed";
    mainWindow?.webContents.send("gateway:status", "failed");
    return;
  }

  console.log(`Launching gateway: stateDir=${stateDir} token=${gatewayToken ? gatewayToken.slice(0, 8) + "..." : "(empty)"}`);
  console.log(`Launching gateway: node=${nodePath} entry=${entryPath} port=${configuredPort}`);

  // Ensure compile cache directory exists for Node 22+ V8 bytecode caching
  const compileCacheDir = path.join(stateDir, "compile-cache");
  if (!fs.existsSync(compileCacheDir)) {
    fs.mkdirSync(compileCacheDir, { recursive: true });
  }

  // Spawn gateway as a hidden background process — logs are forwarded
  // to the renderer via the gateway:log IPC channel (visible in Settings).
  const gwArgs = [
    entryPath,
    "gateway", "run",
    "--port", String(configuredPort),
    "--bind", "loopback",
    "--force",
    "--allow-unconfigured",
  ];

  const gwEnv = {
    ...process.env,
    ...loadStateDirEnv(),
    OPENCLAW_STATE_DIR: stateDir,
    NODE_OPTIONS: "--dns-result-order=ipv4first",
    NODE_ENV: "production",
    NODE_COMPILE_CACHE: compileCacheDir,
  };

  const CREATE_NO_WINDOW = 0x08000000;
  const child = spawn(nodePath, gwArgs, {
    cwd: path.dirname(entryPath),
    env: gwEnv,
    stdio: ["ignore", "pipe", "pipe"],
    windowsHide: true,
    ...(process.platform === "win32" ? { creationFlags: CREATE_NO_WINDOW } : {}),
  });

  gatewayProcess = child;
  gatewaySpawnedByUs = true;
  postSpawnRestartDone = false;

  // Forward stdout/stderr to the renderer's gateway log viewer
  child.stdout?.on("data", (data: Buffer) => {
    const msg = data.toString().trim();
    if (msg) {
      console.log(`[gateway] ${msg}`);
      mainWindow?.webContents.send("gateway:log", msg);
    }
  });
  child.stderr?.on("data", (data: Buffer) => {
    const msg = data.toString().trim();
    if (msg) {
      console.log(`[gateway:err] ${msg}`);
      mainWindow?.webContents.send("gateway:log", msg);
    }
  });

  child.on("error", (err) => {
    console.error("Gateway spawn error:", err);
    mainWindow?.webContents.send("gateway:log", `[error] Gateway spawn failed: ${err.message}`);
    mainWindow?.webContents.send("gateway:log", `[info] node=${nodePath} entry=${entryPath}`);
    gatewayProcess = null;
    gatewayStatus = "failed";
    mainWindow?.webContents.send("gateway:status", "failed");
  });

  child.on("exit", (code, signal) => {
    console.log(`[gateway] exited: code=${code} signal=${signal}`);
    mainWindow?.webContents.send("gateway:log", `Gateway exited: code=${code} signal=${signal}`);
    gatewayProcess = null;
  });

  // Wait for gateway to become ready
  gatewayStatus = "starting";
  mainWindow?.webContents.send("gateway:status", "starting");

  const ready = await waitForGatewayReady(configuredPort);
  if (ready) {
    gatewayStatus = "running";
    mainWindow?.webContents.send("gateway:status", "running");
  } else {
    mainWindow?.webContents.send("gateway:log", `[warn] Gateway health check timed out on port ${configuredPort}`);
    mainWindow?.webContents.send("gateway:log", `[info] node=${nodePath} entry=${entryPath} stateDir=${stateDir}`);
    gatewayStatus = "timeout";
    mainWindow?.webContents.send("gateway:status", "timeout");
  }
  // Always connect WS — even on timeout the gateway may start shortly after,
  // and GatewayClient has built-in reconnect with exponential backoff.
  connectGatewayWs();

  // Start health monitoring to auto-restart if the gateway goes down
  startHealthMonitor();
}

// (end of startGatewayInner)

// ---------------------------------------------------------------------------
// WebSocket gateway client — mirrors the webchat protocol
// ---------------------------------------------------------------------------

function extractText(message: unknown): string | null {
  const m = message as Record<string, unknown>;
  if (typeof m.content === "string") return m.content;
  if (typeof m.text === "string") return m.text;
  if (Array.isArray(m.content)) {
    return (m.content as Array<Record<string, unknown>>)
      .filter((p) => p.type === "text" && typeof p.text === "string")
      .map((p) => p.text as string)
      .join("");
  }
  return null;
}

let wsAuthRestartInProgress = false;

function connectGatewayWs(): void {
  gwClient?.stop();

  gwClient = new GatewayClient({
    port: gatewayPort,
    token: gatewayToken,
    onConnected: (hello) => {
      console.log("[gateway-ws] connected");
      wsAuthRestartInProgress = false;
      // Sync the status indicator — fixes "timeout" showing while WS is actually connected
      if (gatewayStatus !== "running") {
        gatewayStatus = "running";
        mainWindow?.webContents.send("gateway:status", "running");
      }
      // Extract the canonical session key from hello → snapshot → sessionDefaults
      const snapshot = hello?.snapshot as Record<string, unknown> | undefined;
      const sessionDefaults = snapshot?.sessionDefaults as Record<string, unknown> | undefined;
      const mainSessionKey = sessionDefaults?.mainSessionKey as string | undefined;
      mainWindow?.webContents.send("gateway:ws-connected", mainSessionKey || null);

      // After a fresh spawn, auto-discovered plugins (like weixin) may miss
      // the initial channel-start sweep. Send a chat message to openclaw
      // asking it to restart the gateway (triggers in-process restart).
      if (gatewaySpawnedByUs && !postSpawnRestartDone) {
        postSpawnRestartDone = true;
        setTimeout(async () => {
          console.log("[gateway-ws] post-spawn: reloading gateway to activate plugin channels");
          mainWindow?.webContents.send("gateway:log", "[startup] 正在重启网关以激活插件通道…");
          try {
            await gwClient?.reload();
          } catch (err: any) {
            console.error("[gateway-ws] post-spawn reload failed:", err.message);
          }
        }, 5000);
      }
    },
    onDisconnected: (reason) => {
      console.log(`[gateway-ws] disconnected: ${reason}`);
      mainWindow?.webContents.send("gateway:ws-disconnected", reason);
    },
    onAuthError: (message) => {
      // A stale gateway (from a previous install / scheduled task) is running
      // with a different token. Kill it and restart with our token.
      console.log(`[gateway-ws] auth error: ${message} — killing stale gateway`);
      mainWindow?.webContents.send("gateway:log", `[warn] 网关认证失败 (token 不匹配)，正在重启…`);
      if (!wsAuthRestartInProgress) {
        wsAuthRestartInProgress = true;
        stopGatewayProcess();
        setTimeout(async () => {
          try {
            await startGateway();
          } catch (err: any) {
            console.error("[gateway-ws] restart after auth error failed:", err);
            mainWindow?.webContents.send("gateway:log", `[error] 网关重启失败: ${err?.message || err}`);
          } finally {
            wsAuthRestartInProgress = false;
          }
        }, 1500);
      }
    },
    onEvent: (evt) => {
      if (evt.event === "chat") {
        const payload = evt.payload as ChatEventPayload | undefined;
        if (!payload) return;
        // Drop gateway system messages (restart confirmations, doctor prompts)
        // so they don't appear in the chat UI.
        if (payload.state === "final" && payload.message) {
          const msg = payload.message as Record<string, unknown>;
          const text = typeof msg.content === "string"
            ? msg.content
            : Array.isArray(msg.content)
              ? (msg.content as Array<Record<string, unknown>>)
                  .map((b) => (typeof b.text === "string" ? b.text : ""))
                  .join("")
              : "";
          if (
            /^System:/m.test(text) &&
            /(gateway[.\s]restart|openclaw doctor|Gateway restart)/i.test(text)
          ) {
            console.log("[chat:event] suppressed gateway system message");
            return;
          }
        }
        console.log(`[chat:event] state=${payload.state} sessionKey=${payload.sessionKey}`);
        mainWindow?.webContents.send("chat:event", payload);
      }
    },
  });
  gwClient.start();
}

// ---------------------------------------------------------------------------
// IPC Handlers
// ---------------------------------------------------------------------------
function registerIpcHandlers(): void {
  // --- Gateway ---
  ipcMain.handle("gateway:get-port", () => gatewayPort);
  ipcMain.handle("gateway:get-token", () => gatewayToken);
  ipcMain.handle("gateway:get-status", () => gatewayStatus);
  ipcMain.handle("gateway:restart", async () => {
    mainWindow?.webContents.send("gateway:log", "[restart] 正在重启网关…");

    // 1. Try asking openclaw to restart via chat message (in-process restart)
    if (gwClient?.connected) {
      try {
        mainWindow?.webContents.send("gateway:log", "[restart] 发送重启指令…");
        await gwClient.sendChat("main", "/gateway restart");
        mainWindow?.webContents.send("gateway:log", "[restart] 已发送重启指令，等待网关重启…");
        return;
      } catch (err: any) {
        mainWindow?.webContents.send("gateway:log", `[restart] 指令发送失败 (${err.message})，回退到硬重启…`);
      }
    }

    // 2. Fallback: hard kill + cold restart
    gwClient?.stop();
    stopGatewayProcess();
    // Wait until the port is actually free (old process may take a moment to die)
    const portFreeDeadline = Date.now() + 8000;
    while (Date.now() < portFreeDeadline) {
      const still = await checkExistingGateway(gatewayPort);
      if (!still) break;
      await new Promise((r) => setTimeout(r, 500));
    }
    try {
      await startGateway();
    } catch (err: any) {
      const msg = `[error] Gateway restart failed: ${err?.message || err}`;
      console.error(msg);
      mainWindow?.webContents.send("gateway:log", msg);
      gatewayStatus = "failed";
      mainWindow?.webContents.send("gateway:status", "failed");
    }
  });

  // --- Config ---
  ipcMain.handle("config:get-state-dir", () => getOpenClawStateDir());
  ipcMain.handle("config:is-configured", () => isConfigured());
  ipcMain.handle("config:read", () => readConfig());
  ipcMain.handle("config:write", (_event, config: any) => {
    const stateDir = getOpenClawStateDir();
    fs.mkdirSync(stateDir, { recursive: true });
    fs.writeFileSync(getConfigPath(), JSON.stringify(config, null, 2), "utf-8");
  });

  // --- Skills ---
  ipcMain.handle("skills:list", () => {
    const homeDir = app.getPath("home");
    // Check both classic and lib/ npm global layouts for builtin skills
    const classicDir = path.join(homeDir, ".openclaw-node", "node_modules", "openclaw", "skills");
    const libDir = path.join(homeDir, ".openclaw-node", "lib", "node_modules", "openclaw", "skills");
    const builtinDir = fs.existsSync(classicDir) ? classicDir : libDir;
    const customDir = path.join(homeDir, ".agents", "skills");
    const managedDir = path.join(homeDir, ".openclaw", "skills");

    // Load certification catalog (builtin)
    let catalog: Record<string, { description: string; platform: string[] }> = {};
    try {
      const catalogPath = path.join(getOpenClawStateDir(), "skill_catalog.json");
      if (fs.existsSync(catalogPath)) {
        catalog = JSON.parse(fs.readFileSync(catalogPath, "utf-8"));
      }
    } catch { /* catalog unavailable — all skills show as non-windows */ }

    // Load managed skill catalog
    let managedCatalog: Record<string, { description: string; platform: string[] }> = {};
    try {
      const managedCatalogPath = path.join(getOpenClawStateDir(), "managed_skill_catalog.json");
      if (fs.existsSync(managedCatalogPath)) {
        managedCatalog = JSON.parse(fs.readFileSync(managedCatalogPath, "utf-8"));
      }
    } catch {}

    // Load allowBundled and entries from config
    const config = readConfig();
    const allowBundled: string[] | undefined = config?.skills?.allowBundled;
    const entries: Record<string, { enabled: boolean }> = config?.skills?.entries ?? {};

    function scanSkills(dir: string, source: "builtin" | "custom" | "managed"): any[] {
      const results: any[] = [];
      if (!fs.existsSync(dir)) return results;
      for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
        if (!entry.isDirectory()) continue;
        const skillMd = path.join(dir, entry.name, "SKILL.md");
        let name = entry.name;
        let description = "";
        if (fs.existsSync(skillMd)) {
          const head = fs.readFileSync(skillMd, "utf-8").slice(0, 1000);
          const nameMatch = head.match(/^name:\s*(.+)/m);
          const descMatch = head.match(/^description:\s*(.+)/m);
          if (nameMatch) name = nameMatch[1].trim();
          if (descMatch) description = descMatch[1].replace(/^["']|["']$/g, "").trim();
        }

        let windowsAdapted = false;
        let enabled = true;

        if (source === "managed") {
          windowsAdapted = managedCatalog[entry.name]?.platform?.includes("windows") ?? false;
          enabled = entries[entry.name]?.enabled ?? windowsAdapted;
          if (!description && managedCatalog[entry.name]?.description) {
            description = managedCatalog[entry.name].description;
          }
        } else {
          windowsAdapted = catalog[entry.name]?.platform?.includes("windows") ?? false;
          if (source === "builtin" && allowBundled && allowBundled.length > 0) {
            enabled = allowBundled.includes(entry.name);
          }
        }

        results.push({ id: entry.name, name, description, source, platform: catalog[entry.name]?.platform ?? managedCatalog[entry.name]?.platform ?? [], enabled, installed: true });
      }
      return results;
    }

    const builtin = scanSkills(builtinDir, "builtin");
    const custom = scanSkills(customDir, "custom");
    const managedOnDisk = scanSkills(managedDir, "managed");

    // Also list catalog-only managed skills (defined in catalog but not yet on disk)
    const onDiskIds = new Set(managedOnDisk.map(s => s.id));
    for (const [id, info] of Object.entries(managedCatalog)) {
      if (!onDiskIds.has(id)) {
        const enabled = entries[id]?.enabled ?? info.platform?.includes("windows") ?? false;
        managedOnDisk.push({
          id, name: id, description: info.description,
          source: "managed" as const, platform: info.platform ?? [], enabled,
          installed: false,
        });
      }
    }

    return { builtin, custom, managed: managedOnDisk };
  });

  ipcMain.handle("skills:update-allowlist", (_event, allowBundled: string[]) => {
    const config = readConfig() || {};
    if (!config.skills) config.skills = {};
    config.skills.allowBundled = allowBundled;
    const stateDir = getOpenClawStateDir();
    fs.mkdirSync(stateDir, { recursive: true });
    fs.writeFileSync(getConfigPath(), JSON.stringify(config, null, 2), "utf-8");
  });

  ipcMain.handle("skills:update-managed-entries",
    (_event, updatedEntries: Record<string, { enabled: boolean }>) => {
      const config = readConfig() || {};
      if (!config.skills) config.skills = {};
      if (!config.skills.entries) config.skills.entries = {};
      Object.assign(config.skills.entries, updatedEntries);
      const stateDir = getOpenClawStateDir();
      fs.mkdirSync(stateDir, { recursive: true });
      fs.writeFileSync(getConfigPath(), JSON.stringify(config, null, 2), "utf-8");
    }
  );

  ipcMain.handle("skills:integrity-check", (): IntegrityResult => {
    return verifySkillIntegrity();
  });

  ipcMain.handle("skills:generate-snapshot", () => {
    generateAndSignSnapshot();
  });

  ipcMain.handle("skills:pending-integrity-result", (): IntegrityResult | null => {
    return pendingIntegrityResult;
  });

  ipcMain.handle("skills:accept-integrity-changes", () => {
    generateAndSignSnapshot();
    pendingIntegrityResult = null;
  });

  // --- Chat (WebSocket gateway protocol) ---
  ipcMain.handle("chat:send-message", async (_event, params: { sessionKey: string; message: string }) => {
    if (!gwClient?.connected) throw new Error("Gateway not connected");
    await gwClient.sendChat(params.sessionKey, params.message);
  });

  ipcMain.handle("chat:load-history", async (_event, params: { sessionKey: string }) => {
    if (!gwClient?.connected) throw new Error("Gateway not connected");
    return await gwClient.loadHistory(params.sessionKey);
  });

  ipcMain.handle("chat:abort", async (_event, params: { sessionKey: string }) => {
    if (!gwClient?.connected) throw new Error("Gateway not connected");
    await gwClient.abortChat(params.sessionKey);
  });

  ipcMain.handle("chat:is-connected", () => gwClient?.connected ?? false);

  // --- Cron / Scheduled Tasks ---
  ipcMain.handle("cron:list", async () => {
    if (!gwClient?.connected) throw new Error("Gateway not connected");
    return await gwClient.listCronJobs();
  });

  // --- Agents ---
  ipcMain.handle("agents:list", async () => {
    if (!gwClient?.connected) return { agents: [] };
    try {
      return await gwClient.listAgents();
    } catch (err) {
      console.warn("[agents:list] failed:", err);
      return { agents: [] };
    }
  });

  // --- Channels ---
  ipcMain.handle("channels:list", async () => {
    if (!gwClient?.connected) return { channels: [] };
    try {
      return await gwClient.listChannels();
    } catch (err) {
      console.warn("[channels:list] failed:", err);
      return { channels: [] };
    }
  });

  // --- WeChat Plugin ---
  function resolveOpenClawPaths(): { nodePath: string; entryPath: string } {
    let nodePath = "node";
    if (app.isPackaged) {
      const bundled = path.join(process.resourcesPath, "node.exe");
      if (fs.existsSync(bundled)) nodePath = bundled;
    }
    if (nodePath === "node") {
      const ocNode = process.env.USERPROFILE
        ? path.join(process.env.USERPROFILE, ".openclaw-node", "node.exe")
        : "";
      if (ocNode && fs.existsSync(ocNode)) nodePath = ocNode;
    }
    let entryPath = "";
    if (app.isPackaged) {
      const bundled = path.join(process.resourcesPath, "openclaw", "openclaw.mjs");
      if (fs.existsSync(bundled)) entryPath = bundled;
    }
    if (!entryPath) {
      const home = process.env.USERPROFILE || "";
      const appData = process.env.APPDATA || "";
      const candidates = [
        home ? path.join(home, ".openclaw-node", "node_modules", "openclaw", "openclaw.mjs") : "",
        home ? path.join(home, ".openclaw-node", "lib", "node_modules", "openclaw", "openclaw.mjs") : "",
        home ? path.join(home, ".openclaw-node", "node_modules", "openclaw", "dist", "index.js") : "",
        appData ? path.join(appData, "npm", "node_modules", "openclaw", "openclaw.mjs") : "",
      ];
      for (const p of candidates) {
        if (p && fs.existsSync(p)) { entryPath = p; break; }
      }
      if (!entryPath) entryPath = candidates[0];
    }
    return { nodePath, entryPath };
  }

  ipcMain.handle("plugin:weixin:get-status", () => {
    const config = readConfig();
    const enabled = !!config?.plugins?.entries?.["openclaw-weixin"]?.enabled;
    const installed = !!config?.plugins?.installs?.["openclaw-weixin"];
    // Check if plugin is installed, enabled, AND has saved login accounts
    let loggedIn = false;
    if (installed && enabled) {
      try {
        const accountsPath = path.join(getOpenClawStateDir(), "openclaw-weixin", "accounts.json");
        if (fs.existsSync(accountsPath)) {
          const accounts = JSON.parse(fs.readFileSync(accountsPath, "utf-8"));
          if (Array.isArray(accounts) && accounts.length > 0) {
            // Verify at least one account has a token file
            const accountsDir = path.join(getOpenClawStateDir(), "openclaw-weixin", "accounts");
            loggedIn = accounts.some((id: string) => {
              const tokenFile = path.join(accountsDir, `${id}.json`);
              return fs.existsSync(tokenFile);
            });
          }
        }
      } catch {}
    }
    return { enabled, installed, loggedIn, loginInProgress: !!weixinLoginProcess };
  });

  ipcMain.handle("plugin:weixin:set-enabled", async (_event, enabled: boolean) => {
    const config = readConfig() || {};
    if (!config.plugins) config.plugins = {};
    if (!config.plugins.entries) config.plugins.entries = {};
    if (!config.plugins.entries["openclaw-weixin"]) config.plugins.entries["openclaw-weixin"] = {};
    config.plugins.entries["openclaw-weixin"].enabled = enabled;
    // Ensure plugins.allow includes openclaw-weixin so the gateway loads it synchronously
    if (!config.plugins.allow) config.plugins.allow = [];
    if (enabled && !config.plugins.allow.includes("openclaw-weixin")) {
      config.plugins.allow.push("openclaw-weixin");
    }
    const stateDir = getOpenClawStateDir();
    fs.mkdirSync(stateDir, { recursive: true });
    fs.writeFileSync(getConfigPath(), JSON.stringify(config, null, 2), "utf-8");
    return { ok: true };
  });

  ipcMain.handle("plugin:weixin:login", async () => {
    if (weixinLoginProcess) {
      weixinLoginProcess.kill();
      weixinLoginProcess = null;
    }
    const { nodePath, entryPath } = resolveOpenClawPaths();
    if (!fs.existsSync(nodePath) || !fs.existsSync(entryPath)) {
      return { ok: false, error: "OpenClaw CLI not found" };
    }
    return new Promise<{ ok: boolean; error?: string }>((resolve) => {
      const args = [entryPath, "channels", "login", "--channel", "openclaw-weixin"];
      const stateDir = getOpenClawStateDir();
      const compileCacheDir = path.join(stateDir, "compile-cache");
      const spawnOpts: any = {
        cwd: path.dirname(entryPath),
        env: {
          ...process.env,
          OPENCLAW_STATE_DIR: stateDir,
          NODE_COMPILE_CACHE: compileCacheDir,
        },
        stdio: ["pipe", "pipe", "pipe"],
        windowsHide: true,
      };
      if (process.platform === "win32") {
        spawnOpts.creationFlags = 0x08000000;
      }
      const child = spawn(nodePath, args, spawnOpts);
      weixinLoginProcess = child;
      let settled = false;

      child.stdout?.on("data", (chunk: Buffer) => {
        mainWindow?.webContents.send("plugin:weixin:login-output", chunk.toString());
      });
      child.stderr?.on("data", (chunk: Buffer) => {
        mainWindow?.webContents.send("plugin:weixin:login-output", chunk.toString());
      });
      child.on("error", (err) => {
        weixinLoginProcess = null;
        if (!settled) { settled = true; resolve({ ok: false, error: err.message }); }
      });
      child.on("close", (code) => {
        weixinLoginProcess = null;
        mainWindow?.webContents.send("plugin:weixin:login-done", { code });
        if (!settled) { settled = true; resolve({ ok: code === 0, error: code !== 0 ? `Exit code ${code}` : undefined }); }
        // After successful login, ask openclaw to restart gateway so weixin channel starts
        if (code === 0) {
          console.log("[weixin-login] Login succeeded — will send /gateway restart in 2s");
          mainWindow?.webContents.send("gateway:log", "[weixin] 登录成功，正在重启网关以激活微信通道…");
          setTimeout(async () => {
            try {
              console.log(`[weixin-login] gwClient=${gwClient ? "connected" : "null"}, sending /gateway restart`);
              await gwClient?.sendChat("main", "/gateway restart");
              console.log("[weixin-login] /gateway restart sent successfully");
            } catch (err: any) {
              console.error("[weixin-login] sendChat failed:", err.message);
            }
          }, 2000);
        }
      });
      setTimeout(() => {
        if (!settled) {
          settled = true;
          child.kill();
          weixinLoginProcess = null;
          resolve({ ok: false, error: "Login timed out" });
        }
      }, 180000);
    });
  });

  ipcMain.handle("plugin:weixin:cancel-login", () => {
    if (weixinLoginProcess) {
      weixinLoginProcess.kill();
      weixinLoginProcess = null;
    }
  });

  // --- Model connection test (runs in main process to avoid CORS) ---
  ipcMain.handle("model:test-connection", async (_event, params: {
    baseUrl: string; apiKey: string; apiFormat: string; modelName: string;
  }) => {
    const { baseUrl, apiKey, apiFormat, modelName } = params;
    const base = baseUrl.replace(/\/$/, "");
    try {
      if (apiFormat === "anthropic") {
        const res = await fetch(base + "/v1/messages", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "x-api-key": apiKey,
            "anthropic-version": "2023-06-01",
          },
          body: JSON.stringify({
            model: modelName || "claude-3-haiku-20240307",
            max_tokens: 1,
            messages: [{ role: "user", content: "hi" }],
          }),
        });
        if (res.ok || res.status === 400) {
          return { ok: true, message: "Connection successful (Anthropic)" };
        }
        return { ok: false, message: `Failed: HTTP ${res.status} ${res.statusText}` };
      } else {
        const headers: Record<string, string> = { "Content-Type": "application/json" };
        if (apiKey) headers["Authorization"] = `Bearer ${apiKey}`;
        const res = await fetch(base + "/chat/completions", {
          method: "POST",
          headers,
          body: JSON.stringify({
            model: modelName || "gpt-4o",
            max_tokens: 1,
            messages: [{ role: "user", content: "hi" }],
          }),
        });
        if (res.ok || res.status === 400) {
          return { ok: true, message: "Connection successful (OpenAI)" };
        }
        return { ok: false, message: `Failed: HTTP ${res.status} ${res.statusText}` };
      }
    } catch (err: any) {
      return { ok: false, message: "Connection failed: " + (err.message || "Network error") };
    }
  });

  // --- Usage (via gateway WebSocket sessions.usage) ---
  ipcMain.handle("usage:get-stats", async () => {
    if (!gwClient?.connected) throw new Error("Gateway 未连接");

    const endDate = new Date().toISOString().split("T")[0];
    const startDate = new Date(Date.now() - 30 * 86400000).toISOString().split("T")[0];

    // Query the gateway's sessions.usage method (same as OpenClaw web dashboard)
    const result = await gwClient.request<any>("sessions.usage", {
      startDate,
      endDate,
      limit: 1000,
      includeContextWeight: true,
    });

    const totals = result?.totals || {};
    const aggregates = result?.aggregates || {};
    const daily = aggregates.daily || [];
    const byModel = aggregates.byModel || [];
    const messages = aggregates.messages || {};

    // Build model breakdown
    const modelBreakdown: Record<string, {
      requests: number; promptTokens: number; completionTokens: number; spend: number;
    }> = {};
    const modelSpend: Record<string, number> = {};
    for (const m of byModel) {
      const name = m.model || m.provider || "unknown";
      const mt = m.totals || {};
      modelBreakdown[name] = {
        requests: m.count || 0,
        promptTokens: mt.input || 0,
        completionTokens: mt.output || 0,
        spend: mt.totalCost || 0,
      };
      modelSpend[name] = mt.totalCost || 0;
    }

    // Build daily spend
    const dailySpend: Record<string, number> = {};
    for (const d of daily) {
      if (d.date) dailySpend[d.date] = d.cost || 0;
    }

    return {
      totalSpend: totals.totalCost || 0,
      maxBudget: null,
      modelSpend,
      keyName: "",
      budgetDuration: null,
      budgetResetAt: null,
      totalPromptTokens: totals.input || 0,
      totalCompletionTokens: totals.output || 0,
      totalTokens: totals.totalTokens || 0,
      totalRequests: messages.total || (result?.sessions?.length || 0),
      modelBreakdown,
      dailySpend,
      hasDetailedLogs: (result?.sessions?.length || 0) > 0,
      // Extra fields from gateway
      cacheReadTokens: totals.cacheRead || 0,
      cacheWriteTokens: totals.cacheWrite || 0,
      sessionCount: result?.sessions?.length || 0,
      toolCalls: aggregates.tools?.totalCalls || 0,
    };
  });

  // --- Settings ---
  ipcMain.handle("settings:get", () => settingsStore.store);
  ipcMain.handle("settings:set", (_event, key: string, value: any) => {
    settingsStore.set(key as any, value);
    if (key === 'autoStart') {
      app.setLoginItemSettings({ openAtLogin: !!value });
    }
  });

  // --- Window ---
  ipcMain.handle("window:minimize", () => mainWindow?.minimize());
  ipcMain.handle("window:maximize", () => {
    if (mainWindow?.isMaximized()) {
      mainWindow.unmaximize();
    } else {
      mainWindow?.maximize();
    }
  });
  ipcMain.handle("window:close", () => mainWindow?.close());

  // --- Shell ---
  ipcMain.handle("shell:open-external", (_event, url: string) => {
    if (typeof url === "string" && (url.startsWith("https://") || url.startsWith("http://"))) {
      shell.openExternal(url);
    }
  });

}

// ---------------------------------------------------------------------------
// App lifecycle
// ---------------------------------------------------------------------------
const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.show();
      mainWindow.focus();
    }
    // Ensure gateway is alive when user re-opens the app
    ensureGatewayConnected().catch((err) =>
      console.error("[second-instance] gateway reconnect failed:", err)
    );
  });
}

app.whenReady().then(async () => {
  registerIpcHandlers();

  // Sync auto-start with OS
  app.setLoginItemSettings({ openAtLogin: settingsStore.get('autoStart') });

  mainWindow = createMainWindow();

  const trayCallbacks = {
    onShowWindow: () => {
      if (mainWindow && !mainWindow.isDestroyed()) {
        mainWindow.show();
        mainWindow.focus();
      }
      // Ensure gateway is alive when user shows window from tray
      ensureGatewayConnected().catch((err) =>
        console.error("[tray-show] gateway reconnect failed:", err)
      );
    },
    onRestartGateway: () => { stopGatewayProcess(); startGateway(); },
  };
  createTray(trayCallbacks);

  // Skill integrity check — must run BEFORE loading renderer so
  // pendingIntegrityResult is ready when App.vue calls the IPC.
  const integrityResult = verifySkillIntegrity();
  if (!integrityResult.snapshotExists) {
    console.log("No skill integrity snapshot found — generating baseline (installer may not have run)...");
    generateAndSignSnapshot();
  } else if (!integrityResult.valid) {
    console.log("Skill integrity check failed — changes detected");
    pendingIntegrityResult = integrityResult;
  }

  // Load the Vue renderer UI
  if (isDev) {
    // Poll until Vite dev server is ready (up to 60s)
    const waitForVite = async () => {
      for (let i = 0; i < 120; i++) {
        try {
          await mainWindow!.loadURL(VITE_DEV_URL);
          return; // success
        } catch {
          await new Promise((r) => setTimeout(r, 500));
        }
      }
      // Last attempt — let it throw naturally
      await mainWindow!.loadURL(VITE_DEV_URL);
    };
    await waitForVite();
  } else {
    const indexPath = path.join(__dirname, "../renderer/dist/index.html");
    try {
      await mainWindow.loadFile(indexPath);
    } catch (err) {
      console.error("Failed to load renderer, retrying:", err);
      await new Promise((r) => setTimeout(r, 1000));
      await mainWindow.loadFile(indexPath);
    }
  }

  // Watch skill directories for mid-session changes
  startSkillFileWatcher();

  startGateway().catch((err) => {
    console.error("Failed to start gateway:", err);
  });
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") {
    app.quit();
  }
});

app.on("before-quit", () => {
  (app as any).isQuitting = true;
  if (healthCheckInterval) clearInterval(healthCheckInterval);
  gwClient?.stop();
  stopGatewayProcess();
});

app.on("activate", () => {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.show();
  }
  ensureGatewayConnected().catch((err) =>
    console.error("[activate] gateway reconnect failed:", err)
  );
});
