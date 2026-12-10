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

const filteredScores = computed(() => {
  const list = report.value?.question_scores || [];
  if (roundFilter.value === "all") return list;
  return list.filter((q) => q.round === roundFilter.value);
});

const renderedHtml = computed(() => renderMarkdown(report.value?.markdown || ""));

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
  window.print();
}
</script>

<template>
  <div class="rep-page">
    <div class="rep-toolbar no-print">
      <button class="btn btn-ghost" @click="router.push('/history')">← 返回历史记录</button>
      <div v-if="report" class="rep-exports">
        <button class="btn btn-ghost" @click="downloadMd">下载 .md</button>
        <button class="btn btn-ghost" @click="copyMd">{{ copied ? "已复制 ✓" : "复制全文" }}</button>
        <button class="btn btn-primary" @click="printPdf">打印 / 存 PDF</button>
      </div>
    </div>

    <p v-if="errorText" class="err">{{ errorText }}</p>

    <div v-if="loading" class="card empty">正在加载复盘报告…</div>

    <template v-else-if="report">
      <!-- 概览与雷达 -->
      <section class="card rep-hero">
        <div class="hero-left">
          <div class="hero-badges">
            <span class="scene-badge">{{ scenesStore.sceneOf(report.scene).label }}</span>
            <span class="pill">{{ scenesStore.difficultyLabel(report.difficulty) }}模式</span>
            <span v-if="report.is_early_exit" class="pill warn">提前结束</span>
          </div>
          <h1>{{ report.company }}</h1>
          <p class="hero-sub">
            {{ report.position && report.position !== "—" ? `${report.position} · ` : "" }}
            作答 {{ report.answer_count }} 题 · 生成于 {{ report.generated_at }}
          </p>

          <div class="score-box">
            <span class="score-num">{{ report.total_score.toFixed(1) }}</span>
            <span class="score-unit">/ 100 综合分</span>
          </div>

          <div v-if="report.highlights.length" class="tag-row">
            <span class="tag-label ok">表现最好：</span>
            <span v-for="h in report.highlights" :key="h" class="tag ok">{{ h }}</span>
          </div>
          <div v-if="report.weaknesses.length" class="tag-row">
            <span class="tag-label warn">重点补强：</span>
            <span v-for="w in report.weaknesses" :key="w" class="tag warn">{{ w }}</span>
          </div>
        </div>

        <div class="hero-right">
          <ScoreRadar :dims="radarDims" />
        </div>
      </section>

      <!-- 逐题明细 -->
      <section v-if="report.question_scores.length" class="card rep-sec">
        <div class="sec-head">
          <h2>逐题评分明细</h2>
          <div class="chips no-print">
            <button
              class="chip"
              :class="{ active: roundFilter === 'all' }"
              @click="roundFilter = 'all'"
            >
              全部 ({{ report.question_scores.length }})
            </button>
            <button
              v-for="r in report.rounds_done"
              :key="r"
              class="chip"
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
              <span class="scene-badge">{{ scenesStore.roundLabel(report.scene, qs.round) }}</span>
              <span class="qs-sum">{{ qs.summary }}</span>
            </div>
            <p class="qs-q">{{ qs.question }}</p>
            <div class="qs-dims">
              <div v-for="d in qs.dimensions" :key="d.dimension" class="dim-row">
                <span class="dim-name">{{ d.dimension }}</span>
                <div class="dim-bar">
                  <div class="dim-fill" :style="{ width: `${Math.min(100, Math.max(0, d.score))}%` }" />
                </div>
                <span class="dim-val">{{ Math.round(d.score) }}</span>
              </div>
            </div>
            <button class="ans-toggle no-print" @click="toggleExpand(qs.index)">
              {{ expandedSet[qs.index] ? "收起我的回答" : "查看我的回答" }}
            </button>
            <p v-if="expandedSet[qs.index]" class="qs-ans">{{ qs.answer }}</p>
          </div>
        </div>
      </section>

      <!-- 30 天改进计划（可勾选打卡） -->
      <section class="card rep-sec">
        <h2>30 天改进计划（点击勾选打卡）</h2>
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

      <!-- Markdown 全文 -->
      <section class="card rep-sec">
        <div class="sec-head">
          <h2>复盘报告全文</h2>
          <div class="chips no-print">
            <button class="chip" :class="{ active: mdTab === 'render' }" @click="mdTab = 'render'">
              阅读视图
            </button>
            <button class="chip" :class="{ active: mdTab === 'raw' }" @click="mdTab = 'raw'">
              Markdown 源码
            </button>
          </div>
        </div>
        <div v-if="mdTab === 'render'" class="md-body" v-html="renderedHtml" />
        <pre v-else class="md-raw">{{ report.markdown }}</pre>
      </section>
    </template>
  </div>
</template>

<style scoped>
.rep-page {
  max-width: 960px;
  margin: 0 auto;
  padding: 20px 16px 48px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.rep-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.rep-exports { display: flex; gap: 8px; flex-wrap: wrap; }
.rep-exports .btn, .rep-toolbar .btn { padding: 7px 14px; font-size: 13px; }
.empty { text-align: center; padding: 36px 20px; color: var(--text-2); }

.rep-hero {
  display: grid;
  grid-template-columns: 1.3fr 1fr;
  gap: 20px;
  align-items: center;
}
.hero-badges { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 10px; }
.rep-hero h1 { font-size: 22px; margin: 0 0 6px; }
.hero-sub { font-size: 13px; color: var(--text-2); margin: 0 0 14px; }
.score-box { display: flex; align-items: baseline; gap: 6px; margin-bottom: 14px; }
.score-num { font-size: 36px; font-weight: 800; color: var(--primary); }
.score-unit { font-size: 13px; color: var(--text-2); }
.tag-row { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; margin-bottom: 6px; font-size: 12px; }
.tag-label { font-weight: 600; }
.tag-label.ok { color: var(--ok); }
.tag-label.warn { color: var(--danger); }
.tag { padding: 2px 8px; border-radius: 999px; background: var(--primary-soft-solid); }

.scene-badge {
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 6px;
  background: var(--primary-soft);
  color: var(--primary);
}
.pill {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--primary-soft-solid);
  color: var(--text-2);
}
.pill.warn { color: var(--danger); }

.rep-sec h2 { font-size: 17px; margin: 0 0 14px; }
.sec-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 14px;
}
.sec-head h2 { margin: 0; }
.chips { display: flex; gap: 6px; flex-wrap: wrap; }
.chip {
  font: inherit;
  font-size: 12px;
  padding: 5px 12px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text-2);
  cursor: pointer;
}
.chip.active {
  border-color: var(--primary);
  background: var(--primary-soft);
  color: var(--primary);
  font-weight: 600;
}

.qs-list { display: flex; flex-direction: column; gap: 12px; }
.qs-card {
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 12px 14px;
}
.qs-top { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 6px; }
.qs-idx { font-size: 13px; font-weight: 600; }
.qs-sum { font-size: 12px; color: var(--text-2); }
.qs-q { font-size: 14px; margin: 0 0 10px; line-height: 1.5; }
.qs-dims { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 6px 14px; }
.dim-row { display: flex; align-items: center; gap: 6px; font-size: 12px; }
.dim-name { min-width: 58px; color: var(--text-2); }
.dim-bar { flex: 1; height: 6px; border-radius: 999px; background: var(--primary-soft); overflow: hidden; }
.dim-fill { height: 100%; background: var(--primary); border-radius: 999px; }
.dim-val { width: 24px; text-align: right; font-weight: 600; }
.ans-toggle {
  margin-top: 8px;
  border: none;
  background: none;
  color: var(--primary);
  font-size: 12px;
  padding: 0;
  cursor: pointer;
}
.qs-ans {
  margin: 8px 0 0;
  padding: 8px 10px;
  border-radius: 8px;
  background: var(--primary-soft-solid);
  font-size: 13px;
  line-height: 1.6;
  white-space: pre-wrap;
}

.plan-list { list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 8px; }
.plan-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: 9px;
  cursor: pointer;
  font-size: 14px;
}
.plan-item.checked { opacity: 0.65; text-decoration: line-through; }
.plan-box {
  width: 18px;
  height: 18px;
  border-radius: 5px;
  border: 1.5px solid var(--primary);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 700;
  color: #fff;
  flex-shrink: 0;
}
.plan-item.checked .plan-box { background: var(--primary); }

.md-body { font-size: 14px; line-height: 1.75; }
.md-body :deep(.md-h1) { font-size: 20px; margin: 0 0 12px; }
.md-body :deep(.md-h2) { font-size: 17px; margin: 18px 0 8px; }
.md-body :deep(.md-h3) { font-size: 15px; margin: 14px 0 6px; }
.md-body :deep(.md-table-wrap) { overflow-x: auto; margin: 10px 0; }
.md-body :deep(.md-table) { width: 100%; border-collapse: collapse; font-size: 13px; }
.md-body :deep(.md-table th),
.md-body :deep(.md-table td) { border: 1px solid var(--border); padding: 6px 10px; text-align: left; }
.md-body :deep(.md-quote) {
  margin: 8px 0;
  padding: 8px 12px;
  border-left: 3px solid var(--primary);
  background: var(--primary-soft-solid);
}
.md-raw {
  margin: 0;
  padding: 12px;
  border-radius: 8px;
  background: var(--primary-soft-solid);
  font-size: 13px;
  white-space: pre-wrap;
  overflow-x: auto;
}

@media (max-width: 720px) {
  .rep-hero { grid-template-columns: 1fr; }
}
@media print {
  .no-print { display: none !important; }
  .rep-page { max-width: 100%; padding: 0; }
}
</style>
