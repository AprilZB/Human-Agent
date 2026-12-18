<template>
  <div class="login-page">
    <div class="login-container">
      <!-- 左侧深蓝品牌展示区（参照 APHR 登录页风格） -->
      <div class="login-brand">
        <div class="brand-overlay">
          <img src="@/assets/logo/LOGO.png" alt="Logo" class="brand-logo" />
          <h1 class="brand-title">Human-Agent</h1>
          <p class="brand-subtitle">数字员工 + 甲丁智能体</p>
          <p class="brand-desc">智能制造排产与人效协同平台</p>
        </div>
      </div>

      <!-- 右侧登录表单区 -->
      <div class="login-form-wrapper">
        <div class="login-card">
          <h2 class="login-title">系统登录</h2>

          <el-form
            ref="formRef"
            :model="loginForm"
            :rules="rules"
            @submit.prevent="handleLogin"
          >
            <el-form-item prop="username">
              <el-input
                v-model="loginForm.username"
                placeholder="域账号 / 工号"
                size="large"
                :prefix-icon="User"
                clearable
              />
            </el-form-item>

            <el-form-item prop="password">
              <el-input
                v-model="loginForm.password"
                type="password"
                placeholder="密码 (默认 Accu@1126)"
                size="large"
                :prefix-icon="Lock"
                show-password
                @keyup.enter="handleLogin"
              />
            </el-form-item>

            <el-form-item class="remember-row">
              <el-checkbox v-model="loginForm.remember">
                记住账号
              </el-checkbox>
            </el-form-item>

            <el-form-item>
              <el-button
                type="primary"
                size="large"
                :loading="loading"
                class="login-button"
                @click="handleLogin"
              >
                登录
              </el-button>
            </el-form-item>

            <div class="sso-divider">
              <div class="divider-line"></div>
              <span class="divider-text">或使用单点登录</span>
              <div class="divider-line"></div>
            </div>

            <el-form-item class="sso-item">
              <el-button
                size="large"
                class="sso-button sso-casdoor-btn"
                @click="handleSSOLogin('casdoor')"
              >
                使用公司域账号登录 (CASDoor SSO)
              </el-button>
            </el-form-item>

            <el-form-item class="sso-item">
              <el-button
                size="large"
                class="sso-button sso-dingtalk-btn"
                @click="handleSSOLogin('dingtalk')"
              >
                <svg class="dingtalk-icon" viewBox="0 0 1024 1024" width="18" height="18" aria-hidden="true">
                  <path
                    fill="currentColor"
                    d="M512 64C264.6 64 64 264.6 64 512s200.6 448 448 448 448-200.6 448-448S759.4 64 512 64zm226.4 391.2c-7.5 22.8-24.2 58.6-48.7 101.6h.1l-73.3 125.9 62.7 14.3c6.4 1.5 9.1 8.6 5.2 13.8L546.8 871.1c-4.4 5.9-13.8 2.8-13.8-4.5v-112l-62.2-10.1c-8.2-1.3-11.2-11.4-5.2-17.2l62.8-60.4-112.9-37.9c-27.7-9.3-42.6-39.4-33.2-67.1 2.2-6.5 5.6-12.3 10-17.2l-57.4-24.7c-22.2-9.5-33.1-34.8-24.7-57.5 1.8-4.9 4.5-9.5 7.9-13.5l-43.1-27.3c-13.9-8.8-17.3-27.4-7.4-40.6 8.3-11.1 23.2-14.6 35.6-8.4l246.3 123.7c12.4 6.2 26.8 6.8 39.7 1.6l113.5-46c20.4-8.3 41.3 10.6 35.7 31.4z"
                  />
                </svg>
                <span>使用钉钉登录</span>
              </el-button>
            </el-form-item>
          </el-form>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { User, Lock } from '@element-plus/icons-vue'
import { useUserStore } from '@/store/user'
import { fetchSsoConfig, type SsoConfig } from '@/api/auth'

const router = useRouter()
const route = useRoute()
const userStore = useUserStore()

const formRef = ref<FormInstance>()
const loading = ref(false)

// 默认参照 APHR 系统的 CASDoor 配置，挂载后会从后端 /api/v1/auth/sso-config 动态刷新
const ssoConfig = ref<SsoConfig>({
  endpoint: 'https://sso.0401.me',
  client_id: '95666f1668a36c0fc35d',
  organization: 'microport'
})

const loginForm = reactive({
  username: '',
  password: '',
  remember: false
})

const rules: FormRules = {
  username: [{ required: true, message: '请输入域账号或工号', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }]
}

const getDefaultHome = (role?: string) => {
  if (role === 'DATA_ADMIN') return '/data'
  if (role === 'SYS_ADMIN') return '/settings'
  if (role === 'EMPLOYEE') return '/my-portal'
  return '/dashboard'
}

async function handleLogin() {
  if (!formRef.value) return

  await formRef.value.validate(async (valid) => {
    if (!valid) return

    loading.value = true
    try {
      const res = await userStore.login({
        username: loginForm.username.trim(),
        password: loginForm.password
      })

      if (loginForm.remember) {
        localStorage.setItem('saved_username', loginForm.username.trim())
      } else {
        localStorage.removeItem('saved_username')
      }

      ElMessage.success(`欢迎回来，${res.user.name}`)

      const redirect = (route.query.redirect as string) || getDefaultHome(res.user.role)
      router.replace(redirect)
    } catch (error: any) {
      console.error('Login failed:', error)
      ElMessage.error(error.response?.data?.detail || '登录失败，请检查域账号和密码')
    } finally {
      loading.value = false
    }
  })
}

function handleSSOLogin(mode: 'casdoor' | 'dingtalk') {
  const redirectParam = route.query.redirect as string
  if (redirectParam) {
    sessionStorage.setItem('sso_redirect_after_login', redirectParam)
  } else {
    sessionStorage.removeItem('sso_redirect_after_login')
  }

  const endpoint = ssoConfig.value.endpoint.replace(/\/$/, '')
  const clientId = ssoConfig.value.client_id
  const redirectUri = encodeURIComponent(`${window.location.origin}/login/casdoor`)
  const state = mode === 'dingtalk' ? 'dingtalk' : 'casdoor'
  const ssoUrl = `${endpoint}/login/oauth/authorize?client_id=${clientId}&response_type=code&redirect_uri=${redirectUri}&scope=read&state=${state}`
  window.location.href = ssoUrl
}

onMounted(async () => {
  const savedUsername = localStorage.getItem('saved_username')
  if (savedUsername) {
    loginForm.username = savedUsername
    loginForm.remember = true
  }

  try {
    ssoConfig.value = await fetchSsoConfig()
  } catch (e) {
    // 回退使用默认 APHR CASDoor 配置
  }
})
</script>

<style scoped>
/* 显式覆写 Element Plus 浅色主题变量，确保不受全局 html.dark 深海主题影响，与 APHR 登录页视觉完全一致 */
.login-page {
  --el-color-primary: #042a72;
  --el-bg-color: #ffffff;
  --el-bg-color-overlay: #ffffff;
  --el-fill-color-blank: #ffffff;
  --el-text-color-primary: #303133;
  --el-text-color-regular: #606266;
  --el-text-color-secondary: #909399;
  --el-text-color-placeholder: #a8abb2;
  --el-border-color: #dcdfe6;
  --el-border-color-hover: #c0c4cc;

  width: 100%;
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background-color: #f0f2f5;
  color: #303133;
}

.login-container {
  display: flex;
  width: 900px;
  max-width: 92%;
  background: #ffffff;
  border-radius: 12px;
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.1);
  overflow: hidden;
  flex-direction: row;
}

@media (max-width: 768px) {
  .login-container {
    flex-direction: column;
    max-width: 100%;
    min-height: 100vh;
    border-radius: 0;
  }
}

.login-brand {
  flex: 1;
  position: relative;
  background: linear-gradient(145deg, #042a72 0%, #063896 55%, #031d52 100%);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 40px;
}

.brand-overlay {
  position: relative;
  z-index: 1;
  text-align: center;
  color: #ffffff;
}

.brand-logo {
  width: 160px;
  height: auto;
  margin-bottom: 24px;
  filter: drop-shadow(0 6px 12px rgba(0, 0, 0, 0.35)) drop-shadow(0 0 12px rgba(255, 255, 255, 0.35));
}

.brand-title {
  font-size: 34px;
  font-weight: 700;
  margin: 0 0 14px 0;
  line-height: 1.2;
  color: #ffffff;
  text-shadow: 0 2px 4px rgba(0, 0, 0, 0.3);
}

.brand-subtitle {
  font-size: 20px;
  font-weight: 500;
  margin: 0 0 10px 0;
  color: #ffffff;
  text-shadow: 0 1px 2px rgba(0, 0, 0, 0.2);
}

.brand-desc {
  font-size: 13px;
  margin: 0;
  color: rgba(255, 255, 255, 0.78);
  letter-spacing: 0.5px;
}

.login-form-wrapper {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 40px;
  background: #ffffff;
}

.login-card {
  width: 100%;
  max-width: 380px;
}

.login-title {
  font-size: 24px;
  font-weight: 600;
  color: #333333;
  margin: 0 0 28px 0;
  text-align: center;
}

.remember-row {
  margin-bottom: 16px;
}

.login-button {
  width: 100%;
  background-color: #042a72;
  border-color: #042a72;
  font-weight: 600;
}

.login-button:hover,
.login-button:focus {
  background-color: #063896;
  border-color: #063896;
}

.sso-divider {
  display: flex;
  align-items: center;
  text-align: center;
  margin: 22px 0 18px;
  width: 100%;
}

.divider-line {
  flex: 1;
  border-bottom: 1px solid #dcdfe6;
}

.divider-text {
  color: #909399;
  font-size: 13px;
  padding: 0 14px;
}

.sso-item {
  margin-bottom: 12px;
}

.sso-item:last-child {
  margin-bottom: 0;
}

.sso-button {
  width: 100%;
  border-radius: 4px;
  font-weight: 500;
  transition: all 0.2s;
}

.sso-casdoor-btn {
  color: #303133;
  border-color: #dcdfe6;
  background-color: #ffffff;
}

.sso-casdoor-btn:hover {
  background-color: #f5f7fa;
  border-color: #c0c4cc;
  color: #042a72;
}

.sso-dingtalk-btn {
  color: #007fff;
  border-color: #b3d8ff;
  background-color: #f0f8ff;
}

.sso-dingtalk-btn:hover {
  background-color: #e0f0ff;
  border-color: #007fff;
  color: #0066cc;
}

.dingtalk-icon {
  margin-right: 8px;
  vertical-align: middle;
}

:deep(.el-input__wrapper) {
  background-color: #ffffff;
  box-shadow: 0 0 0 1px #dcdfe6 inset;
}

:deep(.el-input__wrapper.is-focus) {
  box-shadow: 0 0 0 1px #042a72 inset;
}

:deep(.el-input__inner) {
  color: #303133;
}

:deep(.el-checkbox__label) {
  color: #606266;
}
</style>
