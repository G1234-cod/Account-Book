<template>
  <div>
    <div class="page-title">记一笔 / 历史补录 <span class="muted">支持任意历史日期，业务日按 (支付时间 − 4h) 自动计算</span></div>
    <div class="card">
      <div v-if="error" class="error-box">{{ error }}</div>
      <form @submit.prevent="submit">
        <div class="form-row">
          <div class="field">
            <label>支付时间（本地，+08:00）</label>
            <input type="datetime-local" v-model="form.pay_time" required />
            <span class="muted">业务日预览：<strong>{{ bizPreview }}</strong>（04:00 前算前一天）</span>
          </div>
          <div class="field">
            <label>金额（元）</label>
            <input v-model="form.amount" inputmode="decimal" placeholder="如 12.50" required />
          </div>
          <div class="field">
            <label>交易类型</label>
            <select v-model="form.tx_type" @change="onTxTypeChange">
              <option v-for="(label, key) in TX_TYPE_LABELS" :key="key" :value="key">{{ label }}</option>
            </select>
          </div>
          <div class="field">
            <label>方向 {{ form.tx_type === 'expense' || form.tx_type === 'lend' ? '（固定 out）' : form.tx_type === 'transfer' ? '' : '（固定 in）' }}</label>
            <select v-model="form.direction" :disabled="form.directionLocked">
              <option value="out">out（转出/支出）</option>
              <option value="in">in（转入/收入）</option>
            </select>
          </div>
          <div class="field">
            <label>分类 {{ form.tx_type !== 'expense' ? '（非支出固定为 other）' : '' }}</label>
            <select v-model="form.category_code" :disabled="form.tx_type !== 'expense'" required>
              <option v-for="c in activeCategories" :key="c.code" :value="c.code">{{ c.name }}（{{ c.cost_type }}）</option>
            </select>
          </div>
          <div class="field">
            <label>正餐子标签（仅分类=正餐）</label>
            <select v-model="form.sub_tag" :disabled="form.tx_type !== 'expense' || form.category_code !== 'meal'">
              <option value="">无</option>
              <option value="breakfast">早餐</option>
              <option value="lunch">午餐</option>
              <option value="dinner">晚餐</option>
            </select>
          </div>
          <div class="field">
            <label>交易对方 raw_payee</label>
            <input v-model="form.raw_payee" placeholder="商户/对方名称" />
          </div>
          <div class="field">
            <label>原文 raw_text（入库前自动脱敏）</label>
            <input v-model="form.raw_text" placeholder="商品、备注等（可空）" />
          </div>
          <div class="field">
            <label>账户来源 account_from</label>
            <input v-model="form.account_from" placeholder="如 现金 / 微信零钱" />
          </div>
          <div class="field">
            <label>账户去向 account_to</label>
            <input v-model="form.account_to" placeholder="可空" />
          </div>
          <div class="field">
            <label>关联原单（仅 expense 原单）</label>
            <select v-model="form.related_bill_id">
              <option :value="null">无</option>
              <option v-for="b in expenseOptions" :key="b.id" :value="b.id">
                #{{ b.id }} {{ b.biz_date }} {{ b.raw_payee || b.category_code }} {{ formatYuan(b.amount_cents) }}
              </option>
            </select>
          </div>
          <div class="field">
            <label>备注</label>
            <input v-model="form.note" placeholder="可空" />
          </div>
        </div>
        <div class="notice">手工新建会记为 source_type=manual、is_manual_locked=1，并写审计事件。</div>
        <div class="btn-row">
          <button class="btn primary" type="submit" :disabled="submitting">{{ submitting ? '记账中…' : '保存并记账' }}</button>
          <router-link class="btn" to="/bills">返回流水</router-link>
        </div>
      </form>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'
import { loadCategories, showToast, store } from '../store'
import { bizDateFromLocal, dateTimeLocalValue, formatYuan, isoFromLocal, toCents, TX_TYPE_LABELS } from '../utils'

const router = useRouter()
const error = ref('')
const submitting = ref(false)
const expenseOptions = ref([])

const form = reactive({
  pay_time: dateTimeLocalValue(),
  amount: '',
  tx_type: 'expense',
  direction: 'out',
  category_code: 'meal',
  sub_tag: '',
  raw_payee: '',
  raw_text: '',
  account_from: '',
  account_to: '',
  related_bill_id: null,
  note: ''
})

const activeCategories = computed(() => store.categories.filter((c) => c.is_active || c.code === 'other'))
const bizPreview = computed(() => bizDateFromLocal(form.pay_time))
const directionLocked = computed(() => form.tx_type !== 'transfer')
const ALLOWED = {
  expense: ['out'],
  lend: ['out'],
  split_in: ['in'],
  refund: ['in'],
  income: ['in'],
  repay: ['in'],
  transfer: ['out', 'in']
}

function onTxTypeChange() {
  const allowed = ALLOWED[form.tx_type] || ['out']
  if (!allowed.includes(form.direction)) form.direction = allowed[0]
  if (form.tx_type !== 'expense') {
    form.category_code = 'other'
    form.sub_tag = ''
  }
}

async function submit() {
  error.value = ''
  let cents
  try {
    cents = toCents(form.amount)
  } catch (e) {
    error.value = e.message
    return
  }
  submitting.value = true
  try {
    const body = {
      pay_time: isoFromLocal(form.pay_time),
      amount_cents: cents,
      direction: form.direction,
      tx_type: form.tx_type,
      category_code: form.category_code,
      sub_tag: form.sub_tag || '',
      raw_payee: form.raw_payee || '',
      raw_text: form.raw_text || '',
      note: form.note || '',
      account_from: form.account_from || null,
      account_to: form.account_to || null,
      related_bill_id: form.related_bill_id ?? null
    }
    const bill = await api('/bills', { method: 'POST', body })
    showToast(`已入账 #${bill.id}（业务日 ${bill.biz_date}）`, 'success')
    router.push('/bills')
  } catch (e) {
    if (e.status === 401) {
      store.authenticated = false
      router.replace('/login')
      return
    }
    error.value = e.message
  } finally {
    submitting.value = false
  }
}

onMounted(async () => {
  if (!store.categories.length) await loadCategories()
  try {
    const r = await api('/bills?tx_type=expense&page_size=200')
    expenseOptions.value = r.items
  } catch (e) {
    expenseOptions.value = []
  }
})
</script>
