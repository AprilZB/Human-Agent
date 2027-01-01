<template>
  <el-container class="app-wrapper cyber-app-bg">
    <!-- 顶部联想科技风斜切导航栏 -->
    <el-header class="cyber-header">
      <div class="brand-wing">
        <img src="@/assets/logo/LOGO.png" alt="logo" class="brand-logo" />
        <div class="brand-texts">
          <div class="brand-title">数字员工 + 甲丁智能体</div>
          <div class="brand-sub">Digital Employee + Jiading AI Agent · {{ viewSubtitle }}</div>
        </div>
      </div>

      <!-- 中部科技风胶囊导航 (保留派工、生产报表、加班报表、员工考评并增加智能看板与人工维护入口) -->
      <div class="top-nav-pills">
        <template v-if="isCockpitUser">
          <div
            class="nav-pill"
            :class="{ active: activeMenu === '/dashboard' }"
            @click="go('/dashboard')"
          >
            <el-icon><Monitor /></el-icon>
            <span>智能看板</span>
          </div>
          <div
            v-if="canDispatch"
            class="nav-pill"
            :class="{ active: activeMenu === '/dispatch' }"
            @click="go('/dispatch')"
          >
            <el-icon><Operation /></el-icon>
            <span>派工工作台</span>
          </div>
          <div
            class="nav-pill"
            :class="{ active: activeMenu === '/report/production' }"
            @click="go('/report/production')"
          >
            <el-icon><Document /></el-icon>
            <span>生产报表</span>
          </div>
          <div
            class="nav-pill"
            :class="{ active: activeMenu === '/report/overtime' }"
            @click="go('/report/overtime')"
          >
            <el-icon><Timer /></el-icon>
            <span>加班报表</span>
          </div>
          <div
            class="nav-pill"
            :class="{ active: activeMenu === '/grading' }"
            @click="go('/grading')"
          >
            <el-icon><Star /></el-icon>
            <span>员工考评</span>
          </div>
          <div
            v-if="canDispatch"
            class="nav-pill nav-pill-green"
            @click="userStore.openManualMaint('equipment')"
          >
            <el-icon><Tools /></el-icon>
            <span>人工数据维护</span>
          </div>
        </template>

        <div
          v-if="loginRole === 'EMPLOYEE'"
          class="nav-pill"
          :class="{ active: activeMenu === '/my-portal' }"
          @click="go('/my-portal')"
        >
          <el-icon><Monitor /></el-icon>
          <span>员工自助工作台</span>
        </div>

        <div
          v-if="['DATA_ADMIN', 'PLANT_DIRECTOR', 'SYS_ADMIN', 'WORKSHOP_MANAGER', 'TEAM_LEADER'].includes(loginRole)"
          class="nav-pill"
          :class="{ active: activeMenu === '/data' }"
          @click="go('/data')"
        >
          <el-icon><Coin /></el-icon>
          <span>主数据维护</span>
        </div>

        <a
          class="nav-pill"
          href="http://plm.microport.com.cn/Windchill/"
          target="_blank"
          rel="noopener noreferrer"
          style="text-decoration: none;"
          title="跳转至公司 PLM 系统查阅工艺与 SOP 文件"
        >
          <el-icon><Link /></el-icon>
          <span>PLM</span>
        </a>

        <div
          v-if="loginRole === 'SYS_ADMIN' || loginRole === 'PLANT_DIRECTOR'"
          class="nav-pill"
          :class="{ active: activeMenu === '/settings' }"
          @click="go('/settings')"
        >
          <el-icon><Setting /></el-icon>
          <span>系统设置</span>
        </div>
      </div>

      <!-- 右侧实时时钟与角色切换 -->
      <div class="header-right">
        <div class="clock-box">
          <div class="clock-time">{{ clockTime }}</div>
          <div class="clock-date">{{ clockDate }}</div>
        </div>
        <el-dropdown trigger="click">
          <div class="user-pill">
            <span class="user-avatar">{{ userInitial }}</span>
            <span class="user-name">{{ userStore.userInfo?.name || '未登录' }}</span>
            <el-icon><ArrowDown /></el-icon>
          </div>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item disabled>账号: {{ userStore.userInfo?.username || '-' }} ({{ userRoleName }})</el-dropdown-item>
              <el-dropdown-item divided @click="pwdDialogOpen = true">修改密码</el-dropdown-item>
              <el-dropdown-item @click="handleLogout">退出登录</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
    </el-header>

    <!-- 主体区：左侧六边形角色导航 + 内容主区域 + 右侧悬浮工具栏 -->
    <div class="app-body">
      <RoleHexNav v-if="isCockpitUser" />

      <el-main class="app-main">
        <router-view :key="viewRefreshKey" />
      </el-main>

      <!-- 右侧悬浮快捷功能栏 -->
      <div class="floating-dock" v-if="userStore.userInfo">
        <el-tooltip v-if="isCockpitUser" content="甲丁AI精准问答助手" placement="left">
          <div class="dock-btn dock-ai" @click="userStore.aiChatOpen = true">🤖</div>
        </el-tooltip>
        <el-tooltip content="企业知识库与对话归档" placement="left">
          <div class="dock-btn" @click="go('/knowledge')">📚</div>
        </el-tooltip>
        <el-tooltip v-if="isCockpitUser" content="非IoT人工数据维护" placement="left">
          <div class="dock-btn" @click="userStore.openManualMaint('equipment')">🛠️</div>
        </el-tooltip>
        <el-tooltip v-if="isCockpitUser" content="派工工作台" placement="left">
          <div class="dock-btn" @click="go('/dispatch')">📋</div>
        </el-tooltip>
        <el-tooltip v-if="isCockpitUser" content="生产与良率报表" placement="left">
          <div class="dock-btn" @click="go('/report/production')">📊</div>
        </el-tooltip>
      </div>
    </div>

    <!-- 全局弹窗：AI精准问答 & 人工数据维护 & 修改密码 -->
    <AiCopilotModal />
    <ManualMaintenanceModal @updated="triggerRefresh" />

    <el-dialog v-model="pwdDialogOpen" title="修改登录密码" width="420px" append-to-body>
      <el-form :model="pwdForm" label-width="88px">
        <el-form-item label="原密码">
          <el-input v-model="pwdForm.old_password" type="password" show-password placeholder="默认密码 Accu@1126" />
        </el-form-item>
        <el-form-item label="新密码">
          <el-input v-model="pwdForm.new_password" type="password" show-password placeholder="至少 6 位" />
        </el-form-item>
        <el-form-item label="确认新密码">
          <el-input v-model="pwdForm.confirm_password" type="password" show-password placeholder="再次输入新密码" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="pwdDialogOpen = false">取消</el-button>
        <el-button type="primary" :loading="pwdSubmitting" @click="submitChangePassword">确认修改</el-button>
      </template>
    </el-dialog>
  </el-container>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ArrowDown,
  Monitor,
  Operation,
  Document,
  Timer,
  Star,
  Tools,
  Coin,
  Link,
  Setting
} from '@element-plus/icons-vue'
import dayjs from 'dayjs'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/store/user'
import { changePasswordApi } from '@/api/auth'
import RoleHexNav from '@/components/cockpit/RoleHexNav.vue'
import AiCopilotModal from '@/components/cockpit/AiCopilotModal.vue'
import ManualMaintenanceModal from '@/components/cockpit/ManualMaintenanceModal.vue'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()

const activeMenu = computed(() => route.path)
const loginRole = computed(() => userStore.userInfo?.role || 'TEAM_LEADER')
const isCockpitUser = computed(() =>
  ['TEAM_LEADER', 'WORKSHOP_MANAGER', 'PLANT_DIRECTOR', 'EXECUTIVE_VIEWER', 'SYS_ADMIN'].includes(loginRole.value)
)
const canDispatch = computed(() =>
  ['TEAM_LEADER', 'WORKSHOP_MANAGER', 'PLANT_DIRECTOR', 'SYS_ADMIN'].includes(loginRole.value)
)

const viewSubtitle = computed(() => {
  if (loginRole.value === 'DATA_ADMIN') return '主数据管理中心'
  if (loginRole.value === 'SYS_ADMIN') return '系统集成与权限管理中心'
  if (loginRole.value === 'EXECUTIVE_VIEWER') return '高层指标观察驾驶舱'
  if (loginRole.value === 'EMPLOYEE') return '员工自助工作台'
  if (userStore.viewRole === 'PLANT_DIRECTOR') return '总监/事业部全局指挥舱'
  if (userStore.viewRole === 'WORKSHOP_MANAGER') return '车间经理统筹驾驶舱'
  return '班组长现场作战台'
})

const userRoleName = computed(() => {
  if (userStore.userInfo?.role_name) {
    return userStore.userInfo.role_name
  }
  const map: Record<string, string> = {
    TEAM_LEADER: '班组长 / 生产主管',
    WORKSHOP_MANAGER: '车间经理',
    PLANT_DIRECTOR: '总监 / 事业部负责人',
    EXECUTIVE_VIEWER: '高层管理者 (指标观察员)',
    DATA_ADMIN: '数据管理员',
    SYS_ADMIN: '系统管理员',
    EMPLOYEE: '普通员工 (自助平台)'
  }
  return map[loginRole.value] || loginRole.value
})

const userInitial = computed(() => (userStore.userInfo?.name || '用').slice(0, 1))

// 实时时钟（当天日期 + 班次）
const formatClockDate = () => {
  const now = dayjs()
  const hour = now.hour()
  const shift = hour >= 8 && hour < 20 ? '白班' : '夜班'
  return `${now.format('YYYY-MM-DD')} ${shift}`
}
const clockTime = ref(dayjs().format('HH:mm:ss'))
const clockDate = ref(formatClockDate())
let timer: any = null

// 当人工数据维护提交后，通知子页面刷新
const viewRefreshKey = ref(0)
const triggerRefresh = () => {
  viewRefreshKey.value += 1
}

const go = (path: string) => {
  router.push(path)
}

const pwdDialogOpen = ref(false)
const pwdSubmitting = ref(false)
const pwdForm = ref({
  old_password: '',
  new_password: '',
  confirm_password: ''
})

const submitChangePassword = async () => {
  if (!pwdForm.value.old_password || !pwdForm.value.new_password) {
    ElMessage.warning('请填写原密码和新密码')
    return
  }
  if (pwdForm.value.new_password.length < 6) {
    ElMessage.warning('新密码长度不能少于 6 位')
    return
  }
  if (pwdForm.value.new_password !== pwdForm.value.confirm_password) {
    ElMessage.warning('两次输入的新密码不一致')
    return
  }
  pwdSubmitting.value = true
  try {
    await changePasswordApi(pwdForm.value.old_password, pwdForm.value.new_password)
    ElMessage.success('密码修改成功')
    pwdDialogOpen.value = false
    pwdForm.value = { old_password: '', new_password: '', confirm_password: '' }
  } catch (e: any) {
    ElMessage.error(e.response?.data?.detail || '修改密码失败')
  } finally {
    pwdSubmitting.value = false
  }
}

const handleLogout = () => {
  userStore.logout()
  router.replace('/login')
}

onMounted(async () => {
  timer = setInterval(() => {
    clockTime.value = dayjs().format('HH:mm:ss')
    clockDate.value = formatClockDate()
  }, 1000)

  if (userStore.token && !userStore.userInfo) {
    await userStore.refreshUserInfo()
  }
})

onUnmounted(() => {
  if (timer) clearInterval(timer)
})
</script>

<style scoped>
.app-wrapper {
  height: 100vh;
  width: 100vw;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.cyber-header {
  height: 52px;
  padding: 0 12px 0 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: linear-gradient(90deg, #07183c 0%, #091d46 50%, #05112c 100%);
  border-bottom: 1.5px solid #184998;
  box-shadow: 0 2px 18px rgba(0, 212, 255, 0.12);
  z-index: 20;
  flex-shrink: 0;
}

.brand-wing {
  height: 100%;
  padding: 0 26px 0 12px;
  display: flex;
  align-items: center;
  gap: 8px;
  background: linear-gradient(90deg, #0c265c, #10357a 75%, #081a42);
  clip-path: polygon(0 0, 100% 0, 94% 100%, 0 100%);
  border-bottom: 2px solid #00f0ff;
  flex-shrink: 0;
  min-width: 255px;
}

.brand-logo {
  height: 32px;
  width: 32px;
  border-radius: 50%;
  border: 1.5px solid #00f0ff;
  box-shadow: 0 0 10px rgba(0, 240, 255, 0.45);
}

.brand-title {
  font-size: 16px;
  font-weight: 900;
  color: #ffffff;
  letter-spacing: 0.6px;
  white-space: nowrap;
  text-shadow: 0 0 10px rgba(0, 212, 255, 0.45);
}

.brand-sub {
  font-size: 10px;
  color: #67b8ff;
  white-space: nowrap;
}

.top-nav-pills {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  justify-content: flex-start;
  gap: 5px;
  padding: 0 6px;
  margin-right: 10px;
  overflow-x: auto;
  overflow-y: hidden;
  scrollbar-width: none;
}
.top-nav-pills::-webkit-scrollbar {
  display: none;
}

.nav-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 8px;
  border-radius: 4px;
  font-size: 11.5px;
  color: #93c5fd;
  background: rgba(11, 34, 80, 0.72);
  border: 1px solid #1e56a0;
  cursor: pointer;
  white-space: nowrap;
  flex-shrink: 0;
  transition: all 0.2s;
}

.nav-pill:hover {
  color: #ffffff;
  border-color: #00d4ff;
  background: rgba(0, 168, 255, 0.2);
}

.nav-pill.active {
  color: #ffffff;
  font-weight: 700;
  background: rgba(0, 212, 255, 0.24);
  border-color: #00f0ff;
  box-shadow: 0 0 12px rgba(0, 240, 255, 0.3);
}

.nav-pill-green {
  color: #4ade80;
  border-color: rgba(16, 185, 129, 0.65);
  background: rgba(6, 78, 59, 0.45);
}

.nav-pill-green:hover {
  color: #ffffff;
  border-color: #34d399;
  background: rgba(16, 185, 129, 0.35);
}

.header-right {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-shrink: 0;
}

.clock-box {
  text-align: right;
  line-height: 1.2;
}
.clock-time {
  font-size: 15px;
  font-weight: 700;
  color: #e0f2fe;
  font-family: Consolas, monospace;
}
.clock-date {
  font-size: 10.5px;
  color: #7dd3fc;
}

.user-pill {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 12px 4px 6px;
  border-radius: 18px;
  background: #0d2b64;
  border: 1px solid #2670e8;
  cursor: pointer;
  color: #ffffff;
  font-size: 12.5px;
}

.user-avatar {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: #00d4ff;
  color: #03091a;
  font-weight: bold;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
}

.app-body {
  flex: 1;
  min-height: 0;
  display: flex;
  overflow: hidden;
  position: relative;
}

.app-main {
  flex: 1;
  min-width: 0;
  min-height: 0;
  padding: 8px 46px 8px 10px;
  overflow-x: hidden;
  overflow-y: auto;
  background: transparent;
  display: flex;
  flex-direction: column;
}

.floating-dock {
  position: fixed;
  right: 6px;
  top: 50%;
  transform: translateY(-50%);
  display: flex;
  flex-direction: column;
  gap: 8px;
  z-index: 30;
}

.dock-btn {
  width: 34px;
  height: 34px;
  border-radius: 50%;
  background: rgba(13, 43, 100, 0.9);
  border: 1px solid #3b82f6;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 16px;
  cursor: pointer;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.5);
  transition: all 0.2s;
}

.dock-btn:hover {
  transform: scale(1.1);
  border-color: #00f0ff;
  box-shadow: 0 0 14px rgba(0, 240, 255, 0.55);
}

.dock-ai {
  border-color: #00f0ff;
  background: linear-gradient(135deg, #0d2b64, #0077b6);
}

@media (max-width: 1180px) {
  .clock-box {
    display: none;
  }
  .brand-sub {
    display: none;
  }
  .brand-wing {
    min-width: 215px;
    padding: 0 20px 0 10px;
  }
}
</style>
