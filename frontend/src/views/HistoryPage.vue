<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { ApiError } from "../api/client";
import { deleteInterview, finishInterview, listInterviews } from "../api/interview";
import { useScenesStore } from "../stores/scenes";
import type { InterviewSummaryOut } from "../types/interview";

const router = useRouter();
const scenesStore = useScenesStore();

const items = ref<InterviewSummaryOut[]>([]);
const loading = ref(true);
const refreshing = ref(false);
const errorText = ref("");
const busyId = ref<number | null>(null);
const confirmDeleteId = ref<number | null>(null);

async function load(background = false) {
  if (background) refreshing.value = true;
  else loading.value = true;
  errorText.value = "";
  try {
    await scenesStore.ensureLoaded();
    items.value = await listInterviews(50, 0);
  } catch (e) {
    errorText.value = e instanceof ApiError ? e.message : "历史记录加载失败";
  } finally {
    loading.value = false;
    refreshing.value = false;
  }
}

onMounted(() => void load(false));

function fmtDate(iso: string): string {
  if (!iso) return "";
  return iso.slice(0, 16).replace("T", " ");
}

function resume(id: number) {
  void router.push({ path: "/interview", query: { resume: String(id) } });
}

function openReport(id: number) {
  void router.push(`/report/${id}`);
}

async function generateReport(id: number) {
  if (busyId.value !== null) return;
  busyId.value = id;
  errorText.value = "";
  try {
    await finishInterview(id);
    await router.push(`/report/${id}`);
  } catch (e) {
    errorText.value = e instanceof ApiError ? e.message : "生成复盘失败，请稍后重试";
  } finally {
    busyId.value = null;
  }
}

async function confirmRemove(id: number) {
  if (busyId.value !== null) return;
  busyId.value = id;
  errorText.value = "";
  try {
    await deleteInterview(id);
    items.value = items.value.filter((it) => it.id !== id);
    confirmDeleteId.value = null;
  } catch (e) {
    errorText.value = e instanceof ApiError ? e.message : "删除失败，请稍后重试";
  } finally {
    busyId.value = null;
  }
}
</script>

<template>
  <div class="hist-page">
    <div class="card hist-head">
      <div>
        <span class="badge-pill">ARCHIVE</span>
        <h1>历史面试记录</h1>
        <p class="sub">仅展示当前登录账号下的面试场次，支持断点续面、提前出复盘或清理记录</p>
      </div>
      <div class="head-actions">
        <button class="btn btn-ghost btn-sm" :disabled="loading || refreshing" @click="load(true)">
          {{ refreshing ? "刷新中…" : "刷新" }}
        </button>
        <button class="btn btn-primary btn-sm" @click="router.push('/interview')">新建面试</button>
      </div>
    </div>

    <p v-if="errorText" class="err-banner">{{ errorText }}</p>

    <div v-if="loading" class="card empty">正在加载历史记录…</div>

    <div v-else-if="!items.length" class="card empty">
      <div class="empty-icon" aria-hidden="true">💬</div>
      <p>还没有面试记录，完成一场模拟面试后即可在此回看</p>
      <button class="btn btn-primary btn-sm" @click="router.push('/interview')">开始第一场面试</button>
    </div>

    <div v-else class="hist-list">
      <div v-for="it in items" :key="it.id" class="card hist-card">
        <span class="status-bar" :class="it.status" />

        <div class="hc-main">
          <div class="hc-top">
            <span class="hc-topic">{{ it.topic }}</span>
            <span class="pill" :class="it.status">
              {{ it.status === "ongoing" ? "进行中" : "已完成" }}
            </span>
            <span class="round-tag">{{ scenesStore.roundLabel(it.scene, it.current_round) }}</span>
            <span v-if="it.scene !== 'job'" class="scene-purple">
              {{ scenesStore.sceneOf(it.scene).short }}
            </span>
          </div>

          <div class="hc-meta">
            <span>强度：{{ scenesStore.difficultyLabel(it.difficulty) }}</span>
            <span>·</span>
            <span>创建于 {{ fmtDate(it.created_at) }}</span>
            <span class="id-mono">#{{ it.id }}</span>
          </div>

          <p v-if="it.evaluation" class="hc-eval">{{ it.evaluation }}</p>
        </div>

        <div class="hc-actions">
          <template v-if="confirmDeleteId === it.id">
            <span class="confirm-tip">确定删除？</span>
            <button
              class="btn btn-danger-ghost btn-sm"
              :disabled="busyId === it.id"
              @click="confirmRemove(it.id)"
            >
              {{ busyId === it.id ? "删除中…" : "确认" }}
            </button>
            <button class="btn btn-ghost btn-sm" :disabled="busyId === it.id" @click="confirmDeleteId = null">
              取消
            </button>
          </template>
          <template v-else>
            <button v-if="it.status === 'ongoing'" class="btn btn-primary btn-sm" @click="resume(it.id)">
              继续面试
            </button>
            <button
              v-if="it.status === 'ongoing'"
              class="btn btn-ghost btn-sm"
              :disabled="busyId === it.id"
              @click="generateReport(it.id)"
            >
              {{ busyId === it.id ? "生成中…" : "生成复盘" }}
            </button>
            <button
              v-if="it.status === 'completed' && it.has_report"
              class="btn btn-primary btn-sm"
              @click="openReport(it.id)"
            >
              复盘报告
            </button>
            <button v-if="it.status === 'completed'" class="btn btn-ghost btn-sm" @click="resume(it.id)">
              查看对话
            </button>
            <button class="btn btn-danger-ghost btn-sm" @click="confirmDeleteId = it.id">
              删除
            </button>
          </template>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.hist-page {
  max-width: 1120px;
  margin: 0 auto;
  padding: 24px 20px 36px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.hist-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
}
.hist-head h1 { margin: 10px 0 4px; font-size: 22px; font-weight: 900; color: var(--ink); }
.sub { margin: 0; font-size: 12px; color: var(--text-3); }
.head-actions { display: flex; gap: 8px; }
.btn-sm { padding: 8px 16px; font-size: 12px; }

.err-banner {
  margin: 0;
  border-radius: 12px;
  background: #fff1ec;
  padding: 10px 14px;
  font-size: 13px;
  color: var(--danger);
}

.empty {
  text-align: center;
  padding: 48px 20px;
  color: var(--text-2);
}
.empty-icon {
  width: 54px;
  height: 54px;
  margin: 0 auto 12px;
  border-radius: 16px;
  background: var(--primary-soft);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 24px;
}
.empty p { margin: 0 0 16px; font-size: 14px; }

.hist-list { display: flex; flex-direction: column; gap: 12px; }
.hist-card {
  padding: 18px 20px;
  display: flex;
  align-items: center;
  gap: 16px;
  transition: transform 0.18s ease, box-shadow 0.18s ease;
}
.hist-card:hover {
  transform: translateY(-2px);
  box-shadow: var(--shadow);
}

.status-bar {
  width: 6px;
  height: 48px;
  border-radius: 999px;
  background-image: var(--brand-grad);
  flex-shrink: 0;
}
.status-bar.completed { background: var(--ok); }

.hc-main { flex: 1; min-width: 0; }
.hc-top { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.hc-topic { font-size: 16px; font-weight: 800; color: var(--ink); }

.pill {
  font-size: 10px;
  font-weight: 700;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--primary-soft);
  color: var(--primary-dark);
}
.pill.completed { background: var(--teal-soft); color: var(--ok); }

.round-tag {
  font-size: 10px;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--paper);
  color: var(--text-2);
}
.scene-purple {
  font-size: 10px;
  font-weight: 700;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--purple-soft);
  color: var(--purple);
}

.hc-meta {
  margin-top: 6px;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  font-size: 11px;
  color: var(--text-3);
}
.id-mono { font-family: ui-monospace, monospace; color: var(--text-4); }

.hc-eval {
  margin: 8px 0 0;
  padding: 8px 12px;
  border-radius: 10px;
  background: var(--surface-warm);
  border: 1px solid var(--border);
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-2);
}

.hc-actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; flex-shrink: 0; }
.confirm-tip { font-size: 12px; font-weight: 700; color: var(--danger); }

@media (max-width: 720px) {
  .hist-card { flex-direction: column; align-items: stretch; }
  .status-bar { width: 100%; height: 4px; }
  .hc-actions { justify-content: flex-end; }
}
</style>
