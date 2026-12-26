<template>
  <div>
    <div class="page-title">
      流水 <span class="muted">{{ store.month }}</span>
      <span style="flex: 1"></span>
      <router-link class="btn small primary" to="/bills/new">记一笔 / 历史补录</router-link>
    </div>

    <div class="card section">
      <div class="form-row three">
        <div class="field" style="margin: 0">
          <label>交易类型</label>
          <select v-model="filters.tx_type">
            <option value="">全部</option>
            <option v-for="(label, key) in TX_TYPE_LABELS" :key="key" :value="key">{{ label }}</option>
          </select>
        </div>
        <div class="field" style="margin: 0">
          <label>分类</label>
          <select v-model="filters.category_code">
            <option value="">全部</option>
            <option v-for="c in store.categories" :key="c.code" :value="c.code">{{ c.name }}{{ c.is_active ? '' : '（已停用）' }}</option>
          </select>
        </div>
        <div class="field" style="margin: 0">
          <label>渠道</label>
          <select v-model="filters.channel">
            <option value="">全部</option>
            <option v-for="(label, key) in CHANNEL_LABELS" :key="key" :value="key">{{ label }}</option>
          </select>
        </div>
      </div>
      <div class="btn-row" style="margin-top: 10px">
        <label class="checkbox"><input type="checkbox" v-model="filters.group_meals" /> 折叠餐次（仅正餐）</label>
        <label class="checkbox"><input type="checkbox" v-model="filters.include_deleted" /> 显示已删除</label>
        <span style="flex: 1"></span>
        <button class="btn small" @click="load" :disabled="loading">刷新</button>
      </div>
    </div>

    <div v-if="error" class="error-box">{{ error }} <button class="btn small" @click="load">重试</button></div>
    <div v-if="loading">
      <div class="skeleton" style="margin-bottom: 8px" v-for="n in 4" :key="n"></div>
    </div>
    <template v-else-if="items.length">
      <div class="muted" style="margin: 4px 0 10px">共 {{ total }} 条{{ filters.group_meals ? '（顶层条目，餐次已折叠）' : '' }} · 第 {{ page }} 页</div>
      <template v-for="item in items" :key="item.item_type === 'meal_group' ? item.group_key : 'b' + item.bill.id">
        <div v-if="item.item_type === 'meal_group'" class="bill-row meal-group">
          <div class="bill-head" style="cursor: pointer" @click="toggleGroup(item.group_key)">
            <div>
              <div class="bill-payee">
                {{ item.biz_date }} · {{ SUB_TAG_LABELS[item.sub_tag] || '正餐' }}
                <span class="pill blue">已折叠 {{ item.count }} 笔</span>
                <span class="muted">{{ expanded[item.group_key] ? '点击收起' : '点击展开单笔' }}</span>
              </div>
              <div class="bill-meta">仅折叠 category=meal 且 tx_type=expense 的账单</div>
            </div>
            <div class="bill-amount">{{ formatYuan(item.total_amount_cents) }}</div>
          </div>
          <div class="drawer-list" v-if="expanded[item.group_key]">
            <BillLine v-for="b in item.items" :key="b.id" :bill="b" @edit="openEdit" @delete="removeBill" @restore="restoreBill" />
          </div>
        </div>
        <BillLine v-else :bill="item.bill" @edit="openEdit" @delete="removeBill" @restore="restoreBill" />
      </template>

      <div class="btn-row" style="justify-content: center; margin-top: 12px">
        <button class="btn small" :disabled="page <= 1" @click="page-- && load()">上一页</button>
        <span class="muted">第 {{ page }} / {{ totalPages }} 页</span>
        <button class="btn small" :disabled="page >= totalPages" @click="page++ && load()">下一页</button>
      </div>
    </template>
    <div v-else-if="!error" class="empty">本月暂无符合条件的流水</div>

    <!-- 微调弹窗 -->
    <div class="modal-mask" v-if="editing" @click.self="editing = null">
      <div class="modal">
        <h3>微调账单 #{{ editing.id }} <span class="muted">（保存后自动锁定为人工修改）</span></h3>
        <div class="error-box" v-if="editError">{{ editError }}</div>
        <div class="form-row">
          <div class="field">
            <label>交易类型</label>
            <select v-model="form.tx_type" @change="onTypeChange">
              <option v-for="(label, key) in TX_TYPE_LABELS" :key="key" :value="key">{{ label }}</option>
            </select>
          </div>
          <div class="field">
            <label>分类 {{ form.tx_type !== 'expense' ? '（非支出固定为 other）' : '' }}</label>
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
            <label>关联原单（expense）</label>
            <select v-model="form.related_bill_id">
              <option :value="null">无</option>
              <option v-for="b in expenseOptions" :key="b.id" :value="b.id">
                #{{ b.id }} {{ b.raw_payee || b.category_code }} {{ formatYuan(b.amount_cents) }}
              </option>
            </select>
          </div>
          <div class="field">
            <label>账户来源 account_from</label>
            <input v-model="form.account_from" placeholder="可空" />
          </div>
          <div class="field">
            <label>账户去向 account_to</label>
            <input v-model="form.account_to" placeholder="可空" />
          </div>
        </div>
        <div class="field">
          <label>备注</label>
          <input v-model="form.note" />
        </div>
        <label class="checkbox" style="margin-bottom: 12px">
          <input type="checkbox" v-model="form.reviewed" /> 已人工复核（写 reviewed_at）
        </label>
        <div class="btn-row">
          <button class="btn primary" @click="saveEdit" :disabled="saving">{{ saving ? '保存中…' : '保存' }}</button>
          <button class="btn" @click="editing = null" :disabled="saving">取消</button>
          <span style="flex: 1"></span>
          <button v-if="editing.is_manual_locked" class="btn small" @click="unlockBill" :disabled="saving" title="解锁并按当前规则重算该账单">解锁并重算</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'
import BillLine from '../components/BillLine.vue'
import { loadCategories, showToast, store } from '../store'
import { CHANNEL_LABELS, formatYuan, SUB_TAG_LABELS, TX_TYPE_LABELS } from '../utils'

const router = useRouter()
const items = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = 50
const loading = ref(false)
const error = ref('')
const expanded = reactive({})
const filters = reactive({ tx_type: '', category_code: '', channel: '', group_meals: true, include_deleted: false })

const editing = ref(null)
const editError = ref('')
const saving = ref(false)
const form = reactive({
  tx_type: 'expense',
  category_code: 'other',
  sub_tag: '',
  note: '',
  related_bill_id: null,
  account_from: '',
  account_to: '',
  reviewed: false
})
const expenseOptions = ref([])
const activeCategories = computed(() => store.categories.filter((c) => c.is_active || c.code === 'other'))
const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))

async function load() {
  loading.value = true
  error.value = ''
  try {
    const qs = new URLSearchParams({ month: store.month, page: String(page.value), page_size: String(pageSize) })
    if (filters.tx_type) qs.set('tx_type', filters.tx_type)
    if (filters.category_code) qs.set('category_code', filters.category_code)
    if (filters.channel) qs.set('channel', filters.channel)
    if (filters.group_meals) qs.set('group_meals', 'true')
    if (filters.include_deleted) qs.set('include_deleted', 'true')
    const r = await api('/bills?' + qs.toString())
    items.value = r.items
    total.value = r.total
  } catch (e) {
    if (e.status === 401) return leave()
    error.value = e.message
  } finally {
    loading.value = false
  }
}

function leave() {
  store.authenticated = false
  router.replace('/login')
}

function toggleGroup(key) {
  expanded[key] = !expanded[key]
}

async function openEdit(bill) {
  editError.value = ''
  editing.value = bill
  Object.assign(form, {
    tx_type: bill.tx_type,
    category_code: bill.category_code,
    sub_tag: bill.sub_tag || '',
    note: bill.note || '',
    related_bill_id: bill.related_bill_id,
    account_from: bill.account_from || '',
    account_to: bill.account_to || '',
    reviewed: Boolean(bill.reviewed_at)
  })
  try {
    const r = await api('/bills?tx_type=expense&page_size=200')
    expenseOptions.value = r.items.filter((b) => b.id !== bill.id)
  } catch (e) {
    expenseOptions.value = []
  }
}

function onTypeChange() {
  if (form.tx_type !== 'expense') {
    form.category_code = 'other'
    form.sub_tag = ''
  }
}

async function saveEdit() {
  if (!editing.value) return
  editing.value.id
  const payload = {}
  const orig = editing.value
  if (form.tx_type !== orig.tx_type) payload.tx_type = form.tx_type
  if (form.category_code !== orig.category_code) payload.category_code = form.category_code
  if ((form.sub_tag || '') !== (orig.sub_tag || '')) payload.sub_tag = form.sub_tag || ''
  if ((form.note || '') !== (orig.note || '')) payload.note = form.note || ''
  if ((form.related_bill_id ?? null) !== (orig.related_bill_id ?? null)) payload.related_bill_id = form.related_bill_id ?? null
  if ((form.account_from || '') !== (orig.account_from || '')) payload.account_from = form.account_from || null
  if ((form.account_to || '') !== (orig.account_to || '')) payload.account_to = form.account_to || null
  if (form.reviewed !== Boolean(orig.reviewed_at)) payload.reviewed = form.reviewed
  if (!Object.keys(payload).length) {
    editing.value = null
    return
  }
  saving.value = true
  editError.value = ''
  try {
    await api(`/bills/${orig.id}`, { method: 'PATCH', body: payload })
    showToast('已保存', 'success')
    editing.value = null
    await load()
  } catch (e) {
    if (e.status === 401) return leave()
    editError.value = e.message
  } finally {
    saving.value = false
  }
}

async function unlockBill() {
  if (!editing.value) return
  saving.value = true
  editError.value = ''
  try {
    await api(`/bills/${editing.value.id}`, { method: 'PATCH', body: { is_manual_locked: false } })
    showToast('已解锁并按当前规则重算', 'success')
    editing.value = null
    await load()
  } catch (e) {
    if (e.status === 401) return leave()
    editError.value = e.message
  } finally {
    saving.value = false
  }
}

async function removeBill(bill) {
  if (!window.confirm(`确认删除账单 #${bill.id}（${formatYuan(bill.amount_cents)}）？删除后可在“显示已删除”中恢复。`)) return
  try {
    const r = await api(`/bills/${bill.id}`, { method: 'DELETE' })
    let msg = '已删除'
    if (r.related_bill_ids && r.related_bill_ids.length) {
      msg += `；仍有 ${r.related_bill_ids.length} 笔关联账单指向它：#${r.related_bill_ids.join(', #')}（未级联删除）`
    }
    showToast(msg, 'success')
    await load()
  } catch (e) {
    if (e.status === 401) return leave()
    showToast(e.message, 'error')
  }
}

async function restoreBill(bill) {
  try {
    await api(`/bills/${bill.id}/restore`, { method: 'POST' })
    showToast('已恢复', 'success')
    await load()
  } catch (e) {
    if (e.status === 401) return leave()
    showToast(e.message, 'error')
  }
}

onMounted(async () => {
  if (!store.categories.length) await loadCategories()
  await load()
})
watch(() => store.month, () => { page.value = 1; load() })
watch(() => [filters.tx_type, filters.category_code, filters.channel, filters.group_meals, filters.include_deleted], () => { page.value = 1; load() })
</script>
