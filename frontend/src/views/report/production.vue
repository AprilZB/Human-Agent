<template>
  <div class="report-container flex-col-container">
    <!-- 顶部科技风KPI聚合微卡片（展示筛选期全局汇总） -->
    <div class="kpi-strip mb-12">
      <div class="cyber-panel kpi-box">
        <div class="kpi-lbl">筛选期计划总产量（{{ summary.total_orders }} 单）</div>
        <div class="kpi-val" style="color:#00f0ff;">{{ formatNum(summary.total_target) }} <span class="unit">PCS</span></div>
      </div>
      <div class="cyber-panel kpi-box">
        <div class="kpi-lbl">有效报工良品总数（末道产出）</div>
        <div class="kpi-val" style="color:#4ade80;">{{ formatNum(summary.total_completed) }} <span class="unit">PCS</span></div>
      </div>
      <div class="cyber-panel kpi-box">
        <div class="kpi-lbl">综合计划达成率（实际产出/计划）</div>
        <div class="kpi-val" style="color:#38bdf8;">{{ summary.achievement_rate }}%</div>
      </div>
      <div class="cyber-panel kpi-box">
        <div class="kpi-lbl">综合合格率（良品/实际产出）</div>
        <div class="kpi-val" :style="{ color: summary.yield_rate === null ? '#64748b' : (summary.yield_rate >= 98.5 ? '#4ade80' : '#fbbf24') }">
          {{ summary.yield_rate === null ? '-' : `${summary.yield_rate}%` }}
        </div>
      </div>
      <div class="cyber-panel kpi-box" :title="summary.efficiency_hint || '实际入库 / 车间员工出勤工时 × 各车间效率系数'">
        <div class="kpi-lbl">车间效率系数</div>
        <div class="kpi-val" style="color:#c084fc;">
          {{ summary.efficiency_index !== null && summary.efficiency_index !== undefined ? summary.efficiency_index : '-' }}
        </div>
        <div class="kpi-sub">{{ summary.efficiency_hint || '请选择已维护系数的车间' }}</div>
      </div>
    </div>

    <el-card shadow="hover" class="flex-col-card cyber-panel">
      <template #header>
        <div class="filter-bar">
          <span class="panel-title-tag mr-10">// 生产报表</span>
          <el-select v-model="factoryNo" placeholder="全部工厂" clearable style="width: 108px" class="mr-10" @change="resetAndFetch">
            <el-option v-for="f in factories" :key="f" :label="f" :value="f" />
          </el-select>
          <el-select v-model="workshopCode" placeholder="全部车间" clearable filterable style="width: 155px" class="mr-10" @change="resetAndFetch">
            <el-option
              v-for="w in workshops"
              :key="w.workshop_code"
              :label="w.workshop_name"
              :value="w.workshop_code"
            >
              <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
                <span>{{ w.workshop_name }}</span>
                <span style="font-size:11px;" :style="{ color: (w.material_count > 0 || w.mapped_count > 0) ? '#4ade80' : '#94a3b8' }">
                  {{ w.material_count > 0 ? `${w.material_count}个物料` : (w.mapped_count > 0 ? `${w.mapped_count}个SAP中心` : '未映射') }}
                </span>
              </div>
            </el-option>
          </el-select>
          <el-select v-model="statusFilter" placeholder="全部状态" clearable style="width: 125px" class="mr-10" @change="resetAndFetch">
            <el-option label="已建立 (CRTD)" value="CREATED" />
            <el-option label="已释放 (REL)" value="RELEASED" />
            <el-option label="已发料 (GMPS)" value="MATERIAL_ISSUED" />
            <el-option label="生产中 (PCNF)" value="IN_PROGRESS" />
            <el-option label="部分交货 (PDLV)" value="PARTIAL_DLV" />
            <el-option label="已确认 (CNF)" value="CONFIRMED" />
            <el-option label="已交货 (DLV)" value="DELIVERED" />
            <el-option label="技术性完成 (TECO)" value="TECO" />
            <el-option label="已结算" value="SETTLED" />
            <el-option label="已删除 (DLFL)" value="DELETED" />
          </el-select>
          <el-date-picker
            v-model="dateRange"
            type="daterange"
            range-separator="至"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            value-format="YYYY-MM-DD"
            @change="resetAndFetch"
            class="mr-10"
            style="width: 240px;"
          />
          <el-input v-model="productCode" placeholder="订单号 / 物料编码" clearable style="width: 170px" class="mr-10" @keyup.enter="resetAndFetch" @clear="resetAndFetch" />
          <el-button type="primary" @click="resetAndFetch">查询</el-button>
          <el-button type="info" plain class="ml-auto" @click="exportExcel">Excel 导出</el-button>
        </div>
      </template>

      <el-alert
        v-if="mappingHint"
        :title="mappingHint"
        type="warning"
        show-icon
        :closable="false"
        style="margin-bottom: 10px; flex-shrink: 0;"
      />

      <div class="table-wrap">
        <el-table :data="orders" v-loading="loading" border stripe height="100%" class="prod-report-table">
          <el-table-column prop="factory_no" label="工厂" width="58" align="center" />
          <el-table-column prop="order_code" label="生产订单号" width="122" show-overflow-tooltip />
          <el-table-column prop="current_operation" label="当前工序" width="168" show-overflow-tooltip>
            <template #default="{ row }">
              <span class="nowrap-cell" style="color: #7dd3fc;">{{ row.current_operation || '-' }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="order_type" label="订单类型" width="74" align="center" />
          <el-table-column prop="material_code" label="物料编码" width="96" show-overflow-tooltip />
          <el-table-column prop="material_desc" label="物料描述" min-width="115" show-overflow-tooltip>
            <template #default="{ row }">{{ row.material_desc || '-' }}</template>
          </el-table-column>
          <el-table-column prop="workshop_code" label="工作中心" width="88" show-overflow-tooltip />
          <el-table-column prop="scheduled_start_date" label="计划开始" width="108" align="center">
            <template #default="{ row }">
              <span class="nowrap-cell">{{ row.scheduled_start_date || '-' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="订单状态" width="76" align="center">
            <template #default="{ row }">
              <el-tag size="small" :type="getStatusTag(row.status)" effect="plain">
                {{ getStatusLabel(row.status) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="target_quantity" label="计划产量" width="78" align="right">
            <template #default="{ row }">
              <span class="nowrap-cell">{{ formatNum(row.target_quantity) }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="total_completed" label="报工良品" width="78" align="right">
            <template #default="{ row }">
              <span class="nowrap-cell" style="color:#4ade80; font-weight:bold;">{{ formatNum(row.total_completed) }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="total_scrap" label="不良品数" width="74" align="right">
            <template #default="{ row }">
              <span class="nowrap-cell" :style="{ color: row.total_scrap > 0 ? '#f87171' : '#64748b' }">{{ formatNum(row.total_scrap) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="达成率" width="96" align="center">
            <template #default="{ row }">
              <el-progress :percentage="Math.min(100, Number(row.achievement_rate || 0))" :stroke-width="9" :color="row.achievement_rate >= 90 ? '#00d4ff' : '#f59e0b'" />
            </template>
          </el-table-column>
          <el-table-column label="合格率" width="76" align="center">
            <template #default="{ row }">
              <el-tag v-if="row.yield_rate !== null && row.yield_rate !== undefined" size="small" :type="row.yield_rate >= 98.5 ? 'success' : 'warning'">
                {{ row.yield_rate }}%
              </el-tag>
              <span v-else style="color: #64748b;">-</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="76" align="center" fixed="right">
            <template #default="scope">
              <el-button type="primary" link size="small" @click="openDetail(scope.row)">联合明细</el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>

      <div class="pagination-bar">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :page-sizes="[20, 50, 100, 200]"
          :total="total"
          layout="total, sizes, prev, pager, next, jumper"
          @size-change="resetAndFetch"
          @current-change="fetchData"
        />
      </div>
    </el-card>

    <!-- 360° 联合明细弹窗：工序+状态 / 订单实际BOM / 报工明细 -->
    <el-dialog :title="`生产订单联合明细 - ${detailData?.order?.order_code || ''}`" v-model="dialogVisible" width="1040px" destroy-on-close>
      <div v-loading="detailLoading">
        <div v-if="detailData?.order" class="detail-summary-strip">
          <span><b>工厂：</b>{{ detailData.order.factory_no || '-' }}</span>
          <span><b>物料：</b>{{ detailData.order.material_code }} {{ detailData.order.material_desc }}</span>
          <span><b>批次：</b>{{ detailData.order.batch_no || '-' }}</span>
          <span><b>SAP生效状态：</b>{{ detailData.order.sap_status_codes || '-' }}（{{ detailData.order.sap_status_desc || '-' }}）</span>
        </div>
        <el-tabs v-model="detailTab">
          <el-tab-pane :label="`工序进度与状态 (${detailData?.operations?.length || 0})`" name="ops">
            <el-table :data="detailData?.operations || []" border stripe max-height="400px" size="small">
              <el-table-column prop="operation_line" label="工序行" width="75" align="center" />
              <el-table-column prop="work_center" label="工作中心" width="100" />
              <el-table-column prop="operation_des" label="工序描述" min-width="150" show-overflow-tooltip />
              <el-table-column label="工序状态" min-width="165">
                <template #default="{ row }">
                  <el-tag size="small" :type="getStatusTag(row.primary_status)" effect="plain" style="margin-right:4px;">{{ row.primary_status_label || '-' }}</el-tag>
                  <span style="font-size:11px;color:#94a3b8;">{{ row.active_status_codes || '' }}</span>
                </template>
              </el-table-column>
              <el-table-column label="计划量" width="90" align="right">
                <template #default="{ row }">{{ formatNum(row.operation_qty) }} {{ row.unit || '' }}</template>
              </el-table-column>
              <el-table-column label="有效报工" width="95" align="right">
                <template #default="{ row }"><b style="color:#4ade80;">{{ formatNum(row.confirmed_yield) }}</b></template>
              </el-table-column>
              <el-table-column label="报废" width="75" align="right">
                <template #default="{ row }">{{ formatNum(row.confirmed_scrap) }}</template>
              </el-table-column>
              <el-table-column prop="conf_count" label="报工次数" width="78" align="center" />
            </el-table>
          </el-tab-pane>
          <el-tab-pane :label="`订单实际BOM (${detailData?.components?.length || 0})`" name="comps">
            <el-table :data="detailData?.components || []" border stripe max-height="400px" size="small">
              <el-table-column prop="operation" label="投料工序" width="85" align="center" />
              <el-table-column prop="component_line" label="组件行" width="75" align="center" />
              <el-table-column prop="material_no" label="子件物料编码" width="135" />
              <el-table-column prop="material_desc" label="子件描述" min-width="170" show-overflow-tooltip />
              <el-table-column label="需求数量" width="105" align="right">
                <template #default="{ row }">{{ formatNum(row.required_qty) }} {{ row.unit || '' }}</template>
              </el-table-column>
              <el-table-column prop="storage_location" label="发料库位" width="88" align="center" />
              <el-table-column prop="movement_type" label="移动类型" width="80" align="center" />
            </el-table>
          </el-tab-pane>
          <el-tab-pane :label="`报工确认明细 (${detailData?.confirmations?.length || 0})`" name="confs">
            <el-table :data="detailData?.confirmations || []" border stripe max-height="400px" size="small">
              <el-table-column prop="operation_activity" label="工序行" width="72" align="center" />
              <el-table-column prop="process_name" label="工序名称" width="125" show-overflow-tooltip />
              <el-table-column label="确认单号/计数" width="155">
                <template #default="{ row }">{{ row.confirmation_no }} / {{ row.counter }}</template>
              </el-table-column>
              <el-table-column prop="employee_name" label="输入者" width="95" />
              <el-table-column prop="exec_datetime" label="执行时间" width="145" />
              <el-table-column prop="yield_quantity" label="合格数量" width="90" align="right" />
              <el-table-column prop="scrap_quantity" label="报废数量" width="80" align="right" />
              <el-table-column label="状态" width="85" align="center">
                <template #default="{ row }">
                  <el-tag v-if="row.reversed_flag === 'Y'" size="small" type="danger">已冲销</el-tag>
                  <el-tag v-else-if="row.cancel_flag === 'Y'" size="small" type="warning">取消抵消</el-tag>
                  <el-tag v-else size="small" type="success">有效</el-tag>
                </template>
              </el-table-column>
            </el-table>
          </el-tab-pane>
        </el-tabs>
      </div>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import axios from 'axios'
import dayjs from 'dayjs'
import { ElMessage } from 'element-plus'

const dateRange = ref<string[]>([
  dayjs().startOf('month').format('YYYY-MM-DD'),
  dayjs().endOf('month').format('YYYY-MM-DD')
])
const factoryNo = ref('')
const workshopCode = ref('')
const statusFilter = ref('')
const productCode = ref('')
const factories = ref<string[]>([])
const workshops = ref<Array<{ workshop_code: string; workshop_name: string; sap_work_centers: string[]; mapped_count: number; material_count?: number }>>([])
const mappingHint = ref('')

const page = ref(1)
const pageSize = ref(50)
const total = ref(0)
const orders = ref<any[]>([])
const loading = ref(false)

const summary = reactive({
  total_orders: 0,
  total_target: 0,
  total_actual_output: 0,
  total_completed: 0,
  total_scrap: 0,
  achievement_rate: 0,
  yield_rate: null as number | null,
  efficiency_index: null as number | null,
  workshop_coef: null as number | null,
  attendance_hours: 0,
  efficiency_hint: '',
})

const dialogVisible = ref(false)
const detailLoading = ref(false)
const detailTab = ref('ops')
const detailData = ref<any>(null)

const STATUS_META: Record<string, { label: string; tag: string }> = {
  CREATED: { label: '已建立', tag: 'info' },
  RELEASED: { label: '已释放', tag: 'primary' },
  MATERIAL_ISSUED: { label: '已发料', tag: 'primary' },
  IN_PROGRESS: { label: '生产中', tag: 'warning' },
  PARTIAL_DLV: { label: '部分交货', tag: 'primary' },
  CONFIRMED: { label: '已确认', tag: 'success' },
  DELIVERED: { label: '已交货', tag: 'success' },
  TECO: { label: '技术性完成', tag: 'success' },
  SETTLED: { label: '已结算', tag: 'info' },
  DELETED: { label: '已删除', tag: 'danger' },
}

const getStatusLabel = (c?: string) => (c && STATUS_META[c]?.label) || c || '-'
const getStatusTag = (c?: string) => ((c && STATUS_META[c]?.tag) || 'info') as any

const formatNum = (val: any) => {
  const n = Number(val)
  if (!Number.isFinite(n)) return '0'
  return Number.isInteger(n) ? n.toLocaleString() : Number(n.toFixed(2)).toLocaleString()
}

const fetchFilterOptions = async () => {
  try {
    const res = await axios.get('/api/v1/report/production/options')
    factories.value = res.data.factories || []
    workshops.value = res.data.workshops || []
  } catch {
    factories.value = ['4040', '4041', '4042', '4043', '4046', '4047', '4048', '4110']
    workshops.value = []
  }
}

const fetchData = async () => {
  loading.value = true
  try {
    const params: Record<string, any> = {
      page: page.value,
      size: pageSize.value,
    }
    if (dateRange.value && dateRange.value.length === 2) {
      params.start_date = dateRange.value[0]
      params.end_date = dateRange.value[1]
    }
    if (factoryNo.value) params.factory_no = factoryNo.value
    if (workshopCode.value) params.workshop_code = workshopCode.value
    if (statusFilter.value) params.status = statusFilter.value
    if (productCode.value.trim()) params.product_code = productCode.value.trim()

    const res = await axios.get('/api/v1/report/production', { params })
    orders.value = res.data.records || []
    total.value = res.data.total || 0
    mappingHint.value = res.data.mapping_hint || ''
    Object.assign(summary, res.data.summary || {
      total_orders: 0, total_target: 0, total_actual_output: 0, total_completed: 0, total_scrap: 0,
      achievement_rate: 0, yield_rate: null, efficiency_index: null, workshop_coef: null, attendance_hours: 0, efficiency_hint: ''
    })
  } catch {
    ElMessage.error('查询生产报表失败')
  } finally {
    loading.value = false
  }
}

const resetAndFetch = () => {
  page.value = 1
  fetchData()
}

const openDetail = async (row: any) => {
  dialogVisible.value = true
  detailTab.value = 'ops'
  detailLoading.value = true
  detailData.value = null
  try {
    const res = await axios.get(`/api/v1/data/production-orders/${encodeURIComponent(row.order_code)}/detail`)
    detailData.value = res.data
  } catch {
    ElMessage.error('获取订单联合明细失败')
  } finally {
    detailLoading.value = false
  }
}

const exportExcel = () => {
  window.open('/api/v1/data/production-orders/export', '_blank')
}

onMounted(() => {
  fetchFilterOptions()
  fetchData()
})
</script>

<style scoped>
.report-container {
  height: 100%;
  min-height: 0;
}
.kpi-strip {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 10px;
  flex-shrink: 0;
}
.kpi-box {
  padding: 8px 14px;
}
.kpi-lbl { font-size: 12px; color: #93c5fd; margin-bottom: 2px; }
.kpi-val { font-size: 20px; font-weight: 800; }
.kpi-sub { font-size: 11px; color: #94a3b8; margin-top: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.unit { font-size: 11px; color: #64748b; }
.mb-12 { margin-bottom: 8px; }
.panel-title-tag { font-weight: bold; font-style: italic; color: #00f0ff; font-size: 14px; }

.filter-bar { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 0; }
.mr-10 { margin-right: 10px; }
.ml-auto { margin-left: auto; }

.flex-col-container {
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.flex-col-card {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  margin-bottom: 0;
}
:deep(.flex-col-card .el-card__body) {
  flex: 1;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  padding: 12px;
}
.table-wrap {
  flex: 1;
  min-height: 0;
}
.pagination-bar {
  display: flex;
  justify-content: flex-end;
  padding-top: 10px;
  flex-shrink: 0;
}
.detail-summary-strip {
  margin-bottom: 10px;
  padding: 8px 12px;
  background: rgba(15, 23, 42, 0.45);
  border: 1px solid rgba(56, 189, 248, 0.22);
  border-radius: 6px;
  font-size: 12.5px;
  display: flex;
  flex-wrap: wrap;
  gap: 8px 20px;
}
.nowrap-cell {
  white-space: nowrap;
}
:deep(.prod-report-table .el-table__cell .cell) {
  padding-left: 6px;
  padding-right: 6px;
  white-space: nowrap;
}
</style>
