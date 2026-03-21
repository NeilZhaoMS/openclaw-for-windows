import { app, BrowserWindow, ipcMain, dialog } from "electron";
import * as path from "path";
import {
  isSandboxieInstalled,
  getSbieIniPath,
  getDefaultDirectories,
  validateRule,
  queryDirectoryRules,
  setDirectoryRules,
  addDirectoryRule,
  removeDirectoryRule,
  type DirectoryRule,
} from "./sandbox-config";

let mainWindow: BrowserWindow | null = null;

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 720,
    height: 640,
    minWidth: 520,
    minHeight: 480,
    title: "MicroClaw 权限管理",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
    },
    autoHideMenuBar: true,
    show: false,
    backgroundColor: "#f5f7fa",
  });

  mainWindow.once("ready-to-show", () => {
    mainWindow?.show();
  });

  // Load renderer
  if (process.env.VITE_DEV_SERVER_URL) {
    mainWindow.loadURL(process.env.VITE_DEV_SERVER_URL);
  } else {
    mainWindow.loadFile(path.join(__dirname, "..", "renderer", "dist", "index.html"));
  }

  mainWindow.on("closed", () => {
    mainWindow = null;
  });
}

function registerIpcHandlers() {
  // --- Window ---
  ipcMain.handle("window:minimize", () => mainWindow?.minimize());
  ipcMain.handle("window:maximize", () => {
    if (mainWindow?.isMaximized()) mainWindow.unmaximize();
    else mainWindow?.maximize();
  });
  ipcMain.handle("window:close", () => mainWindow?.close());

  // --- Sandbox (Sandboxie) file-access permissions ---
  ipcMain.handle("sandbox:is-installed", () => isSandboxieInstalled());
  ipcMain.handle("sandbox:get-sbie-path", () => getSbieIniPath());
  ipcMain.handle("sandbox:get-default-dirs", () => getDefaultDirectories());

  ipcMain.handle("sandbox:validate-rule", (_event, rule: DirectoryRule) => {
    return validateRule(rule);
  });

  ipcMain.handle("sandbox:query-rules", async (_event, boxName?: string) => {
    return await queryDirectoryRules(boxName);
  });

  ipcMain.handle("sandbox:set-rules", async (_event, rules: DirectoryRule[], boxName?: string) => {
    await setDirectoryRules(rules, boxName);
  });

  ipcMain.handle("sandbox:add-rule", async (_event, rule: DirectoryRule, boxName?: string) => {
    await addDirectoryRule(rule, boxName);
  });

  ipcMain.handle("sandbox:remove-rule", async (_event, rulePath: string, boxName?: string) => {
    await removeDirectoryRule(rulePath, boxName);
  });

  ipcMain.handle("sandbox:browse-directory", async () => {
    if (!mainWindow) return null;
    const result = await dialog.showOpenDialog(mainWindow, {
      properties: ["openDirectory"],
      title: "选择目录",
    });
    if (result.canceled || !result.filePaths.length) return null;
    return result.filePaths[0];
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
      mainWindow.focus();
    }
  });

  app.whenReady().then(() => {
    registerIpcHandlers();
    createWindow();
  });

  app.on("window-all-closed", () => {
    app.quit();
  });
}
