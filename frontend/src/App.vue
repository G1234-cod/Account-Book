<template>
  <router-view v-if="route.path === '/login'" />
  <div v-else class="app-shell">
    <header class="topbar">
      <span class="brand">个人账本</span>
      <span class="spacer"></span>
      <input class="month-input" type="month" v-model="store.month" aria-label="选择月份" />
      <span class="sync-chip" :title="syncTitle">{{ syncText }}</span>
      <button class="btn small" @click="logout">退出</button>
    </header>
    <div v-if="alertText" class="alert-banner" @click="goSettings">
      ⚠ {{ alertText }}（点击查看设置）
    </div>
    <nav class="nav">
      <router-link to="/">首页</router-link>
      <router-link to="/bills">流水</router-link>
      <router-link to="/bills/new">记一笔</router-link>
      <router-link to="/review">抽检</router-link>
      <router-link to="/categories">分类</router-link>
      <router-link to="/reconcile">对账</router-link>
      <router-link to="/settings">设置</router-link>
    </nav>
    <main class="page">
      <router-view />
    </main>
    <div v-if="store.toast" class="toast" :class="store.toast.type">{{ store.toast.message }}</div>
  </div>
</template>

<script setup>
import { computed, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from './api'
import { loadCategories, loadSyncStatus, store, syncSummaryText } from './store'

const route = useRoute()
const router = useRouter()

const syncText = computed(() => syncSummaryText(store.syncStatus))
const syncTitle = computed(() => {
  const st = store.syncStatus
  if (!st) return ''
  return `最后尝试：${st.last_attempt_at || '—'}\n最后成功：${st.last_success_at || '—'}\n备份包：${st.last_backup_filename || '—'}（生成于 ${st.last_backup_at || '—'}）`
})
const REASON_TEXT = {
  sync_failed_consecutive: '同步连续失败',
  no_success_overdue: '长时间未成功同步',
  backup_file_stale: '手机备份包长时间未更新，请打开 AutoAccounting 后退出以触发备份'
}
const alertText = computed(() => {
  const st = store.syncStatus
  if (!st) return ''
  if (st.alert_active && st.alert_reasons && st.alert_reasons.length) {
    return '同步异常：' + st.alert_reasons.map((r) => REASON_TEXT[r] || r).join('；')
  }
  if (st.last_status === 'failed') return '最近一次同步失败：' + (st.last_error || '未知错误')
  return ''
})

async function logout() {
  try {
    await api('/auth/logout', { method: 'POST' })
  } catch (e) {
    /* ignore */
  }
  store.authenticated = false
  router.replace('/login')
}

function goSettings() {
  router.push('/settings')
}

onMounted(async () => {
  if (store.authenticated) {
    await Promise.all([loadSyncStatus(), loadCategories()])
  }
})

watch(
  () => route.path,
  async () => {
    if (store.authenticated && route.path !== '/login') {
      await loadSyncStatus()
      if (!store.categories.length) await loadCategories()
    }
  }
)
</script>
