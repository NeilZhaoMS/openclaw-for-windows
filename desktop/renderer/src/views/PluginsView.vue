<template>
  <div class="plugins-view">
    <div class="view-header">
      <button class="back-btn" @click="router.back()" title="返回">←</button>
      <div>
        <h2>插件管理</h2>
        <p class="view-desc">管理已安装的 OpenClaw 插件</p>
      </div>
    </div>

    <!-- WeChat Plugin Card -->
    <div class="plugin-card">
      <div class="plugin-header">
        <div class="plugin-icon">
          <svg width="28" height="28" viewBox="0 0 24 24" fill="none">
            <path d="M8.5 11a1 1 0 1 0 0-2 1 1 0 0 0 0 2ZM5.5 11a1 1 0 1 0 0-2 1 1 0 0 0 0 2Z" fill="#07C160"/>
            <path d="M9 2C4.58 2 1 5.13 1 9c0 2.38 1.19 4.47 3 5.74V19l3.28-2.05c.57.14 1.13.05 1.72.05 4.42 0 8-3.13 8-7s-3.58-7-8-7Z" stroke="#07C160" stroke-width="1.5" fill="none"/>
            <path d="M23 14.5c0-3.04-3.13-5.5-7-5.5-.46 0-.91.04-1.35.12C17.6 10.05 20 12 20 14.5c0 .85-.26 1.65-.7 2.37L22 19v-2.74c.63-.8 1-1.74 1-2.76Z" stroke="#07C160" stroke-width="1.5" fill="none"/>
          </svg>
        </div>
        <div class="plugin-info">
          <div class="plugin-name">微信插件</div>
          <div class="plugin-desc">接入微信消息频道，让 AI 助手处理微信消息</div>
        </div>
        <div class="plugin-toggle">
          <el-switch
            v-model="weixinEnabled"
            :loading="toggling"
            @change="handleToggleEnabled"
          />
        </div>
      </div>

      <!-- Plugin body — only visible when enabled -->
      <div v-if="weixinEnabled" class="plugin-body">
        <div class="plugin-section">
          <div class="plugin-section-title">频道登录</div>
          <div class="plugin-section-desc">
            扫描二维码登录微信，登录后 AI 助手可以接收和处理微信消息。
          </div>

          <!-- Login states -->
          <div v-if="!loginActive && !loginSuccess" class="login-actions">
            <el-button type="primary" @click="startLogin" :loading="loginStarting">
              登录微信
            </el-button>
          </div>

          <!-- QR code / terminal output area -->
          <div v-if="loginActive" class="login-terminal-area">
            <div class="terminal-header">
              <span class="terminal-title">等待扫码...</span>
              <el-button size="small" text @click="cancelLogin">取消</el-button>
            </div>
            <pre class="terminal-output" ref="terminalRef">{{ loginOutput }}</pre>
          </div>

          <!-- Login success -->
          <div v-if="loginSuccess" class="login-success">
            <span class="success-icon">✓</span>
            <span>微信登录成功</span>
            <el-button size="small" type="primary" text @click="goToWeixinChat" style="margin-left: auto">
              查看微信消息 →
            </el-button>
          </div>
        </div>

        <div class="plugin-section">
          <div class="plugin-section-title">网关重启</div>
          <div class="plugin-section-desc">
            启用插件或登录后需要重启网关才能生效。
          </div>
          <el-button @click="restartGateway" :loading="restarting">
            重启网关
          </el-button>
          <span v-if="restartDone" class="restart-done">✓ 网关已重启</span>
          <el-button v-if="restartDone" size="small" type="primary" text @click="goToWeixinChat" style="margin-left: 8px">
            查看微信消息 →
          </el-button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted, nextTick } from "vue";
import { useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import { useChatStore } from "@/stores/chat";
import { useGatewayStore } from "@/stores/gateway";

const router = useRouter();
const chatStore = useChatStore();
const gatewayStore = useGatewayStore();

const weixinEnabled = ref(false);
const weixinInstalled = ref(true);
const toggling = ref(false);
const loginActive = ref(false);
const loginStarting = ref(false);
const loginSuccess = ref(false);
const loginOutput = ref("");
const restarting = ref(false);
const restartDone = ref(false);
const terminalRef = ref<HTMLPreElement | null>(null);

let unsubLoginOutput: (() => void) | null = null;
let unsubLoginDone: (() => void) | null = null;

onMounted(async () => {
  // Load current status
  try {
    const status = await window.openclaw.plugin.weixin.getStatus();
    weixinEnabled.value = status.enabled;
    weixinInstalled.value = status.installed;
    loginSuccess.value = status.loggedIn;
    gatewayStore.weixinLoggedIn = status.loggedIn;
    // Restore login-in-progress state if login process is still running
    if (status.loginInProgress && !status.loggedIn) {
      loginActive.value = true;
      loginOutput.value = "登录进程运行中，请用微信扫码...​\n";
    }
  } catch {}

  // Subscribe to login output stream
  unsubLoginOutput = window.openclaw.plugin.weixin.onLoginOutput((text) => {
    loginOutput.value += text;
    nextTick(() => {
      if (terminalRef.value) {
        terminalRef.value.scrollTop = terminalRef.value.scrollHeight;
      }
    });
  });

  unsubLoginDone = window.openclaw.plugin.weixin.onLoginDone(async (result) => {
    loginActive.value = false;
    if (result.code === 0) {
      // Re-check persisted login state
      try {
        const status = await window.openclaw.plugin.weixin.getStatus();
        loginSuccess.value = status.loggedIn;
        gatewayStore.weixinLoggedIn = status.loggedIn;
      } catch {
        loginSuccess.value = true;
        gatewayStore.weixinLoggedIn = true;
      }
      ElMessage.success("微信登录成功");
    } else {
      // Login ended — still check if we got logged in
      try {
        const status = await window.openclaw.plugin.weixin.getStatus();
        loginSuccess.value = status.loggedIn;
        gatewayStore.weixinLoggedIn = status.loggedIn;
      } catch {}
      if (!loginSuccess.value) {
        ElMessage.warning("登录已结束");
      }
    }
  });
});

onUnmounted(() => {
  unsubLoginOutput?.();
  unsubLoginDone?.();
});

async function handleToggleEnabled(val: boolean) {
  toggling.value = true;
  try {
    await window.openclaw.plugin.weixin.setEnabled(val);
    weixinEnabled.value = val;
    if (val) {
      ElMessage.success("微信插件已启用，请重启网关使配置生效");
    } else {
      ElMessage.info("微信插件已禁用");
      loginSuccess.value = false;
    }
  } catch (err: any) {
    ElMessage.error("操作失败: " + (err.message || err));
    weixinEnabled.value = !val; // revert
  } finally {
    toggling.value = false;
  }
}

async function startLogin() {
  loginStarting.value = true;
  loginOutput.value = "";
  loginSuccess.value = false;
  loginActive.value = true;
  loginStarting.value = false;

  try {
    const result = await window.openclaw.plugin.weixin.login();
    // The login-done event handler above will handle UI state
    if (!result.ok && result.error) {
      ElMessage.error("登录失败: " + result.error);
      loginActive.value = false;
    }
  } catch (err: any) {
    loginActive.value = false;
    ElMessage.error("登录失败: " + (err.message || err));
  }
}

async function cancelLogin() {
  await window.openclaw.plugin.weixin.cancelLogin();
  loginActive.value = false;
  loginOutput.value = "";
}

async function restartGateway() {
  restarting.value = true;
  restartDone.value = false;
  try {
    await window.openclaw.gateway.restart();
    restartDone.value = true;
    ElMessage.success("网关已重启");
    // Re-check weixin status after reload (plugin may now be active)
    try {
      const status = await window.openclaw.plugin.weixin.getStatus();
      weixinEnabled.value = status.enabled;
      weixinInstalled.value = status.installed;
      loginSuccess.value = status.loggedIn;
      gatewayStore.weixinLoggedIn = status.loggedIn;
    } catch {}
  } catch (err: any) {
    ElMessage.error("重启失败: " + (err.message || err));
  } finally {
    restarting.value = false;
  }
}

function goToWeixinChat() {
  chatStore.switchSession("main");
  router.push("/chat");
}
</script>

<style scoped>
.plugins-view {
  height: 100%;
  overflow-y: auto;
  padding: 24px 32px;
  max-width: 720px;
}

.view-header {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 28px;
}

.view-header h2 {
  font-size: 20px;
  font-weight: 600;
  margin: 0;
}

.view-desc {
  color: var(--text-secondary);
  font-size: 13px;
  margin-top: 2px;
}

.back-btn {
  width: 32px;
  height: 32px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--bg-secondary);
  color: var(--text-primary);
  font-size: 16px;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: background 0.15s;
  flex-shrink: 0;
}

.back-btn:hover {
  background: var(--bg-tertiary);
}

/* Plugin card */
.plugin-card {
  background: var(--bg-secondary);
  border: 1px solid var(--border);
  border-radius: 12px;
  overflow: hidden;
}

.plugin-header {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 20px 24px;
}

.plugin-icon {
  width: 48px;
  height: 48px;
  border-radius: 12px;
  background: rgba(7, 193, 96, 0.08);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.plugin-info {
  flex: 1;
  min-width: 0;
}

.plugin-name {
  font-size: 16px;
  font-weight: 600;
  color: var(--text-primary);
}

.plugin-desc {
  font-size: 13px;
  color: var(--text-secondary);
  margin-top: 2px;
}

.plugin-toggle {
  flex-shrink: 0;
}

/* Plugin body */
.plugin-body {
  border-top: 1px solid var(--border);
  padding: 0 24px 24px;
}

.plugin-section {
  padding-top: 20px;
}

.plugin-section + .plugin-section {
  border-top: 1px solid var(--border-light);
  margin-top: 20px;
}

.plugin-section-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
  margin-bottom: 4px;
}

.plugin-section-desc {
  font-size: 13px;
  color: var(--text-secondary);
  margin-bottom: 14px;
}

/* Login terminal */
.login-terminal-area {
  background: #1a1a2e;
  border-radius: 8px;
  overflow: hidden;
  margin-top: 8px;
}

.terminal-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 12px;
  background: rgba(255, 255, 255, 0.05);
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}

.terminal-title {
  font-size: 12px;
  color: rgba(255, 255, 255, 0.6);
}

.terminal-output {
  padding: 12px 16px;
  margin: 0;
  font-family: "Cascadia Code", "Consolas", "Courier New", monospace;
  font-size: 12px;
  line-height: 1.5;
  color: #e0e0e0;
  white-space: pre;
  overflow: auto;
  max-height: 360px;
  min-height: 120px;
}

/* Login success */
.login-success {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 16px;
  background: rgba(52, 199, 89, 0.08);
  border-radius: 8px;
  color: #1a8a3e;
  font-size: 14px;
  font-weight: 500;
}

.success-icon {
  font-size: 18px;
  font-weight: bold;
}

/* Restart */
.restart-done {
  color: #1a8a3e;
  font-size: 13px;
  margin-left: 12px;
}

/* Not installed */
.plugin-badge.not-installed {
  font-size: 12px;
  padding: 4px 10px;
  border-radius: 12px;
  background: rgba(0, 0, 0, 0.04);
  color: var(--text-muted);
  flex-shrink: 0;
}

.not-installed-notice {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 14px 16px;
  background: rgba(255, 149, 0, 0.06);
  border-radius: 8px;
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.6;
}

.notice-icon {
  color: #ff9500;
  font-size: 16px;
  flex-shrink: 0;
  margin-top: 1px;
}
</style>
