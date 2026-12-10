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
const ongoing = computed(() => interviews.value.filter(i => i.status === "ongoing").length);
const finished = computed(() => interviews.value.filter(i => i.status === "completed").length);
const displayName = computed(() => auth.user?.nickname || auth.user?.username || "?");

onMounted(async () => {
  try {
    await auth.loadMe();
    nicknameInput.value = auth.user?.nickname || "";
  } catch {
    // 401 已由 client 全局处理（登出+跳转）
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
</script>

<template>
  <div class="card home-card">
    <div class="who">
      <div class="avatar">{{ displayName.charAt(0).toUpperCase() }}</div>
      <div>
        <h1>欢迎回来，{{ displayName }}</h1>
        <p class="sub" v-if="auth.user">
          @{{ auth.user.username }}
          <span v-if="auth.user.email"> · {{ auth.user.email }}</span>
        </p>
        <p class="sub" v-else>加载中...</p>
      </div>
    </div>

    <div class="stats">
      <div class="stat">
        <span class="num">{{ total }}</span>
        <span class="label">累计场次</span>
      </div>
      <div class="stat">
        <span class="num num-ongoing">{{ ongoing }}</span>
        <span class="label">进行中</span>
      </div>
      <div class="stat">
        <span class="num num-done">{{ finished }}</span>
        <span class="label">已完成</span>
      </div>
    </div>

    <div class="actions">
      <button class="btn btn-primary" @click="router.push('/interview')">开始面试</button>
      <button class="btn btn-ghost" @click="router.push('/history')">历史记录</button>
      <button class="btn btn-ghost" @click="showSettings = !showSettings">
        {{ showSettings ? "收起设置" : "账号设置" }}
      </button>
      <button class="btn btn-ghost" @click="router.push('/about')">关于本项目</button>
    </div>

    <div v-if="showSettings" class="settings-box">
      <div class="settings-row">
        <label for="u-nick">显示昵称</label>
        <div class="inline-row">
          <input id="u-nick" v-model="nicknameInput" class="input" maxlength="40" placeholder="设置昵称" />
          <button class="btn btn-ghost" :disabled="saving" @click="saveNickname">保存</button>
        </div>
      </div>

      <form class="settings-row" @submit.prevent="submitPasswordChange">
        <label>修改密码</label>
        <div class="pwd-grid">
          <input v-model="oldPassword" class="input" type="password" placeholder="当前密码" />
          <input v-model="newPassword" class="input" type="password" placeholder="新密码（至少 6 位）" />
          <button
            class="btn btn-primary"
            :disabled="saving || !oldPassword || newPassword.length < 6"
          >
            更新密码
          </button>
        </div>
      </form>

      <p v-if="settingsMsg" class="ok-tip">{{ settingsMsg }}</p>
      <p v-if="settingsErr" class="err">{{ settingsErr }}</p>
    </div>
  </div>
</template>

<style scoped>
.home-card {
  width: 520px;
  max-width: calc(100vw - 32px);
  margin: 8vh auto 0;
}
.who {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-bottom: 24px;
}
.avatar {
  width: 52px;
  height: 52px;
  border-radius: 50%;
  background: linear-gradient(135deg, var(--primary), #7aa2ff);
  color: #fff;
  font-size: 22px;
  font-weight: 600;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 4px 14px rgba(47, 107, 255, 0.3);
}
h1 { font-size: 20px; }
.sub { color: var(--text-2); font-size: 14px; margin-top: 2px; }

.stats {
  display: flex;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  overflow: hidden;
  margin-bottom: 22px;
}
.stat {
  flex: 1;
  text-align: center;
  padding: 14px 8px;
  background: var(--primary-soft-solid);
}
.stat + .stat { border-left: 1px solid var(--border); }
.num { display: block; font-size: 22px; font-weight: 700; color: var(--primary); }
.num-ongoing { color: var(--ok); }
.num-done { color: var(--text-2); }
.label { font-size: 12px; color: var(--text-2); }

.actions { display: flex; gap: 10px; flex-wrap: wrap; }
.settings-box {
  margin-top: 20px;
  padding-top: 16px;
  border-top: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.settings-row {
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 13px;
}
.inline-row {
  display: flex;
  gap: 8px;
}
.inline-row .input {
  flex: 1;
}
.pwd-grid {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.pwd-grid .input {
  flex: 1;
  min-width: 140px;
}
.ok-tip {
  color: var(--ok);
  font-size: 13px;
}
</style>
