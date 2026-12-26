import { reactive } from 'vue'
import { api } from './api'

function initialMonth() {
  const d = new Date(Date.now() - 4 * 3600 * 1000)
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  return `${y}-${m}`
}

export const store = reactive({
  month: initialMonth(),
  authenticated: false,
  authChecked: false,
  syncStatus: null,
  categories: [],
  toast: null
})

let toastTimer = null
export function showToast(message, type = 'info') {
  store.toast = { message, type }
  if (toastTimer) clearTimeout(toastTimer)
  toastTimer = setTimeout(() => {
    store.toast = null
    toastTimer = null
  }, type === 'error' ? 4500 : 2600)
}

export async function checkAuth() {
  try {
    await api('/auth/me')
    store.authenticated = true
  } catch (e) {
    if (e.status === 401) {
      store.authenticated = false
    } else {
      throw e
    }
  } finally {
    store.authChecked = true
  }
  return store.authenticated
}

export async function loadSyncStatus() {
  try {
    store.syncStatus = await api('/sync/status')
  } catch (e) {
    if (e.status !== 401) console.warn('sync status:', e)
  }
}

export async function loadCategories() {
  try {
    const r = await api('/categories')
    store.categories = r.items || []
  } catch (e) {
    if (e.status !== 401) console.warn('categories:', e)
  }
}

export function categoryLabel(code) {
  const c = store.categories.find((x) => x.code === code)
  return c ? c.name : code
}

export function syncSummaryText(st) {
  if (!st) return '同步状态读取中…'
  if (!st.last_attempt_at) return '尚未同步'
  if (st.last_status === 'failed') return '最近同步失败'
  const ago = st.hours_since_last_success
  if (ago === null || ago === undefined) return '尚未成功同步'
  if (ago < 1) return `最后同步：${Math.round(ago * 60)} 分钟前`
  if (ago < 48) return `最后同步：${Math.round(ago)} 小时前`
  return `最后同步：${Math.round(ago / 24)} 天前`
}
