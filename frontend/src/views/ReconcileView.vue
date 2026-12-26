<template>
  <div>
    <div class="page-title">月末 CSV 对账 <span class="muted">可选、可多次、不自动改账</span></div>
    <div class="notice">
      对账为可选操作：上传微信/支付宝 CSV 后只展示差异，不自动修改任何已有账单；勾选疑似漏记行后由你确认补录。多次上传/导出互不影响，文件大小不限。
    </div>

    <div class="card section">
      <h3>上传 CSV</h3>
      <div v-if="error" class="error-box">{{ error }}</div>
      <form @submit.prevent="upload" class="form-row three">
        <div class="field" style="grid-column: span 2; margin: 0">
          <label>账单文件（.csv，自动识别 UTF-8 / GBK）</label>
          <input ref="fileInput" type="file" accept=".csv,text/csv" @change="onFile" />
        </div>
        <div class="field" style="margin: 0">
          <label>渠道 channel</label>
          <select v-model="channel">
            <option value="auto">auto（按表头识别）</option>
            <option value="wechat">wechat</option>
            <option value="alipay">alipay</option>
          </select>
        </div>
        <div class="btn-row" style="grid-column: 1 / -1">
          <button class="btn primary" type="submit" :disabled="uploading || !file">{{ uploading ? '解析中…' : '上传并对账' }}</button>
          <span class="muted">当前选中月份：{{ store.month }}（对账按 CSV 内日期区间自动比对）</span>
        </div>
      </form>
    </div>

    <div v-if="!result && !uploading" class="empty">尚未上传 CSV；不强制对账，未上传时默认现有同步数据准确</div>

    <template v-if="result">
      <div class="grid grid-4 section">
        <div class="card stat-card"><div class="label">CSV 交易行</div><div class="value">{{ result.csv_rows }}</div><div class="hint">忽略（不计收支）{{ result.ignored_rows }} 行</div></div>
        <div class="card stat-card"><div class="label">库内可比对</div><div class="value">{{ result.db_rows }}</div><div class="hint">匹配 {{ result.matched_rows }} 行</div></div>
        <div class="card stat-card" :class="{ warn: result.missing_count > 0 }"><div class="label">疑似漏记</div><div class="value">{{ result.missing_count }}</div><div class="hint">按 CSV 行顺序列出</div></div>
        <div class="card stat-card" :class="{ warn: result.extra_count > 0 }"><div class="label">疑似多记</div><div class="value">{{ result.extra_count }}</div><div class="hint">库内有而 CSV 无</div></div>
      </div>
      <div class="muted" style="margin-bottom: 10px">
        对账批次 #{{ result.reconcile_id }} · {{ result.filename }} · 渠道 {{ result.channel }} · 日期区间 {{ result.date_from }} ~ {{ result.date_to }}
      </div>

      <div class="card section">
        <h3>疑似漏记（勾选后补录）</h3>
        <div v-if="!result.missing.length" class="empty">没有疑似漏记行</div>
        <template v-else>
          <div class="btn-row" style="margin-bottom: 8px">
            <button class="btn small" @click="toggleAll(true)">全选</button>
            <button class="btn small" @click="toggleAll(false)">全不选</button>
            <span style="flex: 1"></span>
            <button class="btn primary" :disabled="importing || !selectedRefs.length" @click="doImport">
              {{ importing ? '补录中…' : `补录选中的 ${selectedRefs.length} 笔` }}
            </button>
          </div>
          <div v-if="importResult" class="notice">
            已补录入 {{ importResult.inserted }} 笔，跳过重复 {{ importResult.skipped_duplicates }} 笔（批次 #{{ importResult.reconcile_id }}）
          </div>
          <ul class="list-simple">
            <li v-for="m in result.missing" :key="m.source_ref">
              <label class="checkbox" style="align-items: flex-start; flex: 1">
                <input type="checkbox" :value="m.source_ref" v-model="selectedRefs" />
                <span>
                  <strong>{{ m.raw_payee || '（无对方）' }}</strong>
                  <span class="pill">{{ m.biz_date }}</span>
                  <span class="pill">{{ m.direction === 'out' ? '支出' : '收入' }}</span>
                  <span class="pill blue">{{ m.suggested_channel }}</span>
                  <span class="muted">第 {{ m.row_no }} 行 · {{ fmtTime(m.pay_time) }}</span>
                  <div class="muted" v-if="m.raw_text">原文：{{ m.raw_text }}</div>
                </span>
              </label>
              <strong>{{ formatYuan(m.amount_cents) }}</strong>
            </li>
          </ul>
        </template>
      </div>

      <div class="card section">
        <h3>疑似多记（库内有、CSV 无）</h3>
        <div v-if="!result.extra_in_db.length" class="empty">没有疑似多记账单</div>
        <ul class="list-simple" v-else>
          <li v-for="x in result.extra_in_db" :key="x.bill_id">
            <span>
              <router-link :to="`/bills?highlight=${x.bill_id}`">#{{ x.bill_id }}</router-link>
              {{ x.raw_payee || '（无对方）' }}
              <span class="pill">{{ x.biz_date }}</span>
              <span class="pill">{{ x.direction === 'out' ? '支出' : '收入' }}</span>
              <span class="pill blue">{{ x.channel }}</span>
              <span class="muted" v-if="x.note">备注：{{ x.note }}</span>
            </span>
            <strong>{{ formatYuan(x.amount_cents) }}</strong>
          </li>
        </ul>
        <div class="muted" style="margin-top: 8px">多记不会自动删除；请到流水页核对后人工删除。</div>
      </div>
    </template>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'
import { showToast, store } from '../store'
import { formatYuan, fmtTime } from '../utils'

const router = useRouter()
const fileInput = ref(null)
const file = ref(null)
const channel = ref('auto')
const uploading = ref(false)
const importing = ref(false)
const error = ref('')
const result = ref(null)
const selectedRefs = ref([])
const importResult = ref(null)

function leave() {
  store.authenticated = false
  router.replace('/login')
}
function onFile(ev) {
  file.value = ev.target.files && ev.target.files[0] ? ev.target.files[0] : null
}
function toggleAll(on) {
  selectedRefs.value = on ? result.value.missing.map((m) => m.source_ref) : []
}
async function upload() {
  if (!file.value) return
  error.value = ''
  uploading.value = true
  importResult.value = null
  selectedRefs.value = []
  try {
    const fd = new FormData()
    fd.append('file', file.value)
    fd.append('channel', channel.value)
    result.value = await api('/reconcile/csv', { method: 'POST', form: fd })
    selectedRefs.value = result.value.missing.map((m) => m.source_ref)
    showToast('对账完成', 'success')
  } catch (e) {
    if (e.status === 401) return leave()
    error.value = e.message
    result.value = null
  } finally {
    uploading.value = false
  }
}
async function doImport() {
  if (!result.value || !selectedRefs.value.length) return
  importing.value = true
  try {
    importResult.value = await api('/bills/batch_import', {
      method: 'POST',
      body: { reconcile_id: result.value.reconcile_id, source_refs: selectedRefs.value }
    })
    showToast(`补录完成：新增 ${importResult.value.inserted} 笔`, 'success')
    selectedRefs.value = []
  } catch (e) {
    if (e.status === 401) return leave()
    showToast(e.message, 'error')
  } finally {
    importing.value = false
  }
}

onMounted(() => {})
</script>
