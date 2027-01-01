<template>
  <el-dialog
    :model-value="visible"
    @update:model-value="$emit('update:visible', $event)"
    title="🏭 SAP 物料库存实时报表"
    width="94%"
    top="3vh"
    :append-to-body="true"
    destroy-on-close
  >
    <div class="inv-wrap">
      <!-- 顶部筛选 + KPI 摘要条 -->
      <div class="inv-toolbar">
        <div class="filter-group">
          <el-select v-model="filters.factory_no" placeholder="全部工厂" clearable size="small" style="width: 98px;" @change="resetAndFetch">
            <el-option v-for="f in options.factories" :key="f" :label="f" :value="f" />
          </el-select>
          <el-select v-model="filters.workshop_code" placeholder="全部车间" clearable size="small" style="width: 118px;" @change="resetAndFetch">
            <el-option v-for="w in options.workshops" :key="w" :label="w" :value="w" />
          </el-select>
          <el-select v-model="filters.inventory_location" placeholder="全部库位" clearable filterable size="small" style="width: 132px;" @change="resetAndFetch">
            <el-option v-for="loc in options.locations" :key="loc.code" :label="loc.name ? `${loc.code} ${loc.name}` : loc.code" :value="loc.code" />
          </el-select>
          <el-select v-model="filters.expiry_filter" placeholder="效期状态" clearable size="small" style="width: 108px;" @change="resetAndFetch">
            <el-option label="30天内到期" value="30" />
            <el-option label="90天内到期" value="90" />
            <el-option label="已过期" value="expired" />
          </el-select>
          <el-input
            v-model="filters.keyword"
            placeholder="物料编码/名称/批次"
            clearable
            size="small"
            style="width: 155px;"
            @keyup.enter="resetAndFetch"
            @clear="resetAndFetch"
          />
          <el-button type="primary" size="small" @click="resetAndFetch">查询</el-button>
          <el-button type="warning" plain size="small" :loading="syncing" @click="triggerSync">同步SAP库存</el-button>
          <el-button type="success" plain size="small" @click="handleExport">Excel 导出</el-button>
        </div>

        <div class="kpi-pills">
          <span class="pill pill-info">快照: <strong>{{ summary.snapshot_date || '-' }}</strong></span>
          <span class="pill pill-cyan">SKU: <strong>{{ summary.sku_count }}</strong></span>
          <span class="pill pill-green">总库存: <strong>{{ summary.total_qty }}</strong></span>
          <span class="pill pill-warn">30天近效期: <strong>{{ summary.expiring_30d_count }}</strong></span>
        </div>
      </div>

      <el-table
        :data="rows"
        v-loading="loading"
        size="small"
        border
        stripe
        height="calc(78vh - 110px)"
        class="inv-table"
      >
        <el-table-column prop="factory_no" label="工厂" width="66" align="center" fixed />
        <el-table-column prop="workshop_code" label="归属车间" width="102" show-overflow-tooltip fixed />
        <el-table-column prop="material_code" label="物料编码" width="108" show-overflow-tooltip fixed />
        <el-table-column prop="material_desc" label="物料描述" min-width="180" show-overflow-tooltip />
        <el-table-column prop="inventory_location" label="库位" width="76" align="center" />
        <el-table-column prop="inventory_location_name" label="库位名称" width="125" show-overflow-tooltip />
        <el-table-column prop="batch_no" label="批次号" width="115" show-overflow-tooltip />
        <el-table-column prop="inventory_type" label="库存类型" width="95" align="center" show-overflow-tooltip />
        <el-table-column label="库存数量" width="105" align="right">
          <template #default="{ row }">
            <strong style="color: #00f0ff;">{{ row.quantity }}</strong>
            <span style="margin-left: 3px; color: #94a3b8; font-size: 11px;">{{ row.unit }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="expiry_date" label="失效日期" width="96" align="center" />
        <el-table-column label="效期" width="84" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.expiry_status === '已过期'" type="danger" size="small" effect="dark">已过期</el-tag>
            <el-tag v-else-if="row.expiry_status === '30天内到期'" type="warning" size="small" effect="dark">30天到期</el-tag>
            <span v-else style="color: #4ade80;">正常</span>
          </template>
        </el-table-column>
        <el-table-column prop="first_receipt_date" label="首次入库" width="96" align="center" />
        <el-table-column prop="manufacture_date" label="生产日期" width="96" align="center" />
      </el-table>

      <div class="inv-footer">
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
}>()

defineEmits(['update:visible'])

const loading = ref(false)
const syncing = ref(false)
const rows = ref<any[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(50)

const options = reactive<{
  factories: string[]
  workshops: string[]
  locations: { code: string; name: string }[]
  inventory_types: string[]
}>({
  factories: [],
  workshops: [],
  locations: [],
  inventory_types: [],
})

const filters = reactive({
  factory_no: '',
  workshop_code: '',
  inventory_location: '',
  inventory_type: '',
  expiry_filter: '',
  keyword: '',
})

const summary = reactive({
  snapshot_date: '',
  sku_count: 0,
  total_qty: 0,
  expiring_30d_count: 0,
})

const loadOptions = async () => {
  try {
    const res = await axios.get('/api/v1/report/inventory/options')
    options.factories = res.data?.factories || []
    options.workshops = res.data?.workshops || []
    options.locations = res.data?.locations || []
    options.inventory_types = res.data?.inventory_types || []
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
    if (filters.factory_no) params.factory_no = filters.factory_no
    if (filters.workshop_code) params.workshop_code = filters.workshop_code
    if (filters.inventory_location) params.inventory_location = filters.inventory_location
    if (filters.inventory_type) params.inventory_type = filters.inventory_type
    if (filters.expiry_filter) params.expiry_filter = filters.expiry_filter
    if (filters.keyword.trim()) params.keyword = filters.keyword.trim()

    const res = await axios.get('/api/v1/report/inventory', { params })
    rows.value = res.data?.items || []
    total.value = res.data?.total || 0
    Object.assign(summary, res.data?.summary || {})
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '加载物料库存报表失败')
  } finally {
    loading.value = false
  }
}

const resetAndFetch = () => {
  page.value = 1
  fetchData()
}

const triggerSync = async () => {
  syncing.value = true
  try {
    const res = await axios.post('/api/v1/report/inventory/sync')
    ElMessage.success(`SAP库存同步成功：快照 ${res.data?.snapshot_date}，共 ${res.data?.synced} 条`)
    await loadOptions()
    resetAndFetch()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '同步失败')
  } finally {
    syncing.value = false
  }
}

const handleExport = () => {
  const q = new URLSearchParams()
  if (filters.factory_no) q.set('factory_no', filters.factory_no)
  if (filters.workshop_code) q.set('workshop_code', filters.workshop_code)
  if (filters.inventory_location) q.set('inventory_location', filters.inventory_location)
  if (filters.expiry_filter) q.set('expiry_filter', filters.expiry_filter)
  if (filters.keyword.trim()) q.set('keyword', filters.keyword.trim())
  window.open(`/api/v1/report/inventory/export?${q.toString()}`)
}

watch(
  () => props.visible,
  (val) => {
    if (val) {
      filters.workshop_code = props.defaultWorkshop || ''
      loadOptions()
      resetAndFetch()
    }
  }
)
</script>

<style scoped>
.inv-wrap {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.inv-toolbar {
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
  gap: 6px;
  white-space: nowrap;
}
.pill {
  padding: 2px 7px;
  border-radius: 4px;
  font-size: 11.5px;
  border: 1px solid #1e4b94;
}
.pill-info { background: rgba(148, 163, 184, 0.14); color: #cbd5e1; }
.pill-cyan { background: rgba(0, 168, 255, 0.16); color: #38bdf8; }
.pill-green { background: rgba(34, 197, 94, 0.2); color: #4ade80; border-color: #16a34a; }
.pill-warn { background: rgba(245, 158, 11, 0.2); color: #fbbf24; border-color: #d97706; }

:deep(.inv-table .cell) {
  white-space: nowrap !important;
  padding: 0 5px !important;
}
.inv-footer {
  display: flex;
  justify-content: flex-end;
  padding-top: 4px;
}
</style>
