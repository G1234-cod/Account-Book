<template>
  <div class="login-wrap">
    <div class="card login-card">
      <h2 style="margin: 0 0 4px; color: var(--accent)">个人账本</h2>
      <p class="muted" style="margin-top: 0">输入访问口令登录（仅服务端校验，不保存明文）</p>
      <div v-if="error" class="error-box">{{ error }}</div>
      <form @submit.prevent="submit">
        <div class="field">
          <label for="password">访问口令</label>
          <input id="password" v-model="password" type="password" autocomplete="current-password" placeholder="请输入访问口令" required />
        </div>
        <button class="btn primary" type="submit" :disabled="loading" style="width: 100%; justify-content: center">
          {{ loading ? '登录中…' : '登录' }}
        </button>
      </form>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api'
import { store } from '../store'

const password = ref('')
const loading = ref(false)
const error = ref('')
const route = useRoute()
const router = useRouter()

async function submit() {
  error.value = ''
  if (!password.value) {
    error.value = '请输入访问口令'
    return
  }
  loading.value = true
  try {
    await api('/auth/login', { method: 'POST', body: { password: password.value } })
    store.authenticated = true
    store.authChecked = true
    const redirect = typeof route.query.redirect === 'string' && route.query.redirect.startsWith('/') ? route.query.redirect : '/'
    router.replace(redirect)
  } catch (e) {
    error.value = e.message || '登录失败'
  } finally {
    loading.value = false
  }
}
</script>
