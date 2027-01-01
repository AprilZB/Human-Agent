<template>
  <div class="grading-container">
    <el-card shadow="hover" class="grading-card">
      <template #header>
        <div class="flex-between">
          <div class="header-left">
            <span class="page-title">员工日考评</span>
            <div class="legend-bar">
              <span class="legend-item">
                <span class="legend-badge badge-today">今</span> 当天 ({{ todayLabel }})
              </span>
              <span class="legend-item">
                <span class="legend-bar-indicator"></span> 本周 ({{ currentWeekRangeLabel }})
              </span>
              <span class="legend-item">
                <span class="legend-color-box bg-weekend"></span> 周末
              </span>
              <span class="legend-item">
                <span class="sched-pill sched-day">白</span> 白班
              </span>
              <span class="legend-item">
                <span class="sched-pill sched-night">夜</span> 夜班
              </span>
              <span class="legend-item">
                <span class="sched-pill sched-leave">假</span> 请假
              </span>
              <span class="legend-item">
                <span class="sched-pill sched-trip">差</span> 出差
              </span>
              <span class="legend-item">
                <span class="sched-pill sched-rest">休</span> 排休
              </span>
              <span class="legend-item">
                <span class="remark-dot-legend"></span> 说明
              </span>
            </div>
          </div>
          <div class="header-actions">
            <el-select
              v-if="workshopOptions.length > 1"
              v-model="selectedWorkshop"
              placeholder="全部车间"
              clearable
              size="small"
              class="mr-8"
              style="width: 118px;"
              @change="currentPage = 1"
            >
              <el-option v-for="ws in workshopOptions" :key="ws" :label="ws" :value="ws" />
            </el-select>
            <el-input
              v-model="searchKeyword"
              placeholder="姓名/工号"
              clearable
              size="small"
              class="mr-8"
              style="width: 105px;"
              @input="currentPage = 1"
            />
            <el-date-picker
              v-model="selectedMonth"
              type="month"
              placeholder="选择月份"
              value-format="YYYY-MM"
              size="small"
              @change="fetchData"
              class="mr-8"
              style="width: 118px;"
            />
            <el-button type="primary" size="small" @click="fetchData" class="mr-8">刷新</el-button>
            <el-button type="success" size="small" @click="openSubmitDialog" class="mr-8">提交月度考评</el-button>
            <el-badge :value="myPendingCount" :hidden="myPendingCount <= 0" class="mr-8">
              <el-button type="warning" size="small" @click="openApprovalDrawer">审批中心</el-button>
            </el-badge>
            <el-button type="warning" plain size="small" class="mr-8" @click="downloadTemplate">模板</el-button>
            <el-upload
              :action="'/api/v1/report/grading/import?month=' + selectedMonth"
              :show-file-list="false"
              :before-upload="beforeImport"
              :on-success="handleImportSuccess"
              :on-error="handleImportError"
              class="mr-8 inline-upload"
            >
              <el-button type="success" plain size="small">导入</el-button>
            </el-upload>
            <el-button type="info" plain size="small" @click="handleExport">导出</el-button>
          </div>
        </div>
      </template>

      <!-- 高性能原生表格（单屏自适应、吸顶表头、零跨行、毫秒级响应） -->
      <div class="table-scroll-wrap" v-loading="loading">
        <table class="native-grade-table">
          <thead>
            <tr>
              <th class="col-emp-id">工号</th>
              <th class="col-emp-name">姓名</th>
              <th
                v-for="col in dayColumns"
                :key="col.day"
                :class="col.thClass"
                :title="col.tooltip"
              >
                <div class="col-header-box">
                  <div class="header-day-num">{{ col.day }}</div>
                  <div class="header-weekday">
                    <span>{{ col.shortWeekday }}</span>
                    <span v-if="col.isToday" class="header-badge badge-today">今</span>
                    <span v-else-if="col.isHoliday" class="header-badge badge-holiday">休</span>
                  </div>
                </div>
              </th>
              <th class="col-monthly">月分</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="pagedEmployees.length === 0 && !loading">
              <td :colspan="dayColumns.length + 3" class="empty-row">暂无考评人员数据</td>
            </tr>
            <tr
              v-for="(row, rIdx) in pagedEmployees"
              :key="row.employee_id"
              :class="{ 'stripe-row': rIdx % 2 === 1 }"
            >
              <td class="col-emp-id" :title="row.workshop_code ? `${row.workshop_code} · ${row.employee_id}` : row.employee_id">
                {{ row.employee_id }}
              </td>
              <td class="col-emp-name" :title="row.workshop_code ? `${row.employee_name}（${row.workshop_code}）` : row.employee_name">
                {{ row.employee_name }}
              </td>
              <td
                v-for="col in dayColumns"
                :key="col.day"
                :class="[col.tdClass, row.batch_locked ? 'td-locked' : '']"
                :title="getCellTooltip(row, col)"
                @click="openEdit(row, col)"
              >
                <div class="grade-cell">
                  <span v-if="normalizeScore(row.grades[col.dateStr]) !== null" :class="getCellClass(row.grades[col.dateStr])">
                    {{ formatCellVal(row.grades[col.dateStr]) }}
                  </span>
                  <span
                    v-else-if="row.schedules && row.schedules[col.dateStr]"
                    :class="['sched-pill', `sched-${row.schedules[col.dateStr].kind}`]"
                  >
                    {{ row.schedules[col.dateStr].short }}
                  </span>
                  <span v-if="row.remarks && row.remarks[col.dateStr]" class="remark-dot"></span>
                </div>
              </td>
              <td class="col-monthly">
                <span :class="['score-pill', getMonthlyPillClass(row.monthly_score)]" :title="row.batch_locked ? `已提交审批(${row.batch_status})` : ''">
                  {{ row.monthly_score }}
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- 底部紧凑分页栏 -->
      <div class="pagination-bar">
        <span class="total-hint">
          共 <strong>{{ filteredEmployees.length }}</strong> 人
          <span v-if="selectedWorkshop">（{{ selectedWorkshop }}）</span>
          <span v-if="currentMonthLockedTip" class="lock-tip">🔒 {{ currentMonthLockedTip }}</span>
        </span>
        <el-pagination
          v-model:current-page="currentPage"
          v-model:page-size="pageSize"
          :page-sizes="[30, 50, 100, 200]"
          layout="sizes, prev, pager, next"
          :total="filteredEmployees.length"
          size="small"
          background
        />
      </div>
    </el-card>

    <!-- 快捷打分弹窗（加减分必填说明） -->
    <el-dialog title="快捷打分" v-model="dialogVisible" width="380px" center :append-to-body="true">
      <div style="text-align: center; margin-bottom: 12px;">
        <p style="font-size: 15px;">
          <strong>{{ currentRow?.employee_name }}</strong> ({{ currentRow?.employee_id }})
          <el-tag v-if="currentRow?.workshop_code" size="small" type="info" style="margin-left: 6px;">{{ currentRow.workshop_code }}</el-tag>
        </p>
        <p style="color: #909399; font-size: 13px; margin-top: 4px;" v-if="currentCol">
          {{ currentCol.dateStr }} ({{ currentCol.weekday }})
          <span v-if="currentCol.isToday" style="color: #409eff; font-weight: bold; margin-left: 6px;">[当天]</span>
          <span v-else-if="currentCol.holidayName" style="color: #f56c6c; font-weight: bold; margin-left: 6px;">[{{ currentCol.holidayName }}]</span>
        </p>
        <p v-if="currentScheduleInfo" style="color: #7dd3fc; font-size: 12px; margin-top: 4px;">
          排班: <strong>{{ currentScheduleInfo.shift }}</strong>
          <span v-if="currentScheduleInfo.punch" style="margin-left: 8px; color: #4ade80;">打卡: {{ currentScheduleInfo.punch }}</span>
          <span v-if="currentScheduleInfo.leave" style="margin-left: 8px; color: #fbbf24;">请假: {{ currentScheduleInfo.leave }}</span>
          <span v-if="currentScheduleInfo.trip" style="margin-left: 8px; color: #38bdf8;">出差: {{ currentScheduleInfo.trip }}</span>
        </p>
      </div>
      <div style="margin-bottom: 14px;">
        <div style="font-size: 12px; color: #fbbf24; margin-bottom: 5px;">
          * 加减分说明（选 ±2 / ±4 时必填，悬浮单元格可查看）：
        </div>
        <el-input
          v-model="gradeRemark"
          type="textarea"
          :rows="2"
          maxlength="200"
          show-word-limit
          placeholder="请输入加分或扣分具体事由（例如：主动支援产线、首检漏检等）"
        />
      </div>
      <div class="quick-grade-btns">
        <div class="btn-row">
          <el-button type="danger" @click="saveGrade(-4)">-4 (极差)</el-button>
          <el-button type="warning" @click="saveGrade(-2)">-2 (较差)</el-button>
        </div>
        <div class="btn-row">
          <el-button type="success" @click="saveGrade(2)">+2 (良好)</el-button>
          <el-button type="primary" @click="saveGrade(4)">+4 (优秀)</el-button>
        </div>
        <div class="btn-row">
          <el-button type="info" @click="saveGrade(0)">0 (一般·免说明)</el-button>
          <el-button plain type="info" @click="saveGrade(null)">清除评分</el-button>
        </div>
      </div>
    </el-dialog>

    <!-- 提交月度考评弹窗 -->
    <el-dialog title="一键提交月度考评汇总审批" v-model="submitDialogVisible" width="440px" :append-to-body="true">
      <el-form label-width="90px" size="small">
        <el-form-item label="考评月份">
          <el-date-picker
            v-model="submitForm.month"
            type="month"
            value-format="YYYY-MM"
            placeholder="默认上个月"
            style="width: 100%;"
          />
        </el-form-item>
        <el-form-item label="提交车间">
          <el-select v-model="submitForm.workshop_code" placeholder="请选择提交车间" style="width: 100%;">
            <el-option v-for="ws in workshopOptions" :key="ws" :label="ws" :value="ws" />
          </el-select>
        </el-form-item>
      </el-form>
      <div style="font-size: 12px; color: #94a3b8; line-height: 1.6; padding: 6px 10px; background: rgba(15, 45, 95, 0.45); border-radius: 4px;">
        说明：提交后将自动锁定该车间当月评分，并按「车间管理矩阵」审批线（直属主管 → 直属经理 → 部门负责人/总监，空节点自动跳过）逐级流转审批；终审通过后归档待回写 APHR 一线员工考核。
      </div>
      <template #footer>
        <el-button size="small" @click="submitDialogVisible = false">取消</el-button>
        <el-button type="primary" size="small" :loading="submittingBatch" @click="confirmSubmitBatch">确认提交审批</el-button>
      </template>
    </el-dialog>

    <!-- 月度考评审批中心抽屉 -->
    <el-drawer v-model="approvalDrawerVisible" title="月度考评汇总审批中心" size="68%" :append-to-body="true">
      <div class="drawer-toolbar">
        <el-radio-group v-model="batchFilterMode" size="small" @change="loadBatches">
          <el-radio-button value="pending">待我审批 ({{ myPendingCount }})</el-radio-button>
          <el-radio-button value="all">全部记录</el-radio-button>
        </el-radio-group>
        <el-button size="small" type="primary" plain @click="loadBatches">刷新</el-button>
      </div>

      <el-table :data="batchList" size="small" border stripe v-loading="batchesLoading" style="width: 100%; margin-top: 10px;">
        <el-table-column prop="grade_month" label="月份" width="88" align="center" />
        <el-table-column prop="workshop_code" label="车间" width="110" show-overflow-tooltip />
        <el-table-column prop="employee_count" label="人数" width="60" align="center" />
        <el-table-column prop="avg_score" label="均分" width="64" align="center" />
        <el-table-column prop="submitted_by_name" label="提交人" width="80" show-overflow-tooltip />
        <el-table-column prop="submitted_at" label="提交时间" width="132" />
        <el-table-column label="当前状态" width="120" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.status === 'PENDING'" type="warning" size="small">待审({{ row.current_approver_name }})</el-tag>
            <el-tag v-else-if="row.status === 'APPROVED'" type="success" size="small">已通过·待入APHR</el-tag>
            <el-tag v-else type="danger" size="small">已驳回</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="150" align="center" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link size="small" @click="viewBatchDetail(row.id)">明细/审批</el-button>
          </template>
        </el-table-column>
      </el-table>

      <!-- 批次明细与审批操作区 -->
      <div v-if="activeBatchDetail" class="batch-detail-box">
        <div class="detail-head">
          <div>
            <strong>【{{ activeBatchDetail.batch.workshop_code }}】{{ activeBatchDetail.batch.grade_month }} 考评汇总明细</strong>
            <span style="margin-left: 10px; font-size: 12px; color: #94a3b8;">
              共 {{ activeBatchDetail.batch.employee_count }} 人 · 均分 {{ activeBatchDetail.batch.avg_score }}
            </span>
          </div>
          <div v-if="activeBatchDetail.batch.can_approve" style="display: flex; gap: 8px;">
            <el-button type="success" size="small" :loading="approvingAction" @click="handleApproveBatch(activeBatchDetail.batch.id)">一键通过</el-button>
            <el-button type="danger" plain size="small" :loading="approvingAction" @click="handleRejectBatch(activeBatchDetail.batch.id)">驳回修改</el-button>
          </div>
        </div>

        <div class="chain-strip" v-if="activeBatchDetail.batch.approval_chain?.length">
          <span>审批线：</span>
          <span v-for="(node, idx) in activeBatchDetail.batch.approval_chain" :key="idx" class="chain-node">
            <el-tag
              size="small"
              :type="activeBatchDetail.batch.status === 'APPROVED' || node.step < activeBatchDetail.batch.current_step ? 'success' : (node.step === activeBatchDetail.batch.current_step && activeBatchDetail.batch.status === 'PENDING' ? 'warning' : 'info')"
            >
              {{ node.level_label }}：{{ node.approver_name }}
            </el-tag>
            <span v-if="idx < activeBatchDetail.batch.approval_chain.length - 1" style="margin: 0 4px;">→</span>
          </span>
        </div>

        <el-table :data="activeBatchDetail.items" size="small" border stripe max-height="300" style="margin-top: 8px;">
          <el-table-column prop="employee_id" label="工号" width="100" />
          <el-table-column prop="employee_name" label="姓名" width="85" />
          <el-table-column prop="total_delta" label="加减分合计" width="90" align="center" />
          <el-table-column prop="monthly_score" label="月度汇总分" width="90" align="center">
            <template #default="{ row }">
              <strong style="color: #00f0ff;">{{ row.monthly_score }}</strong>
            </template>
          </el-table-column>
          <el-table-column label="加减分说明摘要" min-width="260" show-overflow-tooltip>
            <template #default="{ row }">
              <span v-if="row.details && row.details.length">
                {{ row.details.map((d: any) => `${d.date}(${d.score > 0 ? '+' : ''}${d.score}:${d.remark || '无'})`).join('；') }}
              </span>
              <span v-else style="color: #64748b;">无加减分</span>
            </template>
          </el-table-column>
        </el-table>
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, computed } from 'vue'
import axios from 'axios'
import dayjs from 'dayjs'
import { ElMessage, ElMessageBox, ElLoading } from 'element-plus'
import { useUserStore } from '@/store/user'

interface DayColumnMeta {
  day: number
  dateStr: string
  weekday: string
  shortWeekday: string
  isToday: boolean
  isWeekend: boolean
  isHoliday: boolean
  holidayName: string
  isCurrentWeek: boolean
  tooltip: string
  thClass: string
  tdClass: string
}

const selectedMonth = ref(dayjs().format('YYYY-MM'))
const selectedWorkshop = ref('')
const searchKeyword = ref('')
const currentPage = ref(1)
const pageSize = ref(50)

const employees = ref<any[]>([])
const loading = ref(false)

const dialogVisible = ref(false)
const currentRow = ref<any>(null)
const currentCol = ref<DayColumnMeta | null>(null)
const gradeRemark = ref('')

// 月度审批状态
const myPendingCount = ref(0)
const submitDialogVisible = ref(false)
const submittingBatch = ref(false)
const submitForm = ref({
  month: dayjs().subtract(1, 'month').format('YYYY-MM'),
  workshop_code: '',
})
const approvalDrawerVisible = ref(false)
const batchFilterMode = ref<'pending' | 'all'>('pending')
const batchesLoading = ref(false)
const batchList = ref<any[]>([])
const activeBatchDetail = ref<any>(null)
const approvingAction = ref(false)

const weekDays = ['周日', '周一', '周二', '周三', '周四', '周五', '周六']
const shortWeekDays = ['日', '一', '二', '三', '四', '五', '六']

const holidays: Record<string, string> = {
  '2026-01-01': '元旦',
  '2026-02-16': '除夕',
  '2026-02-17': '春节',
  '2026-02-18': '春节',
  '2026-02-19': '春节',
  '2026-02-20': '春节',
  '2026-02-21': '春节',
  '2026-02-22': '春节',
  '2026-04-05': '清明节',
  '2026-05-01': '劳动节',
  '2026-05-02': '劳动节',
  '2026-05-03': '劳动节',
  '2026-06-19': '端午节',
  '2026-09-25': '中秋节',
  '2026-09-26': '中秋假',
  '2026-09-27': '中秋假',
  '2026-10-01': '国庆节',
  '2026-10-02': '国庆假',
  '2026-10-03': '国庆假',
  '2026-10-04': '国庆假',
  '2026-10-05': '国庆假',
  '2026-10-06': '国庆假',
  '2026-10-07': '国庆假',
}

const todayDay = computed(() => {
  if (!selectedMonth.value) return -1
  const now = new Date()
  const realYearMonth = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`
  return selectedMonth.value === realYearMonth ? now.getDate() : -1
})

const currentWeekDays = computed(() => {
  const targetDay = todayDay.value
  if (targetDay <= 0 || !selectedMonth.value) return new Set<number>()
  const [year, month] = selectedMonth.value.split('-').map(Number)
  const targetDate = new Date(year, month - 1, targetDay)
  const diffToMonday = (targetDate.getDay() + 6) % 7
  const mondayDate = new Date(year, month - 1, targetDay - diffToMonday)

  const weekSet = new Set<number>()
  for (let i = 0; i < 7; i++) {
    const d = new Date(mondayDate.getFullYear(), mondayDate.getMonth(), mondayDate.getDate() + i)
    if (d.getFullYear() === year && d.getMonth() === month - 1) {
      weekSet.add(d.getDate())
    }
  }
  return weekSet
})

const todayLabel = computed(() => (todayDay.value > 0 ? `${todayDay.value}日` : '无'))

const currentWeekRangeLabel = computed(() => {
  if (currentWeekDays.value.size === 0) return '无'
  const days = Array.from(currentWeekDays.value).sort((a, b) => a - b)
  return `${days[0]}日 ~ ${days[days.length - 1]}日`
})

const dayColumns = computed<DayColumnMeta[]>(() => {
  if (!selectedMonth.value) return []
  const [year, month] = selectedMonth.value.split('-').map(Number)
  const totalDays = new Date(year, month, 0).getDate()
  const tDay = todayDay.value
  const weekSet = currentWeekDays.value

  const cols: DayColumnMeta[] = []
  for (let day = 1; day <= totalDays; day++) {
    const dateStr = `${selectedMonth.value}-${String(day).padStart(2, '0')}`
    const dow = new Date(year, month - 1, day).getDay()
    const isToday = day === tDay
    const isWeekend = dow === 0 || dow === 6
    const holidayName = holidays[dateStr] || ''
    const isHoliday = !!holidayName
    const isCurrentWeek = weekSet.has(day)

    const thCls = ['col-day-th']
    const tdCls = ['col-day-td']
    if (isToday) {
      thCls.push('th-today')
      tdCls.push('td-today')
    } else if (isHoliday) {
      thCls.push('th-holiday')
      tdCls.push('td-holiday')
    } else if (isWeekend) {
      thCls.push('th-weekend')
      tdCls.push('td-weekend')
    }
    if (isCurrentWeek) {
      thCls.push('th-current-week')
      tdCls.push('td-current-week')
    }

    let tooltip = `${dateStr} (${weekDays[dow]})`
    if (isToday) tooltip += '【当天】'
    if (holidayName) tooltip += `【${holidayName}】`
    else if (isWeekend) tooltip += '【周末】'

    cols.push({
      day,
      dateStr,
      weekday: weekDays[dow],
      shortWeekday: shortWeekDays[dow],
      isToday,
      isWeekend,
      isHoliday,
      holidayName,
      isCurrentWeek,
      tooltip,
      thClass: thCls.join(' '),
      tdClass: tdCls.join(' '),
    })
  }
  return cols
})

const workshopOptions = computed(() => {
  const set = new Set<string>()
  for (const e of employees.value) {
    if (e.workshop_code) set.add(e.workshop_code)
  }
  return Array.from(set).sort()
})

const filteredEmployees = computed(() => {
  const ws = selectedWorkshop.value
  const kw = searchKeyword.value.trim().toLowerCase()
  if (!ws && !kw) return employees.value
  return employees.value.filter((e) => {
    if (ws && e.workshop_code !== ws) return false
    if (kw) {
      const idMatch = String(e.employee_id || '').toLowerCase().includes(kw)
      const nameMatch = String(e.employee_name || '').toLowerCase().includes(kw)
      if (!idMatch && !nameMatch) return false
    }
    return true
  })
})

const pagedEmployees = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value
  return filteredEmployees.value.slice(start, start + pageSize.value)
})

const currentMonthLockedTip = computed(() => {
  const lockedWs = Array.from(new Set(filteredEmployees.value.filter((e) => e.batch_locked).map((e) => e.workshop_code)))
  if (!lockedWs.length) return ''
  return `${lockedWs.slice(0, 3).join('、')}${lockedWs.length > 3 ? '等' : ''} ${selectedMonth.value} 已提交审批锁定`
})

const normalizeScore = (val: any): number | null => {
  if (val === undefined || val === null || val === '' || val === '休') return null
  const num = Number(val)
  if (Number.isNaN(num)) return null
  return num >= 50 ? num - 86 : num
}

const formatCellVal = (val: any) => {
  const n = normalizeScore(val)
  return n === null ? '' : n
}

const getCellClass = (val: any) => {
  const n = normalizeScore(val)
  if (n === null) return 'color-muted'
  if (n === 4) return 'color-primary fw-bold'
  if (n === 2) return 'color-success fw-bold'
  if (n === 0) return 'color-info'
  if (n === -2) return 'color-warning fw-bold'
  if (n === -4) return 'color-danger fw-bold'
  return 'color-info'
}

const currentScheduleInfo = computed(() => {
  if (!currentRow.value || !currentCol.value) return null
  return currentRow.value.schedules?.[currentCol.value.dateStr] || null
})

const getCellTooltip = (row: any, col: DayColumnMeta) => {
  const val = formatCellVal(row.grades[col.dateStr])
  const valLabel = val === '' ? '未评分' : val
  const remark = row.remarks?.[col.dateStr]
  const sched = row.schedules?.[col.dateStr]
  const parts = [`${row.employee_name} ${col.dateStr}｜分值: ${valLabel}`]
  if (sched) {
    let sLine = `排班: ${sched.shift}`
    if (sched.punch) sLine += `｜打卡: ${sched.punch}`
    if (sched.leave) sLine += `｜请假: ${sched.leave}`
    if (sched.trip) sLine += `｜出差: ${sched.trip}`
    parts.push(sLine)
  }
  if (remark) parts.push(`说明: ${remark}`)
  return parts.join('\n')
}

const getMonthlyPillClass = (score: number) => {
  if (score >= 100) return 'pill-primary'
  if (score >= 80) return 'pill-success'
  return 'pill-danger'
}

const fetchData = async () => {
  loading.value = true
  const userStore = useUserStore()
  try {
    let url = '/api/v1/report/grading?month=' + selectedMonth.value
    if (userStore.userInfo?.employee_id) {
      url += '&team_leader_id=' + encodeURIComponent(userStore.userInfo.employee_id)
    }
    const res = await axios.get(url)
    const rows = Array.isArray(res.data) ? res.data : []
    for (const r of rows) {
      if (!r.grades) r.grades = {}
      if (!r.remarks) r.remarks = {}
      if (typeof r.monthly_score !== 'number') {
        let total = 0
        for (const v of Object.values(r.grades)) {
          const n = normalizeScore(v)
          if (n !== null) total += n
        }
        r.monthly_score = 80 + total
      }
    }
    employees.value = rows
    currentPage.value = 1
  } catch (e) {
    ElMessage.error('获取评分数据失败')
  } finally {
    loading.value = false
  }
}

const fetchPendingCount = async () => {
  try {
    const res = await axios.get('/api/v1/report/grading/batches?only_my_pending=1')
    myPendingCount.value = res.data?.my_pending_count || 0
  } catch {
    // ignore
  }
}

let importLoadingInstance: any = null

const beforeImport = () => {
  importLoadingInstance = ElLoading.service({
    lock: true,
    text: '正在读取考评文档并导入中，请稍候...',
    background: 'rgba(0, 0, 0, 0.7)',
  })
  return true
}

const handleImportSuccess = (res: any) => {
  if (importLoadingInstance) importLoadingInstance.close()
  if (res.error) {
    ElMessage.error(res.error)
  } else {
    ElMessageBox.alert(
      `文档读取考评数: ${res.total_read || 0}<br/>` +
      `成功导入数: <span style="color: green">${res.success || 0}</span><br/>` +
      `失败数量: <span style="color: red">${res.fail || 0}</span>`,
      '考评导入结果',
      { dangerouslyUseHTMLString: true, type: res.fail > 0 ? 'warning' : 'success' }
    ).finally(() => fetchData())
  }
}

const handleImportError = (err: any) => {
  if (importLoadingInstance) importLoadingInstance.close()
  ElMessage.error(typeof err === 'string' ? err : '导入失败')
}

const downloadTemplate = () => {
  window.open('/api/v1/report/grading/template?month=' + selectedMonth.value)
}

const handleExport = () => {
  window.open('/api/v1/report/grading/export?month=' + selectedMonth.value)
}

const openEdit = (row: any, col: DayColumnMeta) => {
  if (row.batch_locked) {
    ElMessage.warning(`【${row.workshop_code}】${selectedMonth.value} 考评已提交审批锁定，不可修改`)
    return
  }
  currentRow.value = row
  currentCol.value = col
  gradeRemark.value = row.remarks?.[col.dateStr] || ''
  dialogVisible.value = true
}

const saveGrade = async (deltaScore: number | null) => {
  const row = currentRow.value
  const col = currentCol.value
  if (!row || !col) return

  const remarkText = gradeRemark.value.trim()
  if (deltaScore !== null && deltaScore !== 0 && !remarkText) {
    ElMessage.warning('有加分或扣分时，必须填写加减分说明！')
    return
  }

  const dateStr = col.dateStr
  if (!row.grades) row.grades = {}
  if (!row.remarks) row.remarks = {}

  const hadPrev = Object.prototype.hasOwnProperty.call(row.grades, dateStr)
  const prevRaw = row.grades[dateStr]
  const prevRemark = row.remarks[dateStr]
  const prevNum = normalizeScore(prevRaw) ?? 0
  const prevMonthly = row.monthly_score
  const nextNum = deltaScore === null ? 0 : deltaScore

  // 乐观更新
  if (deltaScore === null) {
    delete row.grades[dateStr]
    delete row.remarks[dateStr]
  } else {
    row.grades[dateStr] = deltaScore
    if (remarkText) row.remarks[dateStr] = remarkText
    else delete row.remarks[dateStr]
  }
  row.monthly_score = prevMonthly - prevNum + nextNum
  dialogVisible.value = false

  try {
    if (deltaScore === null) {
      await axios.delete('/api/v1/report/grading', {
        params: { employee_id: row.employee_id, grade_date: dateStr },
      })
      ElMessage.success({ message: '已清除当日评分', duration: 1200 })
    } else {
      await axios.post('/api/v1/report/grading', {
        employee_id: row.employee_id,
        grade_date: dateStr,
        score: deltaScore,
        remark: remarkText,
      })
      ElMessage.success({ message: '打分成功', duration: 1200 })
    }
  } catch (e: any) {
    if (hadPrev) row.grades[dateStr] = prevRaw
    else delete row.grades[dateStr]
    if (prevRemark !== undefined) row.remarks[dateStr] = prevRemark
    else delete row.remarks[dateStr]
    row.monthly_score = prevMonthly
    ElMessage.error(e?.response?.data?.error || '打分失败')
  }
}

// ===== 月度考评汇总提交 & 审批中心 =====
const openSubmitDialog = () => {
  submitForm.value.month = selectedMonth.value || dayjs().subtract(1, 'month').format('YYYY-MM')
  submitForm.value.workshop_code = selectedWorkshop.value || workshopOptions.value[0] || ''
  submitDialogVisible.value = true
}

const confirmSubmitBatch = async () => {
  if (!submitForm.value.month || !submitForm.value.workshop_code) {
    ElMessage.warning('请选择考评月份与车间')
    return
  }
  submittingBatch.value = true
  try {
    const res = await axios.post('/api/v1/report/grading/batches/submit', submitForm.value)
    ElMessage.success(res.data?.message || '提交成功')
    submitDialogVisible.value = false
    fetchData()
    fetchPendingCount()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '提交失败')
  } finally {
    submittingBatch.value = false
  }
}

const openApprovalDrawer = () => {
  approvalDrawerVisible.value = true
  activeBatchDetail.value = null
  loadBatches()
}

const loadBatches = async () => {
  batchesLoading.value = true
  try {
    const url = batchFilterMode.value === 'pending'
      ? '/api/v1/report/grading/batches?only_my_pending=1'
      : '/api/v1/report/grading/batches'
    const res = await axios.get(url)
    batchList.value = res.data?.items || []
    myPendingCount.value = res.data?.my_pending_count ?? myPendingCount.value
  } catch {
    ElMessage.error('加载审批列表失败')
  } finally {
    batchesLoading.value = false
  }
}

const viewBatchDetail = async (batchId: number) => {
  try {
    const res = await axios.get(`/api/v1/report/grading/batches/${batchId}`)
    activeBatchDetail.value = res.data
  } catch {
    ElMessage.error('获取审批明细失败')
  }
}

const handleApproveBatch = async (batchId: number) => {
  approvingAction.value = true
  try {
    const res = await axios.post(`/api/v1/report/grading/batches/${batchId}/approve`, { comment: '同意' })
    ElMessage.success(res.data?.message || '审批通过')
    await loadBatches()
    await viewBatchDetail(batchId)
    fetchData()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '审批失败')
  } finally {
    approvingAction.value = false
  }
}

const handleRejectBatch = async (batchId: number) => {
  try {
    const { value: reason } = await ElMessageBox.prompt('请输入驳回原因（驳回后该车间可修改重提）：', '驳回考评汇总', {
      confirmButtonText: '确认驳回',
      cancelButtonText: '取消',
      inputValidator: (v) => (v && v.trim() ? true : '驳回原因不能为空'),
    })
    approvingAction.value = true
    const res = await axios.post(`/api/v1/report/grading/batches/${batchId}/reject`, { reason })
    ElMessage.success(res.data?.message || '已驳回')
    await loadBatches()
    await viewBatchDetail(batchId)
    fetchData()
  } catch (e: any) {
    if (e !== 'cancel') {
      ElMessage.error(e?.response?.data?.error || '驳回失败')
    }
  } finally {
    approvingAction.value = false
  }
}

onMounted(() => {
  fetchData()
  fetchPendingCount()
})
</script>

<style scoped>
.flex-between {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  flex-wrap: nowrap;
}
.header-left {
  display: flex;
  align-items: center;
  flex-wrap: nowrap;
  gap: 10px;
  min-width: 0;
  flex-shrink: 0;
}
.page-title {
  font-weight: bold;
  font-size: 15px;
  font-style: italic;
  color: #00f0ff;
  white-space: nowrap;
}
.header-actions {
  display: flex;
  align-items: center;
  flex-wrap: nowrap;
  flex-shrink: 0;
}
.inline-upload {
  display: inline-flex;
  vertical-align: middle;
}
.mr-8 {
  margin-right: 6px;
}

/* Legend Bar */
.legend-bar {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  padding: 3px 8px;
  background-color: rgba(8, 28, 66, 0.85);
  border: 1px solid #1e4b94;
  border-radius: 4px;
  font-size: 11px;
  color: #cbd5e1;
  white-space: nowrap;
}
.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  white-space: nowrap;
}
.legend-badge {
  display: inline-block;
  font-size: 10px;
  line-height: 1;
  padding: 2px 4px;
  border-radius: 3px;
  font-weight: bold;
}
.legend-bar-indicator {
  display: inline-block;
  width: 12px;
  height: 4px;
  background-color: #00f0ff;
  border-radius: 2px;
}
.legend-color-box {
  display: inline-block;
  width: 10px;
  height: 10px;
  border-radius: 2px;
}
.bg-weekend {
  background-color: rgba(245, 158, 11, 0.28);
  border: 1px solid #f59e0b;
}
.remark-dot-legend {
  display: inline-block;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background-color: #fbbf24;
}

/* Native High-Speed Table */
.table-scroll-wrap {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  position: relative;
}

.native-grade-table {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  table-layout: fixed;
  font-size: 11.5px;
  color: #e2e8f0;
  background-color: #041b47;
}

.native-grade-table thead th {
  position: sticky;
  top: 0;
  z-index: 5;
  background-color: #072863;
  border-right: 1px solid #1a3f7e;
  border-bottom: 1px solid #1a3f7e;
  padding: 3px 1px;
  text-align: center;
  font-weight: 600;
  color: #cbd5e1;
  white-space: nowrap;
  user-select: none;
}

.native-grade-table tbody td {
  border-right: 1px solid #13356d;
  border-bottom: 1px solid #13356d;
  padding: 2px 1px;
  text-align: center;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.native-grade-table tbody tr.stripe-row td {
  background-color: rgba(12, 42, 96, 0.42);
}

.native-grade-table tbody tr:hover td {
  background-color: rgba(0, 168, 255, 0.14);
}

.col-emp-id {
  width: 78px;
  text-align: left !important;
  padding-left: 6px !important;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}

.col-emp-name {
  width: 58px;
  text-align: left !important;
  padding-left: 5px !important;
}

.col-monthly {
  width: 56px;
}

.empty-row {
  padding: 32px 0 !important;
  color: #94a3b8;
  font-size: 13px;
}

.col-header-box {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  line-height: 1.15;
  cursor: default;
  padding: 2px 0;
  width: 100%;
}
.header-day-num {
  font-size: 12.5px;
  font-weight: 700;
  line-height: 1.1;
  color: #e2e8f0;
}
.header-weekday {
  font-size: 10px;
  line-height: 1.1;
  margin-top: 2px;
  color: #93c5fd;
  display: inline-flex;
  align-items: center;
  gap: 1px;
}
.header-badge {
  font-size: 9px;
  line-height: 11px;
  height: 11px;
  padding: 0 2px;
  border-radius: 2px;
  font-weight: bold;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  box-sizing: border-box;
  white-space: nowrap;
}
.badge-today {
  background-color: #03091a;
  color: #00f0ff;
  border: 1px solid #00f0ff;
}
.badge-holiday {
  background-color: #ef4444;
  color: #ffffff;
}

.native-grade-table thead th.th-today {
  background: linear-gradient(180deg, #0088ff, #0055aa) !important;
  color: #ffffff !important;
  border-bottom: 2px solid #00f0ff !important;
}
.native-grade-table thead th.th-today .header-day-num {
  color: #ffffff !important;
  font-weight: 800;
  font-size: 13.5px;
}
.native-grade-table thead th.th-today .header-weekday {
  color: #e0f2fe !important;
  font-weight: 600;
}

.native-grade-table thead th.th-current-week {
  border-top: 3px solid #00f0ff !important;
}
.native-grade-table thead th.th-current-week:not(.th-today):not(.th-holiday):not(.th-weekend) {
  background-color: #0b3c7e !important;
}
.native-grade-table thead th.th-current-week:not(.th-today):not(.th-holiday):not(.th-weekend) .header-weekday {
  color: #00f0ff !important;
  font-weight: 600;
}

.native-grade-table thead th.th-holiday:not(.th-today) {
  background-color: #4c1d24 !important;
}
.native-grade-table thead th.th-holiday:not(.th-today) .header-day-num,
.native-grade-table thead th.th-holiday:not(.th-today) .header-weekday {
  color: #fca5a5 !important;
  font-weight: 700;
}

.native-grade-table thead th.th-weekend:not(.th-today):not(.th-holiday) {
  background-color: #423015 !important;
}
.native-grade-table thead th.th-weekend:not(.th-today):not(.th-holiday) .header-day-num,
.native-grade-table thead th.th-weekend:not(.th-today):not(.th-holiday) .header-weekday {
  color: #fcd34d !important;
  font-weight: 700;
}

.native-grade-table tbody td.td-today {
  background-color: rgba(0, 168, 255, 0.16) !important;
  border-left: 1px solid #00d4ff;
  border-right: 1px solid #00d4ff;
}
.native-grade-table tbody td.td-today .grade-cell {
  font-weight: 700;
}
.native-grade-table tbody td.td-current-week:not(.td-today):not(.td-holiday):not(.td-weekend) {
  background-color: rgba(14, 42, 92, 0.45);
}
.native-grade-table tbody td.td-holiday:not(.td-today) {
  background-color: rgba(127, 29, 29, 0.26);
}
.native-grade-table tbody td.td-weekend:not(.td-today):not(.td-holiday) {
  background-color: rgba(120, 53, 15, 0.22);
}
.native-grade-table tbody td.td-locked .grade-cell {
  cursor: not-allowed;
  opacity: 0.82;
}

.grade-cell {
  position: relative;
  cursor: pointer;
  padding: 4px 0;
  border-radius: 3px;
  line-height: 1.25;
}
.grade-cell:hover {
  background-color: rgba(0, 212, 255, 0.28);
}
.remark-dot {
  position: absolute;
  top: 2px;
  right: 2px;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background-color: #fbbf24;
}

.score-pill {
  display: inline-block;
  min-width: 36px;
  padding: 1px 5px;
  border-radius: 4px;
  font-weight: 700;
  font-size: 11.5px;
  line-height: 1.4;
  text-align: center;
}
.pill-primary { background-color: #0284c7; color: #ffffff; }
.pill-success { background-color: #16a34a; color: #ffffff; }
.pill-danger { background-color: #dc2626; color: #ffffff; }

.color-danger { color: #f87171; }
.color-warning { color: #fbbf24; }
.color-success { color: #4ade80; }
.color-primary { color: #00f0ff; }
.color-info { color: #cbd5e1; }
.color-muted { color: #64748b; }
.fw-bold { font-weight: bold; }

.quick-grade-btns {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.btn-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}
.quick-grade-btns .el-button {
  margin-left: 0;
  width: 100%;
}

.pagination-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 6px 12px;
  border-top: 1px solid #1a3f7e;
  background-color: rgba(4, 27, 71, 0.92);
  flex-shrink: 0;
}
.total-hint {
  font-size: 12px;
  color: #93c5fd;
  white-space: nowrap;
}
.total-hint strong {
  color: #00f0ff;
}
.lock-tip {
  margin-left: 12px;
  color: #fbbf24;
  font-weight: 600;
}

.drawer-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.batch-detail-box {
  margin-top: 16px;
  padding: 12px;
  border: 1px solid #1e4b94;
  border-radius: 6px;
  background: rgba(6, 26, 66, 0.55);
}
.detail-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
}
.chain-strip {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
  font-size: 12px;
  color: #cbd5e1;
  margin-bottom: 6px;
}

.grading-container {
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.grading-card {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
:deep(.grading-card .el-card__header) {
  padding: 8px 14px;
}
:deep(.grading-card .el-card__body) {
  flex: 1;
  min-height: 0;
  padding: 0;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
.sched-pill {
  display: inline-block;
  font-size: 11px;
  line-height: 16px;
  padding: 0 3px;
  border-radius: 3px;
  font-weight: 500;
  white-space: nowrap;
}
.sched-day { color: #7dd3fc; background: rgba(56, 189, 248, 0.14); }
.sched-night { color: #c084fc; background: rgba(168, 85, 247, 0.18); }
.sched-leave { color: #fbbf24; background: rgba(251, 191, 36, 0.18); }
.sched-trip { color: #22d3ee; background: rgba(34, 211, 238, 0.18); }
.sched-rest { color: #94a3b8; background: rgba(148, 163, 184, 0.12); }
</style>
