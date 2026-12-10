<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import { useRouter } from "vue-router";
import { createUser, fetchAuthConfig, resendCode, verifyEmail } from "../api/user";
import { useAuthStore } from "../stores/auth";

const router = useRouter();
const auth = useAuthStore();
const username = ref("");
const nickname = ref("");
const email = ref("");
const password = ref("");
const password2 = ref("");
const requireEmail = ref(false);

const step = ref<"form" | "verify">("form");
const code = ref("");
const info = ref("");
const error = ref("");
const busy = ref(false);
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

onMounted(async () => {
  try {
    const cfg = await fetchAuthConfig();
    requireEmail.value = cfg.require_email_verification;
  } catch {
    requireEmail.value = false;
  }
});

onUnmounted(() => {
  if (timer) window.clearInterval(timer);
});

async function doRegister() {
  if (busy.value) return;
  error.value = "";
  info.value = "";
  if (password.value !== password2.value) {
    error.value = "两次输入的密码不一致";
    return;
  }
  busy.value = true;
  try {
    const res = await createUser({
      username: username.value.trim(),
      password: password.value,
      nickname: nickname.value.trim(),
      email: email.value.trim() || undefined,
    });
    if (res.verification_required) {
      step.value = "verify";
      startCooldown();
      info.value = res.dev_code
        ? `开发模式验证码：${res.dev_code}`
        : "验证码已发送至您的邮箱，请输入 6 位验证码完成验证";
      return;
    }
    await auth.login(username.value.trim(), password.value);
    await router.push("/user");
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}

async function doVerify() {
  if (busy.value) return;
  error.value = "";
  busy.value = true;
  try {
    await verifyEmail(email.value.trim(), code.value.trim());
    await auth.login(username.value.trim(), password.value);
    await router.push("/user");
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}

async function doResend() {
  if (busy.value || cooldown.value > 0) return;
  error.value = "";
  busy.value = true;
  try {
    const res = await resendCode(email.value.trim(), "register");
    startCooldown();
    info.value = res.dev_code
      ? `开发模式验证码：${res.dev_code}`
      : "新验证码已发送至您的邮箱";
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
          <template v-if="step === 'verify'">
            <rect x="3" y="5" width="18" height="14" rx="2" />
            <path d="M3 7l9 6 9-6" />
          </template>
          <template v-else>
            <path d="M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8z" />
            <path d="M4 20a8 8 0 0 1 16 0" />
          </template>
        </svg>
      </div>

      <h1>{{ step === "form" ? "创建账号" : "验证邮箱" }}</h1>
      <p class="auth-sub">
        {{ step === "form" ? "注册后即可开启多 Agent 模拟面试" : `已向 ${email} 发送验证码` }}
      </p>

      <div v-if="step === 'form'" class="mode-switch">
        <RouterLink to="/login" class="mode-tab">登录</RouterLink>
        <span class="mode-tab active">注册</span>
      </div>

      <form v-if="step === 'form'" class="auth-form" @submit.prevent="doRegister">
        <div class="field">
          <label for="r-username">用户名（2~20 位字母/数字/下划线）</label>
          <input id="r-username" v-model="username" class="input" autocomplete="username" placeholder="如 zhangsan" />
        </div>
        <div class="field">
          <label for="r-nickname">昵称（可选）</label>
          <input id="r-nickname" v-model="nickname" class="input" maxlength="40" placeholder="留空则展示用户名" />
        </div>
        <div class="field">
          <label for="r-email">邮箱{{ requireEmail ? "（必填，用于验证与找回密码）" : "（可选，用于找回密码）" }}</label>
          <input id="r-email" v-model="email" class="input" type="email" autocomplete="email" placeholder="name@example.com" />
        </div>
        <div class="field">
          <label for="r-password">密码（至少 6 位）</label>
          <input id="r-password" v-model="password" class="input" type="password" autocomplete="new-password" placeholder="至少 6 位" />
        </div>
        <div class="field">
          <label for="r-password2">确认密码</label>
          <input id="r-password2" v-model="password2" class="input" type="password" autocomplete="new-password" placeholder="再次输入密码" />
        </div>

        <p v-if="error" class="err-box">{{ error }}</p>

        <button
          class="btn btn-primary btn-block"
          :disabled="busy || !username.trim() || !password || !password2 || (requireEmail && !email.trim())"
        >
          {{ busy ? "注册中…" : requireEmail ? "下一步：验证邮箱" : "注册并登录" }}
        </button>
      </form>

      <form v-else class="auth-form" @submit.prevent="doVerify">
        <div class="field">
          <label for="r-code">6 位邮箱验证码</label>
          <input id="r-code" v-model="code" class="input code-input" maxlength="6" placeholder="000000" />
        </div>

        <p v-if="info" class="notice-box">{{ info }}</p>
        <p v-if="error" class="err-box">{{ error }}</p>

        <div class="verify-actions">
          <button class="btn btn-primary verify-submit" :disabled="busy || code.trim().length !== 6">
            {{ busy ? "验证中…" : "完成验证并登录" }}
          </button>
          <button type="button" class="btn btn-ghost resend-btn" :disabled="busy || cooldown > 0" @click="doResend">
            {{ cooldown > 0 ? `${cooldown}s 后重发` : "重发验证码" }}
          </button>
        </div>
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

.verify-actions { display: flex; gap: 8px; }
.verify-submit { flex: 1; }
.resend-btn { padding: 8px 14px; font-size: 12px; white-space: nowrap; }
</style>
