<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ApiError } from "../api/client";
import {
  extractMaterial,
  fetchInterview,
  finishInterview,
  listInterviews,
  streamAnswer,
  streamStartInterview,
} from "../api/interview";
import { DIFFICULTY_OPTIONS, useScenesStore } from "../stores/scenes";
import { useSpeech } from "../composables/useSpeech";
import type { InterviewOut, InterviewSummaryOut, MessageOut } from "../types/interview";
import type { Difficulty } from "../types/scene";

const route = useRoute();
const router = useRouter();
const scenesStore = useScenesStore();
const speech = useSpeech();

const selectedScene = ref("job");
const company = ref("");
const position = ref("");
const jdText = ref("");
const resumeText = ref("");
const difficulty = ref<Difficulty>("standard");
const pickedRounds = ref<string[]>(["hr"]);
const uploadingTarget = ref<"" | "spec" | "profile">("");
const uploadHint = ref("");
const specFileEl = ref<HTMLInputElement | null>(null);
const profileFileEl = ref<HTMLInputElement | null>(null);
const prepSteps = ref<{ stage: string; label: string; state: "start" | "done" }[]>([]);

const currentScene = computed(() => scenesStore.sceneOf(selectedScene.value));

const interview = ref<InterviewOut | null>(null);
const streamingText = ref(""); // 流式气泡：面试官正在说的话
const draft = ref("");
const creating = ref(false);
const finishing = ref(false);
const streaming = ref(false);
const errorText = ref("");
const history = ref<InterviewSummaryOut[]>([]); // 历史面试摘要列表
const msgsEl = ref<HTMLElement | null>(null);
let streamController: AbortController | null = null;

function selectScene(key: string) {
  selectedScene.value = key;
  const sc = scenesStore.sceneOf(key);
  pickedRounds.value = sc.rounds.length ? [sc.rounds[0]] : [];
}

function toggleRound(rnd: string) {
  const list = pickedRounds.value;
  if (list.includes(rnd)) {
    if (list.length <= 1) return; // 至少保留一轮
    pickedRounds.value = list.filter((r) => r !== rnd);
  } else {
    const order = currentScene.value.rounds;
    pickedRounds.value = order.filter((r) => r === rnd || list.includes(r));
  }
}

function abortActiveStream() {
  if (streamController) {
    streamController.abort();
    streamController = null;
  }
}

function updateHistoryItem(updated: InterviewOut) {
  const summary: InterviewSummaryOut = {
    id: updated.id,
    topic: updated.topic,
    scene: updated.scene,
    company: updated.company,
    position: updated.position,
    difficulty: updated.difficulty,
    rounds: updated.rounds,
    current_round: updated.current_round,
    status: updated.status,
    created_at: updated.created_at,
    evaluation: updated.evaluation,
    has_report: updated.has_report,
  };
  const idx = history.value.findIndex((it) => it.id === updated.id);
  if (idx >= 0) {
    history.value[idx] = summary;
  } else {
    history.value = [summary, ...history.value];
  }
}

onMounted(async () => {
  await scenesStore.ensureLoaded();
  void speech.probe();
  selectScene(selectedScene.value);
  const resumeId = Number(route.query.resume);
  if (resumeId > 0) {
    await selectInterview(resumeId);
  }
  try {
    history.value = await listInterviews();
  } catch {
    /* 列表加载失败不阻塞开新面试；401 已由全局拦截处理 */
  }
});

onBeforeUnmount(() => {
  abortActiveStream();
  speech.stopAudio();
});

function autoSpeakLatestQuestion(iv: InterviewOut) {
  if (!speech.enabled.value || !speech.autoSpeak.value) return;
  const msgs = iv.messages || [];
  if (!msgs.length) return;
  const lastIdx = msgs.length - 1;
  const last = msgs[lastIdx];
  if (last.role === "interviewer" && last.content) {
    void speech.speak(last.content, iv.scene, last.round || iv.current_round, lastIdx);
  }
}

async function handleTranscribedBlob(blob: Blob | null) {
  if (!blob) {
    speech.micError.value = "没有录到声音，请再试一次";
    return;
  }
  try {
    const text = await speech.transcribe(blob);
    if (!text) {
      speech.micError.value = "没听清，请重说一次或改用文字输入";
      return;
    }
    draft.value = draft.value.trim() ? `${draft.value.trimEnd()} ${text}` : text;
  } catch (e) {
    speech.micError.value = e instanceof ApiError ? e.message : "语音识别失败";
  }
}

async function onBeginRecord() {
  speech.stopAudio();
  await speech.startRecording((autoBlob) => {
    void handleTranscribedBlob(autoBlob);
  });
}

async function onFinishRecord() {
  const blob = await speech.stopRecording();
  await handleTranscribedBlob(blob);
}

function fmtTime(iso: string | undefined): string {
  return iso ? iso.slice(11, 16) : "";
}

// 新消息 / 流式追加时自动滚到底部
watch(
  () => [interview.value?.messages.length, streamingText.value],
  () => {
    void nextTick(() => {
      msgsEl.value?.scrollTo({ top: msgsEl.value.scrollHeight });
    });
  },
);

function backToStart() {
  abortActiveStream();
  speech.stopAudio();
  creating.value = false;
  streaming.value = false;
  streamingText.value = "";
  prepSteps.value = [];
  interview.value = null;
  errorText.value = "";
}

function trackPrepStep(stage: string, label: string, state: "start" | "done") {
  const idx = prepSteps.value.findIndex((s) => s.stage === stage);
  if (idx >= 0) {
    prepSteps.value[idx] = { stage, label, state };
  } else {
    prepSteps.value.push({ stage, label, state });
  }
}

async function onMaterialFileChange(kind: "spec" | "profile", ev: Event) {
  const input = ev.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file) return;
  errorText.value = "";
  uploadHint.value = "";
  uploadingTarget.value = kind;
  try {
    const res = await extractMaterial(file);
    if (kind === "spec") {
      jdText.value = res.text;
    } else {
      resumeText.value = res.text;
    }
    uploadHint.value = `已提取 ${file.name}（${res.chars} 字）`;
  } catch (e) {
    errorText.value = e instanceof ApiError ? e.message : "文件解析失败";
  } finally {
    uploadingTarget.value = "";
  }
}

async function onNewInterview() {
  const cleanCompany = company.value.trim();
  if (cleanCompany.length < 2 || creating.value) return;
  errorText.value = "";
  uploadHint.value = "";
  creating.value = true;
  streaming.value = true;
  streamingText.value = "";
  prepSteps.value = [];

  const sc = currentScene.value;
  const firstRound = pickedRounds.value[0] || sc.rounds[0];
  const shellTopic = position.value.trim() ? `${cleanCompany} · ${position.value.trim()}` : cleanCompany;

  // 先切入房间展示会前准备实时进度清单
  interview.value = {
    id: 0,
    topic: shellTopic,
    scene: selectedScene.value,
    company: cleanCompany,
    position: position.value.trim(),
    difficulty: difficulty.value,
    rounds: [...pickedRounds.value],
    current_round: firstRound,
    status: "ongoing",
    created_at: new Date().toISOString(),
    evaluation: null,
    has_report: false,
    messages: [],
    question_scores: [],
    report: null,
  };

  abortActiveStream();
  const controller = new AbortController();
  streamController = controller;

  try {
    await streamStartInterview(
      {
        scene: selectedScene.value,
        company: cleanCompany,
        position: position.value.trim(),
        jd_text: jdText.value.trim(),
        resume_text: resumeText.value.trim(),
        difficulty: difficulty.value,
        rounds: pickedRounds.value,
      },
      (ev) => {
        if (ev.type === "session" && interview.value) {
          interview.value.id = ev.interview_id;
        } else if (ev.type === "progress") {
          trackPrepStep(ev.stage, ev.label, ev.state);
        } else if (ev.type === "token") {
          streamingText.value += ev.content;
        } else if (ev.type === "end") {
          interview.value = ev.interview;
          updateHistoryItem(ev.interview);
          streamingText.value = "";
          prepSteps.value = [];
          company.value = "";
          position.value = "";
          jdText.value = "";
          resumeText.value = "";
          autoSpeakLatestQuestion(ev.interview);
        } else if (ev.type === "error") {
          errorText.value = ev.message;
          streamingText.value = "";
        }
      },
      controller.signal,
    );
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") {
      return;
    }
    errorText.value = e instanceof ApiError ? e.message : "开场失败，请稍后重试";
    if (!interview.value?.id) {
      interview.value = null;
    }
  } finally {
    if (streamController === controller) {
      streamController = null;
    }
    creating.value = false;
    streaming.value = false;
  }
}

async function selectInterview(id: number) {
  errorText.value = "";
  try {
    interview.value = await fetchInterview(id);
  } catch (e) {
    errorText.value = e instanceof ApiError ? e.message : "加载历史面试失败";
  }
}

async function onFinish() {
  if (!interview.value || interview.value.status !== "ongoing" || streaming.value || finishing.value) {
    return;
  }
  errorText.value = "";
  finishing.value = true;
  try {
    const ended = await finishInterview(interview.value.id);
    interview.value = ended;
    updateHistoryItem(ended);
  } catch (e) {
    errorText.value = e instanceof ApiError ? e.message : "结束面试失败，请稍后重试";
  } finally {
    finishing.value = false;
  }
}

async function onSend() {
  if (!interview.value || !draft.value.trim() || streaming.value || finishing.value) return;
  const content = draft.value.trim();
  draft.value = "";
  streaming.value = true;
  errorText.value = "";
  streamingText.value = "";

  // 乐观上屏：自己的回答立刻可见，end 的全量覆盖兜底
  interview.value = {
    ...interview.value,
    messages: [...interview.value.messages, {
      id: -Date.now(),
      role: "candidate",
      content,
      round: interview.value.current_round,
      is_followup: false,
      probe_focus: "",
      created_at: new Date().toISOString(),
    } as MessageOut],
  };

  abortActiveStream();
  const controller = new AbortController();
  streamController = controller;

  try {
    await streamAnswer(
      interview.value.id,
      content,
      (ev) => {
        if (ev.type === "token") {
          streamingText.value += ev.content;
        } else if (ev.type === "end") {
          interview.value = ev.interview; // 全量覆盖 = 唯一事实
          updateHistoryItem(ev.interview);
          streamingText.value = "";
          autoSpeakLatestQuestion(ev.interview);
        } else if (ev.type === "error") {
          errorText.value = ev.message;
          streamingText.value = "";
        }
      },
      controller.signal,
    );
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") {
      return;
    }
    errorText.value = e instanceof ApiError ? e.message : "连接中断，请稍后重试";
  } finally {
    if (streamController === controller) {
      streamController = null;
    }
    streaming.value = false;
  }
}
</script>

<template>
  <div class="iv-page">
    <!-- ===== 开场面板 ===== -->
    <div v-if="!interview" class="card start-card">
      <h1>AI 模拟面试</h1>
      <p class="sub">{{ currentScene.tagline }}</p>

      <div class="scene-tabs">
        <button
          v-for="sc in scenesStore.scenes"
          :key="sc.key"
          type="button"
          class="scene-tab"
          :class="{ active: selectedScene === sc.key }"
          @click="selectScene(sc.key)"
        >
          {{ sc.label }}
        </button>
      </div>

      <div class="field">
        <label>{{ currentScene.materials.target.label }}</label>
        <input
          v-model="company"
          class="input"
          :disabled="creating"
          :placeholder="currentScene.materials.target.placeholder"
          @keyup.enter="onNewInterview"
        />
      </div>

      <div class="field">
        <label>{{ currentScene.materials.position.label }}（选填）</label>
        <input
          v-model="position"
          class="input"
          :disabled="creating"
          :placeholder="currentScene.materials.position.placeholder"
          @keyup.enter="onNewInterview"
        />
      </div>

      <div class="field">
        <div class="label-row">
          <label>{{ currentScene.materials.spec.label }}（选填）</label>
          <button
            type="button"
            class="upload-link"
            :disabled="creating || uploadingTarget !== ''"
            @click="specFileEl?.click()"
          >
            {{ uploadingTarget === "spec" ? "提取中…" : "上传文件提取" }}
          </button>
          <input
            ref="specFileEl"
            type="file"
            class="hidden-file"
            accept=".txt,.md,.pdf,.png,.jpg,.jpeg,.webp"
            @change="onMaterialFileChange('spec', $event)"
          />
        </div>
        <textarea
          v-model="jdText"
          class="input textarea"
          rows="3"
          :disabled="creating"
          :placeholder="currentScene.materials.spec.placeholder"
        />
      </div>

      <div class="field">
        <div class="label-row">
          <label>{{ currentScene.materials.profile.label }}（选填）</label>
          <button
            type="button"
            class="upload-link"
            :disabled="creating || uploadingTarget !== ''"
            @click="profileFileEl?.click()"
          >
            {{ uploadingTarget === "profile" ? "提取中…" : "上传文件提取" }}
          </button>
          <input
            ref="profileFileEl"
            type="file"
            class="hidden-file"
            accept=".txt,.md,.pdf,.png,.jpg,.jpeg,.webp"
            @change="onMaterialFileChange('profile', $event)"
          />
        </div>
        <textarea
          v-model="resumeText"
          class="input textarea"
          rows="3"
          :disabled="creating"
          :placeholder="currentScene.materials.profile.placeholder"
        />
      </div>

      <p v-if="uploadHint" class="hint upload-ok">{{ uploadHint }}</p>

      <div class="field">
        <label>面试轮次（可多选）</label>
        <div class="chips">
          <button
            v-for="r in currentScene.rounds"
            :key="r"
            type="button"
            class="chip"
            :class="{ active: pickedRounds.includes(r) }"
            @click="toggleRound(r)"
          >
            {{ currentScene.round_labels[r] || r }}
          </button>
        </div>
      </div>

      <div class="field">
        <label>面试强度</label>
        <div class="chips">
          <button
            v-for="d in DIFFICULTY_OPTIONS"
            :key="d.value"
            type="button"
            class="chip"
            :class="{ active: difficulty === d.value }"
            :title="d.desc"
            @click="difficulty = d.value"
          >
            {{ d.label }}
          </button>
        </div>
      </div>

      <button
        class="btn btn-primary btn-block"
        :disabled="creating || company.trim().length < 2"
        @click="onNewInterview"
      >
        {{ creating ? "准备中…" : "开新面试" }}
      </button>

      <p v-if="errorText" class="err">{{ errorText }}</p>

      <template v-if="history.length">
        <h4 class="hist-title">或继续历史面试</h4>
        <ul class="hist">
          <li v-for="it in history" :key="it.id" @click="selectInterview(it.id)">
            <span class="hist-left">
              <span class="scene-badge">{{ scenesStore.sceneOf(it.scene).short }}</span>
              <span class="hist-topic">{{ it.topic }}</span>
            </span>
            <span class="hist-status" :class="it.status">
              {{ scenesStore.roundLabel(it.scene, it.current_round) }} ·
              {{ it.status === "ongoing" ? "进行中" : "已结束" }}
            </span>
          </li>
        </ul>
      </template>
    </div>

    <!-- ===== 面试视图 ===== -->
    <template v-else>
      <header class="iv-head">
        <button class="btn btn-ghost back" @click="backToStart">←</button>
        <div class="iv-title">
          <span class="scene-badge">{{ scenesStore.sceneOf(interview.scene).short }}</span>
          <span class="iv-topic">{{ interview.topic }}</span>
          <span class="pill">{{ scenesStore.roundLabel(interview.scene, interview.current_round) }}</span>
          <span class="pill" :class="interview.status">
            {{ interview.status === "ongoing" ? "进行中" : "已结束" }}
          </span>
        </div>
        <button
          v-if="speech.enabled.value"
          class="btn btn-ghost finish-btn"
          type="button"
          @click="speech.toggleAutoSpeak()"
        >
          {{ speech.autoSpeak.value ? "自动朗读：开" : "自动朗读：关" }}
        </button>
        <button
          v-if="interview.status === 'ongoing'"
          class="btn btn-ghost finish-btn"
          :disabled="streaming || finishing"
          @click="onFinish"
        >
          {{ finishing ? "收尾中…" : "结束面试" }}
        </button>
      </header>

      <div v-if="interview.rounds.length > 1" class="round-stepper">
        <div
          v-for="(r, idx) in interview.rounds"
          :key="r"
          class="step-item"
          :class="{
            active: interview.status === 'ongoing' && r === interview.current_round,
            done: interview.status === 'completed' || idx < interview.rounds.indexOf(interview.current_round),
          }"
        >
          <span class="step-dot">
            {{ interview.status === 'completed' || idx < interview.rounds.indexOf(interview.current_round) ? '✓' : idx + 1 }}
          </span>
          <span class="step-name">{{ scenesStore.roundLabel(interview.scene, r) }}</span>
        </div>
      </div>

      <div ref="msgsEl" class="msgs">
        <div v-if="prepSteps.length" class="prep-box">
          <div class="prep-title">正在进行会前准备</div>
          <div v-for="st in prepSteps" :key="st.stage" class="prep-item" :class="st.state">
            <span class="prep-dot">{{ st.state === 'done' ? '✓' : '…' }}</span>
            <span>{{ st.label }}</span>
          </div>
        </div>

        <div v-for="(m, idx) in interview.messages" :key="m.id"
             class="row" :class="m.role === 'interviewer' ? 'row-l' : 'row-r'">
          <div class="bubble" :class="m.role">
            <div class="meta">
              <span class="who">
                {{ m.role === "interviewer" ? scenesStore.roleName(interview.scene, m.round || interview.current_round) : "我" }}
              </span>
              <span v-if="m.role === 'interviewer' && m.is_followup" class="fu-tag">
                追问{{ m.probe_focus && m.probe_focus !== '无' ? ` · ${m.probe_focus}` : '' }}
              </span>
              <button
                v-if="speech.enabled.value && m.role === 'interviewer'"
                type="button"
                class="speak-btn"
                @click="speech.toggleSpeak(m.content, interview.scene, m.round || interview.current_round, idx)"
              >
                {{ speech.pendingIdx.value === idx ? "合成中…" : speech.playingIdx.value === idx ? "停止" : "朗读" }}
              </button>
              <span class="time">{{ fmtTime(m.created_at) }}</span>
            </div>
            {{ m.content }}
          </div>
        </div>

        <div v-if="streamingText" class="row row-l">
          <div class="bubble interviewer">
            <div class="meta">
              <span class="who">{{ scenesStore.roleName(interview.scene, interview.current_round) }}</span>
            </div>
            {{ streamingText }}<span class="caret">▍</span>
          </div>
        </div>

        <div v-if="interview.evaluation" class="eval">
          <div class="eval-head">
            <h4>面试总评</h4>
            <button
              v-if="interview.status === 'completed' && interview.report"
              class="btn btn-primary report-btn"
              @click="router.push(`/report/${interview.id}`)"
            >
              查看完整复盘报告
            </button>
          </div>
          <p>{{ interview.evaluation }}</p>
        </div>

        <div v-if="interview.status === 'completed' && interview.question_scores?.length" class="qscores">
          <h4>逐题评分明细</h4>
          <div v-for="qs in interview.question_scores" :key="qs.index" class="qscore-card">
            <div class="qscore-head">
              <span class="qscore-idx">第 {{ qs.index }} 题</span>
              <span class="scene-badge">{{ scenesStore.roundLabel(interview.scene, qs.round) }}</span>
              <span class="qscore-sum">{{ qs.summary }}</span>
            </div>
            <p class="qscore-q">{{ qs.question }}</p>
            <div class="qscore-dims">
              <div v-for="d in qs.dimensions" :key="d.dimension" class="dim-row">
                <span class="dim-name">{{ d.dimension }}</span>
                <div class="dim-bar">
                  <div class="dim-fill" :style="{ width: `${Math.min(100, Math.max(0, d.score))}%` }" />
                </div>
                <span class="dim-val">{{ Math.round(d.score) }}</span>
              </div>
            </div>
          </div>
        </div>
      </div>

      <p v-if="errorText" class="err">{{ errorText }}</p>
      <p v-if="speech.micError.value || speech.ttsError.value" class="err">
        {{ speech.micError.value || speech.ttsError.value }}
      </p>

      <div v-if="interview.status === 'ongoing'" class="inputbar">
        <template v-if="speech.recording.value || speech.transcribing.value">
          <div class="rec-bar">
            <span class="rec-dot" />
            <span>{{ speech.transcribing.value ? "正在转写文字…" : `录音中 ${speech.mmss.value} / 02:00` }}</span>
          </div>
          <button
            v-if="speech.recording.value"
            type="button"
            class="btn btn-primary"
            @click="onFinishRecord"
          >
            停止并识别
          </button>
          <button
            v-if="speech.recording.value"
            type="button"
            class="btn btn-ghost"
            @click="speech.cancelRecording()"
          >
            取消
          </button>
        </template>
        <template v-else>
          <input v-model="draft" class="input" :disabled="streaming"
                 @keyup.enter="onSend" placeholder="写下你的回答…" />
          <button
            v-if="speech.enabled.value"
            type="button"
            class="btn btn-ghost"
            :disabled="streaming || finishing"
            @click="onBeginRecord"
          >
            语音
          </button>
          <button class="btn btn-primary send" @click="onSend"
                  :disabled="streaming || !draft.trim()">
            {{ streaming ? "思考中…" : "发送" }}
          </button>
        </template>
      </div>
      <p v-else class="hint ended-hint">本场已结束，回到开场面板可查看历史与总评</p>
    </template>
  </div>
</template>

<style scoped>
.iv-page {
  max-width: 820px;
  margin: 0 auto;
  padding: 16px 16px 12px;
  /* 扣掉壳层的吸顶导航与页脚，让聊天区正好占满一屏 */
  height: calc(100svh - 156px);
  min-height: 480px;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
}

/* --- 开场面板 --- */
.start-card {
  margin-top: 5vh;
  text-align: center;
}
.start-card h1 { font-size: 24px; margin-bottom: 6px; }
.start-card .sub { color: var(--text-2); font-size: 14px; margin-bottom: 18px; }
.scene-tabs {
  display: flex;
  gap: 8px;
  justify-content: center;
  margin-bottom: 18px;
}
.scene-tab {
  font: inherit;
  font-size: 14px;
  font-weight: 500;
  padding: 7px 18px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text-2);
  cursor: pointer;
  transition: all 0.15s;
}
.scene-tab.active {
  background: var(--primary);
  border-color: var(--primary);
  color: #fff;
}
.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.chip {
  font: inherit;
  font-size: 13px;
  padding: 6px 14px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text-2);
  cursor: pointer;
  transition: all 0.15s;
}
.chip.active {
  border-color: var(--primary);
  background: var(--primary-soft);
  color: var(--primary);
  font-weight: 500;
}
.scene-badge {
  font-size: 11px;
  font-weight: 600;
  padding: 2px 7px;
  border-radius: 6px;
  background: var(--primary-soft);
  color: var(--primary);
  white-space: nowrap;
}
.hist-left { display: flex; align-items: center; gap: 8px; min-width: 0; }
.hist-title {
  margin: 26px 0 8px;
  font-size: 14px;
  color: var(--text-2);
  text-align: left;
}
.hist { list-style: none; padding: 0; margin: 0; text-align: left; }
.hist li {
  display: flex;
  justify-content: space-between;
  padding: 11px 14px;
  border: 1px solid var(--border);
  border-radius: 8px;
  margin-bottom: 8px;
  cursor: pointer;
  transition: border-color 0.15s, background 0.15s;
}
.hist li:hover { border-color: var(--primary); background: var(--primary-soft); }
.hist-topic { font-weight: 500; }
.hist-status { font-size: 13px; color: var(--text-2); }
.hist-status.ongoing { color: var(--ok, #16a34a); }

/* --- 头部 --- */
.iv-head {
  display: flex;
  align-items: center;
  gap: 12px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--border);
}
.back { padding: 6px 12px; }
.iv-title { display: flex; align-items: center; gap: 10px; min-width: 0; flex: 1; }
.finish-btn { padding: 6px 12px; font-size: 13px; white-space: nowrap; }
.iv-topic { font-weight: 600; font-size: 17px; }
.pill {
  font-size: 12px;
  padding: 2px 10px;
  border-radius: 999px;
  background: var(--primary-soft);
  color: var(--primary);
  white-space: nowrap;
}
.pill.completed { background: var(--primary-soft-solid); color: var(--text-2); }

/* --- 消息区 --- */
.msgs {
  flex: 1;
  overflow-y: auto;
  padding: 18px 4px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.row { display: flex; animation: fade-up 0.22s ease both; }
.row-l { justify-content: flex-start; }
.row-r { justify-content: flex-end; }
.bubble {
  max-width: 76%;
  padding: 10px 14px;
  border-radius: 14px;
  white-space: pre-wrap;
  line-height: 1.6;
  font-size: 15px;
}
.bubble { box-shadow: var(--shadow-sm); }
.bubble.interviewer {
  background: var(--surface);
  border: 1px solid var(--border);
  border-top-left-radius: 4px;
}
.bubble.candidate {
  background: linear-gradient(135deg, var(--primary), #5c8cff);
  color: #fff;
  border-top-right-radius: 4px;
}
.bubble .meta {
  display: flex;
  gap: 8px;
  font-size: 12px;
  margin-bottom: 4px;
  opacity: 0.65;
}
.bubble.candidate .meta { color: rgba(255, 255, 255, 0.8); }
.caret { animation: blink 1s step-end infinite; }
@keyframes blink { 50% { opacity: 0; } }

/* --- 总评 --- */
.eval {
  background: var(--surface);
  border: 1px solid var(--border);
  border-left: 3px solid var(--primary);
  border-radius: 10px;
  padding: 14px 16px;
}
.eval h4 { margin-bottom: 6px; font-size: 14px; color: var(--primary); }
.eval-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 6px; }
.eval-head h4 { margin-bottom: 0; }
.report-btn { padding: 5px 12px; font-size: 12px; }
.eval p { margin: 0; line-height: 1.7; }

.round-stepper {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 4px;
  border-bottom: 1px solid var(--border);
  overflow-x: auto;
}
.step-item {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: var(--text-2);
  white-space: nowrap;
}
.step-dot {
  width: 20px;
  height: 20px;
  border-radius: 50%;
  border: 1px solid var(--border);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  font-weight: 600;
}
.step-item.active { color: var(--primary); font-weight: 600; }
.step-item.active .step-dot {
  background: var(--primary);
  border-color: var(--primary);
  color: #fff;
}
.step-item.done { color: var(--ok); }
.step-item.done .step-dot {
  background: var(--ok);
  border-color: var(--ok);
  color: #fff;
}
.fu-tag {
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--primary-soft);
  color: var(--primary);
  font-weight: 600;
}
.qscores {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.qscores h4 {
  font-size: 14px;
  color: var(--text);
  margin: 4px 0 0;
}
.qscore-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 12px 14px;
}
.qscore-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 6px;
}
.qscore-idx { font-size: 13px; font-weight: 600; }
.qscore-sum { font-size: 12px; color: var(--text-2); }
.qscore-q { font-size: 13px; color: var(--text); margin: 0 0 8px; line-height: 1.5; }
.qscore-dims { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 6px 14px; }
.dim-row { display: flex; align-items: center; gap: 6px; font-size: 12px; }
.dim-name { min-width: 56px; color: var(--text-2); }
.dim-bar { flex: 1; height: 6px; border-radius: 999px; background: var(--primary-soft); overflow: hidden; }
.dim-fill { height: 100%; background: var(--primary); border-radius: 999px; }
.dim-val { width: 24px; text-align: right; font-weight: 600; }

.label-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 6px;
}
.label-row label { margin-bottom: 0; }
.upload-link {
  border: none;
  background: none;
  color: var(--primary);
  font-size: 12px;
  cursor: pointer;
  padding: 0;
}
.upload-link:disabled { opacity: 0.5; cursor: not-allowed; }
.hidden-file { display: none; }
.textarea { resize: vertical; min-height: 68px; }
.upload-ok { color: var(--ok); margin: -4px 0 12px; text-align: left; }
.prep-box {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.prep-title { font-size: 13px; font-weight: 600; color: var(--primary); }
.prep-item { display: flex; align-items: center; gap: 8px; font-size: 13px; color: var(--text-2); }
.prep-item.done { color: var(--ok); }
.prep-dot {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: var(--primary-soft);
  color: var(--primary);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  font-weight: 700;
}
.prep-item.done .prep-dot { background: var(--ok); color: #fff; }
.speak-btn {
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text-2);
  font-size: 11px;
  padding: 1px 7px;
  border-radius: 999px;
  cursor: pointer;
}
.speak-btn:hover { border-color: var(--primary); color: var(--primary); }
.rec-bar {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 9px 13px;
  border: 1px solid var(--danger);
  border-radius: var(--radius-sm);
  background: var(--surface);
  font-size: 14px;
  color: var(--danger);
}
.rec-dot {
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: var(--danger);
  animation: blink 1s ease-in-out infinite;
}

/* --- 输入区 --- */
.err { text-align: center; }
.inputbar { display: flex; gap: 10px; padding-top: 10px; }
.inputbar .input { flex: 1; }
.send { min-width: 92px; }
.ended-hint { text-align: center; padding: 8px 0 4px; }
</style>
