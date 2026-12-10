<script setup lang="ts">
import { computed, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useAuthStore } from "./stores/auth";

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();

const navs = [
  { path: "/user", label: "主页" },
  { path: "/interview", label: "模拟面试" },
  { path: "/history", label: "历史记录" },
  { path: "/about", label: "关于" },
];

const initial = computed(() => {
  const name = auth.user?.nickname || auth.user?.username || "";
  return name ? name.slice(0, 1).toUpperCase() : "?";
});

const displayName = computed(() => auth.user?.nickname || auth.user?.username || "");

function isActive(path: string): boolean {
  if (path === "/user") return route.path === "/user" || route.path === "/";
  if (path === "/history") return route.path.startsWith("/history") || route.path.startsWith("/report");
  return route.path.startsWith(path);
}

function doLogout() {
  auth.logout();
  void router.push("/login");
}

// 切换路由回到页顶：否则从滚到底的长列表进短页面，视口卡在底部像「点了没反应」
watch(
  () => route.path,
  () => {
    window.scrollTo({ top: 0 });
  },
);
</script>

<template>
  <div class="shell">
    <!-- 吸顶导航 -->
    <header class="topbar">
      <div class="topbar-in">
        <RouterLink to="/user" class="brand">
          <span class="brand-mark" aria-hidden="true">
            <svg viewBox="0 0 24 24" class="brand-svg" fill="none">
              <path d="M4 5h16v11H10l-4 4v-4H4z" fill="currentColor" opacity="0.95" />
              <circle cx="9" cy="10.5" r="1.1" fill="#ff6b4a" />
              <circle cx="12.5" cy="10.5" r="1.1" fill="#ff6b4a" />
              <circle cx="16" cy="10.5" r="1.1" fill="#ff6b4a" />
            </svg>
          </span>
          <span class="brand-text">
            <span class="brand-name">AI 模拟面试</span>
            <span class="brand-sub">Multi-Agent 拟真面试场</span>
          </span>
        </RouterLink>

        <!-- 胶囊导航：当前页高亮暖橙渐变胶囊 -->
        <nav class="capsule">
          <RouterLink v-for="t in navs" :key="t.path" :to="t.path"
                      class="cap" :class="{ active: isActive(t.path) }">
            {{ t.label }}
          </RouterLink>
        </nav>

        <!-- 账号区：未登录给入口，已登录给昵称 + 退出 -->
        <div class="account">
          <template v-if="auth.token">
            <RouterLink to="/user" class="who" :title="auth.user?.username || ''">
              <span class="mini-avatar">{{ initial }}</span>
              <span class="who-name">{{ displayName }}</span>
            </RouterLink>
            <button class="acct-btn" @click="doLogout">退出</button>
          </template>
          <RouterLink v-else to="/login" class="acct-btn login">登录 / 注册</RouterLink>
        </div>
      </div>
    </header>

    <!-- 主体 -->
    <main class="main">
      <RouterView />
    </main>

    <!-- 页脚 -->
    <footer class="foot">
      <div class="foot-in">
        <span>AI 模拟面试 · 多 Agent × LangGraph × 多场景拟真对局</span>
        <span class="foot-dim">会前情报 · 实时评分 · 赛后复盘</span>
      </div>
    </footer>
  </div>
</template>

<style scoped>
.shell {
  min-height: 100svh;
  display: flex;
  flex-direction: column;
}

/* --- 吸顶导航 --- */
.topbar {
  position: sticky;
  top: 0;
  z-index: 40;
  border-bottom: 1px solid rgba(239, 229, 212, 0.85);
  background: var(--surface-glass);
  backdrop-filter: blur(12px);
}
.topbar-in {
  max-width: 1152px;
  margin: 0 auto;
  padding: 10px 20px;
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
}
.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  color: var(--ink);
}
.brand:hover { text-decoration: none; }
.brand-mark {
  width: 38px;
  height: 38px;
  flex-shrink: 0;
  border-radius: 12px;
  background-image: linear-gradient(135deg, #ff6b4a, #ffa94d);
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 4px 14px rgba(255, 107, 74, 0.35);
}
.brand-svg {
  width: 20px;
  height: 20px;
}
.brand-text { display: flex; flex-direction: column; line-height: 1.2; }
.brand-name { font-weight: 800; font-size: 15px; letter-spacing: 0.02em; }
.brand-sub { font-size: 11px; color: var(--text-3); }

/* 胶囊导航 */
.capsule {
  display: flex;
  gap: 4px;
  padding: 4px;
  margin-left: auto;
  border: 1px solid #f0e7d8;
  border-radius: 999px;
  background: var(--surface);
  box-shadow: 0 1px 4px rgba(80, 60, 30, 0.06);
}
.cap {
  padding: 6px 16px;
  border-radius: 999px;
  font-size: 13px;
  color: var(--text-2);
  white-space: nowrap;
  transition: color 0.15s, background 0.15s;
}
.cap:hover { color: var(--brand); text-decoration: none; }
.cap.active {
  background-image: linear-gradient(90deg, #ff6b4a, #ffa94d);
  color: #fff;
  font-weight: 600;
  box-shadow: 0 4px 12px -2px rgba(255, 107, 74, 0.45);
}
.cap.active:hover { color: #fff; }

/* 账号区 */
.account { display: flex; align-items: center; gap: 8px; }
.who {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 5px 12px 5px 6px;
  border: 1px solid #f0e7d8;
  border-radius: 999px;
  background: var(--surface);
  font-size: 12px;
  color: var(--text-2);
}
.who:hover { border-color: var(--brand); text-decoration: none; }
.mini-avatar {
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background-image: linear-gradient(135deg, #ff6b4a, #ffa94d);
  color: #fff;
  font-size: 10px;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
}
.who-name {
  max-width: 96px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.acct-btn {
  padding: 6px 14px;
  border: 1px solid #f0e7d8;
  border-radius: 999px;
  background: var(--surface);
  font-size: 12px;
  color: var(--text-2);
  cursor: pointer;
  transition: border-color 0.15s, color 0.15s;
  text-decoration: none;
}
.acct-btn:hover { border-color: var(--brand); color: var(--brand); text-decoration: none; }
.acct-btn.login {
  background-image: linear-gradient(90deg, #ff6b4a, #ffa94d);
  color: #fff;
  border: none;
  font-weight: 600;
  box-shadow: 0 4px 12px -2px rgba(255, 107, 74, 0.42);
}

/* --- 主体与页脚 --- */
.main { flex: 1; }
.foot {
  margin-top: 40px;
  background: var(--ink);
  color: #a89c8a;
}
.foot-in {
  max-width: 1152px;
  margin: 0 auto;
  padding: 18px 20px;
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  justify-content: space-between;
  font-size: 12px;
}
.foot-dim { color: #7a7063; }

/* --- 窄屏 --- */
@media (max-width: 640px) {
  .topbar-in { padding: 8px 12px; gap: 10px; }
  .brand-sub { display: none; }
  .capsule { order: 3; width: 100%; justify-content: center; margin-left: 0; }
  .cap { flex: 1; text-align: center; padding: 7px 8px; font-size: 12px; }
  .who-name { display: none; }
}
</style>
