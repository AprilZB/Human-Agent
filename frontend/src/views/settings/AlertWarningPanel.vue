<template>
  <div class="alert-center-panel">
    <!-- 顶部统计与巡检控制栏 -->
    <el-row :gutter="14" class="mb-16">
      <el-col :span="4">
        <el-card shadow="never" class="kpi-card">
          <div class="kpi-label">待处理预警 (OPEN)</div>
          <div class="kpi-val" style="color: #E6A23C">{{ summary.open }}</div>
        </el-card>
      </el-col>
      <el-col :span="4">
        <el-card shadow="never" class="kpi-card">
          <div class="kpi-label">严重红灯 (CRITICAL)</div>
          <div class="kpi-val" style="color: #F56C6C">{{ summary.critical }}</div>
        </el-card>
      </el-col>
      <el-col :span="4">
        <el-card shadow="never" class="kpi-card">
          <div class="kpi-label">已确认跟进 (ACKED)</div>
          <div class="kpi-val" style="color: #409EFF">{{ summary.acked }}</div>
        </el-card>
      </el-col>
      <el-col :span="4">
        <el-card shadow="never" class="kpi-card">
          <div class="kpi-label">已闭环 / 自动销警</div>
          <div class="kpi-val" style="color: #67C23A">{{ summary.resolved }}</div>
        </el-card>
      </el-col>
      <el-col :span="8">
        <el-card shadow="never" class="kpi-card">
          <div class="card-header-flex">
            <div>
              <div class="kpi-label">自动巡检引擎（每 {{ scheduler.interval_minutes }} 分钟）</div>
              <div style="font-size: 12px; color: #909399; margin-top: 4px;">
                最近巡检：{{ scheduler.last_scan_time || '待执行' }} ｜ 下次：{{ scheduler.next_run_time || '-' }}
              </div>
            </div>
            <el-button type="primary" size="small" :loading="scanning" @click="handleRunScan">立即全量巡检</el-button>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <el-tabs v-model="innerTab" type="border-card">
      <!-- 子页1：预警事件闭环台账 -->
      <el-tab-pane label="异常预警事件台账" name="events">
        <div class="filter-row mb-12">
          <el-select v-model="evtFilter.category" placeholder="全部分类" clearable style="width: 125px" @change="resetAndFetchEvents">
            <el-option label="人员资质" value="人员资质" />
            <el-option label="考勤合规" value="考勤合规" />
            <el-option label="关键岗位" value="关键岗位" />
            <el-option label="设备运行" value="设备运行" />
            <el-option label="品质良率" value="品质良率" />
          </el-select>
          <el-select v-model="evtFilter.severity" placeholder="全部级别" clearable style="width: 110px" @change="resetAndFetchEvents">
            <el-option label="严重(红)" value="CRITICAL" />
            <el-option label="警告(橙)" value="WARNING" />
            <el-option label="提示(蓝)" value="INFO" />
          </el-select>
          <el-select v-model="evtFilter.status" placeholder="状态" style="width: 135px" @change="resetAndFetchEvents">
            <el-option label="活跃待闭环" value="ACTIVE" />
            <el-option label="待处理(OPEN)" value="OPEN" />
            <el-option label="已确认(ACKED)" value="ACKED" />
            <el-option label="人工已处置" value="RESOLVED" />
            <el-option label="恢复自动销警" value="AUTO_RESOLVED" />
            <el-option label="已忽略" value="IGNORED" />
            <el-option label="全部状态" value="ALL" />
          </el-select>
          <el-input
            v-model="evtFilter.keyword"
            placeholder="搜索工号/姓名/设备/车间/标题"
            clearable
            style="width: 240px"
            @keyup.enter="resetAndFetchEvents"
          />
          <el-button type="primary" @click="resetAndFetchEvents">查询</el-button>
        </div>

        <el-table :data="events" v-loading="evtLoading" border stripe style="width: 100%" height="400px">
          <el-table-column prop="severity" label="级别" width="78" align="center" fixed>
            <template #default="{ row }">
              <el-tag size="small" :type="row.severity === 'CRITICAL' ? 'danger' : (row.severity === 'WARNING' ? 'warning' : 'info')" effect="dark">
                {{ row.severity_label }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="category" label="分类" width="95" align="center" />
          <el-table-column prop="workshop_code" label="车间/部门" width="135" show-overflow-tooltip />
          <el-table-column prop="title" label="预警内容" min-width="260" show-overflow-tooltip />
          <el-table-column prop="metric_value" label="实测值" width="125" show-overflow-tooltip />
          <el-table-column prop="threshold_value" label="判定阈值" width="120" show-overflow-tooltip />
          <el-table-column prop="status" label="状态" width="105" align="center">
            <template #default="{ row }">
              <el-tag size="small" :type="statusTagType(row.status)">{{ statusLabel(row.status) }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="last_detected_at" label="最近检出" width="140" />
          <el-table-column label="操作" width="225" fixed="right" align="center">
            <template #default="{ row }">
              <el-button v-if="row.status === 'OPEN'" type="primary" link size="small" @click="doAction(row, 'ACK')">确认</el-button>
              <el-button v-if="row.status === 'OPEN' || row.status === 'ACKED'" type="success" link size="small" @click="doActionWithNote(row, 'RESOLVE')">已处置</el-button>
              <el-button v-if="row.status === 'OPEN' || row.status === 'ACKED'" type="warning" link size="small" @click="handleDingtalkNotify(row)">钉钉催办</el-button>
              <el-button v-if="row.status === 'OPEN' || row.status === 'ACKED'" type="info" link size="small" @click="doActionWithNote(row, 'IGNORE')">忽略</el-button>
              <el-button v-if="row.status === 'RESOLVED' || row.status === 'IGNORED'" type="primary" link size="small" @click="doAction(row, 'REOPEN')">重开</el-button>
            </template>
          </el-table-column>
        </el-table>

        <div class="pagination-box">
          <el-pagination
            v-model:current-page="evtPage"
            v-model:page-size="evtSize"
            :total="evtTotal"
            layout="total, prev, pager, next"
            @current-change="fetchEvents"
          />
        </div>
      </el-tab-pane>

      <!-- 子页2：可扩展预警规则与阈值配置 -->
      <el-tab-pane label="预警规则与阈值配置（支持按规则开关钉钉推送）" name="rules">
        <el-table :data="rules" v-loading="rulesLoading" border stripe style="width: 100%">
          <el-table-column prop="category" label="分类" width="95" align="center" />
          <el-table-column prop="rule_name" label="规则名称与说明" min-width="230">
            <template #default="{ row }">
              <div class="font-bold">{{ row.rule_name }}</div>
              <div style="font-size: 12px; color: #909399">{{ row.description }}</div>
            </template>
          </el-table-column>
          <el-table-column prop="active_count" label="活跃告警" width="85" align="center">
            <template #default="{ row }">
              <el-tag size="small" :type="row.active_count > 0 ? 'danger' : 'success'">{{ row.active_count }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="启用" width="75" align="center">
            <template #default="{ row }">
              <el-switch v-model="row.is_enabled" size="small" />
            </template>
          </el-table-column>
          <el-table-column label="预警阈值" width="120">
            <template #default="{ row }">
              <el-input-number v-model="row.threshold_warn" :controls="false" size="small" style="width: 75px" />
              <span style="margin-left: 4px; font-size: 12px">{{ row.threshold_unit }}</span>
            </template>
          </el-table-column>
          <el-table-column label="严重红灯" width="120">
            <template #default="{ row }">
              <el-input-number v-model="row.threshold_critical" :controls="false" size="small" style="width: 75px" />
              <span style="margin-left: 4px; font-size: 12px">{{ row.threshold_unit }}</span>
            </template>
          </el-table-column>
          <el-table-column label="进走马灯" width="82" align="center">
            <template #default="{ row }">
              <el-switch v-model="row.show_in_marquee" size="small" />
            </template>
          </el-table-column>
          <el-table-column label="自动钉钉" width="82" align="center">
            <template #default="{ row }">
              <el-switch v-model="row.notify_dingtalk" size="small" />
            </template>
          </el-table-column>
          <el-table-column label="默认接收人工号(逗号隔开)" width="175">
            <template #default="{ row }">
              <el-input v-model="row.notify_target_ids" size="small" placeholder="如 404256402" />
            </template>
          </el-table-column>
          <el-table-column label="操作" width="80" align="center" fixed="right">
            <template #default="{ row }">
              <el-button type="primary" size="small" plain @click="saveRule(row)">保存</el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import axios from 'axios'
import { ElMessage, ElMessageBox, ElNotification } from 'element-plus'
import { useUserStore } from '@/store/user'

const userStore = useUserStore()
const innerTab = ref('events')
const scanning = ref(false)
const rulesLoading = ref(false)
const evtLoading = ref(false)

const rules = ref<any[]>([])
const scheduler = reactive({
  running: false,
  interval_minutes: 15,
  last_scan_time: '',
  next_run_time: '',
})

const events = ref<any[]>([])
const evtTotal = ref(0)
const evtPage = ref(1)
const evtSize = ref(15)
const summary = reactive({
  open: 0,
  acked: 0,
  critical: 0,
  resolved: 0,
})
const evtFilter = reactive({
  category: '',
  severity: '',
  status: 'ACTIVE',
  keyword: '',
})

const statusLabel = (s: string) => {
  const map: Record<string, string> = {
    OPEN: '待处理',
    ACKED: '已确认',
    RESOLVED: '已处置',
    AUTO_RESOLVED: '自动销警',
    IGNORED: '已忽略',
  }
  return map[s] || s
}

const statusTagType = (s: string) => {
  if (s === 'OPEN') return 'danger'
  if (s === 'ACKED') return 'warning'
  if (s === 'RESOLVED' || s === 'AUTO_RESOLVED') return 'success'
  return 'info'
}

const fetchRules = async () => {
  rulesLoading.value = true
  try {
    const res = await axios.get('/api/v1/alerts/rules')
    rules.value = res.data.rules || []
    Object.assign(scheduler, res.data.scheduler || {})
  } catch {
    ElMessage.error('获取预警规则失败')
  } finally {
    rulesLoading.value = false
  }
}

const fetchEvents = async () => {
  evtLoading.value = true
  try {
    const res = await axios.get('/api/v1/alerts/events', {
      params: {
        page: evtPage.value,
        size: evtSize.value,
        category: evtFilter.category,
        severity: evtFilter.severity,
        status: evtFilter.status,
        keyword: evtFilter.keyword,
      },
    })
    events.value = res.data.records || []
    evtTotal.value = res.data.total || 0
    Object.assign(summary, res.data.summary || {})
  } catch {
    ElMessage.error('获取预警事件列表失败')
  } finally {
    evtLoading.value = false
  }
}

const resetAndFetchEvents = () => {
  evtPage.value = 1
  fetchEvents()
}

const handleRunScan = async () => {
  scanning.value = true
  try {
    const res = await axios.post('/api/v1/alerts/scan')
    const d = res.data
    ElNotification({
      title: '全量异常预警巡检完成',
      message: `执行 ${d.rules_executed} 条规则，检出 ${d.total_detected} 项（新增 ${d.new_events} / 自动销警 ${d.auto_resolved}），当前活跃 ${d.open_total} 项`,
      type: 'success',
    })
    fetchRules()
    fetchEvents()
  } catch (e: any) {
    ElMessage.error(e.response?.data?.error || '预警巡检失败')
  } finally {
    scanning.value = false
  }
}

const saveRule = async (row: any) => {
  try {
    await axios.put(`/api/v1/alerts/rules/${row.rule_code}`, {
      is_enabled: row.is_enabled,
      threshold_warn: row.threshold_warn,
      threshold_critical: row.threshold_critical,
      show_in_marquee: row.show_in_marquee,
      notify_dingtalk: row.notify_dingtalk,
      notify_target_ids: row.notify_target_ids,
      cooldown_minutes: row.cooldown_minutes,
    })
    ElMessage.success(`规则「${row.rule_name}」配置已保存`)
  } catch (e: any) {
    ElMessage.error(e.response?.data?.error || '保存规则失败')
  }
}

const doAction = async (row: any, action: string, handleNote = '') => {
  try {
    await axios.post(`/api/v1/alerts/events/${row.id}/action`, {
      action,
      handle_note: handleNote,
      handled_by: userStore.userInfo?.name || '管理员',
    })
    ElMessage.success('预警状态已更新')
    fetchEvents()
    fetchRules()
  } catch (e: any) {
    ElMessage.error(e.response?.data?.error || '操作失败')
  }
}

const doActionWithNote = async (row: any, action: 'RESOLVE' | 'IGNORE') => {
  try {
    const { value } = await ElMessageBox.prompt(
      action === 'RESOLVE' ? '请输入处置措施或闭环说明（可选）：' : '请输入忽略原因（可选）：',
      action === 'RESOLVE' ? '标记预警已处置' : '忽略该预警',
      { confirmButtonText: '确定', cancelButtonText: '取消', inputValue: '' }
    )
    await doAction(row, action, value || '')
  } catch {
    // cancelled
  }
}

const handleDingtalkNotify = async (row: any) => {
  try {
    const defaultTarget = row.target_type === 'EMPLOYEE' && row.target_id ? row.target_id : '404256402'
    const { value } = await ElMessageBox.prompt(
      '请输入钉钉接收人员工号（多个用逗号隔开）：',
      `发送钉钉催办 - ${row.category}`,
      { confirmButtonText: '立即发送', cancelButtonText: '取消', inputValue: defaultTarget }
    )
    if (!value || !value.trim()) return
    const res = await axios.post(`/api/v1/alerts/events/${row.id}/notify`, { employee_ids: value.trim() })
    const r = res.data.report || {}
    ElNotification({
      title: '钉钉催办已触发',
      message: `成功 ${r.success_count || 0} 人，失败 ${r.fail_count || 0} 人`,
      type: (r.success_count || 0) > 0 ? 'success' : 'warning',
    })
    fetchEvents()
  } catch (e: any) {
    if (e !== 'cancel') {
      ElMessage.error(e?.response?.data?.error || '钉钉推送失败')
    }
  }
}

onMounted(() => {
  fetchRules()
  fetchEvents()
})
</script>

<style scoped>
.mb-16 { margin-bottom: 16px; }
.mb-12 { margin-bottom: 12px; }
.font-bold { font-weight: 600; }
.kpi-card { height: 100%; }
.kpi-label { font-size: 12px; color: #909399; }
.kpi-val { font-size: 26px; font-weight: 700; margin-top: 4px; }
.card-header-flex { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.filter-row { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
.pagination-box { margin-top: 12px; display: flex; justify-content: flex-end; }
</style>
