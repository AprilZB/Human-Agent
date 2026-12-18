<template>
  <div class="email-panel">
    <el-row :gutter="16">
      <!-- 左：SMTP 与定时推送配置 -->
      <el-col :span="10">
        <el-card shadow="never" class="mb-16">
          <template #header>
            <div class="card-header">
              <span class="font-bold">SMTP 邮件服务器与每日 09:00 推送配置</span>
              <el-tag :type="configForm.EMAIL_REPORT_ENABLED ? 'success' : 'info'" size="small">
                {{ configForm.EMAIL_REPORT_ENABLED ? '每日定时已开启' : '未启用（配置SMTP后开启）' }}
              </el-tag>
            </div>
          </template>
          <el-form :model="configForm" label-width="115px" size="small">
            <el-form-item label="启用每日推送">
              <el-switch v-model="configForm.EMAIL_REPORT_ENABLED" active-text="开启" inactive-text="关闭" />
              <span class="hint-text">每日推送前一天 (T-1) 出勤数据</span>
            </el-form-item>
            <el-form-item label="每日推送时间">
              <el-time-select
                v-model="configForm.EMAIL_REPORT_SEND_TIME"
                start="06:00"
                step="00:15"
                end="22:00"
                placeholder="选择时间"
                style="width: 140px;"
              />
            </el-form-item>
            <el-divider content-position="left">企业 SMTP 服务器</el-divider>
            <el-form-item label="SMTP 服务器">
              <el-input v-model="configForm.EMAIL_SMTP_HOST" placeholder="如：smtp.exmail.qq.com 或 mail.accupathmed.com" />
            </el-form-item>
            <el-form-item label="SMTP 端口">
              <el-input-number v-model="configForm.EMAIL_SMTP_PORT" :min="1" :max="65535" style="width: 120px;" />
              <el-checkbox v-model="configForm.EMAIL_SMTP_USE_SSL" style="margin-left: 12px;">SSL (465)</el-checkbox>
              <el-checkbox v-model="configForm.EMAIL_SMTP_USE_TLS">STARTTLS (587)</el-checkbox>
            </el-form-item>
            <el-form-item label="SMTP 登录账号">
              <el-input v-model="configForm.EMAIL_SMTP_USERNAME" placeholder="发件认证账号/邮箱" />
            </el-form-item>
            <el-form-item label="SMTP 密码/授权码">
              <el-input v-model="configForm.EMAIL_SMTP_PASSWORD" type="password" show-password placeholder="输入密码或授权码" />
            </el-form-item>
            <el-form-item label="发件人邮箱">
              <el-input v-model="configForm.EMAIL_SENDER_ADDRESS" placeholder="默认同登录账号" />
            </el-form-item>
            <el-form-item label="发件人显示名">
              <el-input v-model="configForm.EMAIL_SENDER_NAME" placeholder="智能生产调度平台" />
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :loading="saving" @click="saveConfig">保存配置</el-button>
            </el-form-item>
          </el-form>

          <el-divider content-position="left">连通性测试</el-divider>
          <div class="test-send-bar">
            <el-input v-model="testEmail" size="small" placeholder="输入测试收件邮箱（仅发1封预览邮件）" />
            <el-button type="success" size="small" plain :loading="testing" @click="handleTestSend">发送测试邮件</el-button>
          </div>
          <div v-if="lastRunSummary" class="last-run-info">
            最近运行：{{ lastRunTime }} · {{ lastRunSummary }}
          </div>
        </el-card>
      </el-col>

      <!-- 右：独立车间与事业部邮件拆分预览 -->
      <el-col :span="14">
        <el-card shadow="never" class="mb-16">
          <template #header>
            <div class="card-header">
              <span class="font-bold">独立邮件拆分预览（车间独立 / 事业部独立，绝不混发）</span>
              <div class="header-actions">
                <el-date-picker
                  v-model="previewDate"
                  type="date"
                  value-format="YYYY-MM-DD"
                  size="small"
                  style="width: 140px;"
                  @change="fetchPreview"
                />
                <el-button size="small" @click="fetchPreview" :loading="previewLoading">刷新预览</el-button>
                <el-button type="warning" size="small" :loading="sendingNow" @click="handleSendNow(false)">立即推送当日全部</el-button>
              </div>
            </div>
          </template>

          <el-table :data="previewJobs" v-loading="previewLoading" border stripe size="small" max-height="390px">
            <el-table-column label="维度" width="85" align="center">
              <template #default="{ row }">
                <el-tag size="small" :type="row.scope_type === 'BUSINESS_UNIT' ? 'danger' : 'primary'">
                  {{ row.scope_type === 'BUSINESS_UNIT' ? '事业部' : '车间' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="scope_key" label="独立数据范围" width="160" show-overflow-tooltip />
            <el-table-column label="收件人（直属主管+直属经理 / 部门负责人）" min-width="200">
              <template #default="{ row }">
                <template v-if="row.recipients && row.recipients.length">
                  <div v-for="r in row.recipients" :key="`${r.employee_id}-${r.role_label}`" class="rec-line">
                    <el-tag size="small" type="info" effect="plain">{{ r.role_label }}</el-tag>
                    <span class="rec-name">{{ r.name }}</span>
                    <span class="rec-email">{{ r.email || '(未配置邮箱)' }}</span>
                  </div>
                </template>
                <span v-else style="color: #909399">无收件人</span>
              </template>
            </el-table-column>
            <el-table-column label="出勤/请假/关注" width="145" align="center">
              <template #default="{ row }">
                <span>{{ row.summary?.attended_count ?? 0 }}/{{ row.summary?.total_headcount ?? 0 }}</span>
                <span style="margin: 0 4px; color: #2563eb;">({{ row.summary?.attendance_rate ?? 0 }}%)</span>
                <el-tag v-if="row.summary?.focus_count" size="small" type="warning">{{ row.summary.focus_count }}关注</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="90" align="center" fixed="right">
              <template #default="{ row }">
                <el-button type="primary" link size="small" @click="openHtmlPreview(row)">预览邮件</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-col>
    </el-row>

    <!-- 发送日志 -->
    <el-card shadow="never">
      <template #header>
        <div class="card-header">
          <span class="font-bold">邮件推送历史日志（幂等防重）</span>
          <el-button size="small" @click="fetchLogs" :loading="logsLoading">刷新日志</el-button>
        </div>
      </template>
      <el-table :data="logs" v-loading="logsLoading" border stripe size="small" max-height="260px">
        <el-table-column prop="sent_at" label="发送时间" width="155" />
        <el-table-column prop="report_date" label="统计日期" width="105" align="center" />
        <el-table-column prop="scope_type" label="维度" width="110" align="center" />
        <el-table-column prop="scope_key" label="独立范围" width="160" show-overflow-tooltip />
        <el-table-column label="收件人" width="210" show-overflow-tooltip>
          <template #default="{ row }">{{ row.recipient_name }} ({{ row.recipient_email }})</template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="85" align="center">
          <template #default="{ row }">
            <el-tag size="small" :type="row.status === 'SENT' ? 'success' : (row.status === 'FAILED' ? 'danger' : 'info')">
              {{ row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="trigger_type" label="触发方式" width="95" align="center" />
        <el-table-column prop="error_msg" label="备注/失败原因" min-width="200" show-overflow-tooltip />
      </el-table>
    </el-card>

    <!-- 邮件正文 HTML 预览弹窗 -->
    <el-dialog v-model="htmlPreviewVisible" :title="currentPreviewJob?.subject || '邮件预览'" width="920px" destroy-on-close>
      <div v-if="currentPreviewJob" class="preview-meta">
        <span><b>独立范围：</b>{{ currentPreviewJob.scope_key }}</span>
        <span><b>收件人：</b>{{ (currentPreviewJob.recipients || []).map((r: any) => `${r.name}<${r.email || '无邮箱'}>`).join('；') }}</span>
      </div>
      <div class="html-preview-box" v-html="currentPreviewJob?.html_body || ''"></div>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import axios from 'axios'
import { ElMessage, ElMessageBox } from 'element-plus'

const getYesterdayStr = () => {
  const d = new Date()
  d.setDate(d.getDate() - 1)
  return d.toISOString().slice(0, 10)
}

const configForm = reactive({
  EMAIL_REPORT_ENABLED: false,
  EMAIL_REPORT_SEND_TIME: '09:00',
  EMAIL_SMTP_HOST: '',
  EMAIL_SMTP_PORT: 465,
  EMAIL_SMTP_USE_SSL: true,
  EMAIL_SMTP_USE_TLS: false,
  EMAIL_SMTP_USERNAME: '',
  EMAIL_SMTP_PASSWORD: '',
  EMAIL_SENDER_NAME: '智能生产调度平台',
  EMAIL_SENDER_ADDRESS: '',
})

const lastRunTime = ref('')
const lastRunSummary = ref('')
const saving = ref(false)
const testing = ref(false)
const testEmail = ref('')

const previewDate = ref(getYesterdayStr())
const previewLoading = ref(false)
const previewJobs = ref<any[]>([])
const sendingNow = ref(false)

const htmlPreviewVisible = ref(false)
const currentPreviewJob = ref<any>(null)

const logsLoading = ref(false)
const logs = ref<any[]>([])

const fetchConfig = async () => {
  try {
    const res = await axios.get('/api/v1/email-report/config')
    const c = res.data || {}
    configForm.EMAIL_REPORT_ENABLED = String(c.EMAIL_REPORT_ENABLED).toLowerCase() === 'true'
    configForm.EMAIL_REPORT_SEND_TIME = c.EMAIL_REPORT_SEND_TIME || '09:00'
    configForm.EMAIL_SMTP_HOST = c.EMAIL_SMTP_HOST || ''
    configForm.EMAIL_SMTP_PORT = Number(c.EMAIL_SMTP_PORT || 465)
    configForm.EMAIL_SMTP_USE_SSL = String(c.EMAIL_SMTP_USE_SSL ?? 'true').toLowerCase() === 'true'
    configForm.EMAIL_SMTP_USE_TLS = String(c.EMAIL_SMTP_USE_TLS ?? 'false').toLowerCase() === 'true'
    configForm.EMAIL_SMTP_USERNAME = c.EMAIL_SMTP_USERNAME || ''
    configForm.EMAIL_SMTP_PASSWORD = c.EMAIL_SMTP_PASSWORD || ''
    configForm.EMAIL_SENDER_NAME = c.EMAIL_SENDER_NAME || '智能生产调度平台'
    configForm.EMAIL_SENDER_ADDRESS = c.EMAIL_SENDER_ADDRESS || ''
    lastRunTime.value = c.EMAIL_LAST_RUN_TIME || ''
    lastRunSummary.value = c.EMAIL_LAST_RUN_SUMMARY || ''
  } catch {
    // ignore
  }
}

const saveConfig = async () => {
  saving.value = true
  try {
    await axios.post('/api/v1/email-report/config', { ...configForm })
    ElMessage.success('邮件推送配置已保存并更新定时调度')
    fetchConfig()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '保存配置失败')
  } finally {
    saving.value = false
  }
}

const fetchPreview = async () => {
  previewLoading.value = true
  try {
    const res = await axios.get('/api/v1/email-report/preview', {
      params: { report_date: previewDate.value },
    })
    previewJobs.value = res.data.jobs || []
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '加载预览失败')
  } finally {
    previewLoading.value = false
  }
}

const openHtmlPreview = (row: any) => {
  currentPreviewJob.value = row
  htmlPreviewVisible.value = true
}

const handleTestSend = async () => {
  if (!testEmail.value.trim()) {
    ElMessage.warning('请先填写测试收件邮箱')
    return
  }
  testing.value = true
  try {
    const res = await axios.post('/api/v1/email-report/test-send', {
      test_email: testEmail.value.trim(),
      report_date: previewDate.value,
    })
    ElMessage.success(res.data.message || '测试邮件发送成功')
    fetchLogs()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '测试发送失败')
    fetchLogs()
  } finally {
    testing.value = false
  }
}

const handleSendNow = async (forceResend = false) => {
  try {
    await ElMessageBox.confirm(
      `确认向全部对应车间主管、直属经理与事业部负责人推送【${previewDate.value}】的独立出勤日报邮件吗？`,
      '确认正式推送',
      { type: 'warning' }
    )
    sendingNow.value = true
    const res = await axios.post('/api/v1/email-report/send-now', {
      report_date: previewDate.value,
      force_resend: forceResend,
    })
    ElMessage.success(res.data.summary || '推送完成')
    fetchConfig()
    fetchLogs()
  } catch (e: any) {
    if (e !== 'cancel') {
      ElMessage.error(e?.response?.data?.error || '推送失败')
    }
  } finally {
    sendingNow.value = false
  }
}

const fetchLogs = async () => {
  logsLoading.value = true
  try {
    const res = await axios.get('/api/v1/email-report/logs', { params: { page: 1, size: 30 } })
    logs.value = res.data.records || []
  } catch {
    // ignore
  } finally {
    logsLoading.value = false
  }
}

onMounted(() => {
  fetchConfig()
  fetchPreview()
  fetchLogs()
})
</script>

<style scoped>
.mb-16 { margin-bottom: 16px; }
.font-bold { font-weight: 600; }
.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.hint-text {
  font-size: 12px;
  color: #909399;
  margin-left: 10px;
}
.test-send-bar {
  display: flex;
  gap: 8px;
}
.last-run-info {
  margin-top: 10px;
  font-size: 12px;
  color: #606266;
}
.rec-line {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 3px;
  font-size: 12px;
}
.rec-name { font-weight: 600; }
.rec-email { color: #606266; }
.preview-meta {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px;
  background: #f5f7fa;
  border-radius: 6px;
  margin-bottom: 12px;
  font-size: 13px;
}
.html-preview-box {
  max-height: 60vh;
  overflow: auto;
  border: 1px solid #ebeef5;
  border-radius: 6px;
  padding: 12px;
  background: #fafafa;
}
</style>
