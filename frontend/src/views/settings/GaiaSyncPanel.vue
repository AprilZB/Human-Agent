<template>
  <div class="gaia-panel">
    <!-- 顶部状态与标准公司代码字典卡片 -->
    <el-row :gutter="14" class="mb-12">
      <el-col :span="8">
        <el-card shadow="never" class="status-card">
          <template #header>
            <div class="card-header-flex nowrap-line">
              <span class="font-bold">盖雅 (Gaia) 接口连通状态</span>
              <el-tag :type="connStatus.tested ? (connStatus.success ? 'success' : 'danger') : 'info'" size="small">
                {{ connStatus.tested ? (connStatus.success ? `正常 · ${connStatus.latency_ms}ms` : '连接失败') : '待测试' }}
              </el-tag>
            </div>
          </template>
          <div class="status-metric">
            <div class="metric-item nowrap-line">
              <span class="metric-label">服务地址：</span>
              <el-tooltip :content="gaiaForm.GAIA_BASE_URL" placement="top">
                <span class="metric-val text-ellipsis">{{ gaiaForm.GAIA_BASE_URL || '-' }}</span>
              </el-tooltip>
            </div>
            <div class="metric-item nowrap-line">
              <span class="metric-label">开发者ID / 默认公司：</span>
              <span class="metric-val">{{ gaiaForm.GAIA_APP_ID || '-' }} / <b class="text-cyan">{{ gaiaForm.GAIA_COMPANY_CODE }}</b></span>
            </div>
            <div class="metric-item nowrap-line">
              <span class="metric-label">密钥状态：</span>
              <span class="metric-val" :class="secretSet ? 'text-green' : 'text-amber'">
                {{ secretSet ? '已加密保存 (25min缓存)' : '未配置' }}
              </span>
            </div>
          </div>
          <div class="card-actions nowrap-line">
            <el-button type="primary" plain size="small" :loading="testing" @click="handleTestConn(false)">测试连通</el-button>
            <el-button type="success" plain size="small" :loading="testingAll" @click="handleTestConn(true)">校验全部公司码</el-button>
          </div>
        </el-card>
      </el-col>

      <el-col :span="8">
        <el-card shadow="never" class="status-card">
          <template #header>
            <div class="card-header-flex nowrap-line">
              <span class="font-bold">标准公司/组织代码字典</span>
              <el-tag type="primary" size="small" effect="plain">{{ companyDict.length }} 个主体</el-tag>
            </div>
          </template>
          <div class="company-chip-grid">
            <el-tooltip
              v-for="c in companyDict"
              :key="c.code"
              :content="`${c.code} · ${c.name}`"
              placement="top"
            >
              <div
                class="company-chip nowrap-line"
                :class="{ 'chip-active': queryForm.unit_code === c.code }"
                @click="selectQuickUnit(c.code)"
              >
                <span class="chip-code">{{ c.code }}</span>
                <span class="chip-name text-ellipsis">{{ c.name }}</span>
                <el-icon v-if="companyTestMap[c.code] === true" class="chip-ok"><CircleCheckFilled /></el-icon>
              </div>
            </el-tooltip>
          </div>
        </el-card>
      </el-col>

      <el-col :span="8">
        <el-card shadow="never" class="status-card">
          <template #header>
            <div class="card-header-flex nowrap-line">
              <span class="font-bold">APHR 打卡 + 盖雅假勤融合</span>
              <el-tag :type="scheduler.last_sync_status === 'SUCCESS' ? 'success' : (scheduler.last_sync_status === 'FAILED' ? 'danger' : 'info')" size="small">
                {{ scheduler.last_sync_status || 'PENDING' }}
              </el-tag>
            </div>
          </template>
          <div class="status-metric">
            <div class="metric-item nowrap-line">
              <span class="metric-label">定时同步：</span>
              <el-switch
                v-model="gaiaForm.GAIA_SYNC_ENABLED"
                size="small"
                active-text="开启"
                inactive-text="暂停"
                @change="handleSaveConfig(false)"
              />
            </div>
            <div class="metric-item nowrap-line">
              <span class="metric-label">本地融合量：</span>
              <span class="metric-val">
                盖雅 <b class="text-cyan">{{ scheduler.stats?.gaia_synced_rows || 0 }}</b> |
                融合打卡 <b class="text-green">{{ scheduler.stats?.fused_punch_rows || 0 }}</b>
              </span>
            </div>
            <div class="metric-item nowrap-line">
              <span class="metric-label">加班上行单：</span>
              <span class="metric-val">
                成功 <b class="text-green">{{ scheduler.stats?.overtime_submissions_success || 0 }}</b> /
                共 {{ scheduler.stats?.overtime_submissions_total || 0 }} 条
              </span>
            </div>
          </div>
          <div class="card-actions nowrap-line">
            <el-button type="success" size="small" :loading="syncing" @click="handleQuickMonthSync">同步当月排班假勤</el-button>
            <el-button size="small" @click="fetchConfig">刷新</el-button>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 单行紧凑连接参数配置 -->
    <el-card shadow="never" class="mb-12 compact-form-card">
      <div class="inline-config-bar">
        <div class="cfg-field" style="flex: 1.5; min-width: 220px;">
          <span class="cfg-lbl">接口域名</span>
          <el-input v-model="gaiaForm.GAIA_BASE_URL" size="small" placeholder="https://microportoatest.gaiaworkforce.com" />
        </div>
        <div class="cfg-field" style="width: 175px;">
          <span class="cfg-lbl">AppId</span>
          <el-input v-model="gaiaForm.GAIA_APP_ID" size="small" placeholder="开发者ID" />
        </div>
        <div class="cfg-field" style="width: 195px;">
          <span class="cfg-lbl">密钥</span>
          <el-input v-model="gaiaForm.GAIA_APP_SECRET" size="small" type="password" show-password placeholder="Secret" />
        </div>
        <div class="cfg-field" style="width: 155px;">
          <span class="cfg-lbl">公司码</span>
          <el-select v-model="gaiaForm.GAIA_COMPANY_CODE" size="small" style="width: 100px;">
            <el-option v-for="c in companyDict" :key="c.code" :label="`${c.code} ${c.name}`" :value="c.code" />
          </el-select>
        </div>
        <div class="cfg-field" style="width: 245px;">
          <span class="cfg-lbl">默认组织</span>
          <el-select v-model="syncUnitList" multiple collapse-tags collapse-tags-tooltip size="small" style="width: 175px;">
            <el-option v-for="c in companyDict" :key="c.code" :label="`${c.code} ${c.name}`" :value="c.code" />
          </el-select>
        </div>
        <el-button type="primary" size="small" class="ml-auto" :loading="saving" @click="handleSaveConfig(true)">保存配置</el-button>
      </div>
      <div class="inline-config-bar mt-8">
        <div class="cfg-field" style="flex: 1.4; min-width: 240px;">
          <span class="cfg-lbl">可提加班职级</span>
          <el-input v-model="gaiaForm.GAIA_OT_ELIGIBLE_LEVELS" size="small" placeholder="如 G-1,G-2,G-3,G-4,G-5,G-6（填*全员放行）" />
        </div>
        <div class="cfg-field" style="flex: 1; min-width: 190px;">
          <span class="cfg-lbl">工号白名单</span>
          <el-input v-model="gaiaForm.GAIA_OT_ALLOW_EMP_IDS" size="small" placeholder="逗号分隔，优先放行" />
        </div>
        <div class="cfg-field" style="flex: 1; min-width: 190px;">
          <span class="cfg-lbl">工号黑名单</span>
          <el-input v-model="gaiaForm.GAIA_OT_DENY_EMP_IDS" size="small" placeholder="逗号分隔，禁止提报" />
        </div>
        <div class="cfg-field" style="width: 135px;">
          <span class="cfg-lbl">起算(H)</span>
          <el-input v-model="gaiaForm.GAIA_OT_MIN_HOURS" size="small" placeholder="0.25" style="width: 72px;" />
        </div>
        <div class="cfg-field" style="width: 210px;">
          <span class="cfg-lbl">导入起始日</span>
          <el-date-picker
            v-model="gaiaForm.GAIA_OT_IMPORT_MIN_DATE"
            type="date"
            value-format="YYYY-MM-DD"
            clearable
            size="small"
            placeholder="不限(切换日防历史)"
            style="width: 132px;"
          />
        </div>
      </div>
    </el-card>

    <!-- 主工作区：明细拉取融合 & 批量加班提报记录 -->
    <el-card shadow="never">
      <el-tabs v-model="subTab" @tab-change="handleSubTabChange">
        <el-tab-pane label="排班 / 请假 / 出差 / 加班拉取与融合" name="attendance">
          <div class="single-filter-bar mb-10">
            <el-select v-model="queryForm.company_code" size="small" style="width: 130px;" placeholder="鉴权公司码">
              <el-option v-for="c in companyDict" :key="c.code" :label="`${c.code} · ${c.name}`" :value="c.code" />
            </el-select>
            <el-select
              v-model="queryForm.unit_code"
              filterable
              allow-create
              clearable
              size="small"
              style="width: 160px;"
              placeholder="组织编码 unitCode"
            >
              <el-option v-for="c in companyDict" :key="c.code" :label="`${c.code} · ${c.name}`" :value="c.code" />
            </el-select>
            <el-input
              v-model="queryForm.emp_id"
              size="small"
              clearable
              style="width: 145px;"
              placeholder="指定工号 empId"
              @keyup.enter="handlePreview"
            />
            <el-date-picker
              v-model="queryForm.dateRange"
              type="daterange"
              range-separator="至"
              start-placeholder="开始日期"
              end-placeholder="结束日期"
              value-format="YYYY-MM-DD"
              size="small"
              style="width: 235px;"
            />
            <el-button type="primary" plain size="small" :loading="previewLoading" @click="handlePreview">实时查询预览</el-button>
            <div class="bar-right">
              <span v-if="previewSummary.total > 0" class="stat-pill nowrap-line">
                共 <b>{{ previewSummary.total }}</b> 人天 · {{ previewSummary.unique_employees }} 人 ·
                假 <b>{{ previewSummary.leave_days }}</b> · 差 <b>{{ previewSummary.trip_days }}</b> ·
                加班 <b>{{ previewSummary.overtime_days }}</b> · 匹配打卡 <b>{{ previewSummary.matched_aphr_punches }}</b>
              </span>
              <el-button type="success" size="small" :loading="syncing" @click="handleSyncRange">拉取并融合入库</el-button>
            </div>
          </div>

          <el-table :data="previewRows" v-loading="previewLoading || syncing" border stripe size="small" height="330px">
            <el-table-column prop="employee_id" label="工号" width="110" fixed />
            <el-table-column prop="employee_name" label="姓名" width="85" fixed show-overflow-tooltip />
            <el-table-column prop="org_name" label="盖雅组织" width="135" show-overflow-tooltip />
            <el-table-column prop="date" label="日期" width="105" align="center" />
            <el-table-column prop="shift_name" label="盖雅排班班次" width="155" show-overflow-tooltip />
            <el-table-column label="APHR签到" width="135" align="center" show-overflow-tooltip>
              <template #default="{ row }">
                <span :class="row.punch_in ? 'text-green' : 'text-gray'">{{ row.punch_in || '-' }}</span>
              </template>
            </el-table-column>
            <el-table-column label="APHR签退" width="135" align="center" show-overflow-tooltip>
              <template #default="{ row }">
                <span :class="row.punch_out ? 'text-green' : 'text-gray'">{{ row.punch_out || '-' }}</span>
              </template>
            </el-table-column>
            <el-table-column label="请假单" min-width="140" show-overflow-tooltip>
              <template #default="{ row }">
                <span v-if="row.leaves && row.leaves.length" class="text-amber">{{ formatDocList(row.leaves) }}</span>
                <span v-else class="text-gray">-</span>
              </template>
            </el-table-column>
            <el-table-column label="出差/外出" min-width="140" show-overflow-tooltip>
              <template #default="{ row }">
                <span v-if="row.trips && row.trips.length" class="text-cyan">{{ formatDocList(row.trips) }}</span>
                <span v-else class="text-gray">-</span>
              </template>
            </el-table-column>
            <el-table-column label="盖雅加班单" min-width="195" show-overflow-tooltip>
              <template #default="{ row }">
                <span v-if="row.overtimes && row.overtimes.length" class="text-green">{{ formatOtList(row.overtimes) }}</span>
                <span v-else class="text-gray">-</span>
              </template>
            </el-table-column>
            <el-table-column prop="gaia_overtime_hours" label="加班(H)" width="82" align="right">
              <template #default="{ row }">
                <b v-if="row.gaia_overtime_hours > 0" class="text-cyan">{{ row.gaia_overtime_hours }}</b>
                <span v-else class="text-gray">0</span>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane label="批量加班提报记录 (SPROCESSBATCHOVERTIMEFORM)" name="submissions">
          <div class="single-filter-bar mb-10">
            <el-input
              v-model="subFilter.keyword"
              size="small"
              clearable
              style="width: 210px;"
              placeholder="工号 / 姓名 / 盖雅单号 FormNo"
              @keyup.enter="fetchSubmissions"
            />
            <el-select v-model="subFilter.status" size="small" clearable style="width: 115px;" placeholder="提报状态" @change="fetchSubmissions">
              <el-option label="成功" value="SUCCESS" />
              <el-option label="失败" value="FAIL" />
            </el-select>
            <el-button type="primary" size="small" @click="fetchSubmissions">查询</el-button>
            <div class="bar-right">
              <el-button type="success" size="small" @click="openQuickSubmitDialog">批量提报测试/录入</el-button>
            </div>
          </div>

          <el-table :data="submissionRows" v-loading="subLoading" border stripe size="small" height="310px">
            <el-table-column prop="submitted_at" label="提交时间" width="155" />
            <el-table-column prop="gaia_form_no" label="盖雅单号" width="105" show-overflow-tooltip>
              <template #default="{ row }">
                <b v-if="row.gaia_form_no" class="text-cyan">{{ row.gaia_form_no }}</b>
                <span v-else class="text-gray">-</span>
              </template>
            </el-table-column>
            <el-table-column prop="employee_id" label="工号" width="110" />
            <el-table-column prop="employee_name" label="姓名" width="85" show-overflow-tooltip />
            <el-table-column prop="ot_date" label="排班日期" width="105" align="center" />
            <el-table-column label="加班时段" width="115" align="center">
              <template #default="{ row }">{{ row.start_time }} ~ {{ row.end_time }}</template>
            </el-table-column>
            <el-table-column prop="planned_hours" label="申报(H)" width="80" align="right" />
            <el-table-column prop="submit_status" label="状态" width="82" align="center">
              <template #default="{ row }">
                <el-tag size="small" :type="row.submit_status === 'SUCCESS' ? 'success' : 'danger'">
                  {{ row.submit_status === 'SUCCESS' ? '成功' : '失败' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="盖雅标题 / 失败原因" min-width="240" show-overflow-tooltip>
              <template #default="{ row }">
                <span v-if="row.submit_status === 'SUCCESS'">{{ row.gaia_form_title || row.remark || '-' }}</span>
                <span v-else class="text-danger">{{ row.error_message || '提交失败' }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="submitted_by" label="操作人" width="95" show-overflow-tooltip />
          </el-table>
        </el-tab-pane>
      </el-tabs>
    </el-card>

    <!-- 快捷批量提报弹窗 -->
    <el-dialog v-model="quickSubVisible" title="批量上传加班记录至盖雅" width="860px" destroy-on-close>
      <div class="single-filter-bar mb-10">
        <el-select v-model="quickCompanyCode" size="small" style="width: 170px;">
          <el-option v-for="c in companyDict" :key="c.code" :label="`${c.code} · ${c.name}`" :value="c.code" />
        </el-select>
        <el-button type="primary" plain size="small" @click="addQuickRow">+ 添加行</el-button>
      </div>
      <el-table :data="quickItems" border stripe size="small" max-height="280px">
        <el-table-column label="工号 (EmpId)" width="135">
          <template #default="{ row }">
            <el-input v-model="row.EmpId" size="small" placeholder="工号" />
          </template>
        </el-table-column>
        <el-table-column label="排班日期 (OTDate)" width="145">
          <template #default="{ row }">
            <el-date-picker
              v-model="row.OTDate"
              type="date"
              value-format="YYYY-MM-DD"
              size="small"
              style="width: 128px;"
              @change="(v: string) => { if (!row.OTActualDate) row.OTActualDate = v }"
            />
          </template>
        </el-table-column>
        <el-table-column label="实际日期 (OTActualDate)" width="150">
          <template #default="{ row }">
            <el-date-picker v-model="row.OTActualDate" type="date" value-format="YYYY-MM-DD" size="small" style="width: 128px;" />
          </template>
        </el-table-column>
        <el-table-column label="开始 (HH:mm)" width="110">
          <template #default="{ row }">
            <el-time-select v-model="row.StartTime" start="00:00" step="00:15" end="23:45" size="small" style="width: 92px;" />
          </template>
        </el-table-column>
        <el-table-column label="结束 (HH:mm)" width="110">
          <template #default="{ row }">
            <el-time-select v-model="row.EndTime" start="00:00" step="00:15" end="23:45" size="small" style="width: 92px;" />
          </template>
        </el-table-column>
        <el-table-column label="加班说明" min-width="140">
          <template #default="{ row }">
            <el-input v-model="row.Remark" size="small" placeholder="加班原因" />
          </template>
        </el-table-column>
        <el-table-column label="操作" width="65" align="center">
          <template #default="{ $index }">
            <el-button type="danger" link size="small" :disabled="quickItems.length <= 1" @click="quickItems.splice($index, 1)">移除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <template #footer>
        <el-button size="small" @click="quickSubVisible = false">取消</el-button>
        <el-button type="primary" size="small" :loading="submittingOt" @click="submitQuickOvertime">提交至盖雅</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import axios from 'axios'
import dayjs from 'dayjs'
import { ElMessage, ElNotification } from 'element-plus'
import { CircleCheckFilled } from '@element-plus/icons-vue'

const companyDict = ref<any[]>([
  { code: '1000', name: '微创医疗' },
  { code: 'MTJX', name: '浙江脉通智造科技（集团）有限公司' },
  { code: 'BTYL', name: '百通医疗科技（嘉兴）有限公司' },
  { code: 'FW', name: '上海发微医用材料有限公司' },
  { code: 'PTCI', name: 'Precision Tube & Catheter Inc.' },
  { code: 'CMSH', name: '创脉医疗科技（上海）有限公司' },
])

const gaiaForm = reactive({
  GAIA_BASE_URL: 'https://microportoatest.gaiaworkforce.com',
  GAIA_APP_ID: '',
  GAIA_APP_SECRET: '',
  GAIA_COMPANY_CODE: '1000',
  GAIA_SYNC_ENABLED: false,
  GAIA_OT_ELIGIBLE_LEVELS: 'G-1,G-2,G-3,G-4,G-5,G-6,G1',
  GAIA_OT_ALLOW_EMP_IDS: '',
  GAIA_OT_DENY_EMP_IDS: '',
  GAIA_OT_MIN_HOURS: '0.25',
  GAIA_OT_IMPORT_MIN_DATE: '',
})
const secretSet = ref(false)
const syncUnitList = ref<string[]>(['MTJX', 'BTYL'])
const scheduler = reactive<any>({
  enabled: false,
  last_sync_status: 'PENDING',
  last_sync_time: '',
  stats: {},
})

const connStatus = reactive({
  tested: false,
  success: false,
  latency_ms: 0,
})
const companyTestMap = reactive<Record<string, boolean>>({})

const testing = ref(false)
const testingAll = ref(false)
const saving = ref(false)
const syncing = ref(false)

const subTab = ref('attendance')
const queryForm = reactive({
  company_code: '1000',
  unit_code: 'BTYL',
  emp_id: '',
  dateRange: [dayjs().startOf('month').format('YYYY-MM-DD'), dayjs().endOf('month').format('YYYY-MM-DD')],
})
const previewLoading = ref(false)
const previewRows = ref<any[]>([])
const previewSummary = reactive({
  total: 0,
  unique_employees: 0,
  leave_days: 0,
  trip_days: 0,
  overtime_days: 0,
  matched_aphr_punches: 0,
})

const subLoading = ref(false)
const submissionRows = ref<any[]>([])
const subFilter = reactive({
  keyword: '',
  status: '',
})

const quickSubVisible = ref(false)
const quickCompanyCode = ref('1000')
const submittingOt = ref(false)
const quickItems = ref<any[]>([])

const formatDocList = (arr: any[]) =>
  arr.map((x) => `${x.type}(${x.duration}${x.unit}/${x.status})`).join('；')

const formatOtList = (arr: any[]) =>
  arr.map((x) => `${(x.startTime || '').slice(11, 16)}~${(x.endTime || '').slice(11, 16)}(${x.status})`).join('；')

const fetchConfig = async () => {
  try {
    const res = await axios.get('/api/v1/gaia/config')
    const cfg = res.data.config || {}
    gaiaForm.GAIA_BASE_URL = cfg.GAIA_BASE_URL || ''
    gaiaForm.GAIA_APP_ID = cfg.GAIA_APP_ID || ''
    gaiaForm.GAIA_APP_SECRET = cfg.GAIA_APP_SECRET || ''
    gaiaForm.GAIA_COMPANY_CODE = cfg.GAIA_COMPANY_CODE || '1000'
    gaiaForm.GAIA_SYNC_ENABLED = String(cfg.GAIA_SYNC_ENABLED).toLowerCase() === 'true'
    gaiaForm.GAIA_OT_ELIGIBLE_LEVELS = cfg.GAIA_OT_ELIGIBLE_LEVELS ?? 'G-1,G-2,G-3,G-4,G-5,G-6,G1'
    gaiaForm.GAIA_OT_ALLOW_EMP_IDS = cfg.GAIA_OT_ALLOW_EMP_IDS || ''
    gaiaForm.GAIA_OT_DENY_EMP_IDS = cfg.GAIA_OT_DENY_EMP_IDS || ''
    gaiaForm.GAIA_OT_MIN_HOURS = String(cfg.GAIA_OT_MIN_HOURS || '0.25')
    gaiaForm.GAIA_OT_IMPORT_MIN_DATE = cfg.GAIA_OT_IMPORT_MIN_DATE || ''
    secretSet.value = !!cfg.GAIA_APP_SECRET_SET
    if (Array.isArray(cfg.company_dict) && cfg.company_dict.length > 0) {
      companyDict.value = cfg.company_dict
    }
    const rawUnits = String(cfg.GAIA_SYNC_UNIT_CODES || 'MTJX,BTYL')
    syncUnitList.value = rawUnits.split(',').map((s) => s.trim()).filter(Boolean)
    queryForm.company_code = gaiaForm.GAIA_COMPANY_CODE
    Object.assign(scheduler, res.data.scheduler || {})
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '加载盖雅配置失败')
  }
}

const handleSaveConfig = async (notify = true) => {
  saving.value = true
  try {
    const res = await axios.post('/api/v1/gaia/config', {
      ...gaiaForm,
      GAIA_SYNC_ENABLED: String(gaiaForm.GAIA_SYNC_ENABLED),
      GAIA_SYNC_UNIT_CODES: syncUnitList.value.join(','),
    })
    Object.assign(scheduler, res.data.scheduler || {})
    secretSet.value = !!res.data.config?.GAIA_APP_SECRET_SET
    if (notify) ElMessage.success('盖雅配置已保存')
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '保存盖雅配置失败')
  } finally {
    saving.value = false
  }
}

const handleTestConn = async (allCompanies = false) => {
  if (allCompanies) testingAll.value = true
  else testing.value = true
  try {
    const res = await axios.post('/api/v1/gaia/test', {
      base_url: gaiaForm.GAIA_BASE_URL,
      app_id: gaiaForm.GAIA_APP_ID,
      secret: gaiaForm.GAIA_APP_SECRET,
      company_code: gaiaForm.GAIA_COMPANY_CODE,
      test_all_companies: allCompanies,
    })
    connStatus.tested = true
    connStatus.success = !!res.data.success
    connStatus.latency_ms = res.data.latency_ms || 0
    if (Array.isArray(res.data.company_results)) {
      res.data.company_results.forEach((r: any) => {
        companyTestMap[r.code] = !!r.success
      })
    }
    const okCnt = (res.data.company_results || []).filter((x: any) => x.success).length
    ElNotification({
      title: '盖雅鉴权测试通过',
      message: allCompanies
        ? `全部 ${okCnt}/${(res.data.company_results || []).length} 个公司代码鉴权通过 (${connStatus.latency_ms}ms)`
        : `公司代码 ${gaiaForm.GAIA_COMPANY_CODE} 鉴权正常 (${connStatus.latency_ms}ms)`,
      type: 'success',
    })
  } catch (e: any) {
    connStatus.tested = true
    connStatus.success = false
    ElNotification({
      title: '盖雅鉴权失败',
      message: e?.response?.data?.error || e.message || '连接异常',
      type: 'error',
    })
  } finally {
    testing.value = false
    testingAll.value = false
  }
}

const selectQuickUnit = (code: string) => {
  queryForm.unit_code = code
  handlePreview()
}

const handlePreview = async () => {
  if (!queryForm.dateRange || queryForm.dateRange.length !== 2) {
    ElMessage.warning('请选择查询日期区间')
    return
  }
  previewLoading.value = true
  try {
    const res = await axios.post('/api/v1/gaia/attendance/preview', {
      company_code: queryForm.company_code,
      unit_code: queryForm.unit_code,
      emp_id: queryForm.emp_id,
      start_date: queryForm.dateRange[0],
      end_date: queryForm.dateRange[1],
    })
    previewRows.value = res.data.records || []
    previewSummary.total = res.data.total || 0
    previewSummary.unique_employees = res.data.unique_employees || 0
    previewSummary.leave_days = res.data.leave_days || 0
    previewSummary.trip_days = res.data.trip_days || 0
    previewSummary.overtime_days = res.data.overtime_days || 0
    previewSummary.matched_aphr_punches = res.data.matched_aphr_punches || 0
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '查询盖雅考勤明细失败')
  } finally {
    previewLoading.value = false
  }
}

const handleSyncRange = async () => {
  if (!queryForm.dateRange || queryForm.dateRange.length !== 2) {
    ElMessage.warning('请选择同步日期区间')
    return
  }
  syncing.value = true
  try {
    const res = await axios.post('/api/v1/gaia/attendance/sync', {
      company_code: queryForm.company_code,
      unit_code: queryForm.unit_code || syncUnitList.value.join(','),
      emp_id: queryForm.emp_id,
      start_date: queryForm.dateRange[0],
      end_date: queryForm.dateRange[1],
    })
    const d = res.data
    ElMessage.success(
      `融合入库完成：拉取 ${d.fetched} 条，入库 ${d.upserted} 条，关联 APHR 打卡 ${d.fused_with_punch} 条`
    )
    await fetchConfig()
    await handlePreview()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '同步融合失败')
  } finally {
    syncing.value = false
  }
}

const handleQuickMonthSync = async () => {
  syncing.value = true
  try {
    const res = await axios.post('/api/v1/gaia/attendance/sync', {
      mode: 'current_month',
      unit_codes: syncUnitList.value,
      company_code: gaiaForm.GAIA_COMPANY_CODE,
    })
    const d = res.data
    ElMessage.success(`当月排班假勤同步完成：入库 ${d.upserted} 条，融合打卡 ${d.fused_with_punch} 条`)
    await fetchConfig()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '同步失败')
  } finally {
    syncing.value = false
  }
}

const fetchSubmissions = async () => {
  subLoading.value = true
  try {
    const res = await axios.get('/api/v1/gaia/overtime/submissions', {
      params: {
        keyword: subFilter.keyword,
        status: subFilter.status,
        page: 1,
        size: 50,
      },
    })
    submissionRows.value = res.data.records || []
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '获取提报记录失败')
  } finally {
    subLoading.value = false
  }
}

const handleSubTabChange = (name: string) => {
  if (name === 'submissions') fetchSubmissions()
}

const openQuickSubmitDialog = () => {
  const today = dayjs().format('YYYY-MM-DD')
  quickCompanyCode.value = gaiaForm.GAIA_COMPANY_CODE || '1000'
  quickItems.value = [
    {
      EmpId: previewRows.value[0]?.employee_id || '',
      OTDate: today,
      OTActualDate: today,
      StartTime: '18:00',
      EndTime: '20:00',
      Remark: '生产加班',
    },
  ]
  quickSubVisible.value = true
}

const addQuickRow = () => {
  const today = dayjs().format('YYYY-MM-DD')
  quickItems.value.push({
    EmpId: '',
    OTDate: today,
    OTActualDate: today,
    StartTime: '18:00',
    EndTime: '20:00',
    Remark: '生产加班',
  })
}

const submitQuickOvertime = async () => {
  submittingOt.value = true
  try {
    const res = await axios.post('/api/v1/gaia/overtime/submit', {
      company_code: quickCompanyCode.value,
      items: quickItems.value,
    })
    const d = res.data
    if (d.fail_employees === 0) {
      ElMessage.success(`批量提交成功：共 ${d.success_employees} 人，已自动回查刷新盖雅加班单`)
      quickSubVisible.value = false
    } else {
      const errs = (d.details || [])
        .filter((x: any) => x.Status !== 'success')
        .map((x: any) => `${x.EmpId}: ${x.ErrorMessage}`)
        .join('；')
      ElMessage.warning(`成功 ${d.success_employees} 人，失败 ${d.fail_employees} 人（${errs}）`)
    }
    fetchSubmissions()
    fetchConfig()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '提交加班失败')
  } finally {
    submittingOt.value = false
  }
}

onMounted(async () => {
  await fetchConfig()
  handlePreview()
})
</script>

<style scoped>
.mb-12 { margin-bottom: 12px; }
.mb-10 { margin-bottom: 10px; }
.mt-8 { margin-top: 8px; }
.ml-auto { margin-left: auto; }
.font-bold { font-weight: 600; }
.text-cyan { color: #00f0ff; }
.text-green { color: #4ade80; }
.text-amber { color: #fbbf24; }
.text-danger { color: #f87171; }
.text-gray { color: #94a3b8; }

.nowrap-line {
  white-space: nowrap;
  flex-shrink: 0;
}

.card-header-flex {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}

.status-card {
  background: rgba(8, 28, 66, 0.85);
  border: 1px solid #1e4b94;
  height: 100%;
}

.status-metric {
  font-size: 12.5px;
  line-height: 23px;
}

.metric-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
}

.metric-label {
  color: #93c5fd;
  flex-shrink: 0;
}

.metric-val {
  color: #e2e8f0;
}

.text-ellipsis {
  max-width: 190px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  display: inline-block;
  vertical-align: bottom;
}

.card-actions {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px dashed #1e4b94;
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

.company-chip-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
}

.company-chip {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 5px 8px;
  border-radius: 4px;
  background: rgba(6, 21, 57, 0.72);
  border: 1px solid #1e4b94;
  cursor: pointer;
  font-size: 12px;
  overflow: hidden;
}

.company-chip:hover,
.chip-active {
  border-color: #00f0ff;
  background: rgba(0, 240, 255, 0.12);
}

.chip-code {
  color: #00f0ff;
  font-weight: 700;
  flex-shrink: 0;
}

.chip-name {
  color: #cbd5e1;
  max-width: 100%;
}

.chip-ok {
  color: #4ade80;
  margin-left: auto;
  flex-shrink: 0;
}

.compact-form-card :deep(.el-card__body) {
  padding: 10px 14px;
}

.inline-config-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: nowrap;
  overflow-x: auto;
}

.cfg-field {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.cfg-lbl {
  font-size: 12.5px;
  color: #93c5fd;
  white-space: nowrap;
  flex-shrink: 0;
}

.single-filter-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: nowrap;
}

.bar-right {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.stat-pill {
  font-size: 12px;
  color: #cbd5e1;
  background: rgba(15, 39, 86, 0.8);
  border: 1px solid #1e4b94;
  padding: 3px 10px;
  border-radius: 4px;
}

:deep(.el-table .cell) {
  white-space: nowrap;
}
</style>
