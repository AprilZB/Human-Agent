<template>
  <div class="dispatch-page">
    <!-- 顶部科技风汇总卡片（支持点击下钻切换当天待派工/已派工/可用人员池） -->
    <div class="kpi-strip mb-14">
      <div class="cyber-panel kpi-box">
        <div class="kpi-lbl">管辖车间范围（上级向下覆盖）</div>
        <div class="kpi-val" style="color:#00f0ff;font-size:17px;">{{ operatorScope.scope_label || '加载中...' }}</div>
        <div class="kpi-sub">操作者: {{ operatorScope.operator_name || userStore.userInfo?.name || '-' }} · 白班 (08:00 - 20:00)</div>
      </div>
      <div
        class="cyber-panel kpi-box kpi-clickable"
        :class="{ 'kpi-active': activeTab === 'pending' }"
        @click="drillPendingToday"
      >
        <div class="kpi-lbl">待派工任务单 (点击查看当天)</div>
        <div class="kpi-val" style="color:#fbbf24;">{{ pendingOrders.length }} 单</div>
        <div class="kpi-sub">AI已自动生成匹配推荐方案 &gt;</div>
      </div>
      <div
        class="cyber-panel kpi-box kpi-clickable"
        :class="{ 'kpi-active': activeTab === 'dispatched' }"
        @click="drillDispatchedToday"
      >
        <div class="kpi-lbl">已派工记录 (点击查看当天)</div>
        <div class="kpi-val" style="color:#4ade80;">{{ dispatchedOrders.length }} 单</div>
        <div class="kpi-sub">支持打印派工单与钉钉推送 &gt;</div>
      </div>
      <div
        class="cyber-panel kpi-box kpi-clickable"
        @click="openPersonnelPool"
      >
        <div class="kpi-lbl">可用人员池 (点击查看人员)</div>
        <div class="kpi-val" style="color:#38bdf8;">{{ allEmployees.length }} 人</div>
        <div class="kpi-sub">联动 APHR 技能矩阵与盖雅考勤 &gt;</div>
      </div>
    </div>

    <AlertMarqueeBar :alerts="alerts" title="派工协同预警" class="mb-14" />

    <!-- 工单派工主体 -->
    <el-card shadow="hover" class="work-order-card cyber-panel">
      <el-tabs v-model="activeTab" @tab-change="handleTabChange">
        <el-tab-pane label="待派工任务" name="pending">
          <div class="filter-bar mb-14" style="display:flex;align-items:center;flex-wrap:wrap;gap:8px;">
            <span style="color:#93c5fd;">派工日期:</span>
            <el-date-picker
              v-model="pendingDate"
              type="date"
              placeholder="全部日期（点击可选某天）"
              clearable
              format="YYYY-MM-DD"
              value-format="YYYY-MM-DD"
              style="width: 165px;"
              @change="fetchPendingOrders"
            />
            <el-select v-model="factoryFilter" placeholder="全部工厂" clearable style="width: 112px;" @change="fetchPendingOrders">
              <el-option v-for="f in factories" :key="f" :label="f" :value="f" />
            </el-select>
            <el-select
              v-if="operatorScope.allowed_workshops.length > 1"
              v-model="selectedWorkshop"
              placeholder="全部下辖车间"
              clearable
              filterable
              style="width: 155px;"
              @change="handleWorkshopScopeChange"
            >
              <el-option v-for="w in operatorScope.allowed_workshops" :key="w" :label="w" :value="w" />
            </el-select>
            <el-input
              v-model="searchKeyword"
              placeholder="工单号/订单号/物料/工作中心/工序"
              clearable
              style="width: 230px;"
              @keyup.enter="fetchPendingOrders"
              @clear="fetchPendingOrders"
            />
            <el-button type="primary" @click="fetchPendingOrders">刷新工单</el-button>
            <el-button
              type="success"
              plain
              :loading="batchMatching || autoRefining"
              :disabled="pendingOrders.length === 0"
              @click="runBatchLlmSchedule"
            >
              {{ batchMatching ? '大模型择优重排中...' : (autoRefining ? '大模型后台择优中...' : '🤖 大模型择优重排') }}
            </el-button>
            <el-button
              type="success"
              :loading="batchConfirming"
              :disabled="confirmableOrders.length === 0"
              @click="batchConfirmCurrentPage"
            >
              {{ selectedPendingRows.length > 0 ? `✅ 一键确认已选 (${confirmableOrders.length}单)` : `✅ 一键确认当前页全部 (${confirmableOrders.length}单)` }}
            </el-button>
          </div>

          <el-table
            ref="pendingTableRef"
            :data="pendingOrders"
            :default-sort="{ prop: 'work_order_code', order: 'ascending' }"
            :row-class-name="getPendingRowClassName"
            border
            style="width: 100%"
            max-height="520"
            v-loading="loading"
            @selection-change="handlePendingSelectionChange"
          >
            <el-table-column type="selection" width="46" align="center" />
            <el-table-column prop="factory_no" label="工厂" width="82" align="center" sortable />
            <el-table-column prop="work_order_code" label="工单号" width="235" sortable />
            <el-table-column prop="material_code" label="产品代码" width="135" show-overflow-tooltip sortable />
            <el-table-column prop="work_center_code" label="工作中心" width="120" show-overflow-tooltip sortable>
              <template #default="{ row }">{{ row.work_center_code || '-' }}</template>
            </el-table-column>
            <el-table-column prop="process_name" label="工序" min-width="140" show-overflow-tooltip sortable>
              <template #default="{ row }">
                <span v-if="row.operation_line" style="color:#7dd3fc;margin-right:4px;">[{{ row.operation_line }}]</span>
                {{ row.process_name }}
              </template>
            </el-table-column>
            <el-table-column prop="target_quantity" label="计划数量" width="112" align="right" sortable>
              <template #default="{ row }">{{ row.target_quantity }} {{ row.unit || '' }}</template>
            </el-table-column>
            <el-table-column prop="sap_op_status_codes" label="工序状态" width="118" align="center" sortable>
              <template #default="{ row }">
                <el-tag size="small" :type="row.sap_op_status === 'IN_PROGRESS' ? 'warning' : 'primary'" effect="plain">
                  {{ row.sap_op_status_codes || row.sap_op_status || '待执行' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="required_count" label="需人数" width="88" align="center" sortable />
            <el-table-column label="AI 智能派工建议（悬浮查看匹配依据）" min-width="230">
              <template #default="scope">
                <el-tooltip v-for="emp in scope.row.assignments" :key="emp.employee_id" :content="emp.reason" placement="top">
                  <el-tag size="small" type="success" class="mr-10 mb-5">
                    🤖 {{ getEmpName(emp) }}
                  </el-tag>
                </el-tooltip>
                <el-button
                  v-if="!scope.row.assignments || scope.row.assignments.length === 0"
                  size="small"
                  type="primary"
                  link
                  :loading="matchingWoCode === scope.row.work_order_code"
                  @click="runSingleAiMatch(scope.row)"
                >
                  🤖 生成 AI 推荐
                </el-button>
              </template>
            </el-table-column>

            <el-table-column label="操作" width="170" align="center" fixed="right">
              <template #default="scope">
                <el-button type="success" size="small" @click="quickConfirm(scope.row)">一键确认</el-button>
                <el-button type="primary" plain size="small" @click="openDispatchDialog(scope.row)">调配</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane label="已派工记录" name="dispatched">
          <div class="filter-bar mb-14">
            <span class="mr-10" style="color:#93c5fd;">选择派工日期:</span>
            <el-date-picker
              v-model="dispatchedDateRange"
              type="daterange"
              range-separator="至"
              start-placeholder="开始日期"
              end-placeholder="结束日期"
              format="YYYY-MM-DD"
              value-format="YYYY-MM-DD"
              @change="fetchDispatchedOrders"
            />
            <el-button type="primary" class="ml-10" @click="fetchDispatchedOrders">刷新记录</el-button>
          </div>

          <el-table :data="dispatchedOrders" border stripe style="width: 100%" v-loading="loading">
            <el-table-column prop="work_order_code" label="工单号" min-width="160" />
            <el-table-column prop="material_code" label="产品代码" min-width="130" />
            <el-table-column prop="process_name" label="工序" width="105" />
            <el-table-column prop="target_quantity" label="目标数量" width="95" align="center" />
            <el-table-column prop="created_at" label="派工时间" width="195" align="center">
              <template #default="{ row }">
                <span style="white-space: nowrap;">{{ row.created_at }}</span>
              </template>
            </el-table-column>
            <el-table-column label="已派发人员" min-width="260">
              <template #default="scope">
                <el-tag v-for="emp in scope.row.assignments" :key="emp.employee_id" size="small" type="success" class="mr-10 mb-5">
                  {{ getEmpName(emp) }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="状态" width="95" align="center">
              <template #default>
                <el-tag type="success">已派发</el-tag>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>
      </el-tabs>
    </el-card>

    <!-- 派工预览及调整弹窗 -->
    <el-dialog v-model="dialogVisible" title="人员分配预览与调整" width="640px" destroy-on-close>
      <div v-loading="matchLoading">
        <div class="mb-14" style="color:#93c5fd;">
          当前工单: <strong style="color:#00f0ff;">{{ currentWo?.work_order_code }}</strong> | 所需人数: <strong style="color:#4ade80;">{{ currentWo?.required_count }}</strong>
        </div>

        <el-transfer
          v-model="selectedEmployees"
          :data="allEmployees"
          :titles="['可用人员', '已派发人员']"
          filter-placeholder="请输入姓名"
          filterable
        >
          <template #default="{ option }">
            <el-tooltip :content="getAiReason(option.key)" placement="right" :disabled="!getAiReason(option.key)">
              <span>
                {{ option.label }}
                <el-tag size="small" type="success" v-if="getAiReason(option.key)">AI推荐</el-tag>
              </span>
            </el-tooltip>
          </template>
        </el-transfer>
      </div>

      <template #footer>
        <div class="dialog-footer flex-between">
          <div class="left-actions">
            <el-button type="info" plain @click="printDispatch">打印派工单</el-button>
            <el-button type="warning" plain @click="dingtalkPush">钉钉推送</el-button>
          </div>
          <div class="right-actions">
            <el-button @click="dialogVisible = false">取消</el-button>
            <el-button type="primary" @click="confirmDispatch" :disabled="matchLoading">确认派工</el-button>
          </div>
        </div>
      </template>
    </el-dialog>

    <!-- 可用人员池下钻详情弹窗 -->
    <el-dialog v-model="poolVisible" :title="`👷 可用人员池明细（${operatorScope.scope_label || '本车间'}，共 ${employeeDetails.length} 人）`" width="920px">
      <el-table :data="employeeDetails" border stripe height="440px" size="small">
        <el-table-column prop="employee_id" label="工号" width="105" />
        <el-table-column prop="name" label="姓名" width="85" />
        <el-table-column prop="workshop_code" label="所属车间" width="125" show-overflow-tooltip />
        <el-table-column prop="position_nature" label="岗位性质" width="88" align="center">
          <template #default="{ row }">
            <el-tag size="small" :type="row.position_nature === '关键' ? 'danger' : (row.position_nature === '一般工序' ? 'primary' : 'info')" effect="plain">
              {{ row.position_nature || '-' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="健康证" width="88" align="center">
          <template #default="{ row }">
            <el-tag size="small" :type="row.health_cert_status === '有效' ? 'success' : 'danger'">
              {{ row.health_cert_status || '无' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="上岗证" width="88" align="center">
          <template #default="{ row }">
            <el-tag size="small" :type="row.work_cert_status === '有效' ? 'success' : 'warning'">
              {{ row.work_cert_status || '无' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="技能矩阵" min-width="180">
          <template #default="{ row }">
            <el-tag v-for="s in (row.skills || []).slice(0, 4)" :key="s" size="small" class="mr-5 mb-5">{{ s }}</el-tag>
            <span v-if="!row.skills || row.skills.length === 0" style="color:#64748b;">-</span>
          </template>
        </el-table-column>
      </el-table>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import axios from 'axios'
import dayjs from 'dayjs'
import { useUserStore } from '@/store/user'
import AlertMarqueeBar from '@/components/cockpit/AlertMarqueeBar.vue'

const userStore = useUserStore()
const activeTab = ref('pending')
const loading = ref(false)
const poolVisible = ref(false)

const alerts = ref<any[]>([])

const TODAY_STR = dayjs().format('YYYY-MM-DD')
const MONTH_START = dayjs().startOf('month').format('YYYY-MM-DD')
const MONTH_END = dayjs().endOf('month').format('YYYY-MM-DD')
const pendingDate = ref(TODAY_STR)
const factoryFilter = ref('')
const selectedWorkshop = ref('')
const searchKeyword = ref('')
const factories = ref<string[]>([])
const matchingWoCode = ref('')
const batchMatching = ref(false)
const batchConfirming = ref(false)
const pendingTableRef = ref<any>(null)
const selectedPendingRows = ref<any[]>([])
const pendingOrders = ref<any[]>([])

const confirmableOrders = computed(() => {
  const source = selectedPendingRows.value.length > 0 ? selectedPendingRows.value : pendingOrders.value
  return source.filter((wo: any) => Array.isArray(wo.assignments) && wo.assignments.length > 0)
})

const handlePendingSelectionChange = (rows: any[]) => {
  selectedPendingRows.value = rows || []
}

const operatorScope = ref<{
  role: string
  operator_name: string
  is_all: boolean
  can_view_all: boolean
  allowed_workshops: string[]
  active_workshop: string
  scope_label: string
}>({
  role: '',
  operator_name: '',
  is_all: false,
  can_view_all: false,
  allowed_workshops: [],
  active_workshop: '',
  scope_label: '',
})
const dispatchedDateRange = ref<string[]>([MONTH_START, MONTH_END])
const dispatchedOrders = ref<any[]>([])

const dialogVisible = ref(false)
const matchLoading = ref(false)
const currentWo = ref<any>(null)
const selectedEmployees = ref<string[]>([])
const aiReasons = ref<Record<string, string>>({})

const empNameMap = ref<Record<string, string>>({})
const autoRefining = ref(false)
let pendingFetchSeq = 0
let refineAbortCtrl: AbortController | null = null

const employeeDetails = ref<any[]>([])
const allEmployees = ref<Array<{ key: string; label: string }>>([])

const getEmpName = (emp: any) => {
  if (!emp) return ''
  if (typeof emp === 'object') {
    if (emp.name) return emp.name
    if (emp.employee_name) return emp.employee_name
    const eid = String(emp.employee_id || '')
    return empNameMap.value[eid] || eid
  }
  const strId = String(emp)
  return empNameMap.value[strId] || strId
}

const loadAlerts = async () => {
  try {
    const res = await axios.get('/api/v1/cockpit/alerts', {
      params: {
        role: userStore.userInfo?.role || 'TEAM_LEADER',
        workshop_code: userStore.activeWorkshopCode || ''
      }
    })
    alerts.value = Array.isArray(res.data) ? res.data : (res.data?.alerts || [])
  } catch {
    alerts.value = []
  }
}

const loadOperatorScope = async () => {
  try {
    const res = await axios.get('/api/v1/prod/operator-scope', {
      params: { workshop_code: selectedWorkshop.value || '' }
    })
    operatorScope.value = {
      role: res.data.role || '',
      operator_name: res.data.operator_name || '',
      is_all: Boolean(res.data.is_all),
      can_view_all: Boolean(res.data.can_view_all),
      allowed_workshops: res.data.allowed_workshops || [],
      active_workshop: res.data.active_workshop || '',
      scope_label: res.data.scope_label || '',
    }
    if (!selectedWorkshop.value && operatorScope.value.allowed_workshops.length === 1) {
      selectedWorkshop.value = operatorScope.value.allowed_workshops[0]
    }
  } catch {
    // ignore
  }
}

const loadEmployees = async () => {
  try {
    const res = await axios.get('/api/v1/prod/workshop-employees', {
      params: { workshop_code: selectedWorkshop.value || '' }
    })
    if (Array.isArray(res.data)) {
      employeeDetails.value = res.data
      allEmployees.value = res.data.map((e: any) => ({
        key: String(e.employee_id),
        label: e.workshop_code ? `${e.name || e.employee_id} (${e.workshop_code})` : (e.name || String(e.employee_id))
      }))
      res.data.forEach((e: any) => {
        if (e.employee_id && e.name) {
          empNameMap.value[String(e.employee_id)] = e.name
        }
      })
    }
  } catch (e) {}
}

const handleWorkshopScopeChange = async () => {
  await Promise.all([loadOperatorScope(), loadEmployees(), fetchPendingOrders()])
}

const syncEmpNameMap = (orders: any[]) => {
  if (!Array.isArray(orders)) return
  orders.forEach((wo: any) => {
    (wo.assignments || []).forEach((a: any) => {
      const eid = String(a.employee_id || '')
      const name = a.name || a.employee_name
      if (eid && name) empNameMap.value[eid] = name
    })
  })
}

const fetchFactories = async () => {
  try {
    const res = await axios.get('/api/v1/data/factories')
    factories.value = res.data.factories || []
  } catch {
    factories.value = ['4040', '4041', '4042', '4043', '4046', '4047', '4048', '4110']
  }
}

const triggerBackgroundLlmRefine = async (seq: number) => {
  if (refineAbortCtrl) {
    refineAbortCtrl.abort()
    refineAbortCtrl = null
  }
  const candidates = pendingOrders.value
    .filter((wo: any) => {
      const asgns = wo.assignments || []
      if (asgns.length === 0) return true
      return asgns.some((a: any) => String(a.reason || '').includes('当日负载('))
    })
    .slice(0, 8)
    .map((wo: any) => wo.work_order_code)

  if (!candidates.length) {
    autoRefining.value = false
    return
  }

  const ctrl = new AbortController()
  refineAbortCtrl = ctrl
  autoRefining.value = true
  try {
    const res = await axios.post(
      '/api/v1/prod/work-orders/batch-ai-match',
      {
        work_order_codes: candidates,
        workshop_code: selectedWorkshop.value || '',
      },
      { signal: ctrl.signal }
    )
    if (seq !== pendingFetchSeq) return
    const amap = res.data.assignments_map || {}
    pendingOrders.value.forEach((wo: any) => {
      if (amap[wo.work_order_code]) {
        wo.assignments = amap[wo.work_order_code]
      }
    })
    syncEmpNameMap(pendingOrders.value)
  } catch (e: any) {
    // 切换车间取消旧请求或超时时静默保留合规预排结果，不打断用户
  } finally {
    if (seq === pendingFetchSeq) {
      autoRefining.value = false
    }
    if (refineAbortCtrl === ctrl) {
      refineAbortCtrl = null
    }
  }
}

const fetchPendingOrders = async () => {
  const seq = ++pendingFetchSeq
  if (refineAbortCtrl) {
    refineAbortCtrl.abort()
    refineAbortCtrl = null
  }
  autoRefining.value = false
  loading.value = true
  try {
    const params: Record<string, any> = { status: 'PENDING,UNASSIGNED' }
    if (pendingDate.value) params.date = pendingDate.value
    if (factoryFilter.value) params.factory_no = factoryFilter.value
    if (selectedWorkshop.value) params.workshop_code = selectedWorkshop.value
    if (searchKeyword.value.trim()) params.keyword = searchKeyword.value.trim()
    const res = await axios.get('/api/v1/prod/work-orders', { params })
    if (seq !== pendingFetchSeq) return
    pendingOrders.value = res.data
    syncEmpNameMap(res.data)
  } catch (error) {
    if (seq === pendingFetchSeq) {
      ElMessage.error('拉取待派工单失败')
    }
  } finally {
    if (seq === pendingFetchSeq) {
      loading.value = false
      // 表格秒开后，在后台静默对首屏待排工单发起大模型多候选人择优（无全表遮罩）
      void triggerBackgroundLlmRefine(seq)
    }
  }
}

const runBatchLlmSchedule = async () => {
  if (!pendingOrders.value.length) return
  if (refineAbortCtrl) {
    refineAbortCtrl.abort()
    refineAbortCtrl = null
  }
  autoRefining.value = false
  batchMatching.value = true
  try {
    const targetCodes = pendingOrders.value.slice(0, 60).map((w: any) => w.work_order_code)
    const res = await axios.post('/api/v1/prod/work-orders/batch-ai-match', {
      work_order_codes: targetCodes,
      workshop_code: selectedWorkshop.value || '',
    })
    const amap = res.data.assignments_map || {}
    pendingOrders.value.forEach((wo: any) => {
      if (amap[wo.work_order_code]) {
        wo.assignments = amap[wo.work_order_code]
      }
    })
    syncEmpNameMap(pendingOrders.value)
    ElMessage.success(res.data.message || `大模型已完成 ${targetCodes.length} 张工单的多候选人择优排班`)
  } catch (e: any) {
    ElMessage.error(e.response?.data?.detail || '大模型批量择优排班失败')
  } finally {
    batchMatching.value = false
  }
}

const runSingleAiMatch = async (wo: any) => {
  matchingWoCode.value = wo.work_order_code
  try {
    const res = await axios.post('/api/v1/prod/work-orders/' + encodeURIComponent(wo.work_order_code) + '/match', {
      workshop_code: selectedWorkshop.value || ''
    })
    wo.assignments = res.data.assignments || []
    syncEmpNameMap([wo])
    if (wo.assignments.length > 0) {
      ElMessage.success(`已为 ${wo.work_order_code} 生成 ${wo.assignments.length} 名 AI 推荐人选`)
    } else {
      ElMessage.warning('未找到匹配的持证候选人，请点击调配手动指定')
    }
  } catch {
    ElMessage.error('AI 推荐匹配失败')
  } finally {
    matchingWoCode.value = ''
  }
}

const fetchDispatchedOrders = async () => {
  loading.value = true
  try {
    const [start, end] = dispatchedDateRange.value || [MONTH_START, MONTH_END]
    let url = '/api/v1/prod/work-orders?status=ASSIGNED'
    if (start && end) url += '&start_date=' + start + '&end_date=' + end
    const res = await axios.get(url)
    dispatchedOrders.value = res.data
    syncEmpNameMap(res.data)
  } catch (error) {
    ElMessage.error('拉取已派工记录失败')
  } finally {
    loading.value = false
  }
}

const drillPendingToday = () => {
  activeTab.value = 'pending'
  pendingDate.value = TODAY_STR
  fetchPendingOrders()
}

const drillDispatchedToday = () => {
  activeTab.value = 'dispatched'
  dispatchedDateRange.value = [TODAY_STR, TODAY_STR]
  fetchDispatchedOrders()
}

const openPersonnelPool = async () => {
  if (employeeDetails.value.length === 0) {
    await loadEmployees()
  }
  poolVisible.value = true
}

const handleTabChange = (name: string) => {
  if (name === 'pending') fetchPendingOrders()
  else if (name === 'dispatched') fetchDispatchedOrders()
}

const quickConfirm = async (wo: any) => {
  if (!wo.assignments || wo.assignments.length === 0) {
    ElMessage.warning('该工单暂无系统推荐方案，请手动调配')
    return
  }
  const emps = wo.assignments.map((a: any) => a.employee_id)
  try {
    await axios.post('/api/v1/prod/work-orders/' + wo.work_order_code + '/confirm-dispatch', { employees: emps })
    ElMessage.success('一键派工成功！已同步至已派工记录。')
    await Promise.all([fetchPendingOrders(), fetchDispatchedOrders()])
  } catch (error) {
    ElMessage.error('确认派工失败')
  }
}

const batchConfirmCurrentPage = async () => {
  const source = selectedPendingRows.value.length > 0 ? selectedPendingRows.value : pendingOrders.value
  const targets = source.filter((wo: any) => Array.isArray(wo.assignments) && wo.assignments.length > 0)
  if (!targets.length) {
    ElMessage.warning('当前没有包含推荐人员的待派工单可确认')
    return
  }
  const skipped = source.length - targets.length
  const scopeDesc = selectedPendingRows.value.length > 0 ? `已勾选的 ${targets.length} 张` : `当前页全部 ${targets.length} 张`
  const skipHint = skipped > 0 ? `（将自动跳过 ${skipped} 张暂无推荐人选的工单）` : ''

  try {
    await ElMessageBox.confirm(
      `确定将${scopeDesc}待派工单按当前推荐人选批量确认派工吗？${skipHint}`,
      '批量一键确认派工',
      {
        confirmButtonText: `确认派工 (${targets.length}单)`,
        cancelButtonText: '取消',
        type: 'warning',
      }
    )
  } catch {
    return
  }

  if (refineAbortCtrl) {
    refineAbortCtrl.abort()
    refineAbortCtrl = null
  }
  autoRefining.value = false
  batchConfirming.value = true
  try {
    const items = targets.map((wo: any) => {
      const reasons: Record<string, string> = {}
      const employees: string[] = []
      ;(wo.assignments || []).forEach((a: any) => {
        if (a.employee_id) {
          employees.push(String(a.employee_id))
          if (a.reason) reasons[String(a.employee_id)] = a.reason
        }
      })
      return {
        work_order_code: wo.work_order_code,
        employees,
        reasons,
      }
    })
    const res = await axios.post('/api/v1/prod/work-orders/batch-confirm-dispatch', { items })
    ElMessage.success(res.data?.message || `已一键确认派工 ${targets.length} 张工单`)
    selectedPendingRows.value = []
    pendingTableRef.value?.clearSelection?.()
    await Promise.all([fetchPendingOrders(), fetchDispatchedOrders()])
  } catch (e: any) {
    ElMessage.error(e.response?.data?.detail || '批量确认派工失败')
  } finally {
    batchConfirming.value = false
  }
}

const openDispatchDialog = async (wo: any) => {
  currentWo.value = wo
  dialogVisible.value = true
  selectedEmployees.value = []
  aiReasons.value = {}
  if (wo.assignments && wo.assignments.length > 0) {
    wo.assignments.forEach((a: any) => {
      selectedEmployees.value.push(a.employee_id)
      aiReasons.value[a.employee_id] = a.reason
    })
  } else {
    matchLoading.value = true
    try {
      const res = await axios.post('/api/v1/prod/work-orders/' + wo.work_order_code + '/match', {
        workshop_code: selectedWorkshop.value || ''
      })
      const assignments = res.data.assignments || []
      assignments.forEach((a: any) => {
        selectedEmployees.value.push(a.employee_id)
        aiReasons.value[a.employee_id] = a.reason
      })
    } catch (error) {
      ElMessage.warning('智能匹配失败，请手动分配')
    } finally {
      matchLoading.value = false
    }
  }
}

const getAiReason = (empId: string) => aiReasons.value[empId] || ''

const confirmDispatch = async () => {
  if (selectedEmployees.value.length === 0) {
    ElMessage.warning('至少需要指派一名员工')
    return
  }
  try {
    await axios.post('/api/v1/prod/work-orders/' + currentWo.value.work_order_code + '/confirm-dispatch', {
      employees: selectedEmployees.value
    })
    ElMessage.success('派工成功！工单已流转。')
    dialogVisible.value = false
    await Promise.all([fetchPendingOrders(), fetchDispatchedOrders()])
  } catch (error) {
    ElMessage.error('确认派工失败')
  }
}

const printDispatch = () => {
  ElMessage.success('正在调用打印机...')
  setTimeout(() => window.print(), 500)
}

const dingtalkPush = async () => {
  if (selectedEmployees.value.length === 0) {
    ElMessage.warning('请先选择需要通知的员工')
    return
  }
  const woCode = currentWo.value?.work_order_code || ''
  const procName = currentWo.value?.process_name || '指定工序'
  try {
    const res = await axios.post('/api/v1/prod/dingtalk-push', {
      employee_ids: selectedEmployees.value,
      work_order_code: woCode,
      message: `【派工提醒】您已被分配至生产任务工单：${woCode}，工序：${procName}，请按时出勤开工。`
    })
    if (res.data.success) ElMessage.success(res.data.message || '钉钉派工通知已推送！')
    else ElMessage.warning(res.data.message || '钉钉推送未完全成功')
  } catch (error: any) {
    ElMessage.error(error.response?.data?.message || '钉钉推送失败')
  }
}

const getBaseOrderKey = (row: any) => {
  if (row?.order_code) return String(row.order_code).trim()
  const code = String(row?.work_order_code || '').trim()
  return code.replace(/-\d{4}$/, '')
}

const pendingOrderGroupMap = computed(() => {
  const map = new Map<string, number>()
  let idx = 0
  for (const row of pendingOrders.value) {
    const key = getBaseOrderKey(row)
    if (!map.has(key)) {
      map.set(key, idx % 2)
      idx++
    }
  }
  return map
})

const getPendingRowClassName = ({ row, rowIndex }: { row: any; rowIndex: number }) => {
  const key = getBaseOrderKey(row)
  const grp = pendingOrderGroupMap.value.get(key) ?? 0
  const classes = [grp === 0 ? 'order-group-a' : 'order-group-b']
  if (rowIndex > 0) {
    const prevKey = getBaseOrderKey(pendingOrders.value[rowIndex - 1])
    if (prevKey !== key) {
      classes.push('order-group-divider')
    }
  }
  return classes.join(' ')
}

onMounted(async () => {
  fetchFactories()
  await loadOperatorScope()
  loadAlerts()
  loadEmployees()
  fetchPendingOrders()
  fetchDispatchedOrders()
})
</script>

<style scoped>
.dispatch-page {
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.work-order-card {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
:deep(.work-order-card .el-card__body) {
  flex: 1;
  min-height: 0;
  overflow: auto;
}
.kpi-strip {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
}
.kpi-box {
  padding: 10px 16px;
  text-align: center;
  transition: all 0.2s;
}
.kpi-clickable {
  cursor: pointer;
}
.kpi-clickable:hover {
  border-color: #00f0ff !important;
  box-shadow: 0 0 16px rgba(0, 240, 255, 0.25) !important;
  transform: translateY(-1px);
}
.kpi-active {
  border-color: #00f0ff !important;
  background: rgba(0, 168, 255, 0.16) !important;
}
.kpi-lbl { font-size: 12px; color: #93c5fd; margin-bottom: 4px; }
.kpi-val { font-size: 22px; font-weight: 800; margin-bottom: 2px; }
.kpi-sub { font-size: 11px; color: #64748b; }

.mb-14 { margin-bottom: 10px; }
.mb-5 { margin-bottom: 5px; }
.mr-10 { margin-right: 10px; }
.mr-5 { margin-right: 5px; }
.ml-10 { margin-left: 10px; }
.filter-bar { display: flex; align-items: center; }
.flex-between { display: flex; justify-content: space-between; align-items: center; width: 100%; }

:deep(.el-table tr.order-group-a > td.el-table__cell) {
  background-color: rgba(12, 34, 72, 0.92) !important;
}
:deep(.el-table tr.order-group-b > td.el-table__cell) {
  background-color: rgba(20, 56, 98, 0.92) !important;
}
:deep(.el-table tr.order-group-a > td.el-table__cell:first-child) {
  box-shadow: inset 3px 0 0 #38bdf8;
}
:deep(.el-table tr.order-group-b > td.el-table__cell:first-child) {
  box-shadow: inset 3px 0 0 #f59e0b;
}
:deep(.el-table tr.order-group-divider > td.el-table__cell) {
  border-top: 2px solid rgba(56, 189, 248, 0.45) !important;
}
:deep(.el-table tr.order-group-a:hover > td.el-table__cell),
:deep(.el-table tr.order-group-b:hover > td.el-table__cell) {
  background-color: rgba(30, 82, 138, 0.96) !important;
}
</style>
