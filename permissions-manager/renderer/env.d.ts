/// <reference types="vite/client" />

declare module "*.vue" {
  import type { DefineComponent } from "vue";
  const component: DefineComponent<{}, {}, any>;
  export default component;
}

interface PermissionsAPI {
  window: {
    minimize(): Promise<void>;
    maximize(): Promise<void>;
    close(): Promise<void>;
  };
  sandbox: {
    isInstalled(): Promise<boolean>;
    getSbiePath(): Promise<string | null>;
    getDefaultDirs(): Promise<{ path: string; access: string; isDefault?: boolean }[]>;
    queryRules(boxName?: string): Promise<{ path: string; access: string }[]>;
    setRules(rules: { path: string; access: string }[], boxName?: string): Promise<void>;
    addRule(rule: { path: string; access: string }, boxName?: string): Promise<void>;
    removeRule(rulePath: string, boxName?: string): Promise<void>;
    browseDirectory(): Promise<string | null>;
    validateRule(rule: { path: string; access: string }): Promise<string | null>;
  };
}

interface Window {
  permApi: PermissionsAPI;
}
