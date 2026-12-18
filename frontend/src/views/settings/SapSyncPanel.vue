<template>
  <div class="sap-sync-panel">
    <!-- 顶部状态卡片行 -->
    <el-row :gutter="16" class="mb-16">
      <el-col :span="8">
        <el-card shadow="never" class="status-card">
          <template #header>
            <div class="card-header-flex">
              <span class="font-bold">SAP 数据中台只读连接</span>
              <el-tag :type="connStatus.tested ? (connStatus.success ? 'success' : 'danger') : 'info'" size="small">
                {{ connStatus.tested ? (connStatus.success ? '连通正常' : '连接失败') : '待测试' }}
              </el-tag>
            </div>
          </template>
          <div class="status-metric">
            <div class="metric-item">
              <span class="metric-label">中台地址：</span>
              <span class="metric-val text-ellipsis" :title="`${sapForm.SAP_DB_HOST}:${sapForm.SAP_DB_PORT}/${sapForm.SAP_DB_NAME}`">
                {{ sapForm.SAP_DB_HOST }}:{{ sapForm.SAP_DB_PORT }} / {{ sapForm.SAP_DB_NAME }}
              </span>
            </div>
            <div class="metric-item">
              <span class="metric-label">连接延迟：</span>
              <span class="metric-val">{{ connStatus.tested && connStatus.success ? `${connStatus.latency_ms} ms` : '-' }}</span>
            </div>
            <div class="metric-item">
              <span class="metric-label">中台源表规模：</span>
              <span class="metric-val text-blue font-bold" v-if="connStatus.tested && connStatus.success">
                {{ connStatus.factory_count }}厂 / 物料{{ connStatus.material_count }} / 订单{{ connStatus.order_count_since }} / 报工{{ connStatus.confirmation_count_since }}
              </span>
              <span class="metric-val text-gray" v-else>点击测试探测中台数据量</span>
            </div>
          </div>
          <div class="card-actions">
            <el-button type="primary" plain size="small" :loading="testLoading" @click="handleTestConn">测试中台连通</el-button>
          </div>
        </el-card>
      </el-col>

      <el-col :span="8">
        <el-card shadow="never" class="status-card">
          <template #header>
            <div class="card-header-flex">
              <span class="font-bold">分时段定时调度器</span>
              <el-tag :type="sapForm.SAP_SYNC_ENABLED ? 'success' : 'warning'" size="small">
                {{ scheduler.is_syncing_now ? '同步执行中...' : (sapForm.SAP_SYNC_ENABLED ? '自动运行中' : '已暂停') }}
              </el-tag>
            </div>
          </template>
          <div class="status-metric">
            <div class="metric-item">
              <span class="metric-label">自动同步开关：</span>
              <el-switch v-model="sapForm.SAP_SYNC_ENABLED" active-text="开启" inactive-text="关闭" @change="handleSaveConfig(false)" />
            </div>
            <div class="metric-item">
              <span class="metric-label">调度频次：</span>
              <span class="metric-val">06-12点每1h / 12点后每3h</span>
            </div>
            <div class="metric-item">
              <span class="metric-label">下次自动执行：</span>
              <span class="metric-val text-gray">{{ scheduler.next_run_time || '暂未计划' }}</span>
            </div>
          </div>
          <div class="card-actions">
            <el-button type="success" size="small" :loading="syncLoading" @click="handleTriggerSync('incremental')">立即增量同步</el-button>
            <el-button type="warning" plain size="small" :loading="syncLoading" @click="handleTriggerSync('full')">全量重算</el-button>
          </div>
        </el-card>
      </el-col>

      <el-col :span="8">
        <el-card shadow="never" class="status-card">
          <template #header>
            <div class="card-header-flex">
              <span class="font-bold">本地档案与最近同步</span>
              <el-tag :type="lastStatus === 'SUCCESS' ? 'success' : (lastStatus === 'FAILED' ? 'danger' : 'info')" size="small">
                {{ lastStatus === 'SUCCESS' ? '同步成功' : (lastStatus === 'FAILED' ? '同步失败' : '未同步') }}
              </el-tag>
            </div>
          </template>
          <div class="status-metric">
            <div class="metric-item">
              <span class="metric-label">最近完成时间：</span>
              <span class="metric-val">{{ sapForm.SAP_LAST_SYNC_TIME || '-' }}</span>
            </div>
            <div class="metric-item">
              <span class="metric-label">本地档案量：</span>
              <span class="metric-val">
                物料 <b class="text-blue">{{ localStats.materials }}</b> |
                工序 <b class="text-green">{{ localStats.processes }}</b> |
                BOM <b>{{ localStats.boms }}</b> |
                订单 <b class="text-blue">{{ localStats.orders }}</b> |
                报工 <b>{{ localStats.confirmations }}</b>
              </span>
            </div>
            <div class="metric-item">
              <span class="metric-label">ODS 镜像层：</span>
              <span class="metric-val text-gray">
                工序 {{ localStats.ods_operations }} / 组件 {{ localStats.ods_components }} / 报工 {{ localStats.ods_confirmations }} / 订单态 {{ localStats.ods_order_statuses }} / 工序态 {{ localStats.ods_operation_statuses }}
              </span>
            </div>
          </div>
          <div class="card-actions">
            <el-button type="info" plain size="small" @click="refreshAll">刷新统计与日志</el-button>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 中部：中台只读连接与水位线配置 -->
    <el-card shadow="never" class="mb-16">
      <template #header>
        <div class="card-header-flex">
          <span class="font-bold">SAP 数据中台只读库与同步范围配置</span>
          <el-button type="primary" size="small" :loading="saveLoading" @click="handleSaveConfig(true)">保存配置</el-button>
        </div>
      </template>
      <el-form :model="sapForm" label-width="115px">
        <el-row :gutter="16">
          <el-col :span="6">
            <el-form-item label="中台数据库IP">
              <el-input v-model="sapForm.SAP_DB_HOST" placeholder="10.70.242.118" />
            </el-form-item>
          </el-col>
          <el-col :span="4">
            <el-form-item label="端口" label-width="60px">
              <el-input v-model="sapForm.SAP_DB_PORT" placeholder="3306" />
            </el-form-item>
          </el-col>
          <el-col :span="4">
            <el-form-item label="库名" label-width="60px">
              <el-input v-model="sapForm.SAP_DB_NAME" placeholder="sap_inventory" />
            </el-form-item>
          </el-col>
          <el-col :span="5">
            <el-form-item label="只读账号" label-width="80px">
              <el-input v-model="sapForm.SAP_DB_USER" placeholder="accupath_redol" />
            </el-form-item>
          </el-col>
          <el-col :span="5">
            <el-form-item label="只读密码" label-width="80px">
              <el-input v-model="sapForm.SAP_DB_PASSWORD" type="password" show-password />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="4">
            <el-form-item label="单据起始日期" label-width="98px">
              <el-input v-model="sapForm.SAP_SYNC_DOC_START_DATE" placeholder="20260101" />
            </el-form-item>
          </el-col>
          <el-col :span="5">
            <el-form-item label="物料ETL水位" label-width="95px">
              <el-input :model-value="sapForm.SAP_MAT_LAST_ETL_TIME || '未初始化'" disabled />
            </el-form-item>
          </el-col>
          <el-col :span="5">
            <el-form-item label="工序ETL水位" label-width="95px">
              <el-input :model-value="sapForm.SAP_OP_LAST_ETL_TIME || '未初始化'" disabled />
            </el-form-item>
          </el-col>
          <el-col :span="5">
            <el-form-item label="组件ETL水位" label-width="95px">
              <el-input :model-value="sapForm.SAP_COMP_LAST_ETL_TIME || '未初始化'" disabled />
            </el-form-item>
          </el-col>
          <el-col :span="5">
            <el-form-item label="报工日期水位" label-width="98px">
              <el-input :model-value="sapForm.SAP_CONF_LAST_WATERMARK_DATE || '未初始化'" disabled />
            </el-form-item>
          </el-col>
        </el-row>
      </el-form>
      <div class="schedule-tip">
        <span>调度规则（Cron: <code>{{ scheduler.cron_expression || '0 0,3,6,7,8,9,10,11,12,15,18,21 * * *' }}</code>）：</span>
        <span>{{ scheduler.schedule_desc || '每日 06:00-12:00 每1小时一次，12:00后每3小时一次' }}；物料全量、生产订单单据自 {{ sapForm.SAP_SYNC_DOC_START_DATE }} 起同步并自动二次加工为标准工序、工艺路线与6位精度BOM。</span>
      </div>
    </el-card>

    <!-- 底部：同步执行审计日志 -->
    <el-card shadow="never">
      <template #header>
        <div class="card-header-flex">
          <span class="font-bold">SAP 同步任务执行审计日志（共 {{ logTotal }} 条）</span>
          <el-button size="small" @click="fetchLogs">刷新日志</el-button>
        </div>
      </template>
      <el-table :data="logList" v-loading="logLoading" border stripe style="width: 100%" height="320px">
        <el-table-column prop="id" label="ID" width="65" align="center" />
        <el-table-column prop="started_at" label="开始时间" width="165" />
        <el-table-column prop="trigger_type" label="触发方式" width="95" align="center">
          <template #default="{ row }">
            <el-tag size="small" :type="row.trigger_type === 'SCHEDULED' ? 'info' : 'primary'">
              {{ row.trigger_type === 'SCHEDULED' ? '定时调度' : '手动触发' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="sync_mode" label="模式" width="85" align="center">
          <template #default="{ row }">
            <el-tag size="small" :type="row.sync_mode === 'FULL' ? 'warning' : 'success'">
              {{ row.sync_mode === 'FULL' ? '全量' : '增量' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="90" align="center">
          <template #default="{ row }">
            <el-tag size="small" :type="row.status === 'SUCCESS' ? 'success' : (row.status === 'FAILED' ? 'danger' : 'warning')">
              {{ row.status === 'SUCCESS' ? '成功' : (row.status === 'FAILED' ? '失败' : '运行中') }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="ODS 拉取 (物料 / 工序 / 组件 / 报工 / 状态)" min-width="260">
          <template #default="{ row }">
            <span>{{ row.mat_fetched }} / {{ row.op_fetched }} / {{ row.comp_fetched }} / {{ row.conf_fetched || 0 }} / {{ (row.order_status_fetched || 0) + (row.op_status_fetched || 0) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="档案加工 (物料 / 工序 / BOM / 订单 / 报工)" min-width="265">
          <template #default="{ row }">
            <span>{{ row.mat_upserted }} / {{ row.process_generated }} / {{ row.bom_generated }} / {{ row.order_generated || 0 }} / {{ row.conf_upserted || 0 }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="duration_sec" label="耗时(秒)" width="90" align="right" />
        <el-table-column prop="error_message" label="异常信息" min-width="180" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row.error_message" style="color: #F56C6C">{{ row.error_message }}</span>
            <span v-else style="color: #909399">-</span>
          </template>
        </el-table-column>
      </el-table>
      <div class="pagination-box">
        <el-pagination
          v-model:current-page="logPage"
          v-model:page-size="logSize"
          :total="logTotal"
          layout="total, prev, pager, next"
          @current-change="fetchLogs"
        />
      </div>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import axios from 'axios'
import { ElMessage, ElMessageBox, ElNotification } from 'element-plus'

const sapForm = reactive({
  SAP_DB_HOST: '10.70.242.118',
  SAP_DB_PORT: '3306',
  SAP_DB_NAME: 'sap_inventory',
  SAP_DB_USER: 'accupath_redol',
  SAP_DB_PASSWORD: '',
  SAP_SYNC_ENABLED: true,
  SAP_SYNC_DOC_START_DATE: '20260101',
  SAP_MAT_LAST_ETL_TIME: '',
  SAP_OP_LAST_ETL_TIME: '',
  SAP_COMP_LAST_ETL_TIME: '',
  SAP_CONF_LAST_WATERMARK_DATE: '',
  SAP_LAST_SYNC_TIME: '',
})

const lastStatus = ref('PENDING')
const scheduler = reactive({
  scheduler_running: false,
  next_run_time: '',
  cron_expression: '',
  schedule_desc: '',
  is_syncing_now: false,
})

const localStats = reactive({
  ods_materials: 0,
  ods_operations: 0,
  ods_components: 0,
  ods_confirmations: 0,
  ods_order_statuses: 0,
  ods_operation_statuses: 0,
  materials: 0,
  processes: 0,
  routings: 0,
  boms: 0,
  orders: 0,
  confirmations: 0,
})

const connStatus = reactive({
  tested: false,
  success: false,
  latency_ms: 0,
  material_count: 0,
  factory_count: 0,
  order_count_since: 0,
  operation_count_since: 0,
  component_count_since: 0,
  confirmation_count_since: 0,
})

const testLoading = ref(false)
const saveLoading = ref(false)
const syncLoading = ref(false)

const logList = ref<any[]>([])
const logTotal = ref(0)
const logPage = ref(1)
const logSize = ref(10)
const logLoading = ref(false)

const fetchSapConfig = async () => {
  try {
    const res = await axios.get('/api/v1/sap/config')
    const cfg = res.data.config || {}
    sapForm.SAP_DB_HOST = cfg.SAP_DB_HOST || '10.70.242.118'
    sapForm.SAP_DB_PORT = String(cfg.SAP_DB_PORT || '3306')
    sapForm.SAP_DB_NAME = cfg.SAP_DB_NAME || 'sap_inventory'
    sapForm.SAP_DB_USER = cfg.SAP_DB_USER || 'accupath_redol'
    sapForm.SAP_DB_PASSWORD = cfg.SAP_DB_PASSWORD || ''
    sapForm.SAP_SYNC_ENABLED = String(cfg.SAP_SYNC_ENABLED).toLowerCase() === 'true'
    sapForm.SAP_SYNC_DOC_START_DATE = cfg.SAP_SYNC_DOC_START_DATE || '20260101'
    sapForm.SAP_MAT_LAST_ETL_TIME = cfg.SAP_MAT_LAST_ETL_TIME || ''
    sapForm.SAP_OP_LAST_ETL_TIME = cfg.SAP_OP_LAST_ETL_TIME || ''
    sapForm.SAP_COMP_LAST_ETL_TIME = cfg.SAP_COMP_LAST_ETL_TIME || ''
    sapForm.SAP_CONF_LAST_WATERMARK_DATE = cfg.SAP_CONF_LAST_WATERMARK_DATE || ''
    sapForm.SAP_LAST_SYNC_TIME = cfg.SAP_LAST_SYNC_TIME || ''
    lastStatus.value = cfg.SAP_LAST_SYNC_STATUS || 'PENDING'

    Object.assign(scheduler, res.data.scheduler || {})
    Object.assign(localStats, res.data.local_stats || {})
  } catch (e) {
    ElMessage.error('获取 SAP 中台配置失败')
  }
}

const fetchLogs = async () => {
  logLoading.value = true
  try {
    const res = await axios.get('/api/v1/sap/logs', {
      params: { page: logPage.value, size: logSize.value }
    })
    logList.value = res.data.records || []
    logTotal.value = res.data.total || 0
  } catch (e) {
    ElMessage.error('获取 SAP 同步日志失败')
  } finally {
    logLoading.value = false
  }
}

const refreshAll = () => {
  fetchSapConfig()
  fetchLogs()
}

const handleTestConn = async () => {
  testLoading.value = true
  try {
    const res = await axios.post('/api/v1/sap/test', {
      SAP_DB_HOST: sapForm.SAP_DB_HOST,
      SAP_DB_PORT: sapForm.SAP_DB_PORT,
      SAP_DB_NAME: sapForm.SAP_DB_NAME,
      SAP_DB_USER: sapForm.SAP_DB_USER,
      SAP_DB_PASSWORD: sapForm.SAP_DB_PASSWORD,
      SAP_SYNC_DOC_START_DATE: sapForm.SAP_SYNC_DOC_START_DATE,
    })
    connStatus.tested = true
    connStatus.success = !!res.data.success
    connStatus.latency_ms = res.data.latency_ms || 0
    connStatus.material_count = res.data.material_count || 0
    connStatus.factory_count = res.data.factory_count || 0
    connStatus.order_count_since = res.data.order_count_since || 0
    connStatus.operation_count_since = res.data.operation_count_since || 0
    connStatus.component_count_since = res.data.component_count_since || 0
    connStatus.confirmation_count_since = res.data.confirmation_count_since || 0
    ElNotification({
      title: 'SAP 中台只读库连接成功',
      message: `延迟 ${connStatus.latency_ms}ms | ${connStatus.factory_count}个工厂 | 物料 ${connStatus.material_count} 条 | 订单 ${connStatus.order_count_since} 张 | 报工确认 ${connStatus.confirmation_count_since} 条`,
      type: 'success',
    })
  } catch (error: any) {
    connStatus.tested = true
    connStatus.success = false
    ElNotification({
      title: 'SAP 中台连接失败',
      message: error.response?.data?.error || error.message || '连接失败',
      type: 'error',
    })
  } finally {
    testLoading.value = false
  }
}

const handleSaveConfig = async (showNotice = true) => {
  saveLoading.value = true
  try {
    await axios.post('/api/v1/sap/config', {
      SAP_DB_HOST: sapForm.SAP_DB_HOST,
      SAP_DB_PORT: sapForm.SAP_DB_PORT,
      SAP_DB_NAME: sapForm.SAP_DB_NAME,
      SAP_DB_USER: sapForm.SAP_DB_USER,
      SAP_DB_PASSWORD: sapForm.SAP_DB_PASSWORD,
      SAP_SYNC_ENABLED: String(sapForm.SAP_SYNC_ENABLED),
      SAP_SYNC_DOC_START_DATE: sapForm.SAP_SYNC_DOC_START_DATE,
    })
    if (showNotice) ElMessage.success('SAP 中台配置已保存')
    await fetchSapConfig()
  } catch (e: any) {
    ElMessage.error(e.response?.data?.error || '保存 SAP 配置失败')
  } finally {
    saveLoading.value = false
  }
}

const handleTriggerSync = async (mode: 'incremental' | 'full') => {
  if (mode === 'full') {
    try {
      await ElMessageBox.confirm(
        '全量重算将重新拉取全量物料与 2026 年以来全部生产订单工序/组件，并全量二次加工更新档案（预计耗时 30~60 秒），是否继续？',
        '确认全量同步重算',
        { type: 'warning', confirmButtonText: '立即执行', cancelButtonText: '取消' }
      )
    } catch {
      return
    }
  }
  syncLoading.value = true
  try {
    const res = await axios.post(
      '/api/v1/sap/sync',
      {
        mode,
        SAP_DB_HOST: sapForm.SAP_DB_HOST,
        SAP_DB_PORT: sapForm.SAP_DB_PORT,
        SAP_DB_NAME: sapForm.SAP_DB_NAME,
        SAP_DB_USER: sapForm.SAP_DB_USER,
        SAP_DB_PASSWORD: sapForm.SAP_DB_PASSWORD,
        SAP_SYNC_DOC_START_DATE: sapForm.SAP_SYNC_DOC_START_DATE,
      },
      { timeout: 300000 }
    )
    const d = res.data
    ElMessageBox.alert(
      `<b>同步模式:</b> ${d.mode === 'FULL' ? '全量同步与重算' : '增量同步'}<br/>` +
      `<b>ODS拉取:</b> 物料 ${d.mat_fetched} / 工序行 ${d.op_fetched} / 组件行 ${d.comp_fetched}<br/>` +
      `<b>本次加工产出:</b> 物料 ${d.mat_upserted} / 标准工序 ${d.process_generated} / 工艺路线 ${d.routing_generated} / BOM明细 ${d.bom_generated}<br/>` +
      `<b>执行耗时:</b> ${d.duration_sec} 秒`,
      'SAP 中台同步完成',
      { dangerouslyUseHTMLString: true, type: 'success' }
    )
    refreshAll()
  } catch (error: any) {
    ElMessageBox.alert(error.response?.data?.error || error.message || '同步执行失败', 'SAP 同步异常', { type: 'error' })
    refreshAll()
  } finally {
    syncLoading.value = false
  }
}

onMounted(() => {
  refreshAll()
})
</script>

<style scoped>
.mb-16 { margin-bottom: 16px; }
.font-bold { font-weight: 600; }
.text-blue { color: #409EFF; }
.text-green { color: #67C23A; }
.text-gray { color: #909399; }
.text-ellipsis {
  display: inline-block;
  max-width: 240px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  vertical-align: bottom;
}
.card-header-flex {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.status-card {
  height: 100%;
}
.status-metric {
  min-height: 82px;
  font-size: 13px;
  line-height: 26px;
}
.metric-item {
  display: flex;
  align-items: center;
  gap: 6px;
}
.metric-label {
  color: #606266;
  white-space: nowrap;
}
.card-actions {
  margin-top: 10px;
  display: flex;
  gap: 8px;
}
.schedule-tip {
  font-size: 12px;
  color: #606266;
  background: #f4f7fb;
  border-radius: 6px;
  padding: 8px 12px;
}
.pagination-box {
  margin-top: 14px;
  display: flex;
  justify-content: flex-end;
}
</style>
