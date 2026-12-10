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
const copiedIdx = ref<number | null>(null);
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
  const qScene = typeof route.query.scene === "string" ? route.query.scene : "";
  if (qScene && scenesStore.scenes.some((s) => s.key === qScene)) {
    selectScene(qScene);
  } else {
    selectScene(selectedScene.value);
  }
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

async function copyQuestion(text: string, idx: number) {
  try {
    await navigator.clipboard.writeText(text);
    copiedIdx.value = idx;
    setTimeout(() => {
      if (copiedIdx.value === idx) copiedIdx.value = null;
    }, 1500);
  } catch {
    /* 忽略无剪贴板权限时的错误 */
  }
}

function fmtTime(iso: string | undefined): string {
  return iso ? iso.slice(11, 16) : "";
}

function roundAvatarTag(round: string): string {
  const map: Record<string, string> = {
    hr: "HR",
    tech: "技",
    director: "总",
    english: "英",
    major: "专",
    comprehensive: "综",
  };
  return map[round] || "面";
}

function roundAvatarBg(round: string): string {
  if (round === "hr" || round === "english") {
    return "linear-gradient(135deg,#0e7c6b,#2aa88f)";
  }
  if (round === "tech" || round === "major") {
    return "linear-gradient(135deg,#6d5bd0,#9b8bf0)";
  }
  return "linear-gradient(135deg,#ff6b4a,#ffa94d)";
}

function waveHeight(n: number): string {
  return `${8 + ((n * 7) % 16)}px`;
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
  <div class="iv-shell">
    <!-- ===== 开场配置向导 ===== -->
    <div v-if="!interview" class="setup-wrap fade-up">
      <div class="setup-head">
        <span class="badge-pill">SETUP</span>
        <h1>面试配置</h1>
        <p class="sub">材料越完整，多 Agent 的会前情报与定制题库就越精准</p>
      </div>

      <div class="card setup-card">
        <p v-if="errorText" class="err-banner">{{ errorText }}</p>

        <!-- 面试类型双卡片 -->
        <div class="block">
          <label class="blk-label">
            面试类型
            <span class="blk-hint">决定轮次设置与出题口径</span>
          </label>
          <div class="scene-cards">
            <button
              v-for="sc in scenesStore.scenes"
              :key="sc.key"
              type="button"
              class="pick-card"
              :class="{ active: selectedScene === sc.key }"
              @click="selectScene(sc.key)"
            >
              <span v-if="selectedScene === sc.key" class="pick-check">✓</span>
              <div class="pick-title">{{ sc.label }}</div>
              <div class="pick-desc">{{ sc.tagline }}</div>
            </button>
          </div>
        </div>

        <!-- 面试轮次多选 -->
        <div class="block">
          <label class="blk-label">
            面试轮次
            <span class="blk-hint">可多选 · 至少保留一轮</span>
          </label>
          <div class="round-picks">
            <button
              v-for="(r, idx) in currentScene.rounds"
              :key="r"
              type="button"
              class="round-chip"
              :class="{ active: pickedRounds.includes(r) }"
              @click="toggleRound(r)"
            >
              <span class="round-num">{{ idx + 1 }}</span>
              <span>{{ currentScene.round_labels[r] || r }}</span>
            </button>
          </div>
        </div>

        <!-- 目标与岗位双列 -->
        <div class="two-cols">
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
        </div>

        <!-- 面试强度三卡 -->
        <div class="block">
          <label class="blk-label">
            面试强度
            <span class="blk-hint">决定导演 Agent 的追问策略</span>
          </label>
          <div class="diff-cards">
            <button
              v-for="d in DIFFICULTY_OPTIONS"
              :key="d.value"
              type="button"
              class="pick-card"
              :class="{ active: difficulty === d.value }"
              @click="difficulty = d.value"
            >
              <span v-if="difficulty === d.value" class="pick-check">✓</span>
              <div class="pick-title">{{ d.label }}</div>
              <div class="pick-desc">{{ d.desc }}</div>
            </button>
          </div>
        </div>

        <!-- JD 与简历双列 -->
        <div class="two-cols">
          <div class="field">
            <div class="label-row">
              <label>{{ currentScene.materials.spec.label }}（选填）</label>
              <button
                type="button"
                class="upload-link"
                :disabled="creating || uploadingTarget !== ''"
                @click="specFileEl?.click()"
              >
                {{ uploadingTarget === "spec" ? "提取中…" : "⬆ 上传 .txt / .pdf / 图片" }}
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
              rows="4"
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
                {{ uploadingTarget === "profile" ? "提取中…" : "⬆ 上传 .txt / .pdf / 图片" }}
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
              rows="4"
              :disabled="creating"
              :placeholder="currentScene.materials.profile.placeholder"
            />
          </div>
        </div>

        <p v-if="uploadHint" class="upload-ok">{{ uploadHint }}</p>

        <div class="setup-foot">
          <span class="hint">🔒 材料仅用于本场题库生成</span>
          <button
            class="btn btn-primary"
            :disabled="creating || company.trim().length < 2"
            @click="onNewInterview"
          >
            {{ creating ? "Agent 集结中…" : "开始面试 →" }}
          </button>
        </div>
      </div>

      <div v-if="history.length" class="quick-hist">
        <div class="qh-head">
          <h4>最近场次（点击快速恢复）</h4>
          <RouterLink to="/history" class="qh-more">查看全部历史 →</RouterLink>
        </div>
        <div class="qh-list">
          <button
            v-for="it in history.slice(0, 5)"
            :key="it.id"
            type="button"
            class="card qh-item"
            @click="selectInterview(it.id)"
          >
            <span class="qh-bar" :class="it.status" />
            <span class="scene-badge">{{ scenesStore.sceneOf(it.scene).short }}</span>
            <span class="qh-topic">{{ it.topic }}</span>
            <span class="qh-status" :class="it.status">
              {{ scenesStore.roundLabel(it.scene, it.current_round) }} ·
              {{ it.status === "ongoing" ? "进行中" : "已完成" }}
            </span>
          </button>
        </div>
      </div>
    </div>

    <!-- ===== 面试对局房间 ===== -->
    <div v-else class="room-wrap">
      <div class="card room-card">
        <!-- 房间顶栏 -->
        <header class="room-head">
          <div class="room-left">
            <div v-if="interview.rounds.length > 1" class="round-stepper">
              <template v-for="(r, idx) in interview.rounds" :key="r">
                <div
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
                <span
                  v-if="idx < interview.rounds.length - 1"
                  class="step-line"
                  :class="{ done: interview.status === 'completed' || idx < interview.rounds.indexOf(interview.current_round) }"
                />
              </template>
            </div>
            <div v-else class="room-title-row">
              <span class="scene-badge">{{ scenesStore.sceneOf(interview.scene).short }}</span>
              <span class="room-topic">{{ interview.topic }}</span>
              <span class="round-pill">{{ scenesStore.roundLabel(interview.scene, interview.current_round) }}</span>
            </div>
          </div>

          <div class="room-actions">
            <button
              v-if="speech.enabled.value"
              type="button"
              class="pill-btn"
              :class="{ active: speech.autoSpeak.value }"
              @click="speech.toggleAutoSpeak()"
            >
              {{ speech.autoSpeak.value ? "🔊 朗读中" : "🔈 自动朗读" }}
            </button>
            <button
              v-if="interview.status === 'completed' && interview.report"
              type="button"
              class="link-action"
              @click="router.push(`/report/${interview.id}`)"
            >
              查看复盘报告
            </button>
            <button
              v-if="interview.status === 'ongoing'"
              type="button"
              class="end-btn"
              :disabled="streaming || finishing"
              @click="onFinish"
            >
              {{ finishing ? "生成中…" : "结束面试" }}
            </button>
            <button type="button" class="exit-btn" @click="backToStart">退出</button>
          </div>
        </header>

        <!-- 对话消息区 -->
        <div ref="msgsEl" class="room-msgs">
          <!-- 会前准备进度卡片 -->
          <div v-if="prepSteps.length" class="prep-card">
            <div class="prep-title">会前准备 · 多 Agent 协同中</div>
            <div v-for="st in prepSteps" :key="st.stage" class="prep-item" :class="st.state">
              <span class="prep-dot">{{ st.state === "done" ? "✓" : "◌" }}</span>
              <span>{{ st.label }}</span>
            </div>
          </div>

          <!-- 历史与当前消息 -->
          <div
            v-for="(m, idx) in interview.messages"
            :key="m.id"
            class="msg-row"
            :class="m.role === 'candidate' ? 'is-user' : 'is-ai'"
          >
            <span
              class="avatar msg-av"
              :style="{
                backgroundImage:
                  m.role === 'candidate'
                    ? 'linear-gradient(135deg,#2b2622,#5b5348)'
                    : roundAvatarBg(m.round || interview.current_round),
              }"
            >
              {{ m.role === "candidate" ? "我" : roundAvatarTag(m.round || interview.current_round) }}
            </span>

            <div class="bubble" :class="m.role === 'candidate' ? 'user-bubble' : 'ai-bubble'">
              <div class="bubble-meta">
                <span class="bubble-who">
                  {{ m.role === "interviewer" ? scenesStore.roleName(interview.scene, m.round || interview.current_round) : "我" }}
                </span>
                <span v-if="m.role === 'interviewer' && m.is_followup" class="fu-tag">
                  追问{{ m.probe_focus && m.probe_focus !== "无" ? ` · ${m.probe_focus}` : "" }}
                </span>
                <div v-if="m.role === 'interviewer'" class="bubble-tools">
                  <button
                    v-if="speech.enabled.value"
                    type="button"
                    class="mini-tool"
                    @click="speech.toggleSpeak(m.content, interview.scene, m.round || interview.current_round, idx)"
                  >
                    {{ speech.pendingIdx.value === idx ? "合成中…" : speech.playingIdx.value === idx ? "停止" : "朗读" }}
                  </button>
                  <button
                    type="button"
                    class="mini-tool"
                    :class="{ ok: copiedIdx === idx }"
                    @click="copyQuestion(m.content, idx)"
                  >
                    {{ copiedIdx === idx ? "已复制" : "复制" }}
                  </button>
                </div>
                <span class="bubble-time">{{ fmtTime(m.created_at) }}</span>
              </div>
              <div class="bubble-text">{{ m.content }}</div>
            </div>
          </div>

          <!-- 流式打字中气泡 -->
          <div v-if="streamingText" class="msg-row is-ai">
            <span
              class="avatar msg-av"
              :style="{ backgroundImage: roundAvatarBg(interview.current_round) }"
            >
              {{ roundAvatarTag(interview.current_round) }}
            </span>
            <div class="bubble ai-bubble">
              <div class="bubble-meta">
                <span class="bubble-who">{{ scenesStore.roleName(interview.scene, interview.current_round) }}</span>
              </div>
              <div class="bubble-text">{{ streamingText }}<span class="stream-caret" /></div>
            </div>
          </div>

          <!-- 面试总评卡片 -->
          <div v-if="interview.evaluation" class="eval-card">
            <div class="eval-head">
              <h4>面试总评</h4>
              <button
                v-if="interview.status === 'completed' && interview.report"
                class="btn btn-primary btn-sm"
                @click="router.push(`/report/${interview.id}`)"
              >
                查看完整复盘报告 →
              </button>
            </div>
            <p>{{ interview.evaluation }}</p>
          </div>

          <!-- 完赛逐题明细 -->
          <div v-if="interview.status === 'completed' && interview.question_scores?.length" class="qscores-box">
            <h4>逐题评分明细</h4>
            <div v-for="qs in interview.question_scores" :key="qs.index" class="qscore-card">
              <div class="qscore-head">
                <span class="q-badge">第 {{ qs.index }} 题</span>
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

        <!-- 错误提示 -->
        <p v-if="errorText" class="room-err">{{ errorText }}</p>
        <p v-if="speech.micError.value || speech.ttsError.value" class="room-err">
          {{ speech.micError.value || speech.ttsError.value }}
        </p>

        <!-- 底部输入栏 -->
        <div v-if="interview.status === 'ongoing'" class="room-input">
          <div v-if="speech.recording.value || speech.transcribing.value" class="rec-strip">
            <span v-if="speech.recording.value" class="rec-dot" />
            <span class="rec-time">
              {{ speech.transcribing.value ? "正在转写文字…" : `${speech.mmss.value} / 02:00` }}
            </span>
            <div class="wave-bars">
              <span v-for="n in 24" :key="n" class="wave-bar" :style="{ height: waveHeight(n) }" />
            </div>
            <template v-if="speech.recording.value">
              <button type="button" class="rec-cancel" @click="speech.cancelRecording()">取消</button>
              <button type="button" class="rec-stop" @click="onFinishRecord">停止并识别</button>
            </template>
          </div>

          <div v-else class="input-row">
            <input
              v-model="draft"
              class="input"
              :disabled="streaming"
              placeholder="写下你的回答，回车发送…"
              @keyup.enter="onSend"
            />
            <button
              v-if="speech.enabled.value"
              type="button"
              class="btn btn-ghost btn-sm"
              :disabled="streaming || finishing"
              @click="onBeginRecord"
            >
              🎙 语音
            </button>
            <button
              class="btn btn-primary btn-sm"
              :disabled="streaming || !draft.trim()"
              @click="onSend"
            >
              {{ streaming ? "思考中…" : "发送" }}
            </button>
          </div>
        </div>

        <div v-else class="room-ended">
          本场已结束 · 可在上方查看总评或前往 <RouterLink to="/history">历史记录</RouterLink> 导出复盘报告
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.iv-shell { padding: 20px 16px 12px; }

/* ===== 配置向导 ===== */
.setup-wrap { max-width: 920px; margin: 0 auto; }
.setup-head { margin-bottom: 16px; }
.setup-head h1 { margin: 10px 0 4px; font-size: 24px; font-weight: 900; color: var(--ink); }
.sub { margin: 0; font-size: 13px; color: var(--text-3); }

.setup-card { padding: 26px 28px; display: flex; flex-direction: column; gap: 18px; }
.err-banner {
  margin: 0;
  border-radius: 12px;
  background: #fff1ec;
  padding: 10px 14px;
  font-size: 13px;
  color: var(--danger);
}

.block { display: flex; flex-direction: column; gap: 8px; }
.blk-label { font-size: 13px; font-weight: 700; color: var(--ink); }
.blk-hint { margin-left: 6px; font-size: 12px; font-weight: 400; color: var(--text-4); }

.scene-cards { display: grid; grid-template-columns: repeat(2, 1fr); gap: 12px; }
.diff-cards { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; }
.pick-card {
  position: relative;
  text-align: left;
  padding: 14px 16px;
  border-radius: 14px;
  border: 2px solid #eee4d2;
  background: #fff;
  cursor: pointer;
  transition: all 0.15s ease;
}
.pick-card:hover { border-color: #f3c9ad; }
.pick-card.active {
  border-color: var(--brand);
  background: #fff7ef;
  box-shadow: 0 6px 18px -8px rgba(255, 107, 74, 0.45);
}
.pick-check {
  position: absolute;
  right: 10px;
  top: 10px;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: var(--brand);
  color: #fff;
  font-size: 11px;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
}
.pick-title { font-size: 14px; font-weight: 700; color: var(--ink); }
.pick-card.active .pick-title { color: var(--primary-dark); }
.pick-desc { margin-top: 4px; font-size: 12px; line-height: 1.45; color: var(--text-3); }

.round-picks { display: flex; flex-wrap: wrap; gap: 10px; }
.round-chip {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 8px 14px;
  border-radius: 12px;
  border: 2px solid #eee4d2;
  background: #fff;
  font-size: 13px;
  font-weight: 700;
  color: var(--text-2);
  cursor: pointer;
  transition: all 0.15s;
}
.round-chip.active {
  border-color: var(--brand);
  background: #fff7ef;
  color: var(--primary-dark);
}
.round-num {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: #f4ece0;
  color: var(--text-4);
  font-size: 11px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.round-chip.active .round-num {
  background-image: var(--brand-grad);
  color: #fff;
}

.two-cols { display: grid; grid-template-columns: repeat(2, 1fr); gap: 14px; }
.label-row { display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; }
.label-row label { margin-bottom: 0; }
.upload-link {
  border: none;
  background: none;
  padding: 0;
  font-size: 12px;
  font-weight: 600;
  color: var(--primary-dark);
  cursor: pointer;
}
.upload-link:hover { text-decoration: underline; }
.upload-link:disabled { opacity: 0.5; cursor: not-allowed; }
.hidden-file { display: none; }
.textarea { resize: vertical; min-height: 86px; line-height: 1.6; }
.upload-ok { margin: -4px 0 0; font-size: 12px; color: var(--ok); font-weight: 600; }

.setup-foot {
  padding-top: 14px;
  border-top: 1px solid var(--border);
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}

/* 快捷历史 */
.quick-hist { margin-top: 22px; }
.qh-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
.qh-head h4 { margin: 0; font-size: 13px; color: var(--text-2); }
.qh-more { font-size: 12px; font-weight: 600; color: var(--primary-dark); }
.qh-list { display: flex; flex-direction: column; gap: 8px; }
.qh-item {
  width: 100%;
  padding: 12px 16px;
  display: flex;
  align-items: center;
  gap: 10px;
  cursor: pointer;
  text-align: left;
  transition: transform 0.15s, border-color 0.15s;
}
.qh-item:hover { transform: translateY(-1px); border-color: #f3c9ad; }
.qh-bar { width: 4px; height: 22px; border-radius: 999px; background-image: var(--brand-grad); flex-shrink: 0; }
.qh-bar.completed { background: var(--ok); }
.qh-topic { flex: 1; min-width: 0; font-size: 14px; font-weight: 700; color: var(--ink); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.qh-status { font-size: 12px; color: var(--text-3); white-space: nowrap; }
.qh-status.ongoing { color: var(--primary-dark); font-weight: 600; }

.scene-badge {
  font-size: 11px;
  font-weight: 700;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--primary-soft);
  color: var(--primary-dark);
  white-space: nowrap;
}

/* ===== 对局房间 ===== */
.room-wrap { max-width: 1120px; margin: 0 auto; }
.room-card {
  padding: 0;
  height: calc(100dvh - 10.5rem);
  min-height: 500px;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.room-head {
  padding: 12px 20px;
  border-bottom: 1px solid var(--border);
  background: #fff;
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}
.room-left { display: flex; align-items: center; min-width: 0; flex: 1; }
.room-title-row { display: flex; align-items: center; gap: 8px; min-width: 0; }
.room-topic { font-size: 15px; font-weight: 800; color: var(--ink); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.round-pill {
  font-size: 11px;
  font-weight: 600;
  padding: 2px 9px;
  border-radius: 999px;
  background: var(--paper);
  color: var(--text-2);
}

.round-stepper { display: flex; align-items: center; overflow-x: auto; }
.step-item { display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--text-4); white-space: nowrap; }
.step-dot {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: #f4ece0;
  color: var(--text-4);
  font-size: 11px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.step-item.active { color: var(--ink); font-weight: 700; }
.step-item.active .step-dot { background-image: var(--brand-grad); color: #fff; }
.step-item.done { color: var(--ok); }
.step-item.done .step-dot { background: var(--ok); color: #fff; }
.step-line { width: 26px; height: 2px; margin: 0 8px; background: #eee4d2; border-radius: 999px; }
.step-line.done { background: rgba(14, 124, 107, 0.55); }

.room-actions { display: flex; align-items: center; gap: 8px; flex-shrink: 0; }
.pill-btn {
  border-radius: 999px;
  border: 1px solid var(--border-strong);
  background: #fff;
  padding: 5px 11px;
  font-size: 11px;
  font-weight: 600;
  color: var(--text-2);
  cursor: pointer;
}
.pill-btn.active { border-color: #ffd0bd; background: var(--primary-soft); color: var(--primary-dark); }
.link-action {
  border: none;
  background: none;
  font-size: 12px;
  font-weight: 700;
  color: var(--brand);
  cursor: pointer;
}
.end-btn {
  border-radius: 999px;
  border: 1px solid #f5d5cd;
  background: #fff;
  padding: 5px 12px;
  font-size: 11px;
  font-weight: 700;
  color: var(--danger);
  cursor: pointer;
}
.end-btn:hover:not(:disabled) { background: var(--danger-soft); }
.exit-btn {
  border: none;
  background: none;
  font-size: 12px;
  color: var(--text-3);
  cursor: pointer;
}
.exit-btn:hover { color: var(--text-2); }

/* 消息区 */
.room-msgs {
  flex: 1;
  overflow-y: auto;
  background: var(--surface-warm);
  padding: 20px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.prep-card {
  border-radius: 16px;
  border: 1px solid var(--border);
  background: #fff;
  padding: 14px 18px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  box-shadow: var(--shadow-sm);
}
.prep-title { font-size: 12px; font-weight: 700; color: var(--primary-dark); }
.prep-item { display: flex; align-items: center; gap: 8px; font-size: 12px; color: var(--text-2); }
.prep-item.done { color: var(--text-4); }
.prep-dot {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: var(--primary-soft);
  color: var(--brand);
  font-size: 11px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.prep-item.done .prep-dot { background: var(--teal-soft); color: var(--ok); }

.msg-row { display: flex; align-items: flex-start; gap: 10px; animation: fade-up 0.2s ease both; }
.msg-row.is-user { flex-direction: row-reverse; }
.msg-av { margin-top: 2px; }

.bubble {
  max-width: min(76%, 720px);
  padding: 12px 16px;
  border-radius: 16px;
  font-size: 14px;
  line-height: 1.65;
  box-shadow: 0 2px 8px rgba(80, 60, 30, 0.06);
}
.ai-bubble {
  background: #fff;
  border: 1px solid var(--border);
  border-top-left-radius: 4px;
  color: #3d382f;
}
.user-bubble {
  background: var(--ink);
  color: #f5efe4;
  border-top-right-radius: 4px;
}

.bubble-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
  font-size: 11px;
}
.ai-bubble .bubble-who { font-weight: 700; color: var(--primary-dark); }
.user-bubble .bubble-who { font-weight: 600; color: #c9bda9; }
.fu-tag {
  border-radius: 999px;
  background: var(--primary-soft);
  padding: 1px 8px;
  font-size: 10px;
  font-weight: 700;
  color: var(--primary-dark);
}
.bubble-tools { margin-left: auto; display: flex; gap: 4px; }
.mini-tool {
  border: none;
  background: transparent;
  border-radius: 999px;
  padding: 1px 7px;
  font-size: 10px;
  font-weight: 600;
  color: var(--text-4);
  cursor: pointer;
}
.mini-tool:hover { background: #fdf6ec; color: var(--primary-dark); }
.mini-tool.ok { background: var(--teal-soft); color: var(--ok); }
.bubble-time { font-size: 10px; opacity: 0.6; }
.bubble-text { white-space: pre-wrap; word-break: break-word; }

.stream-caret {
  display: inline-block;
  width: 2px;
  height: 15px;
  margin-left: 3px;
  vertical-align: -2px;
  background: var(--brand);
  animation: blink 0.9s step-end infinite;
}
@keyframes blink { 50% { opacity: 0; } }

/* 总评与逐题 */
.eval-card {
  border-radius: 16px;
  border: 1px solid var(--border);
  border-left: 4px solid var(--brand);
  background: #fff;
  padding: 16px 18px;
}
.eval-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 8px; }
.eval-head h4 { margin: 0; font-size: 14px; color: var(--primary-dark); }
.btn-sm { padding: 7px 14px; font-size: 12px; }
.eval-card p { margin: 0; font-size: 13px; line-height: 1.7; color: var(--text-2); }

.qscores-box { display: flex; flex-direction: column; gap: 10px; }
.qscores-box h4 { margin: 4px 0 0; font-size: 13px; color: var(--ink); }
.qscore-card {
  border-radius: 14px;
  border: 1px solid var(--border);
  background: #fff;
  padding: 14px 16px;
}
.qscore-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 6px; }
.q-badge {
  border-radius: 999px;
  background: #f6e7d5;
  padding: 2px 8px;
  font-size: 10px;
  font-weight: 700;
  color: #a3703f;
}
.qscore-sum { font-size: 12px; color: var(--text-3); }
.qscore-q { margin: 0 0 8px; font-size: 13px; font-weight: 600; color: #3d382f; }
.qscore-dims { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 6px 14px; }
.dim-row { display: flex; align-items: center; gap: 6px; font-size: 11px; }
.dim-name { min-width: 56px; color: var(--text-2); }
.dim-bar { flex: 1; height: 6px; border-radius: 999px; background: #ede2cf; overflow: hidden; }
.dim-fill { height: 100%; border-radius: 999px; background: var(--brand); }
.dim-val { width: 24px; text-align: right; font-weight: 700; color: var(--ink); }

.room-err { margin: 0; padding: 6px 16px; background: #fff1ec; font-size: 12px; color: var(--danger); text-align: center; }

/* 输入栏 */
.room-input {
  border-top: 1px solid var(--border);
  background: #fff;
  padding: 12px 18px;
}
.input-row { display: flex; gap: 10px; align-items: center; }
.input-row .input { flex: 1; }

.rec-strip {
  display: flex;
  align-items: center;
  gap: 10px;
  border-radius: 999px;
  border: 1px solid #ffd9c9;
  background: #fff7ef;
  padding: 8px 14px;
}
.rec-dot { width: 9px; height: 9px; border-radius: 50%; background: var(--brand); animation: blink 1s infinite; }
.rec-time { font-size: 12px; font-weight: 700; color: var(--primary-dark); white-space: nowrap; }
.wave-bars { flex: 1; display: flex; align-items: center; justify-content: center; gap: 3px; height: 24px; overflow: hidden; }
.wave-bar { width: 3px; border-radius: 999px; background: var(--brand); opacity: 0.75; }
.rec-cancel { border: none; background: none; font-size: 12px; color: var(--text-3); cursor: pointer; }
.rec-stop { border: none; border-radius: 999px; background: var(--brand); color: #fff; padding: 6px 12px; font-size: 11px; font-weight: 700; cursor: pointer; }

.room-ended {
  border-top: 1px solid var(--border);
  background: #fff;
  padding: 12px 16px;
  text-align: center;
  font-size: 12px;
  color: var(--text-3);
}

@media (max-width: 720px) {
  .scene-cards, .diff-cards, .two-cols { grid-template-columns: 1fr; }
  .bubble { max-width: 86%; }
  .step-name { display: none; }
}
</style>
