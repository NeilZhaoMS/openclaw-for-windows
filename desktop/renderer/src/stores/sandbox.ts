import { defineStore } from "pinia";
import { ref } from "vue";

export type AccessLevel = "rw" | "r" | "deny";

export interface DirectoryRule {
  path: string;
  access: AccessLevel;
  /** true for directories suggested by the system */
  isDefault?: boolean;
}

export const useSandboxStore = defineStore("sandbox", () => {
  const installed = ref(false);
  const rules = ref<DirectoryRule[]>([]);
  const loading = ref(false);
  const saving = ref(false);

  async function checkInstalled(): Promise<boolean> {
    installed.value = await window.openclaw.sandbox.isInstalled();
    return installed.value;
  }

  async function loadRules() {
    loading.value = true;
    try {
      const result = await window.openclaw.sandbox.queryRules();
      rules.value = result as DirectoryRule[];
    } catch {
      rules.value = [];
    } finally {
      loading.value = false;
    }
  }

  async function loadDefaults() {
    const defaults = await window.openclaw.sandbox.getDefaultDirs();
    rules.value = (defaults as DirectoryRule[]).map((d) => ({ ...d, isDefault: true }));
  }

  async function saveRules() {
    saving.value = true;
    try {
      await window.openclaw.sandbox.setRules(
        rules.value.map((r: DirectoryRule) => ({ path: r.path, access: r.access }))
      );
    } finally {
      saving.value = false;
    }
  }

  function addRule(dirPath: string, access: AccessLevel = "rw") {
    if (rules.value.some((r: DirectoryRule) => r.path === dirPath)) return;
    rules.value.push({ path: dirPath, access });
  }

  function removeRule(dirPath: string) {
    rules.value = rules.value.filter((r: DirectoryRule) => r.path !== dirPath);
  }

  function updateAccess(dirPath: string, access: AccessLevel) {
    const rule = rules.value.find((r: DirectoryRule) => r.path === dirPath);
    if (rule) rule.access = access;
  }

  return {
    installed,
    rules,
    loading,
    saving,
    checkInstalled,
    loadRules,
    loadDefaults,
    saveRules,
    addRule,
    removeRule,
    updateAccess,
  };
});
