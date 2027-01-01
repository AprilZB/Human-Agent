import { createRouter, createWebHistory } from 'vue-router'
import type { RouteRecordRaw } from 'vue-router'
import { useUserStore } from '@/store/user'
import { ElMessage } from 'element-plus'

const COCKPIT_ROLES = ['TEAM_LEADER', 'WORKSHOP_MANAGER', 'PLANT_DIRECTOR', 'EXECUTIVE_VIEWER', 'SYS_ADMIN']
const DISPATCH_ROLES = ['TEAM_LEADER', 'WORKSHOP_MANAGER', 'PLANT_DIRECTOR', 'SYS_ADMIN']

const getDefaultHome = (role?: string) => {
  if (role === 'DATA_ADMIN') return '/data'
  if (role === 'SYS_ADMIN') return '/settings'
  if (role === 'EMPLOYEE') return '/my-portal'
  return '/dashboard'
}

const routes: Array<RouteRecordRaw> = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/login/index.vue'),
    meta: { title: '系统登录', public: true }
  },
  {
    path: '/login/casdoor',
    name: 'SSOCallback',
    component: () => import('@/views/login/SSOCallback.vue'),
    meta: { title: 'SSO 登录验证', public: true }
  },
  {
    path: '/',
    component: () => import('@/layout/index.vue'),
    redirect: '/dashboard',
    children: [
      {
        path: 'dashboard',
        name: 'Dashboard',
        component: () => import('@/views/dashboard/index.vue'),
        meta: { title: '智能看板', roles: COCKPIT_ROLES }
      },
      {
        path: 'dispatch',
        name: 'DispatchWorkbench',
        component: () => import('@/views/dispatch/index.vue'),
        meta: { title: '派工工作台', roles: DISPATCH_ROLES }
      },
      {
        path: '/report/production',
        name: 'ProductionReport',
        component: () => import('@/views/report/production.vue'),
        meta: { title: '生产报表', roles: COCKPIT_ROLES }
      },
      {
        path: '/report/overtime',
        name: 'OvertimeReport',
        component: () => import('@/views/report/overtime.vue'),
        meta: { title: '加班报表', roles: COCKPIT_ROLES }
      },
      {
        path: '/grading',
        name: 'DailyGrading',
        component: () => import('@/views/grading/index.vue'),
        meta: { title: '员工考评', roles: COCKPIT_ROLES }
      },
      {
        path: 'data',
        name: 'DataMaintenance',
        component: () => import('@/views/data/index.vue'),
        meta: { title: '数据维护', roles: ['DATA_ADMIN', 'PLANT_DIRECTOR', 'SYS_ADMIN', 'WORKSHOP_MANAGER', 'TEAM_LEADER'] }
      },
      {
        path: 'settings',
        name: 'SystemSettings',
        component: () => import('@/views/settings/index.vue'),
        meta: { title: '系统设置', roles: ['SYS_ADMIN', 'PLANT_DIRECTOR'] }
      },
      {
        path: 'my-portal',
        name: 'EmployeeSelfPortal',
        component: () => import('@/views/portal/index.vue'),
        meta: { title: '员工自助工作台', roles: ['EMPLOYEE', 'TEAM_LEADER', 'WORKSHOP_MANAGER', 'PLANT_DIRECTOR', 'EXECUTIVE_VIEWER', 'DATA_ADMIN', 'SYS_ADMIN'] }
      },
      {
        path: 'knowledge',
        name: 'KnowledgeBase',
        component: () => import('@/views/knowledge/index.vue'),
        meta: { title: '知识库中心', roles: ['TEAM_LEADER', 'WORKSHOP_MANAGER', 'PLANT_DIRECTOR', 'EXECUTIVE_VIEWER', 'DATA_ADMIN', 'SYS_ADMIN', 'EMPLOYEE'] }
      }
    ]
  },
  {
    path: '/:pathMatch(.*)*',
    redirect: '/dashboard'
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

router.beforeEach(async (to, _from, next) => {
  const userStore = useUserStore()

  // 清理旧版 mock_token，强制走真实登录认证
  if (userStore.token && userStore.token.startsWith('mock_token_')) {
    userStore.logout()
  }

  if (to.meta.public) {
    if (to.path === '/login' && userStore.token && userStore.userInfo) {
      return next(getDefaultHome(userStore.userInfo.role))
    }
    return next()
  }

  if (!userStore.token) {
    return next({
      path: '/login',
      query: to.fullPath && to.fullPath !== '/' ? { redirect: to.fullPath } : undefined
    })
  }

  // 有 Token 但本地尚未加载用户信息时，自动向后端拉取当前用户
  if (!userStore.userInfo) {
    const user = await userStore.refreshUserInfo()
    if (!user) {
      return next({
        path: '/login',
        query: to.fullPath && to.fullPath !== '/' ? { redirect: to.fullPath } : undefined
      })
    }
  }

  const role = userStore.userInfo?.role
  if (role && to.meta.roles && Array.isArray(to.meta.roles)) {
    if (!to.meta.roles.includes(role)) {
      ElMessage.error('无权访问该页面')
      return next(getDefaultHome(role))
    }
  }

  next()
})

export default router
