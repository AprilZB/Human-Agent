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
        <el-option label="加班与资质合规" value="compliance" />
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
        placeholder="全部车间"
        clearable
        filterable
        size="small"
        style="width: 150px;"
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
        <el-tabs v-model="innerTab" class="report-tabs">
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
  business_units: string[]
  workshops: Array<{ workshop_code: string; workshop_name: string; business_units: string[] }>
}>({
  business_units: [],
  workshops: [],
})

const loading = ref(false)
const reportData = ref<any>(null)
const innerTab = ref<'summary' | 'detail'>('summary')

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
  if (options.business_units.length > 0) return
  try {
    const res = await axios.get('/api/v1/report/executive/options')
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
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '加载经营报表失败')
  } finally {
    loading.value = false
  }
}

const exportCsv = () => {
  if (!reportData.value) return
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
  () => [props.modelValue, props.initialType, props.initialPeriod],
  async ([visible, rType, rPeriod]) => {
    if (visible) {
      query.report_type = (rType as string) || 'production'
      query.period = (rPeriod as string) || 'day'
      innerTab.value = 'summary'
      await fetchOptions()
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
</style>
