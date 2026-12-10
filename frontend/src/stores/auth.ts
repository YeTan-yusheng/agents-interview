import { ref } from 'vue';
import { defineStore } from 'pinia';
import type { TokenResponse, User } from '../types/user';
import { login as loginApi, fetchMe } from '../api/user';
import { TOKEN_KEY } from '../api/client';

export const useAuthStore = defineStore('auth', () => {
    const token = ref<string | null>(localStorage.getItem(TOKEN_KEY));
    const user = ref<User | null>(null);

    function setToken(newToken: string) {
        token.value = newToken;
        localStorage.setItem(TOKEN_KEY, newToken);
    }

    async function login(username: string, password: string) {
        const t: TokenResponse = await loginApi({ username, password });
        setToken(t.access_token);
    }

    async function loadMe(){
        if (!token.value) 
            return;
        user.value = await fetchMe();
    }

    function logout() {
        token.value = null;
        user.value = null;
        localStorage.removeItem(TOKEN_KEY);
    }

    return { token, user, setToken, login, loadMe, logout };
})