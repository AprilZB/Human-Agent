<template>
  <div class="sso-callback">
    <div class="loading-container" v-if="loading">
      <el-icon class="is-loading status-icon"><Loading /></el-icon>
      <p>{{ loadingText }}</p>
    </div>
    <div class="error-container" v-else>
      <el-icon class="status-icon" color="#f56c6c"><CircleCloseFilled /></el-icon>
      <p>{{ errorMessage }}</p>
      <el-button type="primary" class="back-btn" @click="goBack">返回登录页</el-button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from '@/store/user'
import { Loading, CircleCloseFilled } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()

const loading = ref(true)
const errorMessage = ref('')

const loadingText = computed(() => {
  return route.query.state === 'dingtalk'
    ? '正在验证钉钉单点登录信息，请稍候...'
    : '正在验证单点登录信息，请稍候...'
})

const getDefaultHome = (role?: string) => {
  if (role === 'DATA_ADMIN') return '/data'
  if (role === 'SYS_ADMIN') return '/settings'
  if (role === 'EMPLOYEE') return '/my-portal'
  return '/dashboard'
}

onMounted(async () => {
  const code = route.query.code as string
  const state = (route.query.state as string) || 'casdoor'

  if (!code) {
    loading.value = false
    errorMessage.value = '授权失败：未获取到授权码 (Code)'
    return
  }

  try {
    const res = await userStore.loginWithCasdoor(code, state)
    ElMessage.success(`单点登录成功，欢迎 ${res.user.name}`)

    const savedRedirect = sessionStorage.getItem('sso_redirect_after_login')
    sessionStorage.removeItem('sso_redirect_after_login')
    router.replace(savedRedirect || getDefaultHome(res.user.role))
  } catch (error: any) {
    loading.value = false
    errorMessage.value = error.response?.data?.detail || '单点登录失败，请联系管理员'
    console.error('SSO Login Error:', error)
  }
})

function goBack() {
  router.replace('/login')
}
</script>

<style scoped>
.sso-callback {
  height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background-color: #f0f2f5;
}

.loading-container,
.error-container {
  display: flex;
  flex-direction: column;
  align-items: center;
  background: #ffffff;
  padding: 40px 60px;
  border-radius: 10px;
  box-shadow: 0 6px 20px rgba(0, 0, 0, 0.08);
}

.status-icon {
  font-size: 48px;
  margin-bottom: 20px;
  color: #042a72;
}

p {
  font-size: 16px;
  color: #606266;
  margin: 0 0 20px 0;
}

.back-btn {
  background-color: #042a72;
  border-color: #042a72;
}
</style>
