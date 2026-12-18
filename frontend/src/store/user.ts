import { defineStore } from 'pinia'
import { ref } from 'vue'
import axios from 'axios'
import { loginByAccount, loginWithCasdoorApi, fetchCurrentUser } from '@/api/auth'

export type UserRole =
  | 'TEAM_LEADER'
  | 'WORKSHOP_MANAGER'
  | 'PLANT_DIRECTOR'
  | 'EXECUTIVE_VIEWER'
  | 'DATA_ADMIN'
  | 'SYS_ADMIN'
  | 'EMPLOYEE'
export type CockpitViewRole = 'TEAM_LEADER' | 'WORKSHOP_MANAGER' | 'PLANT_DIRECTOR'

const applyAxiosAuthHeaders = (tokenVal: string, roleVal?: string) => {
  if (tokenVal) {
    axios.defaults.headers.common['Authorization'] = `Bearer ${tokenVal}`
  } else {
    delete axios.defaults.headers.common['Authorization']
  }
  if (roleVal) {
    axios.defaults.headers.common['X-User-Role'] = roleVal
  } else {
    delete axios.defaults.headers.common['X-User-Role']
  }
}

export const useUserStore = defineStore('user', () => {
  const token = ref(localStorage.getItem('app_token') || '')
  const userInfo = ref<any>(JSON.parse(localStorage.getItem('app_user') || 'null'))

  // 初始化时恢复 axios 全局鉴权头
  applyAxiosAuthHeaders(token.value, userInfo.value?.role)

  // 当前驾驶舱视角（支持经理/厂长切换下钻查看下级视图）
  const viewRole = ref<CockpitViewRole>(
    (localStorage.getItem('app_view_role') as CockpitViewRole) || 'TEAM_LEADER'
  )
  const storedWs = localStorage.getItem('app_workshop_code') || ''
  const storedTeam = localStorage.getItem('app_team_code') || ''
  const activeWorkshopCode = ref<string>(storedWs === '中包车间' ? '' : storedWs)
  const activeTeamCode = ref<string>(storedTeam === 'ZB_TEAM_1' ? '' : storedTeam)

  // 全局弹框状态（AI智能问答浮窗 & 人工数据维护弹窗 & 快捷派工台）
  const aiChatOpen = ref(false)
  const manualMaintOpen = ref(false)
  const manualMaintTab = ref<'equipment' | 'defect' | 'station' | 'marquee'>('equipment')

  const setToken = (newToken: string) => {
    token.value = newToken
    if (newToken) {
      localStorage.setItem('app_token', newToken)
    } else {
      localStorage.removeItem('app_token')
    }
    applyAxiosAuthHeaders(newToken, userInfo.value?.role)
  }

  const setUserInfo = (info: any) => {
    userInfo.value = info
    if (info) {
      localStorage.setItem('app_user', JSON.stringify(info))
      const firstUserWs = info.workshop_code
        ? String(info.workshop_code).split(',')[0].trim()
        : ''
      const resolvedWs = firstUserWs && firstUserWs !== '全厂事业部' && firstUserWs !== '中包车间'
        ? firstUserWs
        : activeWorkshopCode.value
      if (info.role === 'TEAM_LEADER' || info.role === 'WORKSHOP_MANAGER' || info.role === 'PLANT_DIRECTOR') {
        setViewScope({
          role: info.role,
          workshopCode: resolvedWs
        })
      } else if (info.role === 'EXECUTIVE_VIEWER' || info.role === 'SYS_ADMIN') {
        setViewScope({
          role: 'PLANT_DIRECTOR',
          workshopCode: resolvedWs
        })
      }
    } else {
      localStorage.removeItem('app_user')
    }
    applyAxiosAuthHeaders(token.value, info?.role)
  }

  const setViewScope = (opts: { role?: CockpitViewRole; workshopCode?: string; teamCode?: string }) => {
    if (opts.role) {
      viewRole.value = opts.role
      localStorage.setItem('app_view_role', opts.role)
    }
    if (opts.workshopCode !== undefined) {
      activeWorkshopCode.value = opts.workshopCode
      if (opts.workshopCode) {
        localStorage.setItem('app_workshop_code', opts.workshopCode)
      } else {
        localStorage.removeItem('app_workshop_code')
      }
    }
    if (opts.teamCode !== undefined) {
      activeTeamCode.value = opts.teamCode
      if (opts.teamCode) {
        localStorage.setItem('app_team_code', opts.teamCode)
      } else {
        localStorage.removeItem('app_team_code')
      }
    }
  }

  const openManualMaint = (tab: 'equipment' | 'defect' | 'station' | 'marquee' = 'equipment') => {
    manualMaintTab.value = tab
    manualMaintOpen.value = true
  }

  const login = async (payload: { username: string; password: string }) => {
    const res = await loginByAccount(payload.username, payload.password)
    setToken(res.access_token)
    setUserInfo(res.user)
    return res
  }

  const loginWithCasdoor = async (code: string, state?: string) => {
    const res = await loginWithCasdoorApi(code, state)
    setToken(res.access_token)
    setUserInfo(res.user)
    return res
  }

  const refreshUserInfo = async () => {
    if (!token.value) return null
    try {
      const user = await fetchCurrentUser(token.value)
      setUserInfo(user)
      return user
    } catch (e) {
      logout()
      return null
    }
  }

  const logout = () => {
    token.value = ''
    userInfo.value = null
    localStorage.removeItem('app_token')
    localStorage.removeItem('app_user')
    applyAxiosAuthHeaders('', '')
  }

  return {
    token,
    userInfo,
    viewRole,
    activeWorkshopCode,
    activeTeamCode,
    aiChatOpen,
    manualMaintOpen,
    manualMaintTab,
    setToken,
    setUserInfo,
    setViewScope,
    openManualMaint,
    login,
    loginWithCasdoor,
    refreshUserInfo,
    logout
  }
})
