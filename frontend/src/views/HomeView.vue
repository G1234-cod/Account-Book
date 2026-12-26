<template>
  <div>
    <div class="page-title">
      首页看板
      <span class="muted">{{ store.month }}</span>
      <span class="muted" v-if="data">服务器业务日：{{ data.as_of_biz_date }}</span>
      <span style="flex: 1"></span>
      <router-link v-if="pendingCount > 0" class="btn small" to="/review">待抽检 {{ pendingCount }} 笔 →</router-link>
    </div>

    <div v-if="error" class="error-box">
      {{ error }} <button class="btn small" @click="load">重试</button>
    </div>
    <div v-if="loading" class="grid grid-4">
      <div class="skeleton" v-for="n in 4" :key="n"></div>
    </div>

    <template v-else-if="data">
      <div class="grid grid-4 section">
        <!-- ① 今日安全线 / 今日已花 -->
        <div class="card stat-card" :class="card1Class">
          <div class="label">{{ card1Title }}</div>
          <div class="value">{{ card1Value }}</div>
          <div class="hint">{{ card1Hint }}</div>
        </div>

        <!-- ② 本月弹性剩余 -->
        <div class="card stat-card">
          <div class="label">本月弹性剩余</div>
          <template v-if="budget.has_budget">
            <div class="value">{{ formatYuan(budget.remaining_elastic_cents) }}</div>
            <div class="muted" style="font-size: 12px">
              额度 {{ formatYuan(budget.total_elastic_limit_cents) }} · 已用 {{ formatYuan(elasticUsed) }}
            </div>
            <div class="hint" v-if="budget.remaining_elastic_cents === 0">弹性预算已用尽</div>
            <div class="hint" v-if="budget.observation_mode">观察模式中（中性提示）</div>
            <div class="hint" v-else>{{ warningLabel }}</div>
          </template>
          <template v-else>
            <div class="value">未设置预算</div>
            <div class="hint"><router-link to="/settings">去设置预算 →</router-link></div>
          </template>
        </div>

        <!-- ③ 刚性底线已用 -->
        <div class="card stat-card">
          <div class="label">刚性底线已用</div>
          <div class="value">{{ formatYuan(data.by_cost_type.rigid) }}</div>
          <div class="hint">占本月净支出 {{ share(data.by_cost_type.rigid) }}</div>
        </div>

        <!-- ④ AI 与技术投入 -->
        <div class="card stat-card">
          <div class="label">AI 与技术投入</div>
          <div class="value">{{ formatYuan(data.by_cost_type.invest) }}</div>
          <div class="hint">占本月净支出 {{ share(data.by_cost_type.invest) }}</div>
        </div>
      </div>

      <div class="card section">
        <h3>本月三色构成 <span class="muted" style="font-weight: normal">净支出 {{ formatYuan(data.net_expense_cents) }} · 收入单列 {{ formatYuan(data.income_cents) }}</span></h3>
        <template v-if="data.net_expense_cents <= 0">
          <div class="empty">本月净支出 ≤ 0，暂不绘制三色构成条</div>
        </template>
        <template v-else>
          <div class="tricolor" role="img" aria-label="三色构成条">
            <span v-for="seg in triSegments" :key="seg.key" :class="seg.key" :style="{ width: seg.pct + '%' }"></span>
          </div>
          <div class="legend">
            <span><i class="dot" style="background: var(--rigid)"></i>刚性 {{ formatYuan(data.by_cost_type.rigid) }}（{{ pctText(data.by_cost_type.rigid) }}）</span>
            <span><i class="dot" style="background: var(--elastic)"></i>弹性 {{ formatYuan(data.by_cost_type.elastic) }}（{{ pctText(data.by_cost_type.elastic) }}）</span>
            <span><i class="dot" style="background: var(--invest)"></i>投资/技术 {{ formatYuan(data.by_cost_type.invest) }}（{{ pctText(data.by_cost_type.invest) }}）</span>
          </div>
        </template>
        <div class="muted" style="margin-top: 10px">
          小额高频（≤¥30 的支出）：{{ data.small_freq_summary.count }} 笔 · 合计 {{ formatYuan(data.small_freq_summary.cents) }}
        </div>
      </div>

      <div class="grid grid-2 section">
        <div class="card">
          <h3>分类明细 <span class="muted" style="font-weight: normal">（仅统计支出/冲减归因）</span></h3>
          <div v-if="!data.by_category.length" class="empty">本月暂无支出记录</div>
          <ul class="list-simple" v-else>
            <li v-for="c in data.by_category" :key="c.category_code">
              <span>
                <span class="pill" :class="c.cost_type === 'rigid' ? 'blue' : c.cost_type === 'invest' ? 'green' : 'amber'">{{ costLabel(c.cost_type) }}</span>
                {{ c.name }} <span class="muted">{{ c.category_code }} · {{ c.count }} 笔</span>
              </span>
              <strong>{{ formatYuan(c.net_expense_cents) }}</strong>
            </li>
          </ul>
        </div>
        <div class="card">
          <h3>今日与同步</h3>
          <div class="kv">
            <span class="k">今日业务日</span><span>{{ data.today.biz_date }}</span>
            <span class="k">今日已花（净额）</span><span>{{ formatYuan(data.today.spent_cents) }}</span>
            <span class="k">最后同步</span><span>{{ syncText }}</span>
            <span class="k">最后备份包</span><span style="word-break: break-all">{{ store.syncStatus?.last_backup_filename || '—' }}</span>
          </div>
          <div class="btn-row" style="margin-top: 12px">
            <router-link class="btn" to="/bills">查看流水</router-link>
            <router-link class="btn" to="/bills/new">记一笔</router-link>
            <router-link class="btn" to="/reconcile">月末对账</router-link>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'
import { loadSyncStatus, store, syncSummaryText } from '../store'
import { formatYuan } from '../utils'

const data = ref(null)
const pendingCount = ref(0)
const loading = ref(true)
const error = ref('')
const router = useRouter()

const budget = computed(() => data.value?.budget_status || {})
const elasticUsed = computed(() => {
  const b = budget.value
  if (!b.has_budget) return 0
  return (b.elastic_net_expense_cents || 0) - (b.remaining_elastic_cents || 0) + (b.scheduled_elastic_pending_cents || 0)
})
const syncText = computed(() => syncSummaryText(store.syncStatus))
const warningLabel = computed(() => {
  const lv = budget.value.warning_level
  if (lv === 'over_budget') return '已超预算'
  if (lv === 'near_limit') return '接近预算上限'
  return '预算平稳'
})
const card1Title = computed(() => {
  if (data.value.as_of_biz_date.slice(0, 7) !== store.month) return '今日安全线 / 今日已花（仅当前月）'
  if (!budget.value.has_budget) return '本月未设置预算'
  if (budget.value.observation_mode) return '今日已花（观察模式）'
  return '今日安全线 / 今日已花'
})
const card1Value = computed(() => {
  const d = data.value
  const b = budget.value
  if (!d) return ''
  if (d.as_of_biz_date.slice(0, 7) !== store.month) return '仅当前月可看'
  if (!b.has_budget) return '未设置预算'
  if (b.observation_mode) return formatYuan(d.today.spent_cents)
  return formatYuan(b.today_safety_line_cents)
})
const card1Hint = computed(() => {
  const d = data.value
  const b = budget.value
  if (!d) return ''
  if (d.as_of_biz_date.slice(0, 7) !== store.month) return '请切换到当前月份查看今日安全线'
  if (!b.has_budget) return '在设置页设置弹性预算额度'
  if (b.observation_mode) return '观察模式：只展示今日已花，不显示安全线与红色告警'
  return `今日已花 ${formatYuan(d.today.spent_cents)} · 剩余 ${b.remaining_days} 天`
})
const card1Class = computed(() => {
  if (!budget.value.has_budget || budget.value.observation_mode) return ''
  if (budget.value.warning_level === 'over_budget') return 'over'
  if (budget.value.warning_level === 'near_limit') return 'warn'
  return ''
})
const triSegments = computed(() => {
  const net = data.value?.net_expense_cents || 0
  const denom = net > 0 ? net : 1
  return ['rigid', 'elastic', 'invest'].map((key) => ({
    key,
    pct: Math.max(0, Math.min(100, ((data.value.by_cost_type[key] || 0) / denom) * 100))
  }))
})
function pctText(v) {
  const net = data.value?.net_expense_cents || 0
  if (net <= 0) return '—'
  return ((v / net) * 100).toFixed(1) + '%'
}
function share(v) {
  return pctText(v || 0)
}
function costLabel(t) {
  return { rigid: '刚性', elastic: '弹性', invest: '投资' }[t] || t
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [monthly, rules] = await Promise.all([
      api(`/stats/monthly?month=${encodeURIComponent(store.month)}`),
      api(`/stats/rules?month=${encodeURIComponent(store.month)}`).catch(() => null)
    ])
    data.value = monthly
    pendingCount.value = rules ? rules.unreviewed_count : 0
    if (monthly && monthly.as_of_biz_date && monthly.as_of_biz_date.slice(0, 7) !== store.month) {
      // keep selected month; server clock only used for labels
    }
    await loadSyncStatus()
  } catch (e) {
    if (e.status === 401) {
      store.authenticated = false
      router.replace('/login')
      return
    }
    error.value = e.message || '加载失败'
  } finally {
    loading.value = false
  }
}

onMounted(load)
watch(() => store.month, load)
</script>
