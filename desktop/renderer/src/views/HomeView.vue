<template>
  <div class="home-view">
    <!-- Main scrollable content -->
    <div class="home-content">
      <!-- Daily recommended task card -->
      <div class="recommend-card">
        <div class="recommend-header">
          <span class="recommend-badge">● DAILY RECOMMENDED TASK</span>
          <div class="recommend-actions">
            <button class="deploy-btn" @click="handleDeploy">一键部署</button>
            <span class="bonus-tag">首次部署 +100 积分</span>
          </div>
        </div>

        <h1 class="recommend-title">会议资料自动整理</h1>
        <p class="recommend-desc">
          自动汇总与指定会议相关的文件、链接、聊天记录与笔记。MicroClaw
          将在后台无感去重归档，并一键生成可分享的高质量会议资料包。
        </p>

        <div class="recommend-filters">
          <div class="filter-item">
            <span class="filter-label">来源归档：</span>
            <el-select v-model="sourceFilter" size="small" style="width: 160px">
              <el-option label="全部关联应用" value="all" />
              <el-option label="微信" value="wechat" />
              <el-option label="Teams" value="teams" />
              <el-option label="飞书" value="feishu" />
            </el-select>
          </div>
          <div class="filter-item">
            <span class="filter-label">脱敏级别：</span>
            <el-select v-model="sensitivityFilter" size="small" style="width: 160px">
              <el-option label="标准脱敏 (默认)" value="standard" />
              <el-option label="严格脱敏" value="strict" />
              <el-option label="不脱敏" value="none" />
            </el-select>
          </div>
        </div>
      </div>

      <!-- Explore skills card -->
      <div class="explore-card">
        <div class="explore-left">
          <div class="explore-icon"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/><polyline points="3.27 6.96 12 12.01 20.73 6.96"/><line x1="12" y1="22.08" x2="12" y2="12"/></svg></div>
          <div class="explore-text">
            <div class="explore-title">探索发现更多任务与技能</div>
            <div class="explore-desc">加载电商选品情报、自动周报等模块，释放自动化生产力。</div>
          </div>
        </div>
        <div class="explore-right">
          <div class="explore-thumbnails">
            <div class="thumb" v-for="i in 4" :key="i"></div>
            <div class="thumb-more">+42</div>
          </div>
        </div>
      </div>

      <!-- Prompt hint -->
      <div class="prompt-hint">
        需要 MicroClaw 为您处理什么工作？
      </div>
    </div>

    <!-- Compose area at bottom -->
    <div class="home-compose">
      <div class="compose-wrapper">
        <input
          ref="inputRef"
          v-model="inputText"
          class="compose-input"
          placeholder="键入指令执行任务，或通过自然语言开启交互..."
          @keydown.enter.exact.prevent="handleSend"
        />
        <button
          class="compose-send"
          :class="{ active: inputText.trim() }"
          @click="handleSend"
          :disabled="!inputText.trim()"
        >
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M22 2L11 13" /><path d="M22 2L15 22L11 13L2 9L22 2Z" />
          </svg>
        </button>
      </div>
      <div class="compose-footer">
        MicroClaw 已接入端到端加密防护。按 Enter 发送指令。
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from "vue";
import { useRouter } from "vue-router";
import { useChatStore } from "@/stores/chat";

const router = useRouter();
const chatStore = useChatStore();

const inputText = ref("");
const sourceFilter = ref("all");
const sensitivityFilter = ref("standard");
const inputRef = ref<HTMLInputElement>();

function handleDeploy() {
  const sourceLabel: Record<string, string> = {
    all: "全部关联应用",
    wechat: "微信",
    teams: "Teams",
    feishu: "飞书",
  };
  const sensitivityLabel: Record<string, string> = {
    standard: "标准脱敏",
    strict: "严格脱敏",
    none: "不脱敏",
  };
  const src = sourceLabel[sourceFilter.value] || sourceFilter.value;
  const sens = sensitivityLabel[sensitivityFilter.value] || sensitivityFilter.value;

  const prompt = [
    `请帮我自动整理以下会议的相关资料：`,
    ``,
    `会议名称：【在此填写会议名称】`,
    `会议日期：【在此填写日期，如 2026-03-21】`,
    `参与人员：【在此填写主要参与人，用逗号分隔】`,
    ``,
    `整理要求：`,
    `- 来源范围：${src}`,
    `- 脱敏级别：${sens}`,
    `- 请汇总与该会议相关的文件、链接、聊天记录与笔记`,
    `- 自动去重归档，生成可分享的会议资料包`,
    ``,
    `补充说明：【如有额外需求可在此补充，否则删除本行】`,
  ].join("\n");

  chatStore.newSession();
  chatStore.pendingPrompt = prompt;
  router.push("/chat");
}

async function handleSend() {
  const text = inputText.value.trim();
  if (!text) return;
  inputText.value = "";
  chatStore.newSession();
  await router.push("/chat");
  // Send message after navigating to chat
  setTimeout(() => chatStore.sendMessage(text), 100);
}
</script>

<style scoped>
.home-view {
  height: 100%;
  display: flex;
  flex-direction: column;
  background: var(--bg-primary);
  overflow: hidden;
}

.home-content {
  flex: 1;
  overflow-y: auto;
  padding: 32px 40px;
  display: flex;
  flex-direction: column;
  gap: 20px;
}

/* ── Recommend card ── */
.recommend-card {
  background: var(--bg-secondary);
  border-radius: var(--card-radius);
  box-shadow: var(--card-shadow);
  padding: 28px 32px;
}

.recommend-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}

.recommend-badge {
  font-size: 11px;
  font-weight: 700;
  color: var(--accent);
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.recommend-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}

.deploy-btn {
  padding: 10px 28px;
  background: var(--accent);
  color: #fff;
  border: none;
  border-radius: 10px;
  font-size: 14px;
  font-weight: 700;
  cursor: pointer;
  transition: background 0.15s, transform 0.1s;
  font-family: inherit;
  letter-spacing: -0.01em;
  box-shadow: 0 2px 8px rgba(37, 99, 235, 0.25);
}

.deploy-btn:hover {
  background: var(--accent-hover);
  transform: translateY(-1px);
}

.bonus-tag {
  font-size: 11px;
  color: var(--accent);
  background: var(--accent-subtle);
  padding: 5px 12px;
  border-radius: 8px;
  font-weight: 700;
  white-space: nowrap;
  letter-spacing: -0.01em;
}

.recommend-title {
  font-size: 28px;
  font-weight: 700;
  color: var(--text-primary);
  margin-bottom: 10px;
  letter-spacing: -0.04em;
  line-height: 1.2;
}

.recommend-desc {
  font-size: 14px;
  color: var(--text-secondary);
  line-height: 1.75;
  margin-bottom: 20px;
  max-width: 640px;
  font-weight: 400;
}

.recommend-filters {
  display: flex;
  gap: 24px;
  align-items: center;
}

.filter-item {
  display: flex;
  align-items: center;
  gap: 8px;
}

.filter-label {
  font-size: 13px;
  color: var(--text-secondary);
  white-space: nowrap;
}

/* ── Explore card ── */
.explore-card {
  background: var(--bg-secondary);
  border-radius: var(--card-radius);
  box-shadow: var(--card-shadow);
  padding: 20px 28px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  cursor: default;
  transition: box-shadow 0.2s;
}

.explore-card:hover {
  box-shadow: var(--card-shadow-hover);
}

.explore-left {
  display: flex;
  align-items: center;
  gap: 14px;
}

.explore-icon {
  width: 42px;
  height: 42px;
  border-radius: 10px;
  background: var(--accent-subtle);
  display: grid;
  place-items: center;
  font-size: 20px;
  flex-shrink: 0;
}

.explore-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--text-primary);
  margin-bottom: 2px;
}

.explore-desc {
  font-size: 12px;
  color: var(--text-muted);
}

.explore-right {
  flex-shrink: 0;
}

.explore-thumbnails {
  display: flex;
  align-items: center;
  gap: 6px;
}

.thumb {
  width: 40px;
  height: 40px;
  border-radius: 8px;
  background: var(--bg-tertiary);
}

.thumb-more {
  width: 40px;
  height: 40px;
  border-radius: 8px;
  background: var(--accent-subtle);
  color: var(--accent);
  display: grid;
  place-items: center;
  font-size: 11px;
  font-weight: 700;
}

/* ── Prompt hint ── */
.prompt-hint {
  text-align: center;
  font-size: 13px;
  color: var(--text-muted);
  padding: 8px 0;
  margin-top: auto;
}

/* ── Compose bar ── */
.home-compose {
  flex-shrink: 0;
  padding: 0 40px 20px;
}

.compose-wrapper {
  display: flex;
  align-items: center;
  background: var(--bg-secondary);
  border: 1px solid var(--border);
  border-radius: 24px;
  padding: 4px 4px 4px 20px;
  box-shadow: var(--card-shadow);
  transition: border-color 0.15s, box-shadow 0.15s;
}

.compose-wrapper:focus-within {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-subtle);
}

.compose-input {
  flex: 1;
  border: none;
  outline: none;
  background: transparent;
  font-size: 14px;
  color: var(--text-primary);
  font-family: inherit;
  padding: 10px 0;
}

.compose-input::placeholder {
  color: var(--text-muted);
}

.compose-send {
  width: 40px;
  height: 40px;
  border-radius: 50%;
  border: none;
  background: var(--bg-tertiary);
  color: var(--text-muted);
  display: grid;
  place-items: center;
  cursor: pointer;
  transition: background 0.15s, color 0.15s;
  flex-shrink: 0;
}

.compose-send.active {
  background: var(--accent);
  color: #fff;
}

.compose-send:hover:not(:disabled) {
  background: var(--accent);
  color: #fff;
}

.compose-send:disabled {
  cursor: not-allowed;
}

.compose-footer {
  text-align: center;
  font-size: 11px;
  color: var(--text-muted);
  margin-top: 10px;
}
</style>
