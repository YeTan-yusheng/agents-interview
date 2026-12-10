<script setup lang="ts">
const stack = [
  "FastAPI",
  "SQLAlchemy 2 (asyncmy)",
  "LangGraph",
  "MySQL",
  "Vue 3 + TypeScript",
  "Vite",
  "SSE",
  "Docker Compose",
  "Nginx",
];

const highlights = [
  {
    title: "LangGraph 状态机编排",
    desc: "会前准备链、导演调度、多轮面试官与独立评分官组成状态图，按轮次与追问信号动态路由。",
  },
  {
    title: "Checkpointer 断点续聊",
    desc: "图状态持久化到 SQLite，MySQL 同步投影会话与逐题评分明细，支持随时中断与恢复。",
  },
  {
    title: "SSE 逐字流式与语音协同",
    desc: "通过 astream_events 逐字流式输出问题，配合独立 TTS/ASR 接口实现多音色朗读与语音作答。",
  },
  {
    title: "生产级安全与容器化部署",
    desc: "IP/账号双维度登录限流、JWT token_epoch 失效控制、上传大小网关拦截与 Docker 一键编排。",
  },
];

const agentGroups = [
  {
    title: "情报组 · 会前",
    color: "#0e7c6b",
    items: ["简历深挖官", "岗位画像师", "情报调研员", "题库设计师"],
  },
  {
    title: "面试官 · 对局",
    color: "#6d5bd0",
    items: ["现场导演", "HR / 外语面试官", "技术 / 专业面试官", "总监 / 综合面试官", "多维评分官"],
  },
  {
    title: "教练 · 复盘",
    color: "#ff6b4a",
    items: ["复盘教练"],
  },
];
</script>

<template>
  <div class="about-wrap">
    <div class="card head-card">
      <span class="badge-pill">ARCHITECTURE</span>
      <h1>AI 模拟面试系统</h1>
      <p class="sub">
        Multi-Agent 拟真面试场：异步后端 + LangGraph 智能体编排 + 流式与语音交互。
      </p>
      <div class="chips">
        <span v-for="s in stack" :key="s" class="chip">{{ s }}</span>
      </div>
    </div>

    <div class="card crew-card">
      <div class="crew-left">
        <span class="crew-tag">THE CREW</span>
        <h2>多 Agent 协同阵容</h2>
        <p>导演 Agent 实时调度全场：判断追问、切换题目、推进轮次；评分 Agent 在每轮对话后独立打分。</p>
      </div>
      <div class="crew-right">
        <div v-for="g in agentGroups" :key="g.title" class="crew-group">
          <div class="group-head">
            <span class="group-dot" :style="{ background: g.color }" />
            <span class="group-title">{{ g.title }}</span>
            <span class="group-count">{{ g.items.length }}</span>
          </div>
          <ul>
            <li v-for="a in g.items" :key="a">✓ {{ a }}</li>
          </ul>
        </div>
      </div>
    </div>

    <div class="hl-grid">
      <div v-for="h in highlights" :key="h.title" class="card hl-card">
        <h3>{{ h.title }}</h3>
        <p>{{ h.desc }}</p>
      </div>
    </div>

    <div class="cta-banner">
      <h2>梦想的 offer，值得先排练一遍</h2>
      <p>现在开启一场拟真面试，多 Agent 已就位</p>
      <RouterLink to="/interview" class="cta-btn">免费开始模拟面试 →</RouterLink>
    </div>
  </div>
</template>

<style scoped>
.about-wrap {
  max-width: 1080px;
  margin: 0 auto;
  padding: 26px 20px 12px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.head-card h1 { margin: 12px 0 8px; font-size: 24px; font-weight: 900; }
.sub { margin: 0 0 16px; color: var(--text-2); font-size: 14px; line-height: 1.7; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; }
.chip {
  font-size: 12px;
  font-weight: 600;
  padding: 4px 12px;
  border-radius: 999px;
  background: var(--primary-soft);
  color: var(--primary-dark);
}

.crew-card {
  padding: 0;
  overflow: hidden;
  display: grid;
  grid-template-columns: 1fr 2fr;
}
.crew-left {
  background: var(--ink);
  color: #fff;
  padding: 28px;
}
.crew-tag {
  display: inline-block;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.1);
  padding: 4px 12px;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.1em;
  color: #ffb26b;
}
.crew-left h2 { margin: 14px 0 10px; font-size: 22px; font-weight: 900; }
.crew-left p { margin: 0; font-size: 13px; line-height: 1.65; color: #a89c8a; }

.crew-right {
  padding: 28px;
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 18px;
}
.group-head { display: flex; align-items: center; gap: 6px; margin-bottom: 10px; }
.group-dot { width: 8px; height: 8px; border-radius: 50%; }
.group-title { font-size: 13px; font-weight: 700; }
.group-count {
  border-radius: 999px;
  background: var(--paper);
  padding: 1px 7px;
  font-size: 11px;
  color: var(--text-3);
}
.crew-group ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.crew-group li { font-size: 13px; color: var(--text-2); }

.hl-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 16px;
}
.hl-card h3 { margin: 0 0 6px; font-size: 16px; font-weight: 800; }
.hl-card p { margin: 0; font-size: 13px; line-height: 1.7; color: var(--text-2); }

.cta-banner {
  border-radius: 24px;
  padding: 36px 24px;
  text-align: center;
  color: #fff;
  background-image: linear-gradient(115deg, #ff6b4a 0%, #ff8f4d 55%, #f5a623 100%);
}
.cta-banner h2 { margin: 0; font-size: 24px; font-weight: 900; }
.cta-banner p { margin: 8px 0 20px; font-size: 14px; color: rgba(255, 255, 255, 0.88); }
.cta-btn {
  display: inline-block;
  border-radius: 999px;
  background: #fff;
  padding: 11px 28px;
  font-size: 14px;
  font-weight: 800;
  color: var(--primary-dark);
  box-shadow: 0 10px 24px rgba(120, 40, 20, 0.25);
}
.cta-btn:hover { text-decoration: none; transform: translateY(-1px); }

@media (max-width: 860px) {
  .crew-card, .crew-right, .hl-grid { grid-template-columns: 1fr; }
}
</style>
