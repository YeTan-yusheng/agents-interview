<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { changePassword, updateMe } from "../api/user";
import { useAuthStore } from "../stores/auth";
import { listInterviews } from "../api/interview";
import type { InterviewSummaryOut } from "../types/interview";

const router = useRouter();
const auth = useAuthStore();
const interviews = ref<InterviewSummaryOut[]>([]);

const showSettings = ref(false);
const nicknameInput = ref("");
const oldPassword = ref("");
const newPassword = ref("");
const settingsMsg = ref("");
const settingsErr = ref("");
const saving = ref(false);

const total = computed(() => interviews.value.length);
const ongoing = computed(() => interviews.value.filter((i) => i.status === "ongoing").length);
const finished = computed(() => interviews.value.filter((i) => i.status === "completed").length);
const displayName = computed(() => auth.user?.nickname || auth.user?.username || "面试者");

onMounted(async () => {
  try {
    await auth.loadMe();
    nicknameInput.value = auth.user?.nickname || "";
  } catch {
    // 401 已由 client 全局处理
  }
  try {
    interviews.value = await listInterviews();
  } catch {
    /* 401 已全局处理；后端不可达时统计留空 */
  }
});

async function saveNickname() {
  if (saving.value) return;
  settingsErr.value = "";
  settingsMsg.value = "";
  saving.value = true;
  try {
    auth.user = await updateMe(nicknameInput.value);
    settingsMsg.value = "昵称已更新";
  } catch (e) {
    settingsErr.value = (e as Error).message;
  } finally {
    saving.value = false;
  }
}

async function submitPasswordChange() {
  if (saving.value) return;
  settingsErr.value = "";
  settingsMsg.value = "";
  saving.value = true;
  try {
    const res = await changePassword(oldPassword.value, newPassword.value);
    auth.setToken(res.access_token);
    oldPassword.value = "";
    newPassword.value = "";
    settingsMsg.value = "密码已修改，当前会话凭证已自动刷新";
  } catch (e) {
    settingsErr.value = (e as Error).message;
  } finally {
    saving.value = false;
  }
}

// 右侧 LIVE 面板静态演示雷达：表达能力 / 专业深度 / 逻辑结构 / 应变抗压 / 文化匹配
const DEMO = [8.6, 7.2, 8.0, 6.8, 7.9];
function vertex(idx: number, r: number): [number, number] {
  const ang = -Math.PI / 2 + (idx * 2 * Math.PI) / 5;
  return [60 + r * Math.cos(ang), 58 + r * Math.sin(ang)];
}
function gridPts(r: number): string {
  return Array.from({ length: 5 }, (_, i) => vertex(i, r).join(",")).join(" ");
}
const dataVertices = DEMO.map((v, i) => vertex(i, (v / 10) * 42));
const dataPts = dataVertices.map((p) => p.join(",")).join(" ");

const interviewers = [
  { tag: "HR", name: "HR 面试官", role: "动机与稳定性", bg: "linear-gradient(135deg,#0e7c6b,#2aa88f)", active: false },
  { tag: "技", name: "技术面试官", role: "深度拷问", bg: "linear-gradient(135deg,#6d5bd0,#9b8bf0)", active: true },
  { tag: "总", name: "部门总监", role: "终局压测", bg: "linear-gradient(135deg,#ff6b4a,#ffa94d)", active: false },
];

const bars = [
  { name: "表达", v: 8.6 },
  { name: "深度", v: 7.2 },
  { name: "逻辑", v: 8.0 },
];

const steps = [
  {
    en: "RECON",
    title: "会前情报",
    desc: "四个 Agent 并行作业：深挖你的简历亮点、拆解岗位画像、调研公司情报、生成三轮定制题库。",
    tags: ["简历深挖", "岗位画像", "联网调研", "分轮题库"],
    bg: "linear-gradient(135deg,#0e7c6b,#2aa88f)",
  },
  {
    en: "BATTLE",
    title: "多轮对局",
    desc: "求职是 HR、技术、总监，考研是外语测试、专业课、综合面试。导演 Agent 实时判断追问或换题。",
    tags: ["动态追问", "实时多维评分", "导演调度"],
    bg: "linear-gradient(135deg,#6d5bd0,#9b8bf0)",
  },
  {
    en: "REVIEW",
    title: "复盘跃迁",
    desc: "多维雷达图定位短板（维度随场景与轮次变化），分轮小结还原得失，附赠 30 天改进计划。",
    tags: ["多维雷达", "分轮小结", "30 天计划"],
    bg: "linear-gradient(135deg,#ff6b4a,#ffa94d)",
  },
];
</script>

<template>
  <div class="home-wrap">
    <!-- ============ Hero 双栏 ============ -->
    <section class="hero">
      <div class="hero-left">
        <span class="badge-pill">
          <svg viewBox="0 0 24 24" class="pill-star" fill="currentColor">
            <path d="M12 2l2.4 7.6L22 12l-7.6 2.4L12 22l-2.4-7.6L2 12l7.6-2.4z" />
          </svg>
          8 个 Agent · LangGraph 状态机驱动
        </span>

        <h1 class="hero-title">
          上场之前<br />
          <span class="hero-grad">先赢下面试</span>
        </h1>

        <p class="hero-desc">
          欢迎回来，<strong>{{ displayName }}</strong>
          <span v-if="auth.user?.email" class="hero-email">（{{ auth.user.email }}）</span>。
          输入目标公司、简历与岗位 JD（或考研院校与个人陈述），多 Agent 为你还原真实考场。
        </p>

        <div class="hero-actions">
          <button class="btn btn-primary" @click="router.push('/interview')">
            开始模拟面试 →
          </button>
          <button class="btn btn-ghost" @click="router.push('/history')">
            历史记录
          </button>
          <button class="btn btn-ghost" @click="showSettings = !showSettings">
            {{ showSettings ? "收起账号设置" : "账号设置" }}
          </button>
        </div>

        <div class="kaoyan-row">
          <span class="kaoyan-hint">还要准备别的场？</span>
          <button class="kaoyan-link" @click="router.push('/interview?scene=kaoyan')">
            考研复试模拟（英语口语 · 专业综合 · 综合面试）→
          </button>
        </div>

        <div class="hero-stats">
          <div class="stat-item">
            <div class="stat-val">{{ total }}</div>
            <div class="stat-lbl">累计场次</div>
          </div>
          <div class="stat-item">
            <div class="stat-val stat-teal">{{ ongoing }}</div>
            <div class="stat-lbl">进行中</div>
          </div>
          <div class="stat-item">
            <div class="stat-val">{{ finished }}</div>
            <div class="stat-lbl">已完成</div>
          </div>
        </div>
      </div>

      <!-- 右：炭棕墨色 LIVE 面板 -->
      <div class="hero-right">
        <div class="live-board">
          <div class="live-grid" aria-hidden="true" />
          <div class="live-inner">
            <div class="live-head">
              <span class="live-tag">LIVE · 面试现场</span>
              <span class="live-status">
                <span class="live-dot" />
                评分进行中
              </span>
            </div>

            <div class="iv-cards">
              <div
                v-for="i in interviewers"
                :key="i.name"
                class="iv-mini"
                :class="{ active: i.active }"
              >
                <div class="avatar iv-av" :style="{ backgroundImage: i.bg }">{{ i.tag }}</div>
                <div class="iv-name">{{ i.name }}</div>
                <div class="iv-role">{{ i.role }}</div>
              </div>
            </div>

            <div class="live-radar-box">
              <svg viewBox="0 0 120 116" class="live-svg">
                <polygon :points="gridPts(42)" fill="none" stroke="#ffffff" stroke-opacity="0.14" />
                <polygon :points="gridPts(28)" fill="none" stroke="#ffffff" stroke-opacity="0.1" />
                <polygon :points="gridPts(14)" fill="none" stroke="#ffffff" stroke-opacity="0.1" />
                <line
                  v-for="(_, idx) in 5"
                  :key="idx"
                  :x1="60"
                  :y1="58"
                  :x2="vertex(idx, 42)[0]"
                  :y2="vertex(idx, 42)[1]"
                  stroke="#ffffff"
                  stroke-opacity="0.08"
                />
                <polygon
                  :points="dataPts"
                  fill="#ff8f4d"
                  fill-opacity="0.35"
                  stroke="#ff8f4d"
                  stroke-width="2"
                  stroke-linejoin="round"
                />
                <circle
                  v-for="(p, idx) in dataVertices"
                  :key="idx"
                  :cx="p[0]"
                  :cy="p[1]"
                  r="2.5"
                  fill="#ffb26b"
                />
              </svg>

              <div class="live-score-col">
                <div class="live-score-lbl">综合评估</div>
                <div class="live-score-num">
                  <span class="num-big">8.6</span>
                  <span class="num-den">/10</span>
                </div>
                <div class="live-bars">
                  <div v-for="bar in bars" :key="bar.name" class="bar-line">
                    <span class="bar-name">{{ bar.name }}</span>
                    <div class="bar-track">
                      <div class="bar-fill" :style="{ width: bar.v * 10 + '%' }" />
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div class="float-bubble float-left">「请讲讲你的 Kafka 生产调优实践」</div>
        <div class="float-bubble float-right">追问深度 +1 · 换题判定通过</div>
      </div>
    </section>

    <!-- ============ 账号设置（折叠面板） ============ -->
    <section v-if="showSettings" class="settings-sec fade-up">
      <div class="card settings-card">
        <div class="settings-head">
          <div>
            <h3>账号设置</h3>
            <p class="hint">当前账号：@{{ auth.user?.username }}（ID: {{ auth.user?.id }}）</p>
          </div>
          <button class="btn btn-ghost btn-sm" @click="showSettings = false">收起</button>
        </div>

        <div class="settings-grid">
          <div class="settings-block">
            <label for="u-nick">显示昵称</label>
            <div class="inline-row">
              <input id="u-nick" v-model="nicknameInput" class="input" maxlength="40" placeholder="设置昵称" />
              <button class="btn btn-ghost btn-sm" :disabled="saving" @click="saveNickname">保存昵称</button>
            </div>
          </div>

          <form class="settings-block" @submit.prevent="submitPasswordChange">
            <label>修改密码</label>
            <div class="pwd-row">
              <input v-model="oldPassword" class="input" type="password" placeholder="当前密码" />
              <input v-model="newPassword" class="input" type="password" placeholder="新密码（至少 6 位）" />
              <button
                class="btn btn-primary btn-sm"
                :disabled="saving || !oldPassword || newPassword.length < 6"
              >
                更新密码
              </button>
            </div>
          </form>
        </div>

        <p v-if="settingsMsg" class="ok-tip">{{ settingsMsg }}</p>
        <p v-if="settingsErr" class="err">{{ settingsErr }}</p>
      </div>
    </section>

    <!-- ============ 三步流程 ============ -->
    <section class="steps-sec">
      <div class="steps-head">
        <span class="badge-pill">HOW IT WORKS</span>
        <h2>一场面试，三个阶段</h2>
        <p>从情报备战到复盘跃迁，每个阶段都有专职 Agent 协同作战</p>
      </div>

      <div class="steps-grid">
        <div v-for="(step, idx) in steps" :key="step.title" class="card step-card">
          <span class="step-wm">{{ idx + 1 }}</span>
          <div class="step-icon" :style="{ backgroundImage: step.bg }">
            <span>0{{ idx + 1 }}</span>
          </div>
          <div class="step-en">{{ step.en }}</div>
          <h3>{{ step.title }}</h3>
          <p>{{ step.desc }}</p>
          <div class="step-tags">
            <span v-for="tag in step.tags" :key="tag" class="step-tag">{{ tag }}</span>
          </div>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.home-wrap {
  max-width: 1152px;
  margin: 0 auto;
  padding: 28px 20px 20px;
}

.hero {
  display: grid;
  grid-template-columns: 1.05fr 0.95fr;
  gap: 36px;
  align-items: center;
  padding: 18px 0 36px;
}

.pill-star { width: 14px; height: 14px; }

.hero-title {
  margin: 18px 0 0;
  font-size: 46px;
  font-weight: 900;
  line-height: 1.15;
  letter-spacing: -0.02em;
  color: var(--ink);
}
.hero-grad {
  background-image: linear-gradient(110deg, #ff6b4a 10%, #ff8f4d 50%, #f5a623 90%);
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
}
.hero-desc {
  margin: 18px 0 0;
  max-width: 480px;
  font-size: 15px;
  line-height: 1.75;
  color: var(--text-2);
}
.hero-email { color: var(--text-3); font-size: 13px; }

.hero-actions {
  margin-top: 24px;
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.kaoyan-row {
  margin-top: 14px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  font-size: 12px;
}
.kaoyan-hint { color: var(--text-3); }
.kaoyan-link {
  border: none;
  background: none;
  padding: 0;
  font: inherit;
  font-weight: 700;
  color: var(--primary-dark);
  cursor: pointer;
}
.kaoyan-link:hover { text-decoration: underline; }

.hero-stats {
  margin-top: 28px;
  padding-top: 20px;
  max-width: 420px;
  border-top: 1px solid var(--line);
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 14px;
}
.stat-val { font-size: 26px; font-weight: 900; color: var(--ink); }
.stat-teal { color: var(--teal); }
.stat-lbl { font-size: 12px; color: var(--text-3); margin-top: 2px; }

/* 右侧 LIVE 面板 */
.hero-right { position: relative; }
.live-board {
  position: relative;
  overflow: hidden;
  border-radius: 24px;
  background: var(--ink);
  padding: 26px;
  box-shadow: 0 24px 48px -18px rgba(130, 100, 60, 0.45);
}
.live-grid {
  position: absolute;
  inset: 0;
  opacity: 0.07;
  pointer-events: none;
  background-image: linear-gradient(#fff 1px, transparent 1px), linear-gradient(90deg, #fff 1px, transparent 1px);
  background-size: 28px 28px;
}
.live-inner { position: relative; }
.live-head { display: flex; justify-content: space-between; align-items: center; }
.live-tag { font-size: 11px; letter-spacing: 0.14em; color: #a89c8a; font-weight: 600; }
.live-status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border-radius: 999px;
  background: rgba(14, 124, 107, 0.22);
  padding: 4px 10px;
  font-size: 11px;
  font-weight: 600;
  color: #5fd4bd;
}
.live-dot { width: 6px; height: 6px; border-radius: 50%; background: #5fd4bd; }

.iv-cards {
  margin-top: 18px;
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
}
.iv-mini {
  border-radius: 16px;
  border: 1px solid rgba(255, 255, 255, 0.1);
  background: rgba(255, 255, 255, 0.05);
  padding: 12px 8px;
  text-align: center;
}
.iv-mini.active {
  border-color: rgba(255, 143, 77, 0.6);
  background: rgba(255, 143, 77, 0.12);
}
.iv-av { width: 38px; height: 38px; margin: 0 auto; font-size: 12px; }
.iv-name { margin-top: 8px; font-size: 11px; font-weight: 600; color: #e8dfd2; }
.iv-role { font-size: 10px; color: #8a7f6e; margin-top: 2px; }

.live-radar-box {
  margin-top: 16px;
  display: flex;
  align-items: center;
  gap: 16px;
  border-radius: 16px;
  border: 1px solid rgba(255, 255, 255, 0.1);
  background: rgba(255, 255, 255, 0.05);
  padding: 14px 16px;
}
.live-svg { width: 116px; height: 112px; flex-shrink: 0; }
.live-score-col { flex: 1; min-width: 0; }
.live-score-lbl { font-size: 11px; color: #8a7f6e; }
.live-score-num { display: flex; align-items: baseline; gap: 4px; }
.num-big { font-size: 32px; font-weight: 900; color: #fff; }
.num-den { font-size: 13px; color: #8a7f6e; }
.live-bars { margin-top: 8px; display: flex; flex-direction: column; gap: 6px; }
.bar-line { display: flex; align-items: center; gap: 8px; }
.bar-name { width: 34px; font-size: 10px; color: #a89c8a; }
.bar-track { flex: 1; height: 6px; border-radius: 999px; background: rgba(255, 255, 255, 0.1); overflow: hidden; }
.bar-fill { height: 100%; border-radius: 999px; background-image: linear-gradient(90deg, #ff6b4a, #ffa94d); }

.float-bubble {
  position: absolute;
  padding: 9px 14px;
  font-size: 12px;
  border-radius: 14px;
  box-shadow: 0 12px 26px rgba(43, 38, 34, 0.18);
}
.float-left {
  left: -14px;
  top: 28px;
  transform: rotate(-3deg);
  background: #fff;
  border: 1px solid var(--border);
  color: var(--text-2);
}
.float-right {
  right: -10px;
  bottom: 44px;
  transform: rotate(2.5deg);
  background: var(--ink);
  border: 1px solid rgba(255, 255, 255, 0.12);
  color: #f0e7d6;
}

/* 账号设置卡片 */
.settings-sec { margin: 8px 0 28px; }
.settings-card { padding: 22px 24px; }
.settings-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  margin-bottom: 16px;
}
.settings-head h3 { margin: 0 0 4px; font-size: 16px; }
.settings-head p { margin: 0; }
.btn-sm { padding: 7px 14px; font-size: 12px; }

.settings-grid {
  display: grid;
  grid-template-columns: 1fr 1.4fr;
  gap: 16px;
}
.settings-block { display: flex; flex-direction: column; gap: 6px; }
.settings-block label { font-size: 12px; font-weight: 600; color: var(--text-2); }
.inline-row, .pwd-row { display: flex; gap: 8px; flex-wrap: wrap; }
.inline-row .input, .pwd-row .input { flex: 1; min-width: 130px; }
.ok-tip { margin: 10px 0 0; font-size: 13px; color: var(--ok); font-weight: 600; }

/* 三步流程 */
.steps-sec { padding: 26px 0 12px; }
.steps-head { text-align: center; }
.steps-head h2 { margin: 12px 0 6px; font-size: 28px; font-weight: 900; }
.steps-head p { margin: 0; font-size: 14px; color: var(--text-3); }

.steps-grid {
  margin-top: 28px;
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 18px;
}
.step-card {
  position: relative;
  overflow: hidden;
  padding: 24px;
  transition: transform 0.22s ease, box-shadow 0.22s ease;
}
.step-card:hover {
  transform: translateY(-3px);
  box-shadow: 0 18px 40px -16px rgba(255, 107, 74, 0.3);
}
.step-wm {
  position: absolute;
  right: 12px;
  top: -12px;
  font-size: 82px;
  font-weight: 900;
  line-height: 1;
  color: #faf0e2;
  pointer-events: none;
}
.step-icon {
  position: relative;
  width: 42px;
  height: 42px;
  border-radius: 12px;
  color: #fff;
  font-size: 14px;
  font-weight: 800;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 6px 14px rgba(80, 60, 30, 0.16);
}
.step-en {
  position: relative;
  margin-top: 16px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.14em;
  color: var(--primary-dark);
}
.step-card h3 { position: relative; margin: 4px 0 8px; font-size: 18px; font-weight: 800; }
.step-card p { position: relative; margin: 0; font-size: 13px; line-height: 1.65; color: var(--text-2); }
.step-tags { position: relative; margin-top: 14px; display: flex; flex-wrap: wrap; gap: 6px; }
.step-tag {
  border-radius: 999px;
  background: var(--paper);
  padding: 3px 10px;
  font-size: 11px;
  color: var(--text-2);
}

@media (max-width: 900px) {
  .hero { grid-template-columns: 1fr; }
  .float-bubble { display: none; }
  .settings-grid, .steps-grid { grid-template-columns: 1fr; }
  .hero-title { font-size: 34px; }
}
</style>
