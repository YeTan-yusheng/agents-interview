# AI 模拟面试系统（Multi-Agent · LangGraph · 全栈生产级）

基于 FastAPI + LangGraph + MySQL + Vue 3 (TypeScript) 构建的多场景 AI 模拟面试平台，支持**求职面试**与**考研复试**双场景、会前并发情报调研、动态追问与独立评分、全量复盘报告、语音交互（TTS/ASR）、生产级账号安全与 Checkpoint 自动裁剪。

---

## ✨ 核心特性

- **双场景多轮面试引擎**：内置「求职面试（HR / 技术 / 总监）」与「考研复试（英语口语 / 专业综合 / 综合面试）」两套场景定义、轮次配置、独立评分维度与提示词防注入护栏。
- **8 Agent 协同 + 会前准备链**：开场时并发执行简历深挖、岗位/专业画像、联网情报调研（Tavily / Bing）与分轮题库生成，并通过 SSE 实时推送准备进度与首题流式输出。
- **导演调度 & 独立评分**：`DirectorAgent` 基于停机信号与追问上限实时决策「深挖追问 / 切换新题 / 轮次流转 / 结束面试」；`EvaluatorAgent` 在后台独立完成逐题多维打分（对局中隐藏分数，完赛后统一揭晓）。
- **赛后复盘与导出**：`ReviewCoachAgent` 生成含 SVG 能力雷达、逐题维度明细、30 天可勾选改进计划与 Markdown 全文的复盘报告，支持 `.md` 下载、复制与打印存 PDF。
- **语音拟真交互**：支持面试官按轮次切换音色朗读（TTS）与候选人语音作答转写（ASR，120s 上限），未配置语音密钥时自动降级为纯文字模式。
- **生产级安全与配额**：IP + 账号双维度登录防爆破锁定、邮箱验证码注册/重置密码、`token_epoch` 改密全端失效、12MB 上传网关拦截、单账号会话配额与全接口频控。
- **Checkpoint 生命周期管理**：`AsyncSqliteSaver` 支持后台定时与管理员手动触发两级清理（孤儿/过期会话整链删除 + 会话内旧步数裁剪）。
- **CI/CD 与一键容器化**：内置 GitHub Actions（MySQL 8 服务容器后端测试 + Node 22 前端构建）与 Docker Compose 三服务编排。

---

## 🏗️ 系统架构

```mermaid
flowchart LR
    B["浏览器<br/>Vue 3 + TS + Pinia"]
    N["Nginx<br/>静态托管 · /api 反代<br/>SSE 关缓冲 · 12MB 限流"]
    F["FastAPI<br/>JWT(epoch) · 限流 · SSE"]
    G["LangGraph 图<br/>prep / ingest / evaluate<br/>route / ask_llm / finish / score"]
    CP[("AsyncSqliteSaver<br/>流程状态 + 自动裁剪")]
    DB[("MySQL 8<br/>用户 / 会话 / 评分 / 报告")]
    LLM["LLM & 语音服务<br/>OpenAI 兼容协议"]

    B -- "同源 /api" --> N
    N -- "静态资源" --> B
    N -- "反向代理" --> F
    F -- "ainvoke / astream_events" --> G
    G -- "Super-step 落盘" --> CP
    G -- "调用" --> LLM
    F -- "事务投影" --> DB
```

---

## 🚀 快速启动（Docker Compose）

```bash
# 1. 克隆仓库
git clone https://github.com/YeTan-yusheng/agents-interview.git
cd agents-interview

# 2. 复制环境变量模板并填入必填项（MYSQL_ROOT_PASSWORD、JWT_SECRET、LLM_*）
cp .env.example .env

# 3. 一条命令启动全栈（MySQL + FastAPI + Nginx 前端）
docker compose up -d --build

# 4. 访问 http://localhost:8080
```

> 容器拓扑：`nginx(8080) → FastAPI(容器内 8000，宿主机 127.0.0.1:18000 仅供调试) → MySQL(容器网络内)`。

---

## 💻 本地开发与测试

```bash
# 1. 后端（Python 3.13，需准备 backend/.env 指向本地 MySQL）
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload          # Swagger: http://127.0.0.1:8000/docs

# 运行后端全量测试
pytest -q

# 2. 前端（Node 22）
cd frontend
npm ci
npm run dev                            # Vite 代理 /api → 127.0.0.1:8000
npx vue-tsc -b && npm run build
```

---

## 📡 核心 API 一览

| 模块 | 方法 | 路径 | 说明 |
|---|---|---|---|
| 用户与安全 | `GET` | `/api/users/config` | 查询是否开启邮箱验证 |
| 用户与安全 | `POST` | `/api/users` | 注册用户（支持昵称/邮箱与验证码） |
| 用户与安全 | `POST` | `/api/users/login` | 用户名或邮箱登录（防爆破限流） |
| 用户与安全 | `POST` | `/api/users/verify-email` | 核销注册邮箱验证码 |
| 用户与安全 | `POST` | `/api/users/password/forgot` / `reset` | 邮箱验证码找回与重置密码 |
| 用户与安全 | `POST` | `/api/users/password/change` | 改密并递增 `token_epoch` 刷新令牌 |
| 用户与安全 | `GET` / `PATCH` | `/api/users/me` | 读取或更新当前用户信息 |
| 场景与材料 | `GET` | `/api/scenes` | 获取可用面试场景与轮次定义 |
| 场景与材料 | `POST` | `/api/material/extract` | 上传 PDF/图片/文本提取简历或 JD |
| 面试对局 | `POST` | `/api/interview/start` | **SSE 流式**：会前准备进度 + 首题流式输出 |
| 面试对局 | `POST` | `/api/interview/{id}/answer` | **SSE 流式**：提交回答 + 动态追问/轮转 |
| 面试对局 | `POST` | `/api/interview/{id}/finish` | 结束面试并生成总评与复盘报告 |
| 面试对局 | `GET` | `/api/interview/{id}/report` | 获取全量复盘报告（雷达/逐题/计划） |
| 面试对局 | `DELETE` | `/api/interview/{id}` | 级联删除会话、评分与 checkpoint |
| 语音交互 | `GET` | `/api/speech/status` | 查询语音能力是否可用 |
| 语音交互 | `POST` | `/api/speech/synthesize` / `transcribe` | TTS 语音合成 / ASR 语音转文字 |
| 运维管理 | `GET` | `/api/admin/stats` | 管理员统计（含 checkpoint 占用与策略） |
| 运维管理 | `POST` | `/api/admin/maintenance/prune` | 管理员手动触发一次 checkpoint 裁剪 |
| 健康检查 | `GET` | `/health` / `/db-check` | 应用与数据库健康检查 |

---

## ✅ 生产部署检查清单

1. **密钥与口令**：在 `.env` 中配置高强度 `MYSQL_ROOT_PASSWORD` 与 `JWT_SECRET`（至少 32 位随机字符）。
2. **管理员白名单**：设置 `ADMIN_USERNAMES=your_admin_name`（默认空，禁止普通账号访问 `/api/admin/*`）。
3. **邮箱验证与 SMTP**：生产环境如需开启注册验证，设置 `REQUIRE_EMAIL_VERIFICATION=true` 并填写 `MAIL_HOST`、`MAIL_USERNAME`、`MAIL_PASSWORD`、`MAIL_FROM`。
4. **反向代理与大小限制**：若外层额外挂载 Nginx / Caddy，请确保透传 `X-Forwarded-For` 并放行至少 `12m` 请求体（供简历/图片上传与语音提交）。
5. **数据持久化与备份**：定期备份 Docker 卷 `mysql_data` 与 `checkpoint_data`，并根据并发量微调 `CHECKPOINT_KEEP_LAST` 与 `CHECKPOINT_TTL_DAYS`。

---

## 📄 License

MIT
