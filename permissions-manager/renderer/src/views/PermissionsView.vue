<template>
  <div class="permissions-page">
    <!-- Header -->
    <div class="page-header">
      <div class="header-icon">
        <svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
          <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>
          <path d="M9 12l2 2 4-4"/>
        </svg>
      </div>
      <div class="header-text">
        <h1>MicroClaw 文件权限管理</h1>
        <p>管理 MicroClaw 沙盒中应用程序对主机文件系统目录的访问权限。</p>
      </div>
    </div>

    <!-- Restart notice after save -->
    <div v-if="showRestartNotice" class="restart-notice">
      <span class="restart-notice-icon">⚠️</span>
      <span>权限配置已保存成功。如果 MicroClaw 正在沙盒中运行，需要<strong>重启 MicroClaw</strong> 后新配置才会生效。</span>
    </div>

    <!-- Info tip -->
    <div v-if="sandboxStore.installed" class="info-tip">
      <span class="info-tip-icon">
        <svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="8" cy="8" r="7"/><path d="M8 7v4M8 5.5v-.01"/></svg>
      </span>
      <span>修改权限后，已在沙盒中运行的程序不会立即受到影响，需重启 MicroClaw 方可生效。</span>
    </div>

    <!-- Not installed -->
    <div v-if="!sandboxStore.installed" class="card-group">
      <div class="card-row placeholder-row">
        <span class="placeholder-text" style="color: var(--danger)">
          未检测到 Sandboxie 安装，无法配置文件权限。
        </span>
      </div>
    </div>

    <!-- Loading -->
    <div v-else-if="sandboxStore.loading" class="card-group">
      <div class="card-row placeholder-row">
        <span class="placeholder-text">正在加载权限配置…</span>
      </div>
    </div>

    <!-- Rules list -->
    <template v-else>
      <div class="card-group" v-if="sandboxStore.rules.length">
        <div
          v-for="(rule, idx) in sandboxStore.rules"
          :key="rule.path"
          class="card-row sandbox-rule-row"
          :class="{ 'no-border': idx === sandboxStore.rules.length - 1 }"
        >
          <div class="sandbox-rule-info">
            <div class="sandbox-rule-header">
              <span class="sandbox-folder-icon">
                <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M2 5a1 1 0 011-1h4l2 2h6a1 1 0 011 1v8a1 1 0 01-1 1H3a1 1 0 01-1-1V5z"/></svg>
              </span>
              <span class="sandbox-dir-name">{{ rule.path.split('\\').pop() }}</span>
              <span v-if="rule.isDefault" class="badge badge-blue">默认推荐</span>
            </div>
            <div class="sandbox-dir-path">{{ rule.path }}</div>
            <div class="sandbox-rule-status">
              <span class="sandbox-status-dot" :class="{
                'status-rw': rule.access === 'rw',
                'status-r': rule.access === 'r',
                'status-deny': rule.access === 'deny',
              }"></span>
              <span class="sandbox-status-text">
                当前状态: {{ rule.access === 'rw' ? '将授予完整读写权限' : rule.access === 'r' ? '将授予只读权限' : '将拒绝所有访问' }}
              </span>
            </div>
          </div>
          <div class="sandbox-rule-actions">
            <el-select
              :model-value="rule.access"
              @change="(val: string) => updateSandboxAccess(rule.path, val)"
              size="small"
              style="width: 170px"
            >
              <el-option label="读写均允许 (R/W)" value="rw" />
              <el-option label="只读 (R)" value="r" />
              <el-option label="拒绝访问 (Deny)" value="deny" />
            </el-select>
            <button class="sandbox-remove-btn" @click="removeSandboxDirectory(rule.path)" title="移除">
              <svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M4 4l8 8M12 4l-8 8"/></svg>
            </button>
          </div>
        </div>
      </div>
      <div v-else class="card-group">
        <div class="card-row placeholder-row">
          <span class="placeholder-text">暂无已配置的目录权限</span>
        </div>
      </div>

      <div class="sandbox-bottom-bar">
        <el-button text @click="addSandboxDirectory">
          <span style="margin-right:4px">+</span> 添加新目录
        </el-button>
        <el-button type="primary" @click="saveSandboxRules" :loading="sandboxSaving">
          保存权限配置
        </el-button>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from "vue";
import { useSandboxStore, type AccessLevel } from "@/stores/sandbox";
import { ElMessage } from "element-plus";

const sandboxStore = useSandboxStore();
const sandboxSaving = ref(false);
const showRestartNotice = ref(false);

onMounted(async () => {
  await loadSandboxRules();
});

async function loadSandboxRules() {
  await sandboxStore.checkInstalled();
  if (sandboxStore.installed) {
    await sandboxStore.loadRules();
  }
}

async function saveSandboxRules() {
  sandboxSaving.value = true;
  try {
    await sandboxStore.saveRules();
    showRestartNotice.value = true;
    ElMessage.success("权限配置已保存，重启 MicroClaw 后生效");
  } catch (err: any) {
    ElMessage.error("权限配置保存失败: " + (err.message || err));
  } finally {
    sandboxSaving.value = false;
  }
}

async function addSandboxDirectory() {
  const dirPath = await window.permApi.sandbox.browseDirectory();
  if (dirPath) {
    sandboxStore.addRule(dirPath, "rw");
  }
}

function removeSandboxDirectory(dirPath: string) {
  sandboxStore.removeRule(dirPath);
}

async function updateSandboxAccess(dirPath: string, access: string) {
  const err = await window.permApi.sandbox.validateRule({ path: dirPath, access });
  if (err) {
    ElMessage.warning(err);
    return;
  }
  sandboxStore.updateAccess(dirPath, access as AccessLevel);
}
</script>

<style scoped>
.permissions-page {
  max-width: 680px;
  margin: 0 auto;
  padding: 40px 24px;
}

/* Header */
.page-header {
  display: flex;
  align-items: flex-start;
  gap: 16px;
  margin-bottom: 32px;
}

.header-icon {
  width: 48px;
  height: 48px;
  border-radius: 14px;
  background: var(--accent-subtle);
  color: var(--accent);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.header-text h1 {
  font-size: 20px;
  font-weight: 700;
  color: var(--text-primary);
  margin-bottom: 6px;
}

.header-text p {
  font-size: 13px;
  color: var(--text-secondary);
  line-height: 1.6;
}

/* Card groups */
.card-group {
  background: var(--bg-secondary);
  border-radius: var(--card-radius);
  box-shadow: var(--card-shadow);
  overflow: hidden;
}

.card-row {
  display: flex;
  align-items: center;
  padding: 14px 20px;
  border-bottom: 1px solid var(--border-row);
}

.card-row.no-border {
  border-bottom: none;
}

.placeholder-row {
  justify-content: center;
  padding: 32px 20px;
}

.placeholder-text {
  font-size: 13px;
  color: var(--text-muted);
}

/* Badge */
.badge {
  display: inline-block;
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 6px;
  font-weight: 500;
}

.badge-blue {
  background: var(--accent-subtle);
  color: var(--accent);
}

/* Sandbox rules */
.sandbox-rule-row {
  align-items: flex-start;
  padding: 16px;
  gap: 16px;
}

.sandbox-rule-info {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.sandbox-rule-header {
  display: flex;
  align-items: center;
  gap: 8px;
}

.sandbox-folder-icon {
  width: 20px;
  height: 20px;
  color: var(--accent, #5ac8fa);
  flex-shrink: 0;
  display: flex;
  align-items: center;
}

.sandbox-folder-icon svg {
  width: 18px;
  height: 18px;
}

.sandbox-dir-name {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
}

.sandbox-dir-path {
  font-size: 12px;
  color: var(--text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  padding-left: 28px;
}

.sandbox-rule-status {
  display: flex;
  align-items: center;
  gap: 6px;
  padding-left: 28px;
  margin-top: 2px;
}

.sandbox-status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex-shrink: 0;
}

.sandbox-status-dot.status-rw {
  background: #34c759;
}

.sandbox-status-dot.status-r {
  background: #ff9500;
}

.sandbox-status-dot.status-deny {
  background: #ff3b30;
}

.sandbox-status-text {
  font-size: 12px;
  color: var(--text-secondary);
}

.sandbox-rule-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.sandbox-remove-btn {
  background: none;
  border: none;
  cursor: pointer;
  padding: 4px;
  color: var(--text-muted);
  border-radius: 4px;
  display: flex;
  align-items: center;
  transition: color 0.15s, background 0.15s;
}

.sandbox-remove-btn:hover {
  color: var(--danger, #ff3b30);
  background: rgba(255, 59, 48, 0.08);
}

.sandbox-bottom-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: 16px;
}

/* Restart notice */
.restart-notice {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 12px 16px;
  margin-bottom: 16px;
  border-radius: 10px;
  background: #fff8e6;
  border: 1px solid #ffe58f;
  font-size: 13px;
  color: #8a6d3b;
  line-height: 1.5;
}

.restart-notice-icon {
  flex-shrink: 0;
  font-size: 15px;
}

/* Info tip */
.info-tip {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 10px 14px;
  margin-bottom: 16px;
  border-radius: 8px;
  background: var(--accent-subtle);
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.5;
}

.info-tip-icon {
  flex-shrink: 0;
  color: var(--accent);
  display: flex;
  align-items: center;
  margin-top: 1px;
}
</style>
