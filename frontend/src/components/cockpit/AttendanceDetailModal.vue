<template>
  <el-dialog
    :model-value="modelValue"
    @update:model-value="emit('update:modelValue', $event)"
    :title="`${scopeTitle || '车间'} — 出勤与特别关注明细 (${metrics?.target_date || '-'})`"
    width="1020px"
    destroy-on-close
    class="attendance-detail-dialog"
  >
    <div v-if="metrics">
      <el-alert
        v-if="!metrics.has_attendance_data"
        title="当前统计日期暂无同步的打卡记录，出勤人数与出勤率暂按 0 统计（特别关注中的健康证/技能过期与本月已同步加班仍实时生效）。"
        type="warning"
        :closable="false"
        show-icon
        style="margin-bottom: 12px;"
      />

      <!-- 顶部 4 项速览切换 -->
      <div class="kpi-strip">
        <div class="kpi-pill" :class="{ active: currentTab === 'attended' }" @click="currentTab = 'attended'">
          <span class="kpi-num cyan">{{ metrics.attended_count ?? 0 }}</span>
          <span class="kpi-lbl">出勤人数 / {{ metrics.total_headcount ?? 0 }}人</span>
        </div>
        <div class="kpi-pill" :class="{ active: currentTab === 'all' }" @click="currentTab = 'all'">
          <span class="kpi-num blue">{{ metrics.attendance_rate ?? 0 }}%</span>
          <span class="kpi-lbl">出勤率 (全员对照)</span>
        </div>
        <div class="kpi-pill" :class="{ active: currentTab === 'leave' }" @click="currentTab = 'leave'">
          <span class="kpi-num green">{{ metrics.leave_count ?? 0 }}</span>
          <span class="kpi-lbl">请假人数</span>
        </div>
        <div class="kpi-pill" :class="{ active: currentTab === 'focus' }" @click="currentTab = 'focus'">
          <span class="kpi-num amber">{{ metrics.focus_count ?? 0 }}</span>
          <span class="kpi-lbl">特别关注</span>
        </div>
      </div>

      <!-- 筛选栏 -->
      <div class="modal-filter-bar">
        <el-input
          v-model="keyword"
          placeholder="搜索工号 / 姓名 / 车间 / 职位"
          clearable
          size="small"
          style="width: 240px;"
        />
        <el-select
          v-if="currentTab === 'all'"
          v-model="stateFilter"
          placeholder="按出勤状态筛选"
          clearable
          size="small"
          style="width: 150px;"
        >
          <el-option label="已出勤" value="已出勤" />
          <el-option label="未打卡" value="未打卡" />
          <el-option label="请假" value="请假" />
        </el-select>
        <el-select
          v-if="currentTab === 'focus'"
          v-model="riskFilter"
          placeholder="按特别关注类型筛选"
          clearable
          size="small"
          style="width: 180px;"
        >
          <el-option label="加班已超时" value="加班已超时" />
          <el-option label="加班即将超时" value="加班即将超时" />
          <el-option label="无健康证/过期" value="无健康证/过期" />
          <el-option label="无上岗证/技能过期" value="无上岗证/技能过期" />
        </el-select>
        <span class="result-count">当前筛选结果：{{ filteredRows.length }} 人</span>
      </div>

      <!-- 明细表格 -->
      <el-table :data="filteredRows" border stripe size="small" max-height="440px">
        <el-table-column prop="employee_id" label="工号" width="110" fixed />
        <el-table-column prop="name" label="姓名" width="90" fixed />
        <el-table-column prop="workshop_code" label="所属车间" width="120" show-overflow-tooltip />
        <el-table-column prop="prod_position" label="职位" width="90" align="center" />

        <template v-if="currentTab === 'focus'">
          <el-table-column label="关注类型" width="210">
            <template #default="{ row }">
              <el-tag
                v-for="tag in row.risk_tags || []"
                :key="tag"
                size="small"
                :type="getRiskTagType(tag)"
                style="margin-right: 4px; margin-bottom: 2px;"
              >
                {{ tag }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="overtime_hours" label="本月加班(H)" width="100" align="right" />
          <el-table-column prop="risk_reason" label="风险说明" min-width="260" show-overflow-tooltip />
        </template>

        <template v-else-if="currentTab === 'leave'">
          <el-table-column prop="shift_code" label="排班班次" width="110" align="center" />
          <el-table-column prop="attendance_type" label="出勤类型" width="120" align="center" />
          <el-table-column prop="attendance_status" label="考勤状态" width="120" align="center">
            <template #default="{ row }">
              <el-tag size="small" type="warning">{{ row.attendance_status }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="prod_dept_name" label="所属事业部" min-width="180" show-overflow-tooltip />
        </template>

        <template v-else>
          <el-table-column prop="state" label="当日状态" width="95" align="center">
            <template #default="{ row }">
              <el-tag
                size="small"
                :type="row.state === '已出勤' ? 'success' : (row.state === '请假' ? 'warning' : 'info')"
              >
                {{ row.state }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="shift_code" label="班次" width="95" align="center" />
          <el-table-column prop="punch_in" label="签到打卡" width="105" align="center" />
          <el-table-column prop="punch_out" label="签退打卡" width="105" align="center" />
          <el-table-column prop="attendance_status" label="考勤状态" width="100" align="center" />
          <el-table-column prop="prod_dept_name" label="所属事业部" min-width="160" show-overflow-tooltip />
        </template>
      </el-table>
    </div>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, computed, watch } from 'vue'

const props = defineProps<{
  modelValue: boolean
  initialTab: 'attended' | 'all' | 'leave' | 'focus'
  metrics: any
  scopeTitle?: string
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', v: boolean): void
}>()

const currentTab = ref<'attended' | 'all' | 'leave' | 'focus'>('attended')
const keyword = ref('')
const stateFilter = ref('')
const riskFilter = ref('')

watch(
  () => [props.modelValue, props.initialTab],
  ([visible, tab]) => {
    if (visible && tab) {
      currentTab.value = tab as any
      keyword.value = ''
      stateFilter.value = ''
      riskFilter.value = ''
    }
  },
  { immediate: true }
)

const filteredRows = computed(() => {
  const details = props.metrics?.details || {}
  let rows: any[] = details[currentTab.value] || []
  const kw = keyword.value.trim().toLowerCase()
  if (kw) {
    rows = rows.filter((r: any) =>
      `${r.employee_id || ''} ${r.name || ''} ${r.workshop_code || ''} ${r.prod_position || ''} ${r.risk_reason || ''}`
        .toLowerCase()
        .includes(kw)
    )
  }
  if (currentTab.value === 'all' && stateFilter.value) {
    rows = rows.filter((r: any) => r.state === stateFilter.value)
  }
  if (currentTab.value === 'focus' && riskFilter.value) {
    rows = rows.filter((r: any) => Array.isArray(r.risk_tags) && r.risk_tags.includes(riskFilter.value))
  }
  return rows
})

const getRiskTagType = (tag: string) => {
  if (tag === '加班已超时') return 'danger'
  if (tag === '加班即将超时') return 'warning'
  if (tag === '无健康证/过期') return 'danger'
  return 'info'
}
</script>

<style scoped>
.kpi-strip {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 10px;
  margin-bottom: 14px;
}
.kpi-pill {
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid #dcdfe6;
  background: #f8fafc;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  align-items: center;
  transition: all 0.2s;
}
.kpi-pill:hover {
  border-color: #409eff;
  transform: translateY(-1px);
}
.kpi-pill.active {
  border-color: #409eff;
  background: #ecf5ff;
  box-shadow: 0 0 0 2px rgba(64, 158, 255, 0.16);
}
.kpi-num {
  font-size: 22px;
  font-weight: 700;
  line-height: 1.2;
}
.kpi-num.cyan { color: #0891b2; }
.kpi-num.blue { color: #2563eb; }
.kpi-num.green { color: #059669; }
.kpi-num.amber { color: #d97706; }
.kpi-lbl {
  font-size: 12px;
  color: #606266;
  margin-top: 3px;
}
.modal-filter-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
}
.result-count {
  margin-left: auto;
  font-size: 12px;
  color: #909399;
}
</style>
