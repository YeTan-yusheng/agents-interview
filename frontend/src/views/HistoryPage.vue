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
const errorText = ref("");
const busyId = ref<number | null>(null);
const confirmDeleteId = ref<number | null>(null);

async function load() {
  loading.value = true;
  errorText.value = "";
  try {
    await scenesStore.ensureLoaded();
    items.value = await listInterviews(50, 0);
  } catch (e) {
    errorText.value = e instanceof ApiError ? e.message : "历史记录加载失败";
  } finally {
    loading.value = false;
  }
}

onMounted(load);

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
    <div class="hist-head">
      <div>
        <h1>历史面试记录</h1>
        <p class="sub">仅展示当前登录账号下的面试场次，支持断点续面、提前出复盘或清理记录</p>
      </div>
      <button class="btn btn-primary" @click="router.push('/interview')">开新面试</button>
    </div>

    <p v-if="errorText" class="err">{{ errorText }}</p>

    <div v-if="loading" class="card empty">正在加载历史记录…</div>

    <div v-else-if="!items.length" class="card empty">
      <p>还没有面试记录</p>
      <button class="btn btn-primary" @click="router.push('/interview')">开始第一场面试</button>
    </div>

    <div v-else class="hist-list">
      <div v-for="it in items" :key="it.id" class="card hist-card">
        <div class="hc-top">
          <div class="hc-title">
            <span class="scene-badge">{{ scenesStore.sceneOf(it.scene).short }}</span>
            <span class="hc-topic">{{ it.topic }}</span>
          </div>
          <span class="pill" :class="it.status">
            {{ it.status === "ongoing" ? "进行中" : "已完成" }}
          </span>
        </div>

        <div class="hc-meta">
          <span>当前轮次：{{ scenesStore.roundLabel(it.scene, it.current_round) }}</span>
          <span>强度：{{ scenesStore.difficultyLabel(it.difficulty) }}</span>
          <span>创建时间：{{ fmtDate(it.created_at) }}</span>
        </div>

        <p v-if="it.evaluation" class="hc-eval">{{ it.evaluation }}</p>

        <div class="hc-actions">
          <template v-if="confirmDeleteId === it.id">
            <span class="confirm-tip">确定永久删除该场面试及复盘记录吗？</span>
            <button
              class="btn btn-danger-ghost"
              :disabled="busyId === it.id"
              @click="confirmRemove(it.id)"
            >
              {{ busyId === it.id ? "删除中…" : "确认删除" }}
            </button>
            <button class="btn btn-ghost" :disabled="busyId === it.id" @click="confirmDeleteId = null">
              取消
            </button>
          </template>
          <template v-else>
            <button v-if="it.status === 'ongoing'" class="btn btn-primary" @click="resume(it.id)">
              继续面试
            </button>
            <button
              v-if="it.status === 'ongoing'"
              class="btn btn-ghost"
              :disabled="busyId === it.id"
              @click="generateReport(it.id)"
            >
              {{ busyId === it.id ? "生成中…" : "生成复盘" }}
            </button>
            <button
              v-if="it.status === 'completed' && it.has_report"
              class="btn btn-primary"
              @click="openReport(it.id)"
            >
              查看复盘报告
            </button>
            <button v-if="it.status === 'completed'" class="btn btn-ghost" @click="resume(it.id)">
              回看对话
            </button>
            <button class="btn btn-danger-ghost" @click="confirmDeleteId = it.id">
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
  max-width: 920px;
  margin: 0 auto;
  padding: 24px 16px 40px;
}
.hist-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 18px;
}
.hist-head h1 { font-size: 22px; margin: 0 0 4px; }
.sub { color: var(--text-2); font-size: 13px; margin: 0; }
.empty { text-align: center; padding: 36px 20px; color: var(--text-2); }
.empty p { margin: 0 0 14px; }
.hist-list { display: flex; flex-direction: column; gap: 14px; }
.hist-card { padding: 18px 20px; }
.hc-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
}
.hc-title { display: flex; align-items: center; gap: 8px; min-width: 0; }
.hc-topic { font-size: 16px; font-weight: 600; }
.scene-badge {
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 6px;
  background: var(--primary-soft);
  color: var(--primary);
  white-space: nowrap;
}
.pill {
  font-size: 12px;
  padding: 2px 10px;
  border-radius: 999px;
  background: var(--primary-soft);
  color: var(--primary);
  white-space: nowrap;
}
.pill.completed { background: var(--primary-soft-solid); color: var(--text-2); }
.hc-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 18px;
  font-size: 13px;
  color: var(--text-2);
  margin-bottom: 10px;
}
.hc-eval {
  font-size: 13px;
  line-height: 1.6;
  color: var(--text);
  margin: 0 0 12px;
  padding: 8px 12px;
  border-radius: var(--radius-sm);
  background: var(--primary-soft-solid);
}
.hc-actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.hc-actions .btn { padding: 7px 14px; font-size: 13px; }
.confirm-tip { font-size: 13px; color: var(--danger); margin-right: 4px; }
</style>
