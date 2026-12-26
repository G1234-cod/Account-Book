<template>
  <div>
    <div class="page-title">预算与设置 <span class="muted">{{ store.month }}</span></div>

    <!-- 预算与观察模式 -->
    <div class="card section">
      <h3>① 当月预算与观察模式</h3>
      <div v-if="budgetError" class="error-box">{{ budgetError }}</div>
      <div class="muted" v-if="budget && !budget.has_budget">该月尚未设置预算（首次设置若未指定观察模式，将默认开启观察模式）。</div>
      <div class="form-row" style="margin-top: 8px">
        <div class="field">
          <label>弹性预算额度（元）</label>
          <input v-model="budgetForm.limit" inputmode="decimal" placeholder="如 1200.00" />
        </div>
        <div class="field">
          <label>观察模式</label>
          <label class="checkbox" style="padding-top: 7px">
            <input type="checkbox" v-model="budgetForm.observation" /> 开启观察模式
          </label>
          <span class="muted">开启后隐藏今日安全线，不出现红色超支告警；关闭后显示安全线与 warning_level。次月 1 日 04:00 自动关闭。</span>
        </div>
      </div>
      <div class="btn-row">
        <button class="btn primary" :disabled="budgetSaving" @click="saveBudget">{{ budgetSaving ? '保存中…' : '保存预算' }}</button>
        <span class="muted" v-if="budget && budget.has_budget">当前额度 {{ formatYuan(budget.total_elastic_limit_cents) }} · 观察模式{{ budget.observation_mode ? '开' : '关' }}</span>
      </div>
    </div>

    <!-- 周期账单 -->
    <div class="card section">
      <h3>② 周期账单规则</h3>
      <div v-if="recurringError" class="error-box">{{ recurringError }}</div>
      <div v-if="!recurring.length" class="empty" style="padding: 14px">暂无周期账单；周期账单由 Cron 每日 04:05 兜底，错过超 24h 不追溯，同分类近似金额近 3 天已存在则跳过。</div>
      <ul class="list-simple" v-else>
        <li v-for="r in recurring" :key="r.id">
          <span>
            <strong>{{ r.name }}</strong>
            <span class="pill blue">{{ formatYuan(r.amount_cents) }}</span>
            <span class="pill">{{ categoryLabel(r.category_code) }}</span>
            <span class="pill">{{ r.day_of_month === -1 ? '每月月末' : `每月 ${r.day_of_month} 日` }}</span>
            <span class="pill" :class="r.is_active ? 'green' : ''">{{ r.is_active ? '启用' : '停用' }}</span>
            <div class="muted">下次 {{ fmtDateTime(r.next_run_at) }} · 上次 {{ r.last_run_at ? fmtDateTime(r.last_run_at) + ' / ' + (r.last_run_status || '') : '—' }}</div>
          </span>
          <span class="btn-row">
            <button class="btn small" @click="editRecurring(r)">编辑</button>
            <button class="btn small" @click="toggleRecurring(r)">{{ r.is_active ? '停用' : '启用' }}</button>
            <button class="btn small danger" @click="removeRecurring(r)">删除</button>
          </span>
        </li>
      </ul>

      <div style="border-top: 1px dashed var(--border); margin-top: 12px; padding-top: 12px">
        <div class="muted" style="margin-bottom: 6px">{{ recurringForm.id ? `编辑规则 #${recurringForm.id}` : '新建周期规则' }}</div>
        <div class="form-row three">
          <div class="field">
            <label>名称</label>
            <input v-model="recurringForm.name" placeholder="如 云服务器包月" />
          </div>
          <div class="field">
            <label>金额（元）</label>
            <input v-model="recurringForm.amount" inputmode="decimal" placeholder="59.00" />
          </div>
          <div class="field">
            <label>每月日期</label>
            <select v-model.number="recurringForm.day_of_month">
              <option :value="-1">月末（-1）</option>
              <option v-for="d in 31" :key="d" :value="d">{{ d }} 日</option>
            </select>
          </div>
          <div class="field">
            <label>交易类型</label>
            <select v-model="recurringForm.tx_type" @change="onRecurringTypeChange">
              <option v-for="(label, key) in TX_TYPE_LABELS" :key="key" :value="key">{{ label }}</option>
            </select>
          </div>
          <div class="field">
            <label>方向</label>
            <select v-model="recurringForm.direction" :disabled="recurringForm.tx_type !== 'transfer'">
              <option value="out">out</option>
              <option value="in">in</option>
            </select>
          </div>
          <div class="field">
            <label>分类</label>
            <select v-model="recurringForm.category_code" :disabled="recurringForm.tx_type !== 'expense'">
              <option v-for="c in activeCategories" :key="c.code" :value="c.code">{{ c.name }}</option>
            </select>
          </div>
          <div class="field">
            <label>正餐子标签</label>
            <select v-model="recurringForm.sub_tag" :disabled="recurringForm.tx_type !== 'expense' || recurringForm.category_code !== 'meal'">
              <option value="">无</option>
              <option value="breakfast">早餐</option>
              <option value="lunch">午餐</option>
              <option value="dinner">晚餐</option>
            </select>
          </div>
          <div class="field">
            <label>备注</label>
            <input v-model="recurringForm.note" placeholder="可空；账单备注优先规则备注" />
          </div>
          <div class="field">
            <label>状态</label>
            <label class="checkbox" style="padding-top: 7px"><input type="checkbox" v-model="recurringForm.is_active" /> 启用</label>
          </div>
        </div>
        <div class="btn-row">
          <button class="btn primary" :disabled="recurringSaving" @click="saveRecurring">{{ recurringSaving ? '保存中…' : recurringForm.id ? '保存修改' : '新建规则' }}</button>
          <button class="btn" v-if="recurringForm.id" @click="resetRecurring">取消编辑</button>
        </div>
      </div>
    </div>

    <!-- WebDAV 与告警阈值 -->
    <div class="card section">
      <h3>③ WebDAV 与同步告警</h3>
      <div v-if="webdavError" class="error-box">{{ webdavError }}</div>
      <div class="form-row">
        <div class="field">
          <label>WebDAV 地址（如 https://dav.example.com/dav）</label>
          <input v-model="wForm.webdav_url" placeholder="https://..." />
        </div>
        <div class="field">
          <label>用户名</label>
          <input v-model="wForm.webdav_username" autocomplete="off" />
        </div>
        <div class="field">
          <label>密码（{{ webdav.webdav_password_set ? '已设置；留空表示不改' : '未设置' }}）</label>
          <input v-model="wForm.webdav_password" type="password" autocomplete="new-password" placeholder="留空不修改" />
        </div>
        <div class="field">
          <label>每日同步时间（HH:MM，服务端 04:10 调度以部署配置为准）</label>
          <input v-model="wForm.sync_time" placeholder="04:10" />
        </div>
        <div class="field">
          <label>同步失败告警阈值（小时，36–48，默认 40）</label>
          <input v-model.number="wForm.alert_threshold_hours" type="number" min="36" max="48" />
          <span class="muted">控制 no_success_overdue：超过该小时未成功拉取即告警。</span>
        </div>
        <div class="field">
          <label>备份包过期阈值（小时，24–720，默认 168）</label>
          <input v-model.number="wForm.backup_stale_threshold_hours" type="number" min="24" max="720" />
          <span class="muted">控制 backup_file_stale：方案 A 按需同步下，手机备份包超过此时间未更新才告警。</span>
        </div>
      </div>
      <div class="btn-row">
        <button class="btn primary" :disabled="webdavSaving" @click="saveWebdav">{{ webdavSaving ? '保存中…' : '保存 WebDAV 设置' }}</button>
        <span class="muted">告警仅支持邮件（SMTP 环境变量）；email_configured：{{ webdav.email_configured ? '已配置' : '未配置（仅日志 + PWA 横幅）' }}</span>
      </div>
    </div>

    <!-- 同步状态与立即同步 -->
    <div class="card section">
      <h3>④ 同步状态</h3>
      <div class="kv" v-if="sync">
        <span class="k">最近尝试</span><span>{{ fmtDateTime(sync.last_attempt_at) }}（{{ sync.last_status || '—' }}）</span>
        <span class="k">最近成功</span><span>{{ fmtDateTime(sync.last_success_at) }}</span>
        <span class="k">连续失败次数</span><span>{{ sync.consecutive_failures }}</span>
        <span class="k">最后备份包</span><span style="word-break: break-all">{{ sync.last_backup_filename || '—' }}（生成于 {{ fmtDateTime(sync.last_backup_at) }}）</span>
        <span class="k">备份包年龄</span><span>{{ sync.backup_file_age_hours === null || sync.backup_file_age_hours === undefined ? '—' : sync.backup_file_age_hours + ' 小时' }}（过期阈值 {{ sync.backup_stale_threshold_hours }}h{{ sync.backup_stale ? '，已过期' : '' }}）</span>
        <span class="k">告警状态</span>
        <span>
          <span v-if="!sync.alert_active" class="pill green">正常</span>
          <span v-else class="pill red">{{ sync.alert_reasons.join('、') }}</span>
          <span class="muted" v-if="sync.last_error"> 最后错误：{{ sync.last_error }}</span>
        </span>
      </div>
      <div class="btn-row" style="margin-top: 12px">
        <button class="btn primary" :disabled="syncing" @click="syncNow">{{ syncing ? '同步中…' : '立即同步（拉取 WebDAV 最新 .pk）' }}</button>
        <span class="muted">方案 A：先打开 AutoAccounting 并退出到后台触发备份，再点此按钮；或等次日 04:10 自动拉取。</span>
      </div>
      <div v-if="syncResult" class="notice" style="margin-top: 10px">
        同步 #{{ syncResult.sync_run_id }}：{{ syncResult.status }} · 文件 {{ syncResult.backup_filename || '—' }} ·
        总行 {{ syncResult.total_rows }}，新增 {{ syncResult.inserted }}，更新 {{ syncResult.updated }}，跳过 {{ syncResult.skipped }}
        （非 CNY {{ syncResult.skipped_non_cny }} / 其他账本 {{ syncResult.skipped_other_book }} / 无效 {{ syncResult.skipped_invalid }}）
        <span v-if="syncResult.error_message"> · 错误：{{ syncResult.error_message }}</span>
      </div>
    </div>

    <!-- 导出 -->
    <div class="card section">
      <h3>⑤ 数据导出</h3>
      <div class="btn-row">
        <button class="btn" :disabled="exporting" @click="download('csv')">导出 {{ store.month }} CSV</button>
        <button class="btn" :disabled="exporting" @click="download('json')">导出 {{ store.month }} JSON</button>
        <span class="muted">导出当前选中月份全部未删除账单；金额为分；文件由你自行保管。</span>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api, apiBlob } from '../api'
import { categoryLabel, loadCategories, loadSyncStatus, showToast, store } from '../store'
import { centsToInput, formatYuan, fmtDateTime, toCents, TX_TYPE_LABELS } from '../utils'

const router = useRouter()
const activeCategories = computed(() => store.categories.filter((c) => c.is_active || c.code === 'other'))
const sync = computed(() => store.syncStatus)

function leave() {
  store.authenticated = false
  router.replace('/login')
}

// ---- budget ----
const budget = ref(null)
const budgetError = ref('')
const budgetSaving = ref(false)
const budgetForm = reactive({ limit: '', observation: false })

async function loadBudget() {
  budgetError.value = ''
  try {
    budget.value = await api(`/budgets/${store.month}`)
    budgetForm.limit = budget.value.has_budget ? centsToInput(budget.value.total_elastic_limit_cents) : ''
    budgetForm.observation = Boolean(budget.value.observation_mode)
  } catch (e) {
    if (e.status === 401) return leave()
    budgetError.value = e.message
  }
}
async function saveBudget() {
  budgetError.value = ''
  let cents
  try {
    cents = toCents(budgetForm.limit)
  } catch (e) {
    budgetError.value = e.message
    return
  }
  budgetSaving.value = true
  try {
    budget.value = await api(`/budgets/${store.month}`, {
      method: 'PUT',
      body: { total_elastic_limit_cents: cents, observation_mode: budgetForm.observation }
    })
    showToast('预算已保存', 'success')
  } catch (e) {
    if (e.status === 401) return leave()
    budgetError.value = e.message
  } finally {
    budgetSaving.value = false
  }
}

// ---- recurring ----
const recurring = ref([])
const recurringError = ref('')
const recurringSaving = ref(false)
const recurringForm = reactive({
  id: null,
  name: '',
  amount: '',
  tx_type: 'expense',
  direction: 'out',
  category_code: 'ai_infra',
  sub_tag: '',
  day_of_month: 15,
  is_active: true,
  note: ''
})

function resetRecurring() {
  Object.assign(recurringForm, {
    id: null, name: '', amount: '', tx_type: 'expense', direction: 'out', category_code: 'ai_infra',
    sub_tag: '', day_of_month: 15, is_active: true, note: ''
  })
  recurringError.value = ''
}
function onRecurringTypeChange() {
  if (recurringForm.tx_type === 'expense') recurringForm.direction = 'out'
  else if (recurringForm.tx_type === 'transfer') recurringForm.direction = 'out'
  else if (['lend'].includes(recurringForm.tx_type)) recurringForm.direction = 'out'
  else recurringForm.direction = 'in'
  if (recurringForm.tx_type !== 'expense') {
    recurringForm.category_code = 'other'
    recurringForm.sub_tag = ''
  }
}
async function loadRecurring() {
  recurringError.value = ''
  try {
    const r = await api('/recurring')
    recurring.value = r.items
  } catch (e) {
    if (e.status === 401) return leave()
    recurringError.value = e.message
  }
}
function editRecurring(r) {
  Object.assign(recurringForm, {
    id: r.id,
    name: r.name,
    amount: centsToInput(r.amount_cents),
    tx_type: r.tx_type,
    direction: r.direction,
    category_code: r.category_code,
    sub_tag: r.sub_tag || '',
    day_of_month: r.day_of_month,
    is_active: r.is_active,
    note: r.note || ''
  })
  window.scrollTo({ top: 0, behavior: 'smooth' })
}
async function saveRecurring() {
  recurringError.value = ''
  let cents
  try {
    cents = toCents(recurringForm.amount)
  } catch (e) {
    recurringError.value = e.message
    return
  }
  const body = {
    name: recurringForm.name.trim(),
    amount_cents: cents,
    tx_type: recurringForm.tx_type,
    direction: recurringForm.direction,
    category_code: recurringForm.category_code,
    sub_tag: recurringForm.tx_type === 'expense' && recurringForm.category_code === 'meal' ? recurringForm.sub_tag || '' : '',
    day_of_month: Number(recurringForm.day_of_month),
    is_active: Boolean(recurringForm.is_active),
    note: recurringForm.note || ''
  }
  recurringSaving.value = true
  try {
    if (recurringForm.id) await api(`/recurring/${recurringForm.id}`, { method: 'PATCH', body })
    else await api('/recurring', { method: 'POST', body })
    showToast('周期规则已保存', 'success')
    resetRecurring()
    await loadRecurring()
  } catch (e) {
    if (e.status === 401) return leave()
    recurringError.value = e.message
  } finally {
    recurringSaving.value = false
  }
}
async function toggleRecurring(r) {
  try {
    await api(`/recurring/${r.id}`, { method: 'PATCH', body: { is_active: !r.is_active } })
    await loadRecurring()
  } catch (e) {
    if (e.status === 401) return leave()
    showToast(e.message, 'error')
  }
}
async function removeRecurring(r) {
  if (!window.confirm(`删除周期规则「${r.name}」？已生成的历史账单会保留。`)) return
  try {
    await api(`/recurring/${r.id}`, { method: 'DELETE' })
    showToast('已删除规则', 'success')
    if (recurringForm.id === r.id) resetRecurring()
    await loadRecurring()
  } catch (e) {
    if (e.status === 401) return leave()
    showToast(e.message, 'error')
  }
}

// ---- webdav ----
const webdav = ref({ webdav_password_set: false, email_configured: false })
const webdavError = ref('')
const webdavSaving = ref(false)
const wForm = reactive({
  webdav_url: '', webdav_username: '', webdav_password: '', sync_time: '04:10',
  alert_threshold_hours: 40, backup_stale_threshold_hours: 168
})
async function loadWebdav() {
  webdavError.value = ''
  try {
    const r = await api('/settings/webdav')
    webdav.value = r
    Object.assign(wForm, {
      webdav_url: r.webdav_url || '',
      webdav_username: r.webdav_username || '',
      webdav_password: '',
      sync_time: r.sync_time || '04:10',
      alert_threshold_hours: r.alert_threshold_hours,
      backup_stale_threshold_hours: r.backup_stale_threshold_hours
    })
  } catch (e) {
    if (e.status === 401) return leave()
    webdavError.value = e.message
  }
}
async function saveWebdav() {
  webdavError.value = ''
  const body = {
    webdav_url: wForm.webdav_url.trim(),
    webdav_username: wForm.webdav_username,
    sync_time: wForm.sync_time,
    alert_threshold_hours: Number(wForm.alert_threshold_hours),
    backup_stale_threshold_hours: Number(wForm.backup_stale_threshold_hours)
  }
  if (wForm.webdav_password) body.webdav_password = wForm.webdav_password
  webdavSaving.value = true
  try {
    webdav.value = await api('/settings/webdav', { method: 'PUT', body })
    wForm.webdav_password = ''
    showToast('WebDAV 设置已保存', 'success')
    await loadWebdav()
  } catch (e) {
    if (e.status === 401) return leave()
    webdavError.value = e.message
  } finally {
    webdavSaving.value = false
  }
}

// ---- sync / export ----
const syncing = ref(false)
const syncResult = ref(null)
async function syncNow() {
  syncing.value = true
  syncResult.value = null
  try {
    const r = await api('/sync/webdav', { method: 'POST' })
    syncResult.value = r
    showToast(r.status === 'failed' ? '同步失败：' + (r.error_message || '') : `同步完成：新增 ${r.inserted} 笔`, r.status === 'failed' ? 'error' : 'success')
    await loadSyncStatus()
  } catch (e) {
    if (e.status === 401) return leave()
    if (e.status === 409) showToast('已有同步任务在执行，请稍后再试', 'error')
    else showToast(e.message, 'error')
  } finally {
    syncing.value = false
  }
}

const exporting = ref(false)
async function download(format) {
  exporting.value = true
  try {
    const blob = await apiBlob(`/export?format=${format}&month=${encodeURIComponent(store.month)}`)
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `ledger-export-${store.month}.${format}`
    document.body.appendChild(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  } catch (e) {
    if (e.status === 401) return leave()
    showToast(e.message, 'error')
  } finally {
    exporting.value = false
  }
}

async function loadAll() {
  if (!store.categories.length) await loadCategories()
  await Promise.all([loadBudget(), loadRecurring(), loadWebdav(), loadSyncStatus()])
}

onMounted(loadAll)
watch(() => store.month, () => { loadBudget() })
</script>
