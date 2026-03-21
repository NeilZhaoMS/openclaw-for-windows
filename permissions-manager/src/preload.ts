import { contextBridge, ipcRenderer } from "electron";

contextBridge.exposeInMainWorld("permApi", {
  // --- Window ---
  window: {
    minimize: () => ipcRenderer.invoke("window:minimize"),
    maximize: () => ipcRenderer.invoke("window:maximize"),
    close: () => ipcRenderer.invoke("window:close"),
  },

  // --- Sandbox (Sandboxie file-access permissions) ---
  sandbox: {
    isInstalled: () => ipcRenderer.invoke("sandbox:is-installed"),
    getSbiePath: () => ipcRenderer.invoke("sandbox:get-sbie-path"),
    getDefaultDirs: () => ipcRenderer.invoke("sandbox:get-default-dirs"),
    queryRules: (boxName?: string) => ipcRenderer.invoke("sandbox:query-rules", boxName),
    setRules: (rules: Array<{ path: string; access: string }>, boxName?: string) =>
      ipcRenderer.invoke("sandbox:set-rules", rules, boxName),
    addRule: (rule: { path: string; access: string }, boxName?: string) =>
      ipcRenderer.invoke("sandbox:add-rule", rule, boxName),
    removeRule: (rulePath: string, boxName?: string) =>
      ipcRenderer.invoke("sandbox:remove-rule", rulePath, boxName),
    browseDirectory: () => ipcRenderer.invoke("sandbox:browse-directory"),
    validateRule: (rule: { path: string; access: string }) =>
      ipcRenderer.invoke("sandbox:validate-rule", rule),
  },
});
