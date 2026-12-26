<template>
  <div>
    <div class="page-title">分类管理 <span class="muted">系统分类只读，自定义分类可改名/排序/停用</span></div>
    <div v-if="error" class="error-box">{{ error }} <button class="btn small" @click="load">重试</button></div>

    <div class="card section">
      <h3>新建自定义分类</h3>
      <div v-if="formError" class="error-box">{{ formError }}</div>
      <form @submit.prevent="create" class="form-row three">
        <div class="field" style="margin: 0">
          <label>名称（全局唯一）</label>
          <input v-model="newForm.name" placeholder="如 宠物" required />
        </div>
        <div class="field" style="margin: 0">
          <label>成本类型 cost_type</label>
          <select v-model="newForm.cost_type">
            <option value="rigid">rigid（刚性）</option>
            <option value="elastic">elastic（弹性）</option>
            <option value="invest">invest（投资/技术）</option>
          </select>
        </div>
        <div class="field" style="margin: 0">
          <label>排序 sort_order</label>
          <input v-model="newForm.sort_order" type="number" step="1" />
        </div>
        <div class="btn-row" style="grid-column: 1 / -1">
          <button class="btn primary" type="submit" :disabled="creating">{{ creating ? '保存中…' : '新建分类' }}</button>
          <span class="muted">code 自动生成 custom_XX；系统分类不可编辑/删除</span>
        </div>
      </form>
    </div>

    <div v-if="loading"><div class="skeleton" v-for="n in 3" :key="n" style="margin-bottom: 8px"></div></div>
    <template v-else>
      <div class="card section">
        <h3>系统分类（{{ systemItems.length }}）</h3>
        <ul class="list-simple">
          <li v-for="c in systemItems" :key="c.code">
            <span>
              <strong>{{ c.name }}</strong>
              <span class="pill blue">{{ c.code }}</span>
              <span class="pill">{{ COST_TYPE_LABELS[c.cost_type] }}</span>
              <span class="muted">排序 {{ c.sort_order }}</span>
              <span class="pill" v-if="!c.is_active">已停用</span>
            </span>
            <span class="muted">系统只读</span>
          </li>
        </ul>
      </div>
      <div class="card section">
        <h3>自定义分类（{{ customItems.length }}）</h3>
        <div v-if="!customItems.length" class="empty">还没有自定义分类；分类 code 固定由系统生成，停用后历史账单仍显示名称</div>
        <ul class="list-simple" v-else>
          <li v-for="c in customItems" :key="c.code" :style="{ opacity: c.is_active ? 1 : 0.62 }">
            <span>
              <strong>{{ c.name }}</strong>
              <span class="pill blue">{{ c.code }}</span>
              <span class="pill">{{ COST_TYPE_LABELS[c.cost_type] }}</span>
              <span class="muted">排序 {{ c.sort_order }}</span>
              <span class="pill red" v-if="!c.is_active">已停用</span>
            </span>
            <span class="btn-row">
              <button class="btn small" @click="rename(c)">改名</button>
              <button class="btn small" @click="reorder(c)">排序</button>
              <button class="btn small" @click="toggleActive(c)">{{ c.is_active ? '停用' : '恢复' }}</button>
            </span>
          </li>
        </ul>
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'
import { loadCategories, showToast, store } from '../store'
import { COST_TYPE_LABELS } from '../utils'

const router = useRouter()
const items = ref([])
const loading = ref(true)
const error = ref('')
const formError = ref('')
const creating = ref(false)
const newForm = reactive({ name: '', cost_type: 'elastic', sort_order: 100 })
const systemItems = computed(() => items.value.filter((c) => c.is_system))
const customItems = computed(() => items.value.filter((c) => !c.is_system))

function leave() {
  store.authenticated = false
  router.replace('/login')
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const r = await api('/categories')
    items.value = r.items
    await loadCategories()
  } catch (e) {
    if (e.status === 401) return leave()
    error.value = e.message
  } finally {
    loading.value = false
  }
}

async function create() {
  formError.value = ''
  const sort = Number(newForm.sort_order)
  if (!Number.isInteger(sort)) {
    formError.value = '排序需为整数'
    return
  }
  creating.value = true
  try {
    await api('/categories', { method: 'POST', body: { name: newForm.name.trim(), cost_type: newForm.cost_type, sort_order: sort } })
    newForm.name = ''
    showToast('分类已创建', 'success')
    await load()
  } catch (e) {
    if (e.status === 401) return leave()
    formError.value = e.message
  } finally {
    creating.value = false
  }
}

async function rename(c) {
  const val = window.prompt('输入新的分类名称', c.name)
  if (val === null) return
  try {
    await api(`/categories/${encodeURIComponent(c.code)}`, { method: 'PATCH', body: { name: val.trim() } })
    showToast('已更新', 'success')
    await load()
  } catch (e) {
    if (e.status === 401) return leave()
    showToast(e.message, 'error')
  }
}

async function reorder(c) {
  const raw = window.prompt('输入新的排序数字（越小越靠前）', String(c.sort_order))
  if (raw === null) return
  const sort = Number(raw)
  if (!Number.isInteger(sort)) {
    showToast('排序需为整数', 'error')
    return
  }
  try {
    await api(`/categories/${encodeURIComponent(c.code)}`, { method: 'PATCH', body: { sort_order: sort } })
    showToast('已更新', 'success')
    await load()
  } catch (e) {
    if (e.status === 401) return leave()
    showToast(e.message, 'error')
  }
}

async function toggleActive(c) {
  try {
    await api(`/categories/${encodeURIComponent(c.code)}`, { method: 'PATCH', body: { is_active: !c.is_active } })
    showToast(c.is_active ? '已停用（历史账单仍显示名称）' : '已恢复', 'success')
    await load()
  } catch (e) {
    if (e.status === 401) return leave()
    showToast(e.message, 'error')
  }
}

onMounted(load)
</script>
