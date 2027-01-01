<template>
  <div class="report-container flex-col-container">
    <el-card shadow="hover" class="flex-col-card cyber-panel">
      <template #header>
        <div class="filter-bar">
          <span class="panel-title-tag">// 考勤假勤与盖雅加班管理</span>
          <el-date-picker
            v-model="dateRange"
            type="daterange"
            range-separator="至"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            value-format="YYYY-MM-DD"
            size="small"
            style="width: 235px; flex-shrink: 0;"
            @change="fetchData"
          />
          <el-input
            v-model="workshopFilter"
            size="small"
            clearable
            placeholder="车间 / 盖雅组织"
            style="width: 145px; flex-shrink: 0;"
            @keyup.enter="fetchData"
            @clear="fetchData"
          />
          <el-input
            v-model="keyword"
            size="small"
            clearable
            placeholder="工号 / 姓名 / 班次"
            style="width: 155px; flex-shrink: 0;"
            @keyup.enter="fetchData"
            @clear="fetchData"
          />
          <el-button type="primary" size="small" @click="fetchData">查询</el-button>

          <div class="filter-actions">
            <el-button type="success" size="small" @click="openPunchImportDialog">
              打卡核算一键导入盖雅
            </el-button>
            <el-button type="primary" plain size="small" @click="openBatchSubmitDialog()">
              {{ selectedRows.length > 0 ? `手工提报 (${selectedRows.length}人)` : '手工批量提报' }}
            </el-button>
            <el-button type="success" plain size="small" :loading="syncingGaia" @click="handleSyncFromGaia">
              同步盖雅假勤
            </el-button>
            <el-button type="warning" plain size="small" @click="openSubmissionHistory">
              提报记录
            </el-button>
            <el-button type="info" plain size="small" @click="exportExcel">Excel 导出</el-button>
          </div>
        </div>
      </template>

      <el-table
        :data="employees"
        v-loading="loading"
        border
        stripe
        height="100%"
        @selection-change="handleSelectionChange"
      >
        <el-table-column type="selection" width="46" align="center" fixed />
        <el-table-column prop="employee_id" label="工号" width="120" fixed />
        <el-table-column prop="employee_name" label="姓名" width="95" fixed show-overflow-tooltip />
        <el-table-column prop="workshop_code" label="车间 / 组织" min-width="150" show-overflow-tooltip />
        <el-table-column prop="latest_shift" label="最近排班班次" min-width="155" show-overflow-tooltip />
        <el-table-column prop="punch_days" label="打卡天数" width="92" align="center" />
        <el-table-column prop="leave_days" label="请假(天)" width="88" align="center">
          <template #default="{ row }">
            <span :class="row.leave_days > 0 ? 'text-amber font-bold' : 'text-gray'">{{ row.leave_days || 0 }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="trip_days" label="出差(天)" width="88" align="center">
          <template #default="{ row }">
            <span :class="row.trip_days > 0 ? 'text-cyan font-bold' : 'text-gray'">{{ row.trip_days || 0 }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="gaia_overtime_hours" label="盖雅单据加班(H)" width="135" align="right">
          <template #default="{ row }">
            <span :class="row.gaia_overtime_hours > 0 ? 'text-green font-bold' : 'text-gray'">
              {{ row.gaia_overtime_hours || 0 }} H
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="total_overtime" label="核算总加班(H)" width="130" align="right">
          <template #default="{ row }">
            <span class="text-cyan font-bold">{{ row.total_overtime || 0 }} H</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="165" fixed="right" align="center">
          <template #default="{ row }">
            <el-button type="primary" link size="small" @click="openDetail(row)">考勤明细</el-button>
            <el-button type="success" link size="small" @click="openBatchSubmitDialog([row])">提报加班</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- 弹窗 1：考勤与盖雅假勤融合明细 -->
    <el-dialog :title="`考勤与盖雅假勤融合明细 · ${currentEmpLabel}`" v-model="dialogVisible" width="1180px" destroy-on-close>
      <el-tabs v-model="activeTab">
        <el-tab-pane label="筛选期 / 当月明细" name="this_month">
          <el-table :data="thisMonthData" border stripe size="small" v-loading="detailLoading" height="410px">
            <el-table-column prop="attendance_date" label="日期" width="105" fixed />
            <el-table-column prop="shift_code" label="排班班次" width="150" show-overflow-tooltip />
            <el-table-column label="APHR签到" width="135" align="center" show-overflow-tooltip>
              <template #default="{ row }">{{ fmtPunch(row.actual_punch_in) }}</template>
            </el-table-column>
            <el-table-column label="APHR签退" width="135" align="center" show-overflow-tooltip>
              <template #default="{ row }">{{ fmtPunch(row.actual_punch_out) }}</template>
            </el-table-column>
            <el-table-column label="请假单" min-width="135" show-overflow-tooltip>
              <template #default="{ row }">
                <span v-if="row.leaves_json && row.leaves_json.length" class="text-amber">{{ fmtDoc(row.leaves_json) }}</span>
                <span v-else class="text-gray">-</span>
              </template>
            </el-table-column>
            <el-table-column label="出差/外出" min-width="135" show-overflow-tooltip>
              <template #default="{ row }">
                <span v-if="row.trips_json && row.trips_json.length" class="text-cyan">{{ fmtDoc(row.trips_json) }}</span>
                <span v-else class="text-gray">-</span>
              </template>
            </el-table-column>
            <el-table-column label="盖雅加班单" min-width="180" show-overflow-tooltip>
              <template #default="{ row }">
                <span v-if="row.overtimes_json && row.overtimes_json.length" class="text-green">{{ fmtOt(row.overtimes_json) }}</span>
                <span v-else class="text-gray">-</span>
              </template>
            </el-table-column>
            <el-table-column prop="calculated_overtime" label="加班(H)" width="85" align="right" />
            <el-table-column prop="attendance_status" label="状态" width="105" align="center">
              <template #default="{ row }">
                <el-tag size="small" :type="statusTagType(row.attendance_status)">
                  {{ row.attendance_status || '正常' }}
                </el-tag>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>
        <el-tab-pane label="全部历史记录" name="all_history">
          <el-table :data="details" border stripe size="small" v-loading="detailLoading" height="410px">
            <el-table-column prop="attendance_date" label="日期" width="105" fixed />
            <el-table-column prop="shift_code" label="排班班次" width="150" show-overflow-tooltip />
            <el-table-column label="APHR签到" width="135" align="center" show-overflow-tooltip>
              <template #default="{ row }">{{ fmtPunch(row.actual_punch_in) }}</template>
            </el-table-column>
            <el-table-column label="APHR签退" width="135" align="center" show-overflow-tooltip>
              <template #default="{ row }">{{ fmtPunch(row.actual_punch_out) }}</template>
            </el-table-column>
            <el-table-column label="请假单" min-width="135" show-overflow-tooltip>
              <template #default="{ row }">
                <span v-if="row.leaves_json && row.leaves_json.length" class="text-amber">{{ fmtDoc(row.leaves_json) }}</span>
                <span v-else class="text-gray">-</span>
              </template>
            </el-table-column>
            <el-table-column label="出差/外出" min-width="135" show-overflow-tooltip>
              <template #default="{ row }">
                <span v-if="row.trips_json && row.trips_json.length" class="text-cyan">{{ fmtDoc(row.trips_json) }}</span>
                <span v-else class="text-gray">-</span>
              </template>
            </el-table-column>
            <el-table-column label="盖雅加班单" min-width="180" show-overflow-tooltip>
              <template #default="{ row }">
                <span v-if="row.overtimes_json && row.overtimes_json.length" class="text-green">{{ fmtOt(row.overtimes_json) }}</span>
                <span v-else class="text-gray">-</span>
              </template>
            </el-table-column>
            <el-table-column prop="calculated_overtime" label="加班(H)" width="85" align="right" />
            <el-table-column prop="attendance_status" label="状态" width="105" align="center">
              <template #default="{ row }">
                <el-tag size="small" :type="statusTagType(row.attendance_status)">
                  {{ row.attendance_status || '正常' }}
                </el-tag>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>
      </el-tabs>
    </el-dialog>

    <!-- 弹窗 2：批量上传加班记录至盖雅 (/api/Microport/overtime/submit) -->
    <el-dialog title="批量提报加班记录至盖雅" v-model="submitDialogVisible" width="980px" destroy-on-close>
      <div class="filter-bar mb-10">
        <el-select v-model="submitCompanyCode" size="small" style="width: 210px;">
          <el-option v-for="c in companyDict" :key="c.code" :label="`${c.code} · ${c.name}`" :value="c.code" />
        </el-select>
        <el-button type="primary" plain size="small" @click="addSubmitRow">+ 新增加班行</el-button>
        <div class="filter-actions">
          <span class="summary-chip">共 <b>{{ submitRows.length }}</b> 条 · 涉及 <b>{{ distinctSubmitEmps }}</b> 人</span>
        </div>
      </div>

      <el-table :data="submitRows" border stripe size="small" max-height="310px">
        <el-table-column label="工号 (EmpId)" width="140">
          <template #default="{ row }">
            <el-input v-model="row.EmpId" size="small" placeholder="输入工号" @change="fillEmpName(row)" />
          </template>
        </el-table-column>
        <el-table-column label="姓名" width="95" show-overflow-tooltip>
          <template #default="{ row }">
            <span>{{ row.empName || '-' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="排班日期 (OTDate)" width="148">
          <template #default="{ row }">
            <el-date-picker
              v-model="row.OTDate"
              type="date"
              value-format="YYYY-MM-DD"
              size="small"
              style="width: 130px;"
              @change="(v: string) => { row.OTActualDate = v }"
            />
          </template>
        </el-table-column>
        <el-table-column label="实际日期 (OTActualDate)" width="152">
          <template #default="{ row }">
            <el-date-picker v-model="row.OTActualDate" type="date" value-format="YYYY-MM-DD" size="small" style="width: 130px;" />
          </template>
        </el-table-column>
        <el-table-column label="开始时间" width="110">
          <template #default="{ row }">
            <el-time-select v-model="row.StartTime" start="00:00" step="00:15" end="23:45" size="small" style="width: 92px;" />
          </template>
        </el-table-column>
        <el-table-column label="结束时间" width="110">
          <template #default="{ row }">
            <el-time-select v-model="row.EndTime" start="00:00" step="00:15" end="23:45" size="small" style="width: 92px;" />
          </template>
        </el-table-column>
        <el-table-column label="预计(H)" width="75" align="right">
          <template #default="{ row }">
            <b class="text-cyan">{{ calcRowHours(row.StartTime, row.EndTime) }}</b>
          </template>
        </el-table-column>
        <el-table-column label="加班说明 (Remark)" min-width="145">
          <template #default="{ row }">
            <el-input v-model="row.Remark" size="small" placeholder="加班原因" />
          </template>
        </el-table-column>
        <el-table-column label="操作" width="95" align="center">
          <template #default="{ row, $index }">
            <el-button type="primary" link size="small" @click="cloneSubmitRow(row)">复制</el-button>
            <el-button type="danger" link size="small" :disabled="submitRows.length <= 1" @click="submitRows.splice($index, 1)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <!-- 提交结果回执明细 -->
      <div v-if="lastSubmitDetails.length > 0" class="mt-12">
        <el-table :data="lastSubmitDetails" border stripe size="small" max-height="170px">
          <el-table-column prop="EmpId" label="工号" width="115" />
          <el-table-column prop="EmployeeName" label="姓名" width="90" show-overflow-tooltip />
          <el-table-column prop="Status" label="提交结果" width="90" align="center">
            <template #default="{ row }">
              <el-tag size="small" :type="row.Status === 'success' ? 'success' : 'danger'">
                {{ row.Status === 'success' ? '成功' : '失败' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="FormNo" label="盖雅流程单号" width="125">
            <template #default="{ row }">
              <b v-if="row.FormNo" class="text-cyan">{{ row.FormNo }}</b>
              <span v-else class="text-gray">-</span>
            </template>
          </el-table-column>
          <el-table-column prop="TotalHours" label="合并时数(H)" width="105" align="right" />
          <el-table-column label="流程标题 / 失败原因" min-width="240" show-overflow-tooltip>
            <template #default="{ row }">
              <span v-if="row.Status === 'success'">{{ row.FormTitle }}</span>
              <span v-else class="text-danger">{{ row.ErrorMessage }}</span>
            </template>
          </el-table-column>
        </el-table>
      </div>

      <template #footer>
        <el-button size="small" @click="submitDialogVisible = false">关闭</el-button>
        <el-button type="primary" size="small" :loading="submitting" @click="handleConfirmBatchSubmit">
          提交至盖雅生成审批单
        </el-button>
      </template>
    </el-dialog>

    <!-- 弹窗 4：打卡核算加班 → 一键导入盖雅 -->
    <el-dialog title="打卡核算加班 · 一键导入盖雅" v-model="punchImportVisible" width="1220px" destroy-on-close>
      <div class="filter-bar mb-10">
        <el-date-picker
          v-model="punchCalcForm.dateRange"
          type="daterange"
          range-separator="至"
          start-placeholder="开始日期"
          end-placeholder="结束日期"
          value-format="YYYY-MM-DD"
          size="small"
          style="width: 230px; flex-shrink: 0;"
        />
        <el-input
          v-model="punchCalcForm.workshop_code"
          size="small"
          clearable
          placeholder="车间/组织"
          style="width: 125px; flex-shrink: 0;"
        />
        <el-input
          v-model="punchCalcForm.keyword"
          size="small"
          clearable
          placeholder="工号/姓名/职级"
          style="width: 135px; flex-shrink: 0;"
          @keyup.enter="runPunchCalc"
        />
        <el-checkbox v-model="punchCalcForm.only_eligible" size="small" @change="runPunchCalc">仅符合资格</el-checkbox>
        <el-button type="primary" plain size="small" :loading="punchCalcLoading" @click="runPunchCalc">重新核算</el-button>

        <div class="filter-actions">
          <el-select v-model="submitCompanyCode" size="small" style="width: 145px;">
            <el-option v-for="c in companyDict" :key="c.code" :label="`${c.code} · ${c.name}`" :value="c.code" />
          </el-select>
          <span class="summary-chip">
            已选 <b>{{ punchSelectedRows.length }}</b> 条 / <b>{{ punchSelectedHours }}</b>H ·
            过滤不合资格 <b>{{ punchCalcSummary.ineligible_count }}</b>
          </span>
        </div>
      </div>

      <el-table
        ref="punchTableRef"
        :data="punchCandidates"
        v-loading="punchCalcLoading"
        border
        stripe
        size="small"
        height="360px"
        @selection-change="handlePunchSelectionChange"
      >
        <el-table-column type="selection" width="44" align="center" fixed />
        <el-table-column prop="EmpId" label="工号" width="108" fixed />
        <el-table-column prop="empName" label="姓名" width="80" fixed show-overflow-tooltip />
        <el-table-column prop="workshop_code" label="车间/组织" width="115" show-overflow-tooltip />
        <el-table-column prop="job_level" label="职级" width="68" align="center" />
        <el-table-column prop="day_type" label="日期类型" width="84" align="center">
          <template #default="{ row }">
            <el-tag size="small" :type="row.is_holiday ? 'warning' : 'info'" effect="plain">{{ row.day_type }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="打卡起止" width="142" align="center" show-overflow-tooltip>
          <template #default="{ row }">{{ row.punch_in.slice(11, 16) }} ~ {{ row.punch_out.slice(11, 16) }}</template>
        </el-table-column>
        <el-table-column prop="raw_work_hours" label="上班(H)" width="76" align="right" />
        <el-table-column prop="ot_hours" label="核算(H)" width="76" align="right">
          <template #default="{ row }">
            <b class="text-cyan">{{ row.ot_hours }}</b>
          </template>
        </el-table-column>
        <el-table-column prop="OTDate" label="排班日期" width="102" align="center" />
        <el-table-column label="盖雅提报时段" width="115" align="center">
          <template #default="{ row }">
            <span class="text-green">{{ row.StartTime }}~{{ row.EndTime }}</span>
          </template>
        </el-table-column>
        <el-table-column label="资格 / 状态" min-width="170" show-overflow-tooltip>
          <template #default="{ row }">
            <el-tag v-if="row.already_submitted" size="small" type="info">
              已提报{{ row.existing_form_no ? `(${row.existing_form_no})` : '' }}
            </el-tag>
            <el-tag v-else-if="row.is_eligible" size="small" type="success">可导入</el-tag>
            <el-tag v-else size="small" type="danger">{{ row.eligibility_reason }}</el-tag>
          </template>
        </el-table-column>
      </el-table>

      <div v-if="punchImportReceipts.length > 0" class="mt-12">
        <el-table :data="punchImportReceipts" border stripe size="small" max-height="160px">
          <el-table-column prop="EmpId" label="工号" width="110" />
          <el-table-column prop="EmployeeName" label="姓名" width="90" show-overflow-tooltip />
          <el-table-column prop="Status" label="结果" width="95" align="center">
            <template #default="{ row }">
              <el-tag size="small" :type="row.Status === 'success' ? 'success' : (row.Status === 'skipped' ? 'warning' : 'danger')">
                {{ row.Status === 'success' ? '成功' : (row.Status === 'skipped' ? '已拦截防重' : '失败') }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="FormNo" label="盖雅单号" width="115">
            <template #default="{ row }">
              <b v-if="row.FormNo" class="text-cyan">{{ row.FormNo }}</b>
              <span v-else class="text-gray">-</span>
            </template>
          </el-table-column>
          <el-table-column prop="TotalHours" label="时数(H)" width="88" align="right" />
          <el-table-column label="回执 / 失败原因" min-width="260" show-overflow-tooltip>
            <template #default="{ row }">
              <span v-if="row.Status === 'success'">{{ row.FormTitle }}</span>
              <span v-else class="text-danger">{{ row.ErrorMessage }}</span>
            </template>
          </el-table-column>
        </el-table>
      </div>

      <template #footer>
        <el-button size="small" @click="punchImportVisible = false">关闭</el-button>
        <el-button
          type="success"
          size="small"
          :loading="punchImporting"
          :disabled="punchSelectedRows.length === 0"
          @click="handleImportPunchCandidates"
        >
          一键导入已选 ({{ punchSelectedRows.length }}条) 至盖雅
        </el-button>
      </template>
    </el-dialog>

    <!-- 弹窗 3：盖雅批量加班提报历史记录 -->
    <el-dialog title="盖雅批量加班提报记录" v-model="historyVisible" width="1020px" destroy-on-close>
      <div class="filter-bar mb-10">
        <el-input
          v-model="historyFilter.keyword"
          size="small"
          clearable
          style="width: 220px;"
          placeholder="工号 / 姓名 / 盖雅单号 FormNo"
          @keyup.enter="fetchSubmissionHistory"
        />
        <el-select v-model="historyFilter.status" size="small" clearable style="width: 120px;" placeholder="全部状态" @change="fetchSubmissionHistory">
          <el-option label="成功" value="SUCCESS" />
          <el-option label="失败" value="FAIL" />
        </el-select>
        <el-button type="primary" size="small" @click="fetchSubmissionHistory">查询</el-button>
      </div>
      <el-table :data="historyRows" v-loading="historyLoading" border stripe size="small" height="390px">
        <el-table-column prop="submitted_at" label="提交时间" width="155" />
        <el-table-column prop="gaia_form_no" label="盖雅单号" width="110">
          <template #default="{ row }">
            <b v-if="row.gaia_form_no" class="text-cyan">{{ row.gaia_form_no }}</b>
            <span v-else class="text-gray">-</span>
          </template>
        </el-table-column>
        <el-table-column prop="employee_id" label="工号" width="110" />
        <el-table-column prop="employee_name" label="姓名" width="90" show-overflow-tooltip />
        <el-table-column prop="ot_date" label="排班日期" width="105" align="center" />
        <el-table-column label="时段" width="115" align="center">
          <template #default="{ row }">{{ row.start_time }} ~ {{ row.end_time }}</template>
        </el-table-column>
        <el-table-column prop="planned_hours" label="时长(H)" width="80" align="right" />
        <el-table-column prop="submit_status" label="状态" width="80" align="center">
          <template #default="{ row }">
            <el-tag size="small" :type="row.submit_status === 'SUCCESS' ? 'success' : 'danger'">
              {{ row.submit_status === 'SUCCESS' ? '成功' : '失败' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="流程标题 / 失败原因" min-width="230" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row.submit_status === 'SUCCESS'">{{ row.gaia_form_title || row.remark || '-' }}</span>
            <span v-else class="text-danger">{{ row.error_message }}</span>
          </template>
        </el-table-column>
      </el-table>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted, computed, nextTick } from 'vue'
import axios from 'axios'
import dayjs from 'dayjs'
import { ElMessage } from 'element-plus'

const dateRange = ref<string[]>([
  dayjs().startOf('month').format('YYYY-MM-DD'),
  dayjs().endOf('month').format('YYYY-MM-DD'),
])
const workshopFilter = ref('')
const keyword = ref('')
const employees = ref<any[]>([])
const selectedRows = ref<any[]>([])
const loading = ref(false)
const syncingGaia = ref(false)

const companyDict = ref<any[]>([
  { code: '1000', name: '微创医疗' },
  { code: 'MTJX', name: '浙江脉通智造科技（集团）有限公司' },
  { code: 'BTYL', name: '百通医疗科技（嘉兴）有限公司' },
  { code: 'FW', name: '上海发微医用材料有限公司' },
  { code: 'PTCI', name: 'Precision Tube & Catheter Inc.' },
  { code: 'CMSH', name: '创脉医疗科技（上海）有限公司' },
])

const dialogVisible = ref(false)
const currentEmpLabel = ref('')
const activeTab = ref('this_month')
const details = ref<any[]>([])
const detailLoading = ref(false)

const submitDialogVisible = ref(false)
const submitCompanyCode = ref('1000')
const submitRows = ref<any[]>([])
const submitting = ref(false)
const lastSubmitDetails = ref<any[]>([])

const historyVisible = ref(false)
const historyLoading = ref(false)
const historyRows = ref<any[]>([])
const historyFilter = reactive({
  keyword: '',
  status: '',
})

const punchImportVisible = ref(false)
const punchCalcLoading = ref(false)
const punchImporting = ref(false)
const punchTableRef = ref<any>(null)
const punchCandidates = ref<any[]>([])
const punchSelectedRows = ref<any[]>([])
const punchImportReceipts = ref<any[]>([])
const punchCalcForm = reactive({
  dateRange: [dayjs().subtract(6, 'day').format('YYYY-MM-DD'), dayjs().format('YYYY-MM-DD')],
  workshop_code: '',
  keyword: '',
  only_eligible: true,
})
const punchCalcSummary = reactive({
  total_candidates: 0,
  eligible_count: 0,
  ineligible_count: 0,
  already_submitted_count: 0,
  ready_count: 0,
  total_ot_hours: 0,
})

const punchSelectedHours = computed(() =>
  punchSelectedRows.value.reduce((acc, r) => acc + Number(r.ot_hours || 0), 0).toFixed(2)
)

const handlePunchSelectionChange = (rows: any[]) => {
  punchSelectedRows.value = rows
}

const openPunchImportDialog = () => {
  if (dateRange.value && dateRange.value.length === 2) {
    punchCalcForm.dateRange = [...dateRange.value]
  }
  punchCalcForm.workshop_code = workshopFilter.value
  punchCalcForm.keyword = keyword.value
  punchImportReceipts.value = []
  punchImportVisible.value = true
  runPunchCalc()
}

const runPunchCalc = async () => {
  if (!punchCalcForm.dateRange || punchCalcForm.dateRange.length !== 2) {
    ElMessage.warning('请选择核算日期区间')
    return
  }
  punchCalcLoading.value = true
  try {
    const res = await axios.post('/api/v1/gaia/overtime/calc-from-punches', {
      start_date: punchCalcForm.dateRange[0],
      end_date: punchCalcForm.dateRange[1],
      workshop_code: punchCalcForm.workshop_code.trim(),
      keyword: punchCalcForm.keyword.trim(),
      only_eligible: punchCalcForm.only_eligible,
    })
    punchCandidates.value = res.data.records || []
    Object.assign(punchCalcSummary, res.data.summary || {})
    await nextTick()
    if (punchTableRef.value) {
      punchTableRef.value.clearSelection()
      punchCandidates.value.forEach((row) => {
        if (row.can_auto_select) {
          punchTableRef.value.toggleRowSelection(row, true)
        }
      })
    }
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '打卡加班核算失败')
  } finally {
    punchCalcLoading.value = false
  }
}

const handleImportPunchCandidates = async () => {
  if (punchSelectedRows.value.length === 0) return
  punchImporting.value = true
  try {
    const payloadItems = punchSelectedRows.value.map((r) => ({
      EmpId: r.EmpId,
      OTDate: r.OTDate,
      OTActualDate: r.OTActualDate,
      StartTime: r.StartTime,
      EndTime: r.EndTime,
      Remark: r.Remark,
    }))
    const res = await axios.post('/api/v1/gaia/overtime/submit', {
      company_code: submitCompanyCode.value,
      items: payloadItems,
    })
    const d = res.data
    punchImportReceipts.value = d.details || []
    if (d.fail_employees === 0 && (d.skipped_rows || 0) === 0) {
      ElMessage.success(`一键导入成功：共 ${d.success_employees} 人已生成盖雅审批单并刷新本地明细`)
    } else {
      ElMessage.warning(
        `处理完成：成功 ${d.success_employees} 人，拦截防重 ${d.skipped_rows || 0} 条，失败 ${d.fail_employees} 人`
      )
    }
    fetchData()
    runPunchCalc()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '一键导入盖雅失败')
  } finally {
    punchImporting.value = false
  }
}

const empNameMap = computed(() => {
  const m: Record<string, string> = {}
  for (const e of employees.value) {
    if (e.employee_id) m[e.employee_id] = e.employee_name || ''
  }
  return m
})

const distinctSubmitEmps = computed(() => {
  const s = new Set(submitRows.value.map((r) => (r.EmpId || '').trim()).filter(Boolean))
  return s.size
})

const thisMonthData = computed(() => {
  if (dateRange.value && dateRange.value.length === 2) {
    const [sd, ed] = dateRange.value
    return details.value.filter((d) => d.attendance_date >= sd && d.attendance_date <= ed)
  }
  const targetMonth = dayjs().format('YYYY-MM')
  return details.value.filter((d) => d.attendance_date && d.attendance_date.startsWith(targetMonth))
})

const fmtPunch = (val?: string) => {
  if (!val) return '-'
  return String(val).replace('T', ' ').slice(0, 16)
}

const fmtDoc = (arr: any[]) =>
  arr.map((x) => `${x.type}(${x.duration}${x.unit}/${x.status})`).join('；')

const fmtOt = (arr: any[]) =>
  arr.map((x) => `${(x.startTime || '').slice(11, 16)}~${(x.endTime || '').slice(11, 16)}(${x.status})`).join('；')

const statusTagType = (st?: string) => {
  const s = st || ''
  if (s.includes('迟到') || s.includes('早退') || s.includes('审批中')) return 'warning'
  if (s.includes('请假') || s.includes('旷工')) return 'danger'
  if (s.includes('休息') || s.includes('已排班')) return 'info'
  return 'success'
}

const calcRowHours = (st?: string, et?: string) => {
  if (!st || !et || !st.includes(':') || !et.includes(':')) return '0.0'
  const [h1, m1] = st.split(':').map(Number)
  const [h2, m2] = et.split(':').map(Number)
  let mins = h2 * 60 + m2 - (h1 * 60 + m1)
  if (mins <= 0) mins += 24 * 60
  return (mins / 60).toFixed(2)
}

const handleSelectionChange = (rows: any[]) => {
  selectedRows.value = rows
}

const loadGaiaCompanyDict = async () => {
  try {
    const res = await axios.get('/api/v1/gaia/config')
    const cfg = res.data.config || {}
    if (Array.isArray(cfg.company_dict) && cfg.company_dict.length > 0) {
      companyDict.value = cfg.company_dict
    }
    if (cfg.GAIA_COMPANY_CODE) {
      submitCompanyCode.value = cfg.GAIA_COMPANY_CODE
    }
  } catch {
    // ignore non-admin fallback
  }
}

const fetchData = async () => {
  loading.value = true
  try {
    const params: any = {}
    if (dateRange.value && dateRange.value.length === 2) {
      params.start_date = dateRange.value[0]
      params.end_date = dateRange.value[1]
    }
    if (workshopFilter.value.trim()) params.workshop_code = workshopFilter.value.trim()
    if (keyword.value.trim()) params.keyword = keyword.value.trim()
    const res = await axios.get('/api/v1/report/overtime', { params })
    employees.value = res.data || []
  } catch {
    ElMessage.error('查询考勤加班数据失败')
  } finally {
    loading.value = false
  }
}

const handleSyncFromGaia = async () => {
  if (!dateRange.value || dateRange.value.length !== 2) {
    ElMessage.warning('请先选择同步日期区间')
    return
  }
  syncingGaia.value = true
  try {
    const res = await axios.post('/api/v1/gaia/attendance/sync', {
      start_date: dateRange.value[0],
      end_date: dateRange.value[1],
    })
    const d = res.data
    ElMessage.success(`盖雅同步完成：入库 ${d.upserted || 0} 条，融合 APHR 打卡 ${d.fused_with_punch || 0} 条`)
    fetchData()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '从盖雅同步失败')
  } finally {
    syncingGaia.value = false
  }
}

const openDetail = async (row: any) => {
  currentEmpLabel.value = `${row.employee_name} (${row.employee_id})`
  dialogVisible.value = true
  detailLoading.value = true
  activeTab.value = 'this_month'
  try {
    const res = await axios.get('/api/v1/report/overtime/' + row.employee_id)
    details.value = res.data || []
  } catch {
    ElMessage.error('获取考勤明细失败')
  } finally {
    detailLoading.value = false
  }
}

const fillEmpName = (row: any) => {
  const id = (row.EmpId || '').trim()
  row.empName = empNameMap.value[id] || row.empName || ''
}

const openBatchSubmitDialog = (seedRows?: any[]) => {
  const today = dayjs().format('YYYY-MM-DD')
  const targets = seedRows && seedRows.length > 0 ? seedRows : selectedRows.value
  lastSubmitDetails.value = []
  if (targets.length > 0) {
    submitRows.value = targets.map((r) => ({
      EmpId: r.employee_id,
      empName: r.employee_name,
      OTDate: today,
      OTActualDate: today,
      StartTime: '18:00',
      EndTime: '20:00',
      Remark: '生产加班',
    }))
  } else {
    submitRows.value = [
      {
        EmpId: '',
        empName: '',
        OTDate: today,
        OTActualDate: today,
        StartTime: '18:00',
        EndTime: '20:00',
        Remark: '生产加班',
      },
    ]
  }
  submitDialogVisible.value = true
}

const addSubmitRow = () => {
  const today = dayjs().format('YYYY-MM-DD')
  submitRows.value.push({
    EmpId: '',
    empName: '',
    OTDate: today,
    OTActualDate: today,
    StartTime: '18:00',
    EndTime: '20:00',
    Remark: '生产加班',
  })
}

const cloneSubmitRow = (row: any) => {
  submitRows.value.push({ ...row })
}

const handleConfirmBatchSubmit = async () => {
  submitting.value = true
  try {
    const res = await axios.post('/api/v1/gaia/overtime/submit', {
      company_code: submitCompanyCode.value,
      items: submitRows.value,
    })
    const d = res.data
    lastSubmitDetails.value = d.details || []
    if (d.fail_employees === 0) {
      ElMessage.success(`提交成功：共 ${d.success_employees} 人已生成盖雅加班审批单并刷新本地明细`)
    } else {
      ElMessage.warning(`部分完成：成功 ${d.success_employees} 人，失败 ${d.fail_employees} 人，请查看下方回执`)
    }
    fetchData()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '批量提报加班失败')
  } finally {
    submitting.value = false
  }
}

const openSubmissionHistory = () => {
  historyVisible.value = true
  fetchSubmissionHistory()
}

const fetchSubmissionHistory = async () => {
  historyLoading.value = true
  try {
    const res = await axios.get('/api/v1/gaia/overtime/submissions', {
      params: {
        keyword: historyFilter.keyword,
        status: historyFilter.status,
        page: 1,
        size: 80,
      },
    })
    historyRows.value = res.data.records || []
  } catch {
    ElMessage.error('加载提报记录失败')
  } finally {
    historyLoading.value = false
  }
}

const exportExcel = async () => {
  try {
    const params: any = {}
    if (dateRange.value && dateRange.value.length === 2) {
      params.start_date = dateRange.value[0]
      params.end_date = dateRange.value[1]
    }
    if (workshopFilter.value.trim()) params.workshop_code = workshopFilter.value.trim()
    if (keyword.value.trim()) params.keyword = keyword.value.trim()
    const res = await axios.get('/api/v1/report/overtime/export', {
      params,
      responseType: 'blob',
    })
    const url = window.URL.createObjectURL(new Blob([res.data]))
    const link = document.createElement('a')
    link.href = url
    link.setAttribute('download', `考勤与盖雅加班统计_${dayjs().format('YYYYMMDD')}.xlsx`)
    document.body.appendChild(link)
    link.click()
    link.remove()
    window.URL.revokeObjectURL(url)
  } catch {
    ElMessage.error('导出 Excel 失败')
  }
}

onMounted(() => {
  loadGaiaCompanyDict()
  fetchData()
})
</script>

<style scoped>
.report-container { height: 100%; min-height: 0; }
.panel-title-tag {
  font-weight: bold;
  font-style: italic;
  color: #00f0ff;
  font-size: 14px;
  white-space: nowrap;
  flex-shrink: 0;
}
.filter-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: nowrap;
  overflow-x: auto;
}
.filter-actions {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}
.mb-10 { margin-bottom: 10px; }
.mt-12 { margin-top: 12px; }
.font-bold { font-weight: 600; }
.text-cyan { color: #00f0ff; }
.text-green { color: #4ade80; }
.text-amber { color: #fbbf24; }
.text-danger { color: #f87171; }
.text-gray { color: #94a3b8; }

.summary-chip {
  font-size: 12.5px;
  color: #cbd5e1;
  background: rgba(15, 39, 86, 0.8);
  border: 1px solid #1e4b94;
  padding: 3px 10px;
  border-radius: 4px;
  white-space: nowrap;
}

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
  padding: 14px;
}
:deep(.el-table .cell) {
  white-space: nowrap;
}
</style>
