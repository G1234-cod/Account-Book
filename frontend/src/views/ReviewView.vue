<template>
  <div>
    <div class="page-title">
      周度抽检
      <span class="muted">待确认 {{ bills.length }} 笔（time_guess / default / 低置信度，且未复核）</span>
    </div>
    <div class="notice">抽检是后验修正：确认无误只写 reviewed_at，不改变分类、不置锁；修改会置为人工锁定。</div>
    <div v-if="error" class="error-box">{{ error }} <button class="btn small" @click="load">重试</button></div>
    <div v-if="loading"><div class="skeleton" v-for="n in 3" :key="n" style="margin-bottom: 8px"></div></div>
    <div v-else-if="!bills.length && !error" class="empty">本周没有待抽检账单</div>

    <div v-for="b in bills" :key="b.id" class="bill-row">
      <div class="bill-head">
        <div>
          <div class="bill-payee">
            {{ b.raw_payee || '（无对方）' }}
            <span class="pill blue">{{ categoryLabel(b.category_code) }}</span>
            <span v-if="b.sub_tag" class="pill">{{ SUB_TAG_LABELS[b.sub_tag] || b.sub_tag }}</span>
            <span class="pill">{{ TX_TYPE_LABELS[b.tx_type] || b.tx_type }}</span>
            <span class="pill amber">{{ b.rule_source }}</span>
            <span v-if="b.is_low_confidence" class="pill red">低置信度</span>
            <span class="pill">#{{ b.id }}</span>
          </div>
          <div class="bill-meta">{{ fmtTime(b.pay_time) }} · 业务日 {{ b.biz_date }} · 渠道 {{ CHANNEL_LABELS[b.channel] || b.channel }}</div>
          <div class="bill-meta" v-if="b.raw_text">原文：{{ b.raw_text }}</div>
          <div class="bill-meta" v-if="b.note">备注：{{ b.note }}</div>
          <div class="bill-meta" v-if="b.suggested_related_bill_id">
            系统候选关联单：<a href="#" @click.prevent="pickCandidate(b.suggested_related_bill_id)">#{{ b.suggested_related_bill_id }}</a>
          </div>
          <div class="bill-meta" v-if="candidatesFor(b).length">
            近 48h expense 候选：
            <template v-for="(c, i) in candidatesFor(b)" :key="c.id">
              <span v-if="i">、</span><a href="#" @click.prevent="pickCandidate(c.id)">#{{ c.id }} {{ c.raw_payee || c.category_code }} {{ formatYuan(c.amount_cents) }}</a>
            </template>
          </div>
        </div>
        <div style="text-align: right">
          <div class="bill-amount" :class="{ in: b.direction === 'in' }">{{ b.direction === 'in' ? '+' : '-' }}{{ formatYuan(b.amount_cents) }}</div>
        </div>
      </div>
      <div class="btn-row" style="margin-top: 8px">
        <button class="btn primary small" :disabled="busyId === b.id" @click="confirmOk(b)">✓ 确认无误</button>
        <button class="btn small" :disabled="busyId === b.id" @click="openEdit(b)">✎ 修改并确认</button>
        <button class="btn small danger" :disabled="busyId === b.id" @click="markDuplicate(b)">标记重复并移除统计</button>
      </div>
    </div>

    <!-- 修改并确认 -->
    <div class="modal-mask" v-if="editing" @click.self="editing = null">
      <div class="modal">
        <h3>修改并确认 #{{ editing.id }}</h3>
        <div v-if="editError" class="error-box">{{ editError }}</div>
        <div class="form-row">
          <div class="field">
            <label>交易类型</label>
            <select v-model="form.tx_type" @change="form.tx_type !== 'expense' && ((form.category_code = 'other'), (form.sub_tag = ''))">
              <option v-for="(label, key) in TX_TYPE_LABELS" :key="key" :value="key">{{ label }}</option>
            </select>
          </div>
          <div class="field">
            <label>分类</label>
            <select v-model="form.category_code" :disabled="form.tx_type !== 'expense'">
              <option v-for="c in activeCategories" :key="c.code" :value="c.code">{{ c.name }}</option>
            </select>
          </div>
          <div class="field">
            <label>正餐子标签</label>
            <select v-model="form.sub_tag" :disabled="form.tx_type !== 'expense' || form.category_code !== 'meal'">
              <option value="">无</option>
              <option value="breakfast">早餐</option>
              <option value="lunch">午餐</option>
              <option value="dinner">晚餐</option>
            </select>
          </div>
          <div class="field">
            <label>关联原单</label>
            <select v-model="form.related_bill_id">
              <option :value="null">无</option>
              <option v-for="opt in expenseOptions" :key="opt.id" :value="opt.id">#{{ opt.id }} {{ opt.raw_payee || opt.category_code }} {{ formatYuan(opt.amount_cents) }}</option>
            </select>
          </div>
        </div>
        <div class="field">
          <label>备注</label>
          <input v-model="form.note" />
        </div>
        <div class="btn-row">
          <button class="btn primary" :disabled="saving" @click="saveEdit">{{ saving ? '保存中…' : '保存并确认' }}</button>
          <button class="btn" @click="editing = null" :disabled="saving">取消</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'
import { categoryLabel, loadCategories, showToast, store } from '../store'
import { CHANNEL_LABELS, formatYuan, fmtTime, SUB_TAG_LABELS, TX_TYPE_LABELS } from '../utils'

const router = useRouter()
const bills = ref([])
const expenseOptions = ref([])
const loading = ref(true)
const error = ref('')
const busyId = ref(null)
const editing = ref(null)
const editError = ref('')
const saving = ref(false)
const form = reactive({ tx_type: 'expense', category_code: 'other', sub_tag: '', note: '', related_bill_id: null })
const activeCategories = computed(() => store.categories.filter((c) => c.is_active || c.code === 'other'))

function leave() {
  store.authenticated = false
  router.replace('/login')
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const r = await api('/bills?review_only=true&page_size=200')
    bills.value = r.items
    const exp = await api('/bills?tx_type=expense&page_size=200')
    expenseOptions.value = exp.items
  } catch (e) {
    if (e.status === 401) return leave()
    error.value = e.message
  } finally {
    loading.value = false
  }
}

function candidatesFor(b) {
  if (!b.pay_time) return []
  const t = new Date(b.pay_time).getTime()
  return expenseOptions.value
    .filter((x) => x.id !== b.id && x.tx_type === 'expense' && x.direction === 'out')
    .filter((x) => {
      const tx = new Date(x.pay_time).getTime()
      return tx <= t && t - tx <= 48 * 3600 * 1000 && x.amount_cents >= b.amount_cents
    })
    .slice(0, 3)
}

function pickCandidate(id) {
  window.alert(`候选关联账单 #${id}（可在“修改并确认”中设置关联原单）`)
}

async function confirmOk(b) {
  busyId.value = b.id
  try {
    await api(`/bills/${b.id}`, { method: 'PATCH', body: { reviewed: true } })
    bills.value = bills.value.filter((x) => x.id !== b.id)
    showToast(`#${b.id} 已确认无误`, 'success')
  } catch (e) {
    if (e.status === 401) return leave()
    showToast(e.message, 'error')
  } finally {
    busyId.value = null
  }
}

function openEdit(b) {
  Object.assign(form, {
    tx_type: b.tx_type,
    category_code: b.category_code,
    sub_tag: b.sub_tag || '',
    note: b.note || '',
    related_bill_id: b.suggested_related_bill_id || b.related_bill_id || null
  })
  editError.value = ''
  editing.value = b
}

async function saveEdit() {
  if (!editing.value) return
  saving.value = true
  editError.value = ''
  try {
    const payload = {
      tx_type: form.tx_type,
      category_code: form.category_code,
      sub_tag: form.tx_type === 'expense' && form.category_code === 'meal' ? form.sub_tag || '' : '',
      note: form.note || '',
      related_bill_id: form.related_bill_id ?? null,
      reviewed: true
    }
    await api(`/bills/${editing.value.id}`, { method: 'PATCH', body: payload })
    bills.value = bills.value.filter((x) => x.id !== editing.value.id)
    editing.value = null
    showToast('已修改并确认', 'success')
  } catch (e) {
    if (e.status === 401) return leave()
    editError.value = e.message
  } finally {
    saving.value = false
  }
}

async function markDuplicate(b) {
  const def = b.suggested_related_bill_id || (candidatesFor(b)[0] && candidatesFor(b)[0].id) || ''
  const raw = window.prompt('输入被判定为重复的目标原账单 id（将先标记 possible_duplicate_of 再软删除本笔）', String(def))
  if (raw === null) return
  const target = parseInt(String(raw).trim(), 10)
  if (!Number.isInteger(target) || target <= 0) {
    showToast('请输入有效的账单 id', 'error')
    return
  }
  if (!window.confirm(`将 #${b.id} 标记为与 #${target} 疑似重复并删除 #${b.id}，继续？`)) return
  busyId.value = b.id
  try {
    await api(`/bills/${b.id}`, { method: 'PATCH', body: { possible_duplicate_of: target, reviewed: true } })
    await api(`/bills/${b.id}`, { method: 'DELETE' })
    bills.value = bills.value.filter((x) => x.id !== b.id)
    showToast(`#${b.id} 已标记重复并软删除`, 'success')
  } catch (e) {
    if (e.status === 401) return leave()
    showToast(e.message, 'error')
  } finally {
    busyId.value = null
  }
}

onMounted(async () => {
  if (!store.categories.length) await loadCategories()
  await load()
})
watch(() => store.month, () => {})
</script>
