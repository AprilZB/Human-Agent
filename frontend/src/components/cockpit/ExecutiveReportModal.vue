<template>
  <el-dialog
    :model-value="modelValue"
    @update:model-value="emit('update:modelValue', $event)"
    :title="`${reportData?.title || '经营报表'} · ${reportData?.period_label || ''}`"
    width="1120px"
    top="4vh"
    destroy-on-close
    class="exec-report-dialog"
  >
    <!-- 顶部多维筛选栏：报表类型 / 周期(日周月) / 日期 / 事业部 / 车间 -->
    <div class="report-toolbar">
      <el-select v-model="query.report_type" size="small" style="width: 145px;" @change="fetchReport">
        <el-option label="生产报表" value="production" />
        <el-option label="生产效率报表" value="efficiency" />
        <el-option label="出勤报表" value="attendance" />
        <el-option label="异常报表" value="anomaly" />
        <el-option label="人员资质合规" value="compliance" />
      </el-select>

      <el-radio-group v-model="query.period" size="small" @change="fetchReport">
        <el-radio-button value="day">日报</el-radio-button>
        <el-radio-button value="week">周报</el-radio-button>
        <el-radio-button value="month">月报</el-radio-button>
      </el-radio-group>

      <el-date-picker
        v-model="query.ref_date"
        type="date"
        value-format="YYYY-MM-DD"
        size="small"
        style="width: 138px;"
        :clearable="false"
        @change="fetchReport"
      />

      <el-select
        v-if="options.business_units.length > 1 || options.can_view_all"
        v-model="query.business_unit"
        placeholder="全部事业部"
        clearable
        size="small"
        style="width: 185px;"
        @change="onBuChange"
      >
        <el-option v-for="bu in options.business_units" :key="bu" :label="bu" :value="bu" />
      </el-select>

      <el-select
        v-model="query.workshop_code"
        :placeholder="options.can_view_all ? '全部车间' : '本人管辖全部车间'"
        :clearable="options.can_view_all || options.workshops.length > 1"
        filterable
        size="small"
        style="width: 155px;"
        @change="fetchReport"
      >
        <el-option
          v-for="w in filteredWorkshops"
          :key="w.workshop_code"
          :label="w.workshop_name"
          :value="w.workshop_code"
        />
      </el-select>

      <el-button type="primary" size="small" :loading="loading" @click="fetchReport">刷新</el-button>
      <el-button type="success" plain size="small" :disabled="!reportData" @click="exportCsv">导出 CSV</el-button>
    </div>

    <div v-loading="loading" class="report-body">
      <div v-if="reportData">
        <div class="scope-banner">
          <span><b>统计范围：</b>{{ reportData.scope_label }}</span>
          <span><b>统计周期：</b>{{ reportData.period_label }}</span>
        </div>

        <!-- KPI 汇总条 -->
        <div class="kpi-grid">
          <div v-for="(k, idx) in reportData.kpis || []" :key="idx" class="kpi-card" :class="`tone-${k.tone || 'cyan'}`">
            <div class="kpi-val">{{ k.value }}<span v-if="k.unit" class="kpi-unit">{{ k.unit }}</span></div>
            <div class="kpi-lbl">{{ k.label }}</div>
          </div>
        </div>

        <!-- 分项汇总表 + 明细表 Tab -->
        <el-tabs v-model="innerTab" class="report-tabs" @tab-change="onTabChange">
          <el-tab-pane :label="`${reportData.summary_title || '汇总统计'} (${(reportData.summary_rows || []).length})`" name="summary">
            <el-table :data="reportData.summary_rows || []" border stripe size="small" max-height="390px">
              <el-table-column
                v-for="col in reportData.summary_columns || []"
                :key="col.prop"
                :prop="col.prop"
                :label="col.label"
                :min-width="col.width || 100"
                show-overflow-tooltip
                sortable
              />
            </el-table>
          </el-tab-pane>

          <el-tab-pane :label="`${reportData.detail_title || '明细记录'} (${(reportData.detail_rows || []).length})`" name="detail">
            <el-table :data="reportData.detail_rows || []" border stripe size="small" max-height="390px">
              <el-table-column
                v-for="col in reportData.detail_columns || []"
                :key="col.prop"
                :prop="col.prop"
                :label="col.label"
                :min-width="col.width || 100"
                show-overflow-tooltip
                sortable
              />
            </el-table>
          </el-tab-pane>

          <el-tab-pane
            v-if="query.report_type === 'attendance'"
            :label="`每日打卡明细 (${filteredDailyRows.length})`"
            name="daily_detail"
          >
            <div class="daily-detail-bar">
              <span class="dd-label">查询日期：</span>
              <el-date-picker
                v-model="dailyDate"
                type="date"
                value-format="YYYY-MM-DD"
                size="small"
                style="width: 140px;"
                :clearable="false"
                @change="fetchDailyDetail"
              />
              <el-select v-model="dailyFlagFilter" placeholder="全部标记" clearable size="small" style="width: 120px;">
                <el-option label="正常" value="正常" />
                <el-option label="迟到" value="迟到" />
                <el-option label="早退" value="早退" />
                <el-option label="迟到/早退" value="迟到/早退" />
                <el-option label="未打卡" value="未打卡" />
                <el-option label="请假" value="请假" />
              </el-select>
              <el-input
                v-model="dailyKeyword"
                placeholder="搜工号/姓名"
                clearable
                size="small"
                style="width: 140px;"
              />
              <el-button type="primary" size="small" :loading="dailyLoading" @click="fetchDailyDetail">查询</el-button>
              <span v-if="dailySummary" class="dd-stats">
                已出勤 <b>{{ dailySummary.attended }}</b> / {{ dailySummary.total }} 人
                · 正常 <b style="color:#16a34a;">{{ dailySummary.normal }}</b>
                · 迟到/早退 <b style="color:#d97706;">{{ dailySummary.late_early }}</b>
                · 未打卡 <b style="color:#64748b;">{{ dailySummary.unpunched }}</b>
              </span>
            </div>
            <el-table :data="filteredDailyRows" v-loading="dailyLoading" border stripe size="small" max-height="350px">
              <el-table-column prop="employee_id" label="工号" width="102" fixed sortable />
              <el-table-column prop="name" label="姓名" width="82" fixed sortable />
              <el-table-column prop="workshop_code" label="所属车间" width="110" show-overflow-tooltip sortable />
              <el-table-column prop="attendance_date" label="日期" width="100" align="center" />
              <el-table-column prop="shift_code" label="班次" width="118" show-overflow-tooltip />
              <el-table-column prop="first_punch" label="首次打卡时间" width="108" align="center" sortable />
              <el-table-column prop="last_punch" label="末次打卡时间" width="108" align="center" sortable />
              <el-table-column prop="actual_attendance_hours" label="实际出勤时长(小时)" width="136" align="right" sortable />
              <el-table-column prop="overtime_hours" label="加班时长(小时)" width="118" align="right" sortable />
              <el-table-column prop="late_early_flag" label="迟到/早退标记" width="112" align="center" sortable>
                <template #default="{ row }">
                  <el-tag
                    size="small"
                    :type="row.late_early_flag === '正常' ? 'success' : (row.late_early_flag === '未打卡' ? 'info' : (row.late_early_flag === '请假' ? 'primary' : 'warning'))"
                  >
                    {{ row.late_early_flag }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column prop="anomaly_remark" label="异常说明" min-width="150" show-overflow-tooltip />
            </el-table>
          </el-tab-pane>
        </el-tabs>
      </div>
    </div>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, reactive, computed, watch } from 'vue'
import axios from 'axios'
import { ElMessage } from 'element-plus'

const props = defineProps<{
  modelValue: boolean
  initialType: 'production' | 'efficiency' | 'attendance' | 'anomaly' | 'compliance'
  initialPeriod: 'day' | 'week' | 'month'
  defaultWorkshop?: string
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', v: boolean): void
}>()

const todayStr = () => new Date().toISOString().slice(0, 10)

const query = reactive({
  report_type: 'production',
  period: 'day',
  ref_date: todayStr(),
  business_unit: '',
  workshop_code: '',
})

const options = reactive<{
  can_view_all: boolean
  default_workshop: string
  business_units: string[]
  workshops: Array<{ workshop_code: string; workshop_name: string; business_units: string[] }>
}>({
  can_view_all: true,
  default_workshop: '',
  business_units: [],
  workshops: [],
})

const loading = ref(false)
const reportData = ref<any>(null)
const innerTab = ref<'summary' | 'detail' | 'daily_detail'>('summary')

// 出勤报表 - 每日打卡明细（默认当天，可选任意某一天查询）
const dailyDate = ref(todayStr())
const dailyFlagFilter = ref('')
const dailyKeyword = ref('')
const dailyLoading = ref(false)
const dailyRows = ref<any[]>([])
const dailyColumns = ref<any[]>([])
const dailySummary = ref<any>(null)

const filteredDailyRows = computed(() => {
  let list = dailyRows.value || []
  if (dailyFlagFilter.value) {
    list = list.filter(r => r.late_early_flag === dailyFlagFilter.value)
  }
  const kw = dailyKeyword.value.trim().toLowerCase()
  if (kw) {
    list = list.filter(r =>
      String(r.employee_id || '').toLowerCase().includes(kw) ||
      String(r.name || '').toLowerCase().includes(kw)
    )
  }
  return list
})

const fetchDailyDetail = async () => {
  if (query.report_type !== 'attendance') return
  dailyLoading.value = true
  try {
    const res = await axios.get('/api/v1/report/executive/attendance-daily-detail', {
      params: {
        date: dailyDate.value || todayStr(),
        business_unit: query.business_unit,
        workshop_code: query.workshop_code,
      },
    })
    dailyRows.value = res.data.rows || []
    dailyColumns.value = res.data.columns || []
    dailySummary.value = res.data.summary || null
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '加载每日打卡明细失败')
  } finally {
    dailyLoading.value = false
  }
}

const onTabChange = (tabName: string | number) => {
  if (tabName === 'daily_detail' && query.report_type === 'attendance') {
    fetchDailyDetail()
  }
}

const filteredWorkshops = computed(() => {
  if (!query.business_unit) return options.workshops
  return options.workshops.filter(w =>
    Array.isArray(w.business_units) && w.business_units.includes(query.business_unit)
  )
})

const onBuChange = () => {
  if (query.workshop_code && !filteredWorkshops.value.some(w => w.workshop_code === query.workshop_code)) {
    query.workshop_code = ''
  }
  fetchReport()
}

const fetchOptions = async () => {
  try {
    const res = await axios.get('/api/v1/report/executive/options')
    options.can_view_all = Boolean(res.data.can_view_all)
    options.default_workshop = res.data.default_workshop || ''
    options.business_units = res.data.business_units || []
    options.workshops = res.data.workshops || []
  } catch {
    // ignore
  }
}

const fetchReport = async () => {
  loading.value = true
  try {
    const res = await axios.get('/api/v1/report/executive', {
      params: {
        report_type: query.report_type,
        period: query.period,
        ref_date: query.ref_date,
        business_unit: query.business_unit,
        workshop_code: query.workshop_code,
      },
    })
    reportData.value = res.data
    if (query.report_type === 'attendance') {
      fetchDailyDetail()
    }
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '加载经营报表失败')
  } finally {
    loading.value = false
  }
}

const exportCsv = () => {
  if (!reportData.value) return
  if (innerTab.value === 'daily_detail' && query.report_type === 'attendance') {
    const cols = dailyColumns.value.length ? dailyColumns.value : [
      { prop: 'employee_id', label: '工号' },
      { prop: 'name', label: '姓名' },
      { prop: 'workshop_code', label: '所属车间' },
      { prop: 'attendance_date', label: '日期' },
      { prop: 'shift_code', label: '班次' },
      { prop: 'first_punch', label: '首次打卡时间' },
      { prop: 'last_punch', label: '末次打卡时间' },
      { prop: 'actual_attendance_hours', label: '实际出勤时长(小时)' },
      { prop: 'overtime_hours', label: '加班时长(小时)' },
      { prop: 'late_early_flag', label: '迟到/早退标记' },
      { prop: 'anomaly_remark', label: '异常说明' },
    ]
    const rows = filteredDailyRows.value
    const esc = (v: any) => `"${String(v ?? '').replace(/"/g, '""')}"`
    const lines = [
      cols.map((c: any) => esc(c.label)).join(','),
      ...rows.map((r: any) => cols.map((c: any) => esc(r[c.prop])).join(',')),
    ]
    const blob = new Blob(['\uFEFF' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `每日打卡明细_${dailyDate.value}.csv`
    a.click()
    URL.revokeObjectURL(url)
    return
  }
  const isDetail = innerTab.value === 'detail'
  const cols = isDetail ? (reportData.value.detail_columns || []) : (reportData.value.summary_columns || [])
  const rows = isDetail ? (reportData.value.detail_rows || []) : (reportData.value.summary_rows || [])
  const esc = (v: any) => `"${String(v ?? '').replace(/"/g, '""')}"`
  const lines = [
    cols.map((c: any) => esc(c.label)).join(','),
    ...rows.map((r: any) => cols.map((c: any) => esc(r[c.prop])).join(',')),
  ]
  const blob = new Blob(['\uFEFF' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `${reportData.value.title}_${reportData.value.period_label}_${isDetail ? '明细' : '汇总'}.csv`
  a.click()
  URL.revokeObjectURL(url)
}

watch(
  () => [props.modelValue, props.initialType, props.initialPeriod, props.defaultWorkshop],
  async ([visible, rType, rPeriod, defWs]) => {
    if (visible) {
      query.report_type = (rType as string) || 'production'
      query.period = (rPeriod as string) || 'day'
      query.business_unit = ''
      dailyDate.value = todayStr()
      dailyFlagFilter.value = ''
      dailyKeyword.value = ''
      innerTab.value = 'summary'
      await fetchOptions()
      const allowedCodes = new Set(options.workshops.map(w => w.workshop_code))
      if (defWs && allowedCodes.has(defWs as string)) {
        query.workshop_code = defWs as string
      } else if (options.default_workshop && allowedCodes.has(options.default_workshop)) {
        query.workshop_code = options.default_workshop
      } else {
        query.workshop_code = ''
      }
      await fetchReport()
    }
  },
  { immediate: true }
)
</script>

<style scoped>
.report-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 12px;
}
.scope-banner {
  display: flex;
  justify-content: space-between;
  padding: 8px 12px;
  background: #f5f7fa;
  border-radius: 6px;
  font-size: 13px;
  color: #303133;
  margin-bottom: 12px;
}
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 10px;
  margin-bottom: 14px;
}
.kpi-card {
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid #e4e7ed;
  background: #fafafa;
  text-align: center;
}
.kpi-val {
  font-size: 20px;
  font-weight: 700;
  line-height: 1.2;
}
.kpi-unit {
  font-size: 12px;
  font-weight: 400;
  margin-left: 2px;
}
.kpi-lbl {
  font-size: 12px;
  color: #606266;
  margin-top: 4px;
}
.tone-cyan .kpi-val { color: #0891b2; }
.tone-green .kpi-val { color: #059669; }
.tone-blue .kpi-val { color: #2563eb; }
.tone-amber .kpi-val { color: #d97706; }
.tone-red .kpi-val { color: #dc2626; }
.tone-purple .kpi-val { color: #7c3aed; }
.report-body {
  min-height: 260px;
}
.daily-detail-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 10px;
}
.dd-label {
  font-size: 12.5px;
  color: #606266;
  font-weight: 600;
}
.dd-stats {
  margin-left: auto;
  font-size: 12.5px;
  color: #475569;
}
</style>
