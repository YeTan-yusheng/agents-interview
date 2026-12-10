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
  <div class="card auth-card fade-up">
    <div class="brand">面</div>
    <h1>AI 模拟面试系统</h1>
    <p class="sub">{{ mode === "login" ? "登录以开始你的模拟面试" : "通过绑定邮箱重置密码" }}</p>

    <form v-if="mode === 'login'" @submit.prevent="doLogin">
      <div class="field">
        <label for="username">用户名或邮箱</label>
        <input id="username" v-model="username" class="input" autocomplete="username" />
      </div>
      <div class="field">
        <label for="password">密码</label>
        <input id="password" v-model="password" class="input" type="password"
               autocomplete="current-password" />
      </div>
      <p v-if="info" class="ok-tip">{{ info }}</p>
      <p v-if="error" class="err">{{ error }}</p>
      <button class="btn btn-primary btn-block" :disabled="busy || !username.trim() || !password">
        {{ busy ? "登录中…" : "登录" }}
      </button>
    </form>

    <form v-else @submit.prevent="doReset">
      <div class="field">
        <label for="f-email">注册邮箱</label>
        <div class="inline-row">
          <input id="f-email" v-model="resetEmail" class="input" type="email" />
          <button
            type="button"
            class="btn btn-ghost"
            :disabled="busy || cooldown > 0 || !resetEmail.trim()"
            @click="sendResetCode"
          >
            {{ cooldown > 0 ? `${cooldown}s` : "发验证码" }}
          </button>
        </div>
      </div>
      <div class="field">
        <label for="f-code">6 位验证码</label>
        <input id="f-code" v-model="resetCode" class="input" maxlength="6" />
      </div>
      <div class="field">
        <label for="f-new">新密码（至少 6 位）</label>
        <input id="f-new" v-model="newPassword" class="input" type="password" autocomplete="new-password" />
      </div>
      <p v-if="info" class="ok-tip">{{ info }}</p>
      <p v-if="error" class="err">{{ error }}</p>
      <button
        class="btn btn-primary btn-block"
        :disabled="busy || !resetEmail.trim() || resetCode.trim().length !== 6 || newPassword.length < 6"
      >
        {{ busy ? "提交中…" : "确认重置密码" }}
      </button>
    </form>

    <p class="links">
      <template v-if="mode === 'login'">
        没有账号？<RouterLink to="/register">去注册</RouterLink>
        <span class="sep">·</span>
        <a href="#" @click.prevent="mode = 'forgot'; error = ''; info = ''">忘记密码</a>
      </template>
      <template v-else>
        <a href="#" @click.prevent="mode = 'login'; error = ''; info = ''">返回登录</a>
      </template>
    </p>
  </div>
</template>

<style scoped>
.brand {
  width: 54px;
  height: 54px;
  margin: 0 auto 16px;
  border-radius: 15px;
  background: linear-gradient(135deg, var(--primary), #7aa2ff);
  color: #fff;
  font-size: 26px;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 6px 18px rgba(47, 107, 255, 0.35);
}
.inline-row {
  display: flex;
  gap: 8px;
}
.inline-row .input {
  flex: 1;
}
.ok-tip {
  color: var(--ok);
  font-size: 13px;
  margin-bottom: 10px;
}
.sep {
  margin: 0 6px;
  color: var(--text-3);
}
</style>
