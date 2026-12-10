<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ApiError } from "../api/client";
import { fetchInterviewReport } from "../api/interview";
import ScoreRadar from "../components/ScoreRadar.vue";
import { useScenesStore } from "../stores/scenes";
import type { ReviewReportOut } from "../types/interview";
import { renderMarkdown, reportFileName } from "../utils/markdown";

const route = useRoute();
const router = useRouter();
const scenesStore = useScenesStore();

const report = ref<ReviewReportOut | null>(null);
const loading = ref(true);
const errorText = ref("");
const roundFilter = ref("all");
const mdTab = ref<"render" | "raw">("render");
const copied = ref(false);
const expandedSet = ref<Record<number, boolean>>({});
const checkedPlan = ref<Record<number, boolean>>({});

const interviewId = computed(() => Number(route.params.id));
const planStorageKey = computed(() => `report.plan.${interviewId.value}`);

function loadChecked() {
  try {
    const raw = localStorage.getItem(planStorageKey.value);
    checkedPlan.value = raw ? (JSON.parse(raw) as Record<number, boolean>) : {};
  } catch {
    checkedPlan.value = {};
  }
}

function togglePlan(idx: number) {
  checkedPlan.value = { ...checkedPlan.value, [idx]: !checkedPlan.value[idx] };
  try {
    localStorage.setItem(planStorageKey.value, JSON.stringify(checkedPlan.value));
  } catch {
    /* 隐私模式忽略 */
  }
}

onMounted(async () => {
  loading.value = true;
  errorText.value = "";
  try {
    await scenesStore.ensureLoaded();
    report.value = await fetchInterviewReport(interviewId.value);
    loadChecked();
  } catch (e) {
    errorText.value = e instanceof ApiError ? e.message : "复盘报告加载失败";
  } finally {
    loading.value = false;
  }
});

const radarDims = computed(() => {
  if (!report.value) return [];
  return Object.entries(report.value.radar || {}).map(([dimension, score]) => ({
    dimension,
    score,
  }));
});

const donut = computed(() => {
  const score = Math.max(0, Math.min(100, Number(report.value?.total_score || 0)));
  const c = 2 * Math.PI * 52;
  const dash = (score / 100) * c;
  return { dash: dash.toFixed(1), rest: (c - dash).toFixed(1) };
});

const doneCount = computed(() => {
  const len = report.value?.improvement_plan?.length || 0;
  let cnt = 0;
  for (let i = 0; i < len; i += 1) {
    if (checkedPlan.value[i]) cnt += 1;
  }
  return cnt;
});

const filteredScores = computed(() => {
  const list = report.value?.question_scores || [];
  if (roundFilter.value === "all") return list;
  return list.filter((q) => q.round === roundFilter.value);
});

const renderedHtml = computed(() => renderMarkdown(report.value?.markdown || ""));

function avgDims(dims: { score: number }[]): number {
  if (!dims.length) return 0;
  return dims.reduce((acc, d) => acc + Number(d.score || 0), 0) / dims.length;
}

function barColor(score: number): string {
  if (score >= 80) return "#0e7c6b";
  if (score >= 60) return "#ff8f4d";
  return "#d94f3d";
}

function toggleExpand(index: number) {
  expandedSet.value = { ...expandedSet.value, [index]: !expandedSet.value[index] };
}

function downloadMd() {
  if (!report.value) return;
  const blob = new Blob([report.value.markdown], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = reportFileName(report.value.company, report.value.generated_at);
  a.click();
  URL.revokeObjectURL(url);
}

async function copyMd() {
  if (!report.value) return;
  try {
    await navigator.clipboard.writeText(report.value.markdown);
    copied.value = true;
    setTimeout(() => {
      copied.value = false;
    }, 1500);
  } catch {
    errorText.value = "剪贴板写入失败，请手动在源码视图复制";
  }
}

function printPdf() {
  mdTab.value = "render";
  setTimeout(() => window.print(), 120);
}
</script>

<template>
  <div class="rep-page">
    <p v-if="errorText" class="err-banner">{{ errorText }}</p>

    <div v-if="loading" class="card empty">正在加载复盘报告…</div>

    <template v-else-if="report">
      <!-- 页头卡片 -->
      <div class="card rep-head">
        <div>
          <div class="head-badges">
            <span class="badge-pill">REVIEW</span>
            <span v-if="report.scene !== 'job'" class="scene-purple">
              {{ scenesStore.sceneOf(report.scene).label }}
            </span>
            <span v-if="report.is_early_exit" class="early-pill">提前结束</span>
          </div>
          <h1>{{ report.company }} · 复盘报告</h1>
          <div class="head-meta">
            <span v-if="report.position && report.position !== '—'">{{ report.position }}</span>
            <span>{{ scenesStore.difficultyLabel(report.difficulty) }}模式</span>
            <span>作答 {{ report.answer_count }} 题</span>
            <span>{{ report.generated_at }}</span>
          </div>
        </div>

        <div class="rep-exports no-print">
          <button class="btn btn-primary btn-sm" @click="downloadMd">下载 Markdown</button>
          <button class="btn btn-ghost btn-sm" @click="copyMd">{{ copied ? "已复制 ✓" : "复制全文" }}</button>
          <button class="btn btn-ghost btn-sm" @click="printPdf">打印 / PDF</button>
          <button class="btn btn-ghost btn-sm" @click="router.push('/history')">返回</button>
        </div>
      </div>

      <!-- 概览：圆环总分 + 雷达 -->
      <section class="card rep-hero">
        <div class="donut-col">
          <div class="donut-box">
            <svg viewBox="0 0 120 120" class="donut-svg">
              <circle cx="60" cy="60" r="52" fill="none" stroke="#f0e7d6" stroke-width="10" />
              <circle
                cx="60"
                cy="60"
                r="52"
                fill="none"
                stroke="#ff6b4a"
                stroke-width="10"
                stroke-linecap="round"
                :stroke-dasharray="`${donut.dash} ${donut.rest}`"
              />
            </svg>
            <div class="donut-center">
              <span class="donut-num">{{ report.total_score.toFixed(1) }}</span>
              <span class="donut-lbl">综合得分 / 100</span>
            </div>
          </div>
          <div v-if="report.highlights.length" class="hl-line ok">
            表现最好 · {{ report.highlights.join("、") }}
          </div>
          <div v-if="report.weaknesses.length" class="hl-line warn">
            最该补 · {{ report.weaknesses.join("、") }}
          </div>
        </div>

        <div class="radar-col">
          <h3>能力雷达</h3>
          <div class="radar-limit">
            <ScoreRadar :dims="radarDims" empty-hint="本场没有产生评分记录" />
          </div>
        </div>
      </section>

      <!-- 逐题明细 -->
      <section v-if="report.question_scores.length" class="card rep-sec">
        <div class="sec-head">
          <h2 class="sec-title">
            <span class="dot-coral" />逐题明细
          </h2>
          <div class="chips no-print">
            <button
              class="filter-chip"
              :class="{ active: roundFilter === 'all' }"
              @click="roundFilter = 'all'"
            >
              全部 · {{ report.question_scores.length }}
            </button>
            <button
              v-for="r in report.rounds_done"
              :key="r"
              class="filter-chip"
              :class="{ active: roundFilter === r }"
              @click="roundFilter = r"
            >
              {{ scenesStore.roundLabel(report.scene, r) }}
            </button>
          </div>
        </div>

        <div class="qs-list">
          <div v-for="qs in filteredScores" :key="qs.index" class="qs-card">
            <div class="qs-top">
              <span class="qs-idx">第 {{ qs.index }} 题</span>
              <span class="qs-round">{{ scenesStore.roundLabel(report.scene, qs.round) }}</span>
              <span class="qs-avg" :style="{ color: barColor(avgDims(qs.dimensions)) }">
                {{ Math.round(avgDims(qs.dimensions)) }}
              </span>
            </div>

            <p class="qs-q">{{ qs.question }}</p>

            <div class="qs-dims">
              <div v-for="d in qs.dimensions" :key="d.dimension" class="dim-row">
                <span class="dim-name">{{ d.dimension }}</span>
                <div class="dim-bar">
                  <div
                    class="dim-fill"
                    :style="{
                      width: `${Math.min(100, Math.max(0, d.score))}%`,
                      backgroundColor: barColor(d.score),
                    }"
                  />
                </div>
                <span class="dim-val" :style="{ color: barColor(d.score) }">{{ Math.round(d.score) }}</span>
              </div>
            </div>

            <p v-if="qs.summary" class="qs-sum-box">{{ qs.summary }}</p>

            <button class="ans-toggle no-print" @click="toggleExpand(qs.index)">
              {{ expandedSet[qs.index] ? "收起我的回答" : "展开我的回答" }}
            </button>
            <p v-if="expandedSet[qs.index]" class="qs-ans selectable">{{ qs.answer }}</p>
          </div>
        </div>
      </section>

      <!-- 30 天改进计划 -->
      <section class="card rep-sec">
        <div class="sec-head">
          <h2 class="sec-title">
            <span class="dot-teal" />30 天改进计划
          </h2>
          <span class="plan-count">
            {{ doneCount }} / {{ report.improvement_plan.length }} 已完成 · 勾选进度记在本机
          </span>
        </div>

        <ul class="plan-list">
          <li
            v-for="(item, idx) in report.improvement_plan"
            :key="idx"
            class="plan-item"
            :class="{ checked: !!checkedPlan[idx] }"
            @click="togglePlan(idx)"
          >
            <span class="plan-box">{{ checkedPlan[idx] ? "✓" : "" }}</span>
            <span class="plan-txt">{{ item }}</span>
          </li>
        </ul>
      </section>

      <!-- 报告全文 -->
      <section class="card rep-full">
        <div class="full-head">
          <h3>报告全文</h3>
          <div class="md-tabs no-print">
            <button class="md-tab" :class="{ active: mdTab === 'render' }" @click="mdTab = 'render'">
              阅读视图
            </button>
            <button class="md-tab" :class="{ active: mdTab === 'raw' }" @click="mdTab = 'raw'">
              Markdown 源码
            </button>
          </div>
        </div>
        <div class="full-body">
          <div v-if="mdTab === 'render'" class="md-body selectable" v-html="renderedHtml" />
          <pre v-else class="md-raw selectable">{{ report.markdown }}</pre>
        </div>
      </section>
    </template>
  </div>
</template>

<style scoped>
.rep-page {
  max-width: 1120px;
  margin: 0 auto;
  padding: 24px 20px 44px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.err-banner {
  margin: 0;
  border-radius: 12px;
  background: #fff1ec;
  padding: 10px 14px;
  font-size: 13px;
  color: var(--danger);
}
.empty { text-align: center; padding: 48px 20px; color: var(--text-3); }

/* 页头 */
.rep-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  flex-wrap: wrap;
}
.head-badges { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.scene-purple {
  border-radius: 999px;
  background: var(--purple-soft);
  color: var(--purple);
  padding: 2px 10px;
  font-size: 11px;
  font-weight: 700;
}
.early-pill {
  border-radius: 999px;
  background: var(--primary-soft);
  color: var(--primary-dark);
  padding: 2px 10px;
  font-size: 11px;
  font-weight: 700;
}
.rep-head h1 { margin: 10px 0 6px; font-size: 22px; font-weight: 900; color: var(--ink); }
.head-meta { display: flex; flex-wrap: wrap; gap: 12px; font-size: 12px; color: var(--text-3); }
.rep-exports { display: flex; flex-wrap: wrap; gap: 8px; }
.btn-sm { padding: 8px 15px; font-size: 12px; }

/* 概览圆环 + 雷达 */
.rep-hero {
  display: grid;
  grid-template-columns: 220px 1fr;
  gap: 28px;
  align-items: center;
}
.donut-col { display: flex; flex-direction: column; align-items: center; text-align: center; }
.donut-box { position: relative; width: 146px; height: 146px; }
.donut-svg { width: 100%; height: 100%; transform: rotate(-90deg); }
.donut-center {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
}
.donut-num { font-size: 30px; font-weight: 900; color: var(--ink); }
.donut-lbl { font-size: 11px; color: var(--text-3); margin-top: 2px; }
.hl-line { margin-top: 10px; font-size: 11px; font-weight: 600; line-height: 1.5; }
.hl-line.ok { color: var(--ok); }
.hl-line.warn { color: var(--danger); margin-top: 4px; }

.radar-col h3 { margin: 0 0 8px; font-size: 14px; font-weight: 800; color: var(--ink); }
.radar-limit { max-width: 380px; }

/* 逐题明细 */
.sec-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 14px;
}
.sec-title { display: flex; align-items: center; gap: 8px; margin: 0; font-size: 15px; font-weight: 800; color: var(--ink); }
.dot-coral { width: 8px; height: 8px; border-radius: 50%; background: var(--brand); }
.dot-teal { width: 8px; height: 8px; border-radius: 50%; background: var(--ok); }

.chips { display: flex; flex-wrap: wrap; gap: 6px; }
.filter-chip {
  border: none;
  border-radius: 999px;
  background: #f3ece0;
  color: #8a7a62;
  padding: 5px 12px;
  font-size: 11px;
  font-weight: 700;
  cursor: pointer;
  transition: background 0.15s, color 0.15s;
}
.filter-chip.active { background: var(--ink); color: #fff; }

.qs-list { display: flex; flex-direction: column; gap: 12px; }
.qs-card {
  border-radius: 14px;
  border: 1px solid var(--border);
  background: var(--surface-warm);
  padding: 14px 18px;
}
.qs-top { display: flex; align-items: center; gap: 8px; }
.qs-idx {
  border-radius: 999px;
  background: #f6e7d5;
  padding: 2px 9px;
  font-size: 10px;
  font-weight: 700;
  color: #a3703f;
}
.qs-round { font-size: 11px; font-weight: 600; color: var(--text-3); }
.qs-avg { margin-left: auto; font-size: 16px; font-weight: 900; }
.qs-q { margin: 8px 0 10px; font-size: 13px; font-weight: 700; line-height: 1.55; color: #3d382f; }

.qs-dims { display: flex; flex-direction: column; gap: 7px; }
.dim-row { display: flex; align-items: center; gap: 10px; font-size: 11px; }
.dim-name { width: 82px; flex-shrink: 0; color: var(--text-2); }
.dim-bar { flex: 1; height: 6px; border-radius: 999px; background: #ede2cf; overflow: hidden; }
.dim-fill { height: 100%; border-radius: 999px; transition: width 0.5s ease; }
.dim-val { width: 26px; text-align: right; font-weight: 800; }

.qs-sum-box {
  margin: 10px 0 0;
  border-radius: 10px;
  background: #fff;
  padding: 8px 12px;
  font-size: 12px;
  line-height: 1.55;
  color: #6b4f2a;
}
.ans-toggle {
  margin-top: 8px;
  border: none;
  background: none;
  padding: 0;
  font-size: 11px;
  font-weight: 700;
  color: var(--primary-dark);
  cursor: pointer;
}
.ans-toggle:hover { text-decoration: underline; }
.qs-ans {
  margin: 8px 0 0;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: #fff;
  padding: 10px 12px;
  font-size: 12px;
  line-height: 1.65;
  color: var(--text-2);
  white-space: pre-wrap;
}

/* 30 天改进计划 */
.plan-count { font-size: 11px; color: var(--text-4); }
.plan-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.plan-item {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  border-radius: 12px;
  border: 1px solid var(--border);
  background: var(--surface-warm);
  padding: 12px 14px;
  font-size: 13px;
  line-height: 1.6;
  color: #5b5348;
  cursor: pointer;
  transition: border-color 0.15s, background 0.15s;
}
.plan-item:hover { border-color: #ffd0bd; }
.plan-item.checked {
  border-color: #d9ece6;
  background: #f4faf8;
  color: var(--text-3);
  text-decoration: line-through;
}
.plan-box {
  margin-top: 2px;
  width: 18px;
  height: 18px;
  border-radius: 6px;
  border: 2px solid #d9cdb6;
  background: #fff;
  color: #fff;
  font-size: 11px;
  font-weight: 800;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.plan-item.checked .plan-box { border-color: var(--ok); background: var(--ok); }

/* 报告全文 */
.rep-full { padding: 0; overflow: hidden; }
.full-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 14px 22px;
  border-bottom: 1px solid var(--border);
}
.full-head h3 { margin: 0; font-size: 14px; font-weight: 800; color: var(--ink); }
.md-tabs {
  display: flex;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--surface-warm);
  padding: 3px;
}
.md-tab {
  border: none;
  background: transparent;
  border-radius: 999px;
  padding: 4px 12px;
  font-size: 11px;
  font-weight: 700;
  color: var(--text-3);
  cursor: pointer;
}
.md-tab.active { background: #fff; color: var(--brand); box-shadow: 0 1px 4px rgba(80, 60, 30, 0.12); }

.full-body { padding: 24px; }
.md-body { font-size: 13px; line-height: 1.75; color: #5b5348; }
.md-body :deep(.md-h1) { font-size: 20px; font-weight: 900; color: var(--ink); margin: 0 0 12px; }
.md-body :deep(.md-h2) {
  font-size: 16px;
  font-weight: 800;
  color: var(--ink);
  margin: 22px 0 10px;
  border-left: 3px solid var(--brand);
  padding-left: 10px;
}
.md-body :deep(.md-h3) { font-size: 14px; font-weight: 800; color: #3d382f; margin: 16px 0 6px; }
.md-body :deep(.md-table-wrap) { overflow-x: auto; margin: 12px 0; }
.md-body :deep(.md-table) { width: 100%; border-collapse: collapse; font-size: 13px; }
.md-body :deep(.md-table th) {
  border-bottom: 2px solid var(--border);
  background: var(--surface-warm);
  padding: 8px 10px;
  text-align: left;
  font-weight: 700;
  color: var(--ink);
}
.md-body :deep(.md-table td) {
  border-bottom: 1px solid #f5efe3;
  padding: 8px 10px;
  color: #5b5348;
}
.md-body :deep(.md-quote) {
  margin: 12px 0;
  border-radius: 0 10px 10px 0;
  border-left: 4px solid #ffd0bd;
  background: #fff7ec;
  padding: 10px 14px;
  font-size: 12px;
  color: #8a5a1e;
}
.md-raw {
  margin: 0;
  max-height: 520px;
  overflow-y: auto;
  border-radius: 14px;
  background: var(--ink);
  padding: 18px;
  font-size: 12px;
  line-height: 1.65;
  color: #e8dfd2;
  white-space: pre-wrap;
}

@media (max-width: 760px) {
  .rep-hero { grid-template-columns: 1fr; }
}
@media print {
  .rep-page { max-width: 100%; padding: 0; }
}
</style>
