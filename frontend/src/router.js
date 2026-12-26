import { createRouter, createWebHistory } from 'vue-router'
import { checkAuth, store } from './store'
import LoginView from './views/LoginView.vue'
import HomeView from './views/HomeView.vue'
import BillsView from './views/BillsView.vue'
import NewBillView from './views/NewBillView.vue'
import ReviewView from './views/ReviewView.vue'
import CategoriesView from './views/CategoriesView.vue'
import ReconcileView from './views/ReconcileView.vue'
import SettingsView from './views/SettingsView.vue'

const routes = [
  { path: '/login', component: LoginView, meta: { title: '登录' } },
  { path: '/', component: HomeView, meta: { title: '首页看板' } },
  { path: '/bills', component: BillsView, meta: { title: '流水' } },
  { path: '/bills/new', component: NewBillView, meta: { title: '记一笔' } },
  { path: '/review', component: ReviewView, meta: { title: '周度抽检' } },
  { path: '/categories', component: CategoriesView, meta: { title: '分类管理' } },
  { path: '/reconcile', component: ReconcileView, meta: { title: '月末 CSV 对账' } },
  { path: '/settings', component: SettingsView, meta: { title: '预算与设置' } },
  { path: '/:pathMatch(.*)*', redirect: '/' }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

router.beforeEach(async (to) => {
  if (to.path === '/login') return true
  if (!store.authChecked) {
    try {
      await checkAuth()
    } catch (e) {
      /* network error -> treat as unauthenticated and let login page show detail */
    }
  }
  if (!store.authenticated) {
    return { path: '/login', query: to.fullPath && to.fullPath !== '/' ? { redirect: to.fullPath } : {} }
  }
  return true
})

router.afterEach((to) => {
  document.title = to.meta && to.meta.title ? `${to.meta.title} · 个人账本` : '个人账本'
})

export default router
