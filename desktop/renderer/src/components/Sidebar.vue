<template>
  <aside class="sidebar">
    <!-- Brand header -->
    <div class="sidebar-brand">
      <div class="brand-logo"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg></div>
      <span class="brand-name">MicroClaw</span>
    </div>

    <div class="sidebar-label">功能菜单</div>

    <!-- 我的任务 section -->
    <div class="menu-section">
      <div class="menu-section-header" @click="tasksExpanded = !tasksExpanded">
        <div class="menu-section-left">
          <span class="menu-section-icon"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/></svg></span>
          <span class="menu-section-title">我的任务</span>
        </div>
        <span class="menu-section-arrow" :class="{ expanded: tasksExpanded }">‹</span>
      </div>

      <div v-show="tasksExpanded" class="menu-section-body">
        <!-- New task button -->
        <button class="new-task-btn" @click="createNewTask">
          <span class="new-task-icon">+</span>
          <span>新建任务</span>
        </button>

        <!-- Active sessions -->
        <div v-if="activeSessions.length" class="session-group">
          <div class="session-group-header">
            <span class="session-group-dot active"></span>
            <span>执行中 (ACTIVE)</span>
            <span class="session-group-count">{{ activeSessions.length }}</span>
          </div>
          <div
            v-for="s in activeSessions"
            :key="s.key"
            class="session-item"
            :class="{ selected: chatStore.sessionKey === s.key }"
            @click="selectSession(s.key)"
          >
            <span class="session-bullet active">●</span>
            <span class="session-title">{{ s.title }}</span>
            <button
              class="session-delete"
              @click.stop="deleteSession(s.key)"
              title="删除"
            >&times;</button>
          </div>
        </div>

        <!-- Stopped sessions -->
        <div v-if="stoppedSessions.length" class="session-group">
          <div class="session-group-header">
            <span class="session-group-dot stopped"></span>
            <span>已结束 (STOPPED)</span>
          </div>
          <div
            v-for="s in stoppedSessions"
            :key="s.key"
            class="session-item"
            :class="{ selected: chatStore.sessionKey === s.key }"
            @click="selectSession(s.key)"
          >
            <span class="session-bullet stopped">●</span>
            <span class="session-title">{{ s.title }}</span>
            <button
              class="session-delete"
              @click.stop="deleteSession(s.key)"
              title="删除"
            >&times;</button>
          </div>
        </div>

        <div v-if="sessionStore.sessions.length === 0" class="empty-hint">
          点击上方按钮创建第一个任务
        </div>
      </div>
    </div>

    <!-- 能力中心 → Plugins -->
    <div class="menu-section">
      <div class="menu-section-header" @click="router.push('/plugins')">
        <div class="menu-section-left">
          <span class="menu-section-icon"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="2" width="8" height="8" rx="1"/><rect x="14" y="2" width="8" height="8" rx="1"/><rect x="2" y="14" width="8" height="8" rx="1"/><rect x="14" y="14" width="8" height="8" rx="1"/></svg></span>
          <span class="menu-section-title">能力中心</span>
        </div>
      </div>
    </div>

    <!-- 微信消息 section -->
    <div class="menu-section">
      <div class="menu-section-header" @click="weixinExpanded = !weixinExpanded">
        <div class="menu-section-left">
          <span class="menu-section-icon">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none">
              <path d="M9 2C4.58 2 1 5.13 1 9c0 2.38 1.19 4.47 3 5.74V19l3.28-2.05c.57.14 1.13.05 1.72.05 4.42 0 8-3.13 8-7s-3.58-7-8-7Z" stroke="#07C160" stroke-width="1.8" fill="none"/>
              <path d="M23 14.5c0-3.04-3.13-5.5-7-5.5-.46 0-.91.04-1.35.12" stroke="#07C160" stroke-width="1.8" fill="none"/>
            </svg>
          </span>
          <span class="menu-section-title">微信消息</span>
        </div>
        <span class="menu-section-arrow" :class="{ expanded: weixinExpanded }">‹</span>
      </div>

      <div v-show="weixinExpanded" class="menu-section-body">
        <div
          class="session-item weixin-item"
          :class="{ selected: chatStore.sessionKey === 'main' }"
          @click="openWeixinChat"
        >
          <span class="session-bullet weixin">●</span>
          <span class="session-title">微信对话</span>
        </div>
        <div class="weixin-hint">
          <span class="weixin-status-dot" :class="weixinLoggedIn ? 'online' : 'offline'"></span>
          {{ weixinLoggedIn ? '已登录' : '未登录' }}
        </div>
      </div>
    </div>

    <!-- Spacer -->
    <div class="sidebar-spacer"></div>

    <!-- User card + Settings -->
    <div class="sidebar-footer">
      <div class="user-card">
        <div class="user-avatar">李</div>
        <div class="user-info">
          <div class="user-name">
            李玉辰 <span class="user-badge">体验版</span>
          </div>
          <div class="user-points">
            <span class="points-dot"></span>
            可用：500 积分
          </div>
        </div>
        <button class="settings-btn" @click="router.push('/settings')" title="设置">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="var(--text-muted)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>
        </button>
      </div>
    </div>
  </aside>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from "vue";
import { useRouter } from "vue-router";
import { useGatewayStore } from "@/stores/gateway";
import { useChatStore } from "@/stores/chat";
import { useSessionStore } from "@/stores/sessions";

const router = useRouter();
const gateway = useGatewayStore();
const chatStore = useChatStore();
const sessionStore = useSessionStore();

const tasksExpanded = ref(true);
const weixinExpanded = ref(true);
const weixinLoggedIn = ref(false);

// Check WeChat login status on mount
onMounted(async () => {
  try {
    const status = await window.openclaw.plugin.weixin.getStatus();
    weixinLoggedIn.value = status.loggedIn;
  } catch {}
});

// Sessions active in the last 5 minutes or currently streaming are "ACTIVE"
const ACTIVE_THRESHOLD = 5 * 60 * 1000;

const activeSessions = computed(() => {
  const now = Date.now();
  return sessionStore.sortedSessions.filter(
    (s) => chatStore.streaming && chatStore.sessionKey === s.key
      || (now - s.updatedAt < ACTIVE_THRESHOLD)
  );
});

const stoppedSessions = computed(() => {
  const now = Date.now();
  const activeKeys = new Set(activeSessions.value.map((s) => s.key));
  return sessionStore.sortedSessions.filter((s) => !activeKeys.has(s.key));
});

function selectSession(key: string) {
  chatStore.switchSession(key);
  router.push("/chat");
}

function createNewTask() {
  chatStore.newSession();
  router.push("/chat");
}

function deleteSession(key: string) {
  chatStore.deleteSession(key);
}

function openWeixinChat() {
  // WeChat messages are routed to the main agent session
  chatStore.switchSession("main");
  router.push("/chat");
}
</script>

<style scoped>
.sidebar {
  width: var(--sidebar-width);
  min-width: var(--sidebar-width);
  height: 100vh;
  background: var(--bg-secondary);
  border-right: 1px solid var(--border-light);
  display: flex;
  flex-direction: column;
  user-select: none;
  overflow: hidden;
}

/* ── Brand ── */
.sidebar-brand {
  display: flex;
  align-items: center;
  gap: 11px;
  padding: 24px 22px 10px;
}

.brand-logo {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  background: linear-gradient(135deg, #2563eb, #4f8ef7);
  display: grid;
  place-items: center;
  font-size: 17px;
  color: #fff;
  flex-shrink: 0;
  box-shadow: 0 2px 8px rgba(37, 99, 235, 0.25);
}

.brand-name {
  font-size: 18px;
  font-weight: 700;
  color: var(--text-primary);
  letter-spacing: -0.04em;
}

.sidebar-label {
  padding: 20px 22px 10px;
  font-size: 10px;
  color: var(--text-muted);
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.08em;
}

/* ── Menu section ── */
.menu-section {
  margin: 0 14px;
}

.menu-section.disabled {
  opacity: 0.4;
  pointer-events: none;
}

.menu-section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 10px;
  cursor: pointer;
  border-radius: 10px;
  transition: background 0.15s;
}

.menu-section-header:hover:not(.disabled) {
  background: var(--bg-tertiary);
}

.menu-section-header.disabled {
  cursor: default;
}

.menu-section-left {
  display: flex;
  align-items: center;
  gap: 9px;
}

.menu-section-icon {
  width: 22px;
  height: 16px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.menu-section-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
  letter-spacing: -0.01em;
}

.menu-section-arrow {
  font-size: 14px;
  color: var(--text-muted);
  transition: transform 0.2s;
  transform: rotate(-90deg);
}

.menu-section-arrow.expanded {
  transform: rotate(-270deg);
}

/* ── Menu section body ── */
.menu-section-body {
  padding: 2px 4px 10px;
}

/* ── New task button ── */
.new-task-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  width: 100%;
  padding: 11px 14px;
  margin-bottom: 10px;
  background: var(--bg-tertiary);
  color: var(--accent);
  border: 1.5px dashed var(--border);
  border-radius: 10px;
  font-size: 13px;
  font-weight: 600;
  letter-spacing: -0.01em;
  cursor: pointer;
  transition: all 0.15s;
  font-family: inherit;
}

.new-task-btn:hover {
  background: var(--accent-subtle);
  border-color: var(--accent);
}

.new-task-icon {
  font-size: 16px;
  font-weight: 700;
  line-height: 1;
}

/* ── Session groups ── */
.session-group {
  margin-bottom: 6px;
}

.session-group-header {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 10px 5px;
  font-size: 10px;
  font-weight: 700;
  color: var(--text-muted);
  text-transform: uppercase;
  letter-spacing: 0.08em;
}

.session-group-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  flex-shrink: 0;
}

.session-group-dot.active {
  background: var(--accent);
}

.session-group-dot.stopped {
  background: var(--text-muted);
}

.session-group-count {
  background: var(--accent);
  color: #fff;
  font-size: 10px;
  font-weight: 700;
  padding: 1px 7px;
  border-radius: 10px;
  min-width: 18px;
  text-align: center;
  line-height: 1.4;
}

/* ── Session item ── */
.session-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 9px 11px;
  cursor: pointer;
  border-radius: 9px;
  transition: background 0.15s;
  font-size: 13px;
  font-weight: 450;
  color: var(--text-secondary);
  letter-spacing: -0.005em;
}

.session-item:hover {
  background: var(--bg-tertiary);
  color: var(--text-primary);
}

.session-item.selected {
  background: var(--accent-subtle);
  color: var(--accent);
  font-weight: 500;
}

.session-bullet {
  font-size: 8px;
  flex-shrink: 0;
  width: 14px;
  text-align: center;
}

.session-bullet.active {
  color: var(--accent);
}

.session-bullet.stopped {
  color: var(--text-muted);
}

.session-title {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.session-delete {
  display: none;
  padding: 0 4px;
  border: none;
  background: transparent;
  color: var(--text-muted);
  font-size: 15px;
  cursor: pointer;
  border-radius: 4px;
  line-height: 1;
  flex-shrink: 0;
}

.session-delete:hover {
  color: var(--danger);
  background: var(--bg-tertiary);
}

.session-item:hover .session-delete {
  display: block;
}

.empty-hint {
  padding: 24px 10px;
  text-align: center;
  color: var(--text-muted);
  font-size: 12px;
  line-height: 1.7;
}

/* ── Spacer ── */
.sidebar-spacer {
  flex: 1;
}

/* ── Footer: User card ── */
.sidebar-footer {
  border-top: 1px solid var(--border-light);
  padding: 14px;
}

.user-card {
  display: flex;
  align-items: center;
  gap: 11px;
  padding: 12px;
  background: var(--bg-tertiary);
  border-radius: 14px;
}

.user-avatar {
  width: 38px;
  height: 38px;
  border-radius: 50%;
  background: linear-gradient(135deg, #2563eb, #60a5fa);
  color: #fff;
  display: grid;
  place-items: center;
  font-size: 14px;
  font-weight: 700;
  flex-shrink: 0;
  box-shadow: 0 2px 6px rgba(37, 99, 235, 0.2);
}

.user-info {
  flex: 1;
  min-width: 0;
}

.user-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary);
  display: flex;
  align-items: center;
  gap: 6px;
  letter-spacing: -0.01em;
}

.user-badge {
  font-size: 10px;
  font-weight: 500;
  color: var(--accent);
  background: var(--accent-subtle);
  padding: 2px 7px;
  border-radius: 6px;
}

.user-points {
  font-size: 11px;
  color: var(--success);
  margin-top: 3px;
  display: flex;
  align-items: center;
  gap: 4px;
}

.points-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--success);
}

.settings-btn {
  padding: 7px;
  border: none;
  background: transparent;
  cursor: pointer;
  border-radius: 8px;
  font-size: 16px;
  color: var(--text-muted);
  transition: background 0.15s, color 0.15s;
  flex-shrink: 0;
  line-height: 1;
}

.settings-btn:hover {
  background: var(--bg-secondary);
  color: var(--text-secondary);
}

/* ── WeChat section ── */
.session-bullet.weixin {
  color: #07C160;
}

.weixin-item.selected {
  background: rgba(7, 193, 96, 0.08);
}

.weixin-hint {
  display: flex;
  align-items: center;
  gap: 5px;
  padding: 2px 10px 6px 28px;
  font-size: 11px;
  color: var(--text-muted);
}

.weixin-status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
}

.weixin-status-dot.online {
  background: #07C160;
}

.weixin-status-dot.offline {
  background: var(--text-muted);
}
</style>
