<script setup lang="ts">
import { onUnmounted, ref } from "vue";
import { useRouter } from "vue-router";
import { forgotPassword, resetPassword } from "../api/user";
import { useAuthStore } from "../stores/auth";

const router = useRouter();
const auth = useAuthStore();
const username = ref("");
const password = ref("");
const error = ref("");
const busy = ref(false);

const mode = ref<"login" | "forgot">("login");
const resetEmail = ref("");
const resetCode = ref("");
const newPassword = ref("");
const info = ref("");
const cooldown = ref(0);
let timer: number | null = null;

function startCooldown() {
  cooldown.value = 60;
  if (timer) window.clearInterval(timer);
  timer = window.setInterval(() => {
    cooldown.value -= 1;
    if (cooldown.value <= 0 && timer) {
      window.clearInterval(timer);
      timer = null;
    }
  }, 1000);
}

onUnmounted(() => {
  if (timer) window.clearInterval(timer);
});

async function doLogin() {
  if (busy.value) return;
  error.value = "";
  busy.value = true;
  try {
    await auth.login(username.value, password.value);
    await router.push("/user");
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}

async function sendResetCode() {
  if (busy.value || cooldown.value > 0 || !resetEmail.value.trim()) return;
  error.value = "";
  info.value = "";
  busy.value = true;
  try {
    const res = await forgotPassword(resetEmail.value.trim());
    startCooldown();
    info.value = res.dev_code
      ? `开发模式验证码：${res.dev_code}`
      : "验证码已发送至您的邮箱，请注意查收";
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}

async function doReset() {
  if (busy.value) return;
  error.value = "";
  info.value = "";
  busy.value = true;
  try {
    await resetPassword(resetEmail.value.trim(), resetCode.value.trim(), newPassword.value);
    mode.value = "login";
    username.value = resetEmail.value.trim();
    password.value = "";
    info.value = "密码已重置，请使用新密码登录";
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div class="auth-wrap">
    <div class="card auth-card">
      <div class="auth-icon" aria-hidden="true">
        <svg viewBox="0 0 24 24" class="icon-svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8z" />
          <path d="M4 20a8 8 0 0 1 16 0" />
        </svg>
      </div>

      <h1>{{ mode === "login" ? "登录 AI 模拟面试" : "找回密码" }}</h1>
      <p class="auth-sub">
        {{ mode === "login" ? "登录以同步你的面试记录与复盘报告" : "通过绑定邮箱验证码重置密码" }}
      </p>

      <div v-if="mode === 'login'" class="mode-switch">
        <span class="mode-tab active">登录</span>
        <RouterLink to="/register" class="mode-tab">注册</RouterLink>
      </div>

      <form v-if="mode === 'login'" class="auth-form" @submit.prevent="doLogin">
        <div class="field">
          <label for="username">用户名或邮箱</label>
          <input id="username" v-model="username" class="input" autocomplete="username" placeholder="用户名或注册邮箱" />
        </div>
        <div class="field">
          <label for="password">密码</label>
          <input id="password" v-model="password" class="input" type="password" autocomplete="current-password" placeholder="请输入密码" />
        </div>

        <div class="forgot-row">
          <button type="button" class="link-btn" @click="mode = 'forgot'; error = ''; info = ''">忘记密码？</button>
        </div>

        <p v-if="info" class="notice-box">{{ info }}</p>
        <p v-if="error" class="err-box">{{ error }}</p>

        <button class="btn btn-primary btn-block" :disabled="busy || !username.trim() || !password">
          {{ busy ? "登录中…" : "登录" }}
        </button>
      </form>

      <form v-else class="auth-form" @submit.prevent="doReset">
        <div class="field">
          <label for="f-email">注册邮箱</label>
          <div class="inline-row">
            <input id="f-email" v-model="resetEmail" class="input" type="email" placeholder="name@example.com" />
            <button
              type="button"
              class="btn btn-ghost send-btn"
              :disabled="busy || cooldown > 0 || !resetEmail.trim()"
              @click="sendResetCode"
            >
              {{ cooldown > 0 ? `${cooldown}s` : "发验证码" }}
            </button>
          </div>
        </div>
        <div class="field">
          <label for="f-code">6 位验证码</label>
          <input id="f-code" v-model="resetCode" class="input code-input" maxlength="6" placeholder="000000" />
        </div>
        <div class="field">
          <label for="f-new">新密码（至少 6 位）</label>
          <input id="f-new" v-model="newPassword" class="input" type="password" autocomplete="new-password" placeholder="至少 6 位" />
        </div>

        <p v-if="info" class="notice-box">{{ info }}</p>
        <p v-if="error" class="err-box">{{ error }}</p>

        <button
          class="btn btn-primary btn-block"
          :disabled="busy || !resetEmail.trim() || resetCode.trim().length !== 6 || newPassword.length < 6"
        >
          {{ busy ? "提交中…" : "确认重置密码" }}
        </button>

        <button type="button" class="back-link" @click="mode = 'login'; error = ''; info = ''">
          想起来了，返回登录
        </button>
      </form>
    </div>
  </div>
</template>

<style scoped>
.auth-wrap { padding: 12px 16px 40px; }

.auth-icon {
  width: 48px;
  height: 48px;
  margin: 0 auto 12px;
  border-radius: 16px;
  background-image: linear-gradient(135deg, #ff6b4a, #ffa94d);
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 8px 20px -4px rgba(255, 107, 74, 0.45);
}
.icon-svg { width: 24px; height: 24px; }

h1 { margin: 0; font-size: 20px; font-weight: 800; color: var(--ink); }
.auth-sub { margin: 6px 0 0; font-size: 13px; color: var(--text-3); }

.mode-switch {
  margin-top: 18px;
  display: flex;
  gap: 4px;
  padding: 4px;
  border-radius: 999px;
  border: 1px solid #f0e7d8;
  background: var(--paper);
}
.mode-tab {
  flex: 1;
  padding: 7px 0;
  border-radius: 999px;
  font-size: 13px;
  color: var(--text-2);
  text-decoration: none;
  transition: all 0.15s;
}
.mode-tab:hover { color: var(--brand); text-decoration: none; }
.mode-tab.active {
  background-image: linear-gradient(90deg, #ff6b4a, #ffa94d);
  color: #fff;
  font-weight: 600;
  box-shadow: 0 4px 12px -2px rgba(255, 107, 74, 0.4);
}

.auth-form { margin-top: 18px; }
.forgot-row { display: flex; justify-content: flex-end; margin: -4px 0 12px; }
.link-btn {
  border: none;
  background: none;
  padding: 0;
  font-size: 12px;
  color: var(--brand);
  cursor: pointer;
}
.link-btn:hover { text-decoration: underline; }

.inline-row { display: flex; gap: 8px; }
.inline-row .input { flex: 1; }
.send-btn { padding: 8px 14px; font-size: 12px; white-space: nowrap; }

.code-input {
  text-align: center;
  font-size: 18px;
  font-weight: 700;
  letter-spacing: 0.38em;
}

.notice-box {
  margin: 0 0 12px;
  border-radius: 12px;
  background: #fff7ed;
  padding: 9px 12px;
  font-size: 12px;
  color: #b45309;
  text-align: left;
}
.err-box {
  margin: 0 0 12px;
  border-radius: 12px;
  background: #fff1ec;
  padding: 9px 12px;
  font-size: 12px;
  color: var(--danger);
  text-align: left;
}

.back-link {
  margin-top: 14px;
  border: none;
  background: none;
  font-size: 12px;
  color: var(--text-3);
  cursor: pointer;
}
.back-link:hover { color: var(--brand); }
</style>
