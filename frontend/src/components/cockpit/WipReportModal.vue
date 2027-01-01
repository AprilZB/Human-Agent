<template>
  <el-dialog
    :model-value="visible"
    @update:model-value="$emit('update:visible', $event)"
    title="📦 WIP 在制品进度报表"
    width="94%"
    top="3vh"
    :append-to-body="true"
    destroy-on-close
  >
    <div class="wip-wrap">
      <!-- 顶部筛选 + KPI 摘要条（单行紧凑零跨行） -->
      <div class="wip-toolbar">
        <div class="filter-group">
          <el-select
            v-if="workshopOptions.length"
            v-model="filters.workshop_code"
            placeholder="全部车间"
            clearable
            size="small"
            style="width: 122px;"
            @change="resetAndFetch"
          >
            <el-option v-for="ws in workshopOptions" :key="ws" :label="ws" :value="ws" />
          </el-select>
          <el-select v-model="filters.status" placeholder="全部状态" clearable size="small" style="width: 118px;" @change="resetAndFetch">
            <el-option label="待入库/报检中(绿)" value="green" />
            <el-option label="生产/检验中(黄)" value="yellow" />
            <el-option label="待生产(白)" value="white" />
          </el-select>
          <el-date-picker
            v-model="dateRange"
            type="daterange"
            range-separator="~"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            value-format="YYYY-MM-DD"
            size="small"
            style="width: 215px;"
            @change="resetAndFetch"
          />
          <el-input
            v-model="filters.keyword"
            placeholder="订单号/物料/批次"
            clearable
            size="small"
            style="width: 160px;"
            @keyup.enter="resetAndFetch"
            @clear="resetAndFetch"
          />
          <el-button type="primary" size="small" @click="resetAndFetch">查询</el-button>
          <el-button type="success" plain size="small" @click="handleExport">Excel 导出</el-button>
        </div>

        <div class="kpi-pills">
          <span class="pill pill-total">在制订单: <strong>{{ summary.total_orders }}</strong></span>
          <span class="pill pill-green">待入库/报检: <strong>{{ summary.green_count }}</strong></span>
          <span class="pill pill-yellow">生产/检验中: <strong>{{ summary.yellow_count }}</strong></span>
          <span class="pill pill-white">待生产: <strong>{{ summary.white_count }}</strong></span>
        </div>
      </div>

      <!-- 15列 WIP 表格（绿/黄/白三色高亮，零跨行） -->
      <el-table
        :data="rows"
        v-loading="loading"
        size="small"
        border
        height="calc(78vh - 110px)"
        :row-class-name="getRowClassName"
        class="wip-table"
      >
        <el-table-column prop="production_date" label="生产日期" width="96" align="center" fixed />
        <el-table-column prop="order_code" label="生产订单" width="102" align="center" fixed />
        <el-table-column prop="workshop_code" label="车间" width="96" show-overflow-tooltip />
        <el-table-column prop="product_spec" label="产品规格" width="96" show-overflow-tooltip />
        <el-table-column prop="product_name" label="产品名称" min-width="150" show-overflow-tooltip />
        <el-table-column prop="bare_balloon_batch" label="裸球囊批次" width="115" show-overflow-tooltip>
          <template #default="{ row }">{{ row.bare_balloon_batch || '-' }}</template>
        </el-table-column>
        <el-table-column prop="batch_no" label="生产批次" width="115" show-overflow-tooltip />
        <el-table-column prop="order_qty" label="订单数量" width="80" align="right" />
        <el-table-column prop="qualified_qty" label="合格量" width="76" align="right">
          <template #default="{ row }">{{ row.qualified_qty === '' ? '-' : row.qualified_qty }}</template>
        </el-table-column>
        <el-table-column prop="receipt_qty" label="入库量" width="76" align="right">
          <template #default="{ row }">{{ row.receipt_qty === '' ? '-' : row.receipt_qty }}</template>
        </el-table-column>
        <el-table-column prop="yield_rate" label="合格率" width="70" align="center">
          <template #default="{ row }">{{ row.yield_rate || '-' }}</template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="110" align="center" show-overflow-tooltip>
          <template #default="{ row }">
            <span :class="['wip-status-badge', `badge-${row.status_tier}`]">{{ row.status }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="material_code" label="物料编码" width="98" show-overflow-tooltip />
        <el-table-column prop="customer_material_no" label="客户料号" width="90" show-overflow-tooltip>
          <template #default="{ row }">{{ row.customer_material_no || '-' }}</template>
        </el-table-column>
        <el-table-column prop="inspect_date" label="报检日期" width="96" align="center">
          <template #default="{ row }">{{ row.inspect_date || '-' }}</template>
        </el-table-column>
        <el-table-column prop="machine_no" label="机台" width="72" align="center">
          <template #default="{ row }">{{ row.machine_no || '-' }}</template>
        </el-table-column>
      </el-table>

      <div class="wip-footer">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :page-sizes="[30, 50, 100, 200]"
          :total="total"
          layout="total, sizes, prev, pager, next"
          size="small"
          background
          @size-change="resetAndFetch"
          @current-change="fetchData"
        />
      </div>
    </div>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, reactive, watch } from 'vue'
import axios from 'axios'
import { ElMessage } from 'element-plus'

const props = defineProps<{
  visible: boolean
  defaultWorkshop?: string
  defaultBusinessUnit?: string
  workshops?: string[]
}>()

defineEmits(['update:visible'])

const loading = ref(false)
const rows = ref<any[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(50)
const dateRange = ref<string[] | null>(null)
const workshopOptions = ref<string[]>([])

const filters = reactive({
  workshop_code: '',
  business_unit: '',
  status: '',
  keyword: '',
})

const summary = reactive({
  total_orders: 0,
  green_count: 0,
  yellow_count: 0,
  white_count: 0,
})

const getRowClassName = ({ row }: { row: any }) => {
  if (row.status_tier === 'green') return 'wip-row-green'
  if (row.status_tier === 'yellow') return 'wip-row-yellow'
  return 'wip-row-white'
}

const loadWorkshopOptions = async () => {
  if (props.workshops && props.workshops.length) {
    workshopOptions.value = props.workshops
    return
  }
  try {
    const res = await axios.get('/api/v1/report/inventory/options')
    workshopOptions.value = res.data?.workshops || []
  } catch {
    // ignore
  }
}

const fetchData = async () => {
  loading.value = true
  try {
    const params: Record<string, any> = {
      page: page.value,
      page_size: pageSize.value,
    }
    if (filters.workshop_code) params.workshop_code = filters.workshop_code
    if (filters.business_unit) params.business_unit = filters.business_unit
    if (filters.status) params.status = filters.status
    if (filters.keyword.trim()) params.keyword = filters.keyword.trim()
    if (Array.isArray(dateRange.value) && dateRange.value.length === 2) {
      params.start_date = dateRange.value[0]
      params.end_date = dateRange.value[1]
    }
    const res = await axios.get('/api/v1/report/wip', { params })
    rows.value = res.data?.items || []
    total.value = res.data?.total || 0
    Object.assign(summary, res.data?.summary || {})
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '加载WIP报表失败')
  } finally {
    loading.value = false
  }
}

const resetAndFetch = () => {
  page.value = 1
  fetchData()
}

const handleExport = () => {
  const q = new URLSearchParams()
  if (filters.workshop_code) q.set('workshop_code', filters.workshop_code)
  if (filters.business_unit) q.set('business_unit', filters.business_unit)
  if (filters.status) q.set('status', filters.status)
  if (filters.keyword.trim()) q.set('keyword', filters.keyword.trim())
  if (Array.isArray(dateRange.value) && dateRange.value.length === 2) {
    q.set('start_date', dateRange.value[0])
    q.set('end_date', dateRange.value[1])
  }
  window.open(`/api/v1/report/wip/export?${q.toString()}`)
}

watch(
  () => props.visible,
  (val) => {
    if (val) {
      filters.workshop_code = props.defaultWorkshop || ''
      filters.business_unit = props.defaultBusinessUnit || ''
      loadWorkshopOptions()
      resetAndFetch()
    }
  }
)
</script>

<style scoped>
.wip-wrap {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.wip-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  flex-wrap: nowrap;
}
.filter-group {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: nowrap;
}
.kpi-pills {
  display: flex;
  align-items: center;
  gap: 8px;
  white-space: nowrap;
}
.pill {
  padding: 2px 8px;
  border-radius: 4px;
  font-size: 11.5px;
  border: 1px solid #1e4b94;
}
.pill-total { background: rgba(0, 168, 255, 0.16); color: #7dd3fc; }
.pill-green { background: rgba(34, 197, 94, 0.22); color: #4ade80; border-color: #16a34a; }
.pill-yellow { background: rgba(234, 179, 8, 0.22); color: #fde047; border-color: #ca8a04; }
.pill-white { background: rgba(148, 163, 184, 0.16); color: #e2e8f0; border-color: #475569; }

.wip-status-badge {
  display: inline-block;
  padding: 1px 6px;
  border-radius: 3px;
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
}
.badge-green { background: #16a34a; color: #ffffff; }
.badge-yellow { background: #eab308; color: #111827; }
.badge-white { background: #334155; color: #e2e8f0; }

:deep(.wip-table .wip-row-green > td) {
  background-color: rgba(22, 163, 74, 0.18) !important;
}
:deep(.wip-table .wip-row-yellow > td) {
  background-color: rgba(234, 179, 8, 0.16) !important;
}
:deep(.wip-table .cell) {
  white-space: nowrap !important;
  padding: 0 5px !important;
}
.wip-footer {
  display: flex;
  justify-content: flex-end;
  padding-top: 4px;
}
</style>
