<template>
  <div class="wizard-view">
    <div class="wizard-card">
      <el-steps :active="step" align-center finish-status="success" class="wizard-steps">
        <el-step title="欢迎" />
        <el-step title="网络" />
        <el-step title="AI 配置" />
        <el-step title="权限" />
        <el-step title="完成" />
      </el-steps>

      <!-- Step 0: Welcome -->
      <div v-if="step === 0" class="step-content">
        <h2>欢迎使用 OpenClaw</h2>
        <p class="step-desc">让我们快速完成初始配置</p>
        <el-button type="primary" size="large" @click="step = 1">
          开始配置
        </el-button>
      </div>

      <!-- Step 1: Network -->
      <div v-if="step === 1" class="step-content">
        <h2>网络配置</h2>
        <p class="step-desc">选择 NPM 镜像源以加速包下载</p>
        <el-form label-position="top" style="max-width: 400px; margin: 0 auto">
          <el-form-item label="NPM 镜像">
            <el-select v-model="form.mirror" style="width: 100%">
              <el-option label="默认 (npmjs.org)" value="default" />
              <el-option label="淘宝镜像 (npmmirror.com)" value="npmmirror" />
              <el-option label="腾讯云镜像" value="tencent" />
            </el-select>
          </el-form-item>
        </el-form>
        <div class="step-actions">
          <el-button @click="step = 0">上一步</el-button>
          <el-button type="primary" @click="step = 2">下一步</el-button>
        </div>
      </div>

      <!-- Step 2: AI Provider -->
      <div v-if="step === 2" class="step-content">
        <h2>AI 配置</h2>
        <p class="step-desc">配置你的 AI 提供商</p>
        <el-form label-position="top" style="max-width: 400px; margin: 0 auto">
          <el-form-item label="AI 提供商">
            <el-select v-model="form.provider" style="width: 100%">
              <el-option label="Anthropic (Claude)" value="anthropic" />
              <el-option label="OpenAI" value="openai" />
              <el-option label="自定义 (OpenAI 兼容)" value="custom" />
            </el-select>
          </el-form-item>
          <el-form-item label="API Key">
            <el-input
              v-model="form.apiKey"
              type="password"
              show-password
              placeholder="sk-..."
            />
          </el-form-item>
          <el-form-item v-if="form.provider === 'custom'" label="Base URL">
            <el-input v-model="form.baseUrl" placeholder="https://api.example.com/v1" />
          </el-form-item>
          <el-form-item v-if="form.provider === 'custom'" label="模型名称">
            <el-input v-model="form.modelName" placeholder="model-id" />
          </el-form-item>
          <div v-if="errorMsg" class="error-msg">{{ errorMsg }}</div>
        </el-form>
        <div class="step-actions">
          <el-button @click="step = 1">上一步</el-button>
          <el-button @click="skipSetup" text>稍后配置</el-button>
          <el-button type="primary" @click="goToPermissions" :loading="saving">
            下一步
          </el-button>
        </div>
      </div>

      <!-- Step 3: Workspace Permissions -->
      <div v-if="step === 3" class="step-content permissions-step">
        <div class="permissions-icon">
          <svg viewBox="0 0 40 40" width="40" height="40" fill="none" stroke="var(--accent, #5ac8fa)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M5 12l15-8 15 8"/><path d="M5 12v16l15 8 15-8V12"/><path d="M5 12l15 8 15-8"/><path d="M20 20v16"/>
          </svg>
        </div>
        <h2>配置工作区权限</h2>
        <p class="step-desc">
          指定 MicroClaw 可访问的本地目录，并设置精细的读写隔离策略。<br />
          进入系统后可随时在"系统设置"中调整。
        </p>

        <div class="perm-list">
          <div
            v-for="(rule, idx) in sandboxRules"
            :key="rule.path"
            class="perm-card"
          >
            <div class="perm-card-header">
              <div class="perm-card-left">
                <span class="perm-folder-icon">
                  <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M2 5a1 1 0 011-1h4l2 2h6a1 1 0 011 1v8a1 1 0 01-1 1H3a1 1 0 01-1-1V5z"/></svg>
                </span>
                <div class="perm-card-title">
                  <span class="perm-dir-name">{{ rule.path.split('\\').pop() }}</span>
                  <span v-if="rule.isDefault" class="perm-badge">默认推荐</span>
                </div>
              </div>
              <button class="perm-remove-btn" @click="removeSandboxRule(idx)" title="移除">
                <svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M4 4l8 8M12 4l-8 8"/></svg>
              </button>
            </div>
            <div class="perm-card-path">{{ rule.path }}</div>
            <div class="perm-card-footer">
              <div class="perm-status">
                <span class="perm-status-dot" :class="'dot-' + rule.access"></span>
                <span>当前状态: {{ rule.access === 'rw' ? '将授予完整读写权限' : rule.access === 'r' ? '将授予只读权限' : '将拒绝所有访问' }}</span>
              </div>
              <el-select
                v-model="rule.access"
                size="small"
                style="width: 170px"
              >
                <el-option label="读写均允许 (R/W)" value="rw" />
                <el-option label="只读 (R)" value="r" />
                <el-option label="拒绝访问 (Deny)" value="deny" />
              </el-select>
            </div>
          </div>
        </div>

        <div class="perm-actions-bar">
          <el-button text @click="addSandboxDir">
            <span style="margin-right: 4px">+</span> 添加新目录
          </el-button>
          <div class="step-actions" style="margin-top:0">
            <el-button @click="step = 2">上一步</el-button>
            <el-button type="primary" @click="saveAndFinish" :loading="saving">
              完成并进入系统 →
            </el-button>
          </div>
        </div>
      </div>

      <!-- Step 4: Done -->
      <div v-if="step === 4" class="step-content">
        <h2>配置完成</h2>
        <p class="step-desc">{{ statusText }}</p>
        <div class="spinner" v-if="launching"></div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from "vue";
import { useRouter } from "vue-router";

const router = useRouter();

const step = ref(0);
const saving = ref(false);
const launching = ref(false);
const statusText = ref("正在启动 Gateway...");
const errorMsg = ref("");

interface SandboxRule {
  path: string;
  access: "rw" | "r" | "deny";
  isDefault?: boolean;
}

const sandboxRules = ref<SandboxRule[]>([]);

const form = reactive({
  mirror: "default",
  provider: "anthropic",
  apiKey: "",
  baseUrl: "",
  modelName: "",
});

onMounted(async () => {
  // Pre-load default sandbox directories
  try {
    const defaults: SandboxRule[] = await window.openclaw.sandbox.getDefaultDirs();
    sandboxRules.value = defaults.map((d) => ({ ...d, isDefault: true }));
  } catch {
    // Sandboxie not installed or not available — use fallback
    const userProfile = "C:\\Users\\" + (navigator.userAgent.includes("Windows") ? "Default" : "Default");
    sandboxRules.value = [];
  }
});

function goToPermissions() {
  errorMsg.value = "";

  if (!form.apiKey.trim()) {
    errorMsg.value = "请输入 API Key";
    return;
  }
  if (form.provider === "custom" && !form.baseUrl.trim()) {
    errorMsg.value = "请输入 Base URL";
    return;
  }
  step.value = 3;
}

function removeSandboxRule(idx: number) {
  sandboxRules.value.splice(idx, 1);
}

async function addSandboxDir() {
  const dirPath = await window.openclaw.sandbox.browseDirectory();
  if (dirPath && !sandboxRules.value.some((r) => r.path === dirPath)) {
    sandboxRules.value.push({ path: dirPath, access: "rw" });
  }
}

const form = reactive({
  mirror: "default",
  provider: "anthropic",
  apiKey: "",
  baseUrl: "",
  modelName: "",
});

async function saveAndFinish() {
  errorMsg.value = "";

  saving.value = true;
  try {
    const crypto = { randomUUID: () => Math.random().toString(36).slice(2) + Date.now().toString(36) };
    const token = crypto.randomUUID();

    const providerConfig: Record<string, any> = {};
    let primaryModel: string;

    if (form.provider === "anthropic") {
      providerConfig.anthropic = { apiKey: form.apiKey };
      primaryModel = "anthropic/claude-sonnet-4-20250514";
    } else if (form.provider === "openai") {
      providerConfig.openai = { apiKey: form.apiKey };
      primaryModel = "openai/gpt-4o";
    } else {
      providerConfig.custom = {
        baseUrl: form.baseUrl,
        apiKey: form.apiKey,
        api: "openai-completions",
        models: [{ id: form.modelName || "default", name: form.modelName || "default" }],
      };
      primaryModel = `custom/${form.modelName || "default"}`;
    }

    const config = {
      agents: {
        defaults: {
          model: { primary: primaryModel },
        },
      },
      models: { mode: "merge", providers: providerConfig },
      gateway: {
        port: 18789,
        bind: "loopback",
        mode: "local",
        auth: { mode: "token", token },
      },
    };

    await window.openclaw.config.write(config);
    step.value = 4;
    launching.value = true;

    // Save sandbox directory rules
    try {
      if (sandboxRules.value.length > 0) {
        await window.openclaw.sandbox.setRules(
          sandboxRules.value.map(({ path, access }) => ({ path, access }))
        );
      }
    } catch {
      // Sandboxie may not be installed yet — rules will be applied later
    }

    // Wait for gateway to start, then navigate to main UI
    statusText.value = "配置已保存，正在启动...";
    await new Promise((r) => setTimeout(r, 2000));
    launching.value = false;
    statusText.value = "启动完成！";
    await new Promise((r) => setTimeout(r, 500));
    router.push("/chat");
  } catch (err: any) {
    errorMsg.value = "保存失败: " + (err.message || String(err));
  } finally {
    saving.value = false;
  }
}

async function skipSetup() {
  const token = Math.random().toString(36).slice(2) + Date.now().toString(36);
  const config = {
    gateway: {
      port: 18789,
      bind: "loopback",
      mode: "local",
      auth: { mode: "token", token },
    },
  };
  await window.openclaw.config.write(config);
  router.push("/chat");
}
</script>

<style scoped>
.wizard-view {
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--bg-primary);
}

.wizard-card {
  width: 560px;
  background: var(--bg-secondary);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 32px;
  max-height: 90vh;
  overflow-y: auto;
}

.wizard-steps {
  margin-bottom: 32px;
}

.step-content {
  text-align: center;
}

.step-content h2 {
  font-size: 22px;
  margin-bottom: 8px;
}

.step-desc {
  color: var(--text-secondary);
  margin-bottom: 24px;
  font-size: 14px;
}

.welcome-logo,
.done-icon {
  font-size: 64px;
  margin-bottom: 16px;
}

.step-actions {
  display: flex;
  justify-content: center;
  gap: 12px;
  margin-top: 24px;
}

.error-msg {
  color: var(--danger);
  font-size: 13px;
  margin-top: 8px;
}

.spinner {
  width: 32px;
  height: 32px;
  border: 3px solid var(--border);
  border-top-color: var(--accent);
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
  margin: 16px auto;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

/* ── Permissions step ── */
.permissions-step {
  text-align: left;
}

.permissions-step h2,
.permissions-step .step-desc {
  text-align: center;
}

.permissions-icon {
  text-align: center;
  margin-bottom: 8px;
}

.perm-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-bottom: 8px;
  max-height: 320px;
  overflow-y: auto;
}

.perm-card {
  background: var(--bg-primary, #f2f2f7);
  border: 1px solid var(--border, #e5e5ea);
  border-radius: 10px;
  padding: 14px 16px;
}

.perm-card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.perm-card-left {
  display: flex;
  align-items: center;
  gap: 8px;
}

.perm-folder-icon {
  width: 22px;
  height: 22px;
  color: var(--accent, #5ac8fa);
  flex-shrink: 0;
  display: flex;
  align-items: center;
}

.perm-folder-icon svg {
  width: 20px;
  height: 20px;
}

.perm-card-title {
  display: flex;
  align-items: center;
  gap: 8px;
}

.perm-dir-name {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
}

.perm-badge {
  display: inline-flex;
  align-items: center;
  font-size: 11px;
  font-weight: 500;
  padding: 2px 8px;
  border-radius: 10px;
  background: rgba(52, 199, 89, 0.12);
  color: #34c759;
  border: 1px solid rgba(52, 199, 89, 0.25);
}

.perm-remove-btn {
  background: none;
  border: none;
  cursor: pointer;
  padding: 4px;
  color: var(--text-muted, #999);
  border-radius: 4px;
  display: flex;
  align-items: center;
  transition: color 0.15s;
}

.perm-remove-btn:hover {
  color: var(--danger, #ff3b30);
}

.perm-card-path {
  font-size: 12px;
  color: var(--text-muted, #999);
  margin: 4px 0 8px 30px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.perm-card-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-left: 30px;
}

.perm-status {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--text-secondary, #6c6c70);
}

.perm-status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex-shrink: 0;
}

.perm-status-dot.dot-rw {
  background: #34c759;
}

.perm-status-dot.dot-r {
  background: #ff9500;
}

.perm-status-dot.dot-deny {
  background: #ff3b30;
}

.perm-actions-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 16px;
}
</style>
