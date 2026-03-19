<template>
  <aside class="sidebar">
    <!-- Brand header -->
    <div class="sidebar-brand">
      <div class="brand-logo">⚡</div>
      <span class="brand-name">MicroClaw</span>
    </div>

    <div class="sidebar-label">功能菜单</div>

    <!-- 我的任务 section -->
    <div class="menu-section">
      <div class="menu-section-header" @click="tasksExpanded = !tasksExpanded">
        <div class="menu-section-left">
          <span class="menu-section-icon">📋</span>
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

    <!-- 能力中心 (placeholder, not clickable) -->
    <div class="menu-section disabled">
      <div class="menu-section-header disabled">
        <div class="menu-section-left">
          <span class="menu-section-icon">🔒</span>
          <span class="menu-section-title">能力中心</span>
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
          ⚙
        </button>
      </div>
    </div>
  </aside>
</template>

<script setup lang="ts">
import { ref, computed } from "vue";
import { useRouter } from "vue-router";
import { useGatewayStore } from "@/stores/gateway";
import { useChatStore } from "@/stores/chat";
import { useSessionStore } from "@/stores/sessions";

const router = useRouter();
const gateway = useGatewayStore();
const chatStore = useChatStore();
const sessionStore = useSessionStore();

const tasksExpanded = ref(true);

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
</script>

<style scoped>
.sidebar {
  width: var(--sidebar-width);
  min-width: var(--sidebar-width);
  height: 100vh;
  background: var(--bg-secondary);
  border-right: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  user-select: none;
  overflow: hidden;
}

/* ── Brand ── */
.sidebar-brand {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 20px 20px 8px;
}

.brand-logo {
  width: 32px;
  height: 32px;
  border-radius: 8px;
  background: linear-gradient(135deg, #2563eb, #3b82f6);
  display: grid;
  place-items: center;
  font-size: 16px;
  color: #fff;
  flex-shrink: 0;
}

.brand-name {
  font-size: 17px;
  font-weight: 700;
  color: var(--text-primary);
  letter-spacing: -0.02em;
}

.sidebar-label {
  padding: 16px 20px 8px;
  font-size: 12px;
  color: var(--text-muted);
  font-weight: 500;
}

/* ── Menu section ── */
.menu-section {
  margin: 0 12px;
}

.menu-section.disabled {
  opacity: 0.45;
  pointer-events: none;
}

.menu-section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 8px;
  cursor: pointer;
  border-radius: 8px;
  transition: background 0.12s;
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
  gap: 8px;
}

.menu-section-icon {
  font-size: 16px;
  width: 22px;
  text-align: center;
  flex-shrink: 0;
}

.menu-section-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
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
  padding: 0 4px 8px;
}

/* ── New task button ── */
.new-task-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  width: 100%;
  padding: 10px 12px;
  margin-bottom: 8px;
  background: var(--accent-subtle);
  color: var(--accent);
  border: 1px dashed var(--accent);
  border-radius: 8px;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.15s;
  font-family: inherit;
}

.new-task-btn:hover {
  background: var(--accent-light);
}

.new-task-icon {
  font-size: 16px;
  font-weight: 700;
  line-height: 1;
}

/* ── Session groups ── */
.session-group {
  margin-bottom: 4px;
}

.session-group-header {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 8px 4px;
  font-size: 11px;
  font-weight: 600;
  color: var(--text-muted);
  text-transform: uppercase;
  letter-spacing: 0.04em;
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
  padding: 1px 6px;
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
  padding: 8px 10px;
  cursor: pointer;
  border-radius: 6px;
  transition: background 0.12s;
  font-size: 13px;
  color: var(--text-secondary);
}

.session-item:hover {
  background: var(--bg-tertiary);
  color: var(--text-primary);
}

.session-item.selected {
  background: var(--accent-subtle);
  color: var(--accent);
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
  padding: 20px 8px;
  text-align: center;
  color: var(--text-muted);
  font-size: 12px;
  line-height: 1.6;
}

/* ── Spacer ── */
.sidebar-spacer {
  flex: 1;
}

/* ── Footer: User card ── */
.sidebar-footer {
  border-top: 1px solid var(--border);
  padding: 12px;
}

.user-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px;
  background: var(--bg-primary);
  border-radius: 10px;
}

.user-avatar {
  width: 36px;
  height: 36px;
  border-radius: 50%;
  background: linear-gradient(135deg, #f59e0b, #f97316);
  color: #fff;
  display: grid;
  place-items: center;
  font-size: 14px;
  font-weight: 700;
  flex-shrink: 0;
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
}

.user-badge {
  font-size: 10px;
  font-weight: 500;
  color: var(--text-muted);
  background: var(--bg-tertiary);
  padding: 1px 6px;
  border-radius: 4px;
}

.user-points {
  font-size: 11px;
  color: var(--success);
  margin-top: 2px;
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
  padding: 6px;
  border: none;
  background: transparent;
  cursor: pointer;
  border-radius: 6px;
  font-size: 16px;
  color: var(--text-muted);
  transition: background 0.12s, color 0.12s;
  flex-shrink: 0;
  line-height: 1;
}

.settings-btn:hover {
  background: var(--bg-tertiary);
  color: var(--text-secondary);
}
</style>
