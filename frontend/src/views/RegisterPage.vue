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
  <div class="card auth-card fade-up">
    <div class="brand">面</div>
    <h1>{{ step === "form" ? "创建账号" : "验证邮箱" }}</h1>
    <p class="sub">{{ step === "form" ? "注册后立即开始第一场模拟面试" : `已向 ${email} 发送验证码` }}</p>

    <form v-if="step === 'form'" @submit.prevent="doRegister">
      <div class="field">
        <label for="r-username">用户名（2~20 位字母/数字/下划线）</label>
        <input id="r-username" v-model="username" class="input" autocomplete="username" />
      </div>
      <div class="field">
        <label for="r-nickname">昵称（可选）</label>
        <input id="r-nickname" v-model="nickname" class="input" maxlength="40" />
      </div>
      <div class="field">
        <label for="r-email">邮箱{{ requireEmail ? "（必填，用于验证与找回密码）" : "（可选，用于找回密码）" }}</label>
        <input id="r-email" v-model="email" class="input" type="email" autocomplete="email" />
      </div>
      <div class="field">
        <label for="r-password">密码（至少 6 位）</label>
        <input id="r-password" v-model="password" class="input" type="password"
               autocomplete="new-password" />
      </div>
      <div class="field">
        <label for="r-password2">确认密码</label>
        <input id="r-password2" v-model="password2" class="input" type="password"
               autocomplete="new-password" />
      </div>
      <p v-if="error" class="err">{{ error }}</p>
      <button
        class="btn btn-primary btn-block"
        :disabled="busy || !username.trim() || !password || !password2 || (requireEmail && !email.trim())"
      >
        {{ busy ? "注册中…" : requireEmail ? "下一步：验证邮箱" : "注册并登录" }}
      </button>
    </form>

    <form v-else @submit.prevent="doVerify">
      <div class="field">
        <label for="r-code">6 位邮箱验证码</label>
        <input id="r-code" v-model="code" class="input" maxlength="6" />
      </div>
      <p v-if="info" class="ok-tip">{{ info }}</p>
      <p v-if="error" class="err">{{ error }}</p>
      <div class="verify-actions">
        <button class="btn btn-primary" :disabled="busy || code.trim().length !== 6">
          {{ busy ? "验证中…" : "完成验证并登录" }}
        </button>
        <button type="button" class="btn btn-ghost" :disabled="busy || cooldown > 0" @click="doResend">
          {{ cooldown > 0 ? `重发 (${cooldown}s)` : "重发验证码" }}
        </button>
      </div>
    </form>

    <p class="links">
      已有账号？<RouterLink to="/login">去登录</RouterLink>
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
.ok-tip {
  color: var(--ok);
  font-size: 13px;
  margin-bottom: 10px;
}
.verify-actions {
  display: flex;
  gap: 8px;
}
.verify-actions .btn-primary {
  flex: 1;
}
</style>
