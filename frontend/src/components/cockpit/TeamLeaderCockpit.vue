<template>
  <div class="tl-cockpit" v-loading="loading" element-loading-background="rgba(3, 9, 26, 0.72)">
    <!-- 1. 异常预警 -->
    <AlertMarqueeBar :alerts="data.alerts || []" title="异常预警" class="mb-6" />

    <!-- 2. 顶部核心指标行 (4底座 + 中央AI与线体栏 + 右4圆环) -->
    <div class="top-kpi-row mb-6">
      <!-- 左：4个3D能量底座 (可点击查看明细) -->
      <div class="pedestals-group">
        <div class="cyber-pedestal pedestal-cyan" style="cursor: pointer;" @click="openAttDetail('attended')">
          <div class="cyber-pedestal-val">{{ data.pedestals?.attended_count ?? 0 }}</div>
          <div class="cyber-pedestal-label">出勤人数 ⓘ</div>
          <div class="cyber-pedestal-base"></div>
        </div>
        <div class="cyber-pedestal pedestal-blue" style="cursor: pointer;" @click="openAttDetail('all')">
          <div class="cyber-pedestal-val">{{ data.pedestals?.attendance_rate ?? 0 }}%</div>
          <div class="cyber-pedestal-label">出勤率 ⓘ</div>
          <div class="cyber-pedestal-base"></div>
        </div>
        <div
          class="cyber-pedestal"
          style="cursor: pointer;"
          :class="(data.pedestals?.leave_count || 0) > 0 ? 'pedestal-red' : 'pedestal-green'"
          @click="openAttDetail('leave')"
        >
          <div class="cyber-pedestal-val">{{ data.pedestals?.leave_count ?? 0 }}</div>
          <div class="cyber-pedestal-label">请假人数 ⓘ</div>
          <div class="cyber-pedestal-base"></div>
        </div>
        <div class="cyber-pedestal pedestal-amber" style="cursor: pointer;" @click="openAttDetail('focus')">
          <div class="cyber-pedestal-val">{{ data.pedestals?.focus_count ?? 0 }}</div>
          <div class="cyber-pedestal-label">特别关注 ⓘ</div>
          <div class="cyber-pedestal-base"></div>
        </div>
      </div>

      <!-- 中：AI小机器人提问横幅 + 线体/班组上下文 -->
      <div class="center-context-box">
        <div class="ai-prompt-bar" @click="userStore.aiChatOpen = true">
          <div class="ai-robot-avatar">🤖</div>
          <div class="ai-prompt-bubble">
            <span class="bubble-txt">想了解关键岗位技能要求、良率(FPY)或AI派工方案？</span>
            <strong class="ai-click-hint">[AI精准问答]</strong>
          </div>
        </div>
        <div class="line-selector-bar">
          <span v-if="canBackToManager || canBackToDirector" class="ctx-item" style="display: inline-flex; gap: 6px;">
            <el-button
              v-if="canBackToManager"
              size="small"
              type="primary"
              plain
              style="height: 23px; padding: 0 7px; font-size: 11px;"
              @click="backToManager"
            >
              ← 返回车间经理
            </el-button>
            <el-button
              v-if="canBackToDirector"
              size="small"
              type="warning"
              plain
              style="height: 23px; padding: 0 7px; font-size: 11px;"
              @click="backToDirector"
            >
              ← 返回总监
            </el-button>
          </span>
          <span class="ctx-item">
            班组:
            <el-select
              v-if="canSwitchTeam"
              v-model="selectedTeam"
              size="small"
              style="width: 175px; margin-left: 4px;"
              @change="onTeamChange"
            >
              <el-option
                v-for="opt in teamOptions"
                :key="opt.value"
                :label="opt.label"
                :value="opt.value"
              />
            </el-select>
            <strong v-else style="margin-left: 4px; color: #00f0ff;">
              {{ data.context?.team_name || '-' }}
            </strong>
          </span>
          <span class="ctx-item">物料: <strong>{{ data.context?.main_material || '-' }}</strong></span>
          <span class="ctx-item">在岗: <strong style="color: #4ade80;">{{ data.context?.attendance_text || '-' }}</strong></span>
        </div>
      </div>

      <!-- 右：4个环形状态监测仪表 -->
      <div class="rings-group">
        <div class="ring-card" @click="goPage('/report/production')">
          <div class="ring-circle ring-cyan">{{ data.rings?.quality_alert_count ?? 0 }}</div>
          <div class="ring-meta">
            <div class="ring-title">关键质量监控</div>
            <div class="ring-link">查看 &gt;</div>
          </div>
        </div>
        <div class="ring-card" @click="goPage('/report/production')">
          <div class="ring-circle ring-amber">{{ data.rings?.overdue_order_count ?? 0 }}</div>
          <div class="ring-meta">
            <div class="ring-title">订单进度预警</div>
            <div class="ring-link">查看 &gt;</div>
          </div>
        </div>
        <div class="ring-card" @click="goPage('/dispatch')">
          <div class="ring-circle ring-blue">{{ data.rings?.pending_dispatch_count ?? 0 }}</div>
          <div class="ring-meta">
            <div class="ring-title">待派工任务单</div>
            <div class="ring-link" style="color: #00f0ff;">派工 &gt;</div>
          </div>
        </div>
        <div class="ring-card" @click="openAttDetail('focus')">
          <div class="ring-circle ring-red">{{ data.pedestals?.focus_count ?? 0 }}</div>
          <div class="ring-meta">
            <div class="ring-title">资质异常关注</div>
            <div class="ring-link">查看 &gt;</div>
          </div>
        </div>
      </div>
    </div>

    <!-- 3. 主体三栏一屏自适应布局 (左3栏 + 中央AI脑图 + 右2栏) -->
    <div class="main-grid">
      <!-- ===== 左列 ===== -->
      <div class="col-left">
        <!-- L1: 累计异常统计 -->
        <div class="cyber-panel panel-flex panel-l1">
          <div class="cyber-panel-header">
            <span class="cyber-panel-title">累计异常统计</span>
            <div class="mini-tabs">
              <span :class="{ active: anomalyTab === 'person' }" @click="switchAnomalyTab('person')">人员</span>
              <span :class="{ active: anomalyTab === 'station' }" @click="switchAnomalyTab('station')">岗位</span>
            </div>
          </div>
          <div class="panel-body">
            <div class="filter-pills mb-4">
              <span :class="{ active: anomalyScope === 'key' }" @click="switchAnomalyScope('key')">关键岗</span>
              <span :class="{ active: anomalyScope === 'non_key' }" @click="switchAnomalyScope('non_key')">非关键岗</span>
              <span :class="{ active: anomalyScope === 'all' }" @click="switchAnomalyScope('all')">全部</span>
            </div>
            <div class="table-flex-wrap">
              <el-table :data="data.anomalies || []" size="small" height="100%" stripe>
                <el-table-column prop="rank" label="序" width="36" align="center" />
                <el-table-column prop="code" label="工号/工位" min-width="76" show-overflow-tooltip />
                <el-table-column prop="name" label="姓名" min-width="58" show-overflow-tooltip />
                <el-table-column prop="metric" label="状态" min-width="68" show-overflow-tooltip />
                <el-table-column prop="anomaly_count" label="异" width="34" align="center" />
                <el-table-column label="详情" width="46" align="center">
                  <template #default="{ row }">
                    <el-button type="primary" link size="small" @click="showDetailModal('异常详情 - ' + row.name, row.detail)">详情</el-button>
                  </template>
                </el-table-column>
              </el-table>
            </div>
          </div>
        </div>

        <!-- L2: 人员岗位关注 & 工位分布 -->
        <div class="cyber-panel panel-flex panel-l2">
          <div class="cyber-panel-header">
            <span class="cyber-panel-title">人员岗位关注</span>
            <el-button size="small" type="success" plain @click="userStore.openManualMaint('station')" style="height:20px;padding:0 6px;font-size:10.5px;">
              ⚡ 工位标注
            </el-button>
          </div>
          <div class="panel-body">
            <div class="station-legend">
              <span><i style="color:#f87171">*</i>关键岗</span>
              <span><i style="color:#38bdf8">◆</i>支援岗</span>
              <span><i style="color:#4ade80">◆</i>新人</span>
              <span><i style="color:#fbbf24">◆</i>缺口</span>
              <span><i style="color:#a3e635">◆</i>特别关注</span>
            </div>
            <div class="station-grid">
              <div
                v-for="st in data.workstations || []"
                :key="st.station_code"
                class="station-cell"
                :class="'tag-' + (st.station_tag || 'NORMAL').toLowerCase()"
                @click="showDetailModal(`工位 ${st.station_code} (${st.station_name})`, `当前在岗：${st.current_employee_name || '未分配'}\n标签：${st.station_tag}\n备注：${st.remark || '无'}`)"
              >
                <div class="st-code">
                  <span v-if="st.is_key_station" style="color:#f87171;">*</span>{{ st.station_code }} {{ st.station_name }}
                </div>
                <div class="st-emp">{{ st.current_employee_name || '待分配' }}</div>
              </div>
            </div>

            <div class="quick-dispatch-strip" v-if="data.quick_work_order">
              <div class="qd-info">
                <div class="qd-title">📌 {{ data.quick_work_order.work_order_code }} ({{ data.quick_work_order.process_name }})</div>
                <div class="qd-sub">AI推荐: <span style="color:#4ade80">{{ (data.quick_work_order.recommended_names || []).join('、') || '点击工作台匹配' }}</span></div>
              </div>
              <el-button type="success" size="small" @click="quickConfirmWo" style="height:24px;padding:0 8px;font-size:11px;">一键确认</el-button>
            </div>
          </div>
        </div>

        <!-- L3: 产线对应成员表 -->
        <div class="cyber-panel panel-flex panel-l3">
          <div class="cyber-panel-header">
            <span class="cyber-panel-title">产线对应成员表</span>
            <el-button type="primary" link size="small" @click="goPage('/grading')">考评&gt;</el-button>
          </div>
          <div class="panel-body">
            <div class="table-flex-wrap">
              <el-table :data="data.line_members || []" size="small" height="100%" stripe>
                <el-table-column prop="role" label="岗位/角色" min-width="76" show-overflow-tooltip />
                <el-table-column prop="name" label="姓名" width="60" show-overflow-tooltip />
                <el-table-column prop="employee_id" label="工号" min-width="92" show-overflow-tooltip>
                  <template #default="{ row }">
                    <span style="white-space: nowrap;">{{ row.employee_id || row.contact || '-' }}</span>
                  </template>
                </el-table-column>
                <el-table-column prop="status_label" label="状态" width="92" align="center">
                  <template #default="{ row }">
                    <span :style="{ color: row.status_label.includes('待') ? '#fbbf24' : '#4ade80', fontSize: '11px', whiteSpace: 'nowrap' }">{{ row.status_label }}</span>
                  </template>
                </el-table-column>
              </el-table>
            </div>
          </div>
        </div>
      </div>

      <!-- ===== 中列：AI 生产指南全息大脑 ===== -->
      <div class="col-center cyber-panel">
        <div class="ai-header-ribbon">
          <span>AI 生产指南</span>
        </div>

        <div class="ai-quadrant-grid">
          <!-- 左上：人员指南 -->
          <div class="ai-card">
            <div class="ai-card-head">
              <span class="ai-card-title">👥 {{ data.ai_guides?.personnel?.title || '人员指南' }}</span>
              <span class="ai-feedback">👍 👎</span>
            </div>
            <ul class="ai-card-list">
              <li v-for="(line, i) in data.ai_guides?.personnel?.items || []" :key="i">{{ line }}</li>
            </ul>
            <div class="ai-card-time">更新: {{ data.ai_guides?.personnel?.update_time }}</div>
          </div>

          <!-- 右上：产品指南 (良率分析) -->
          <div class="ai-card">
            <div class="ai-card-head">
              <span class="ai-card-title">📦 {{ data.ai_guides?.product?.title || '产品指南 (良率)' }}</span>
              <span class="ai-feedback">👍 👎</span>
            </div>
            <ul class="ai-card-list">
              <li v-for="(line, i) in data.ai_guides?.product?.items || []" :key="i">{{ line }}</li>
            </ul>
            <div class="ai-card-time">更新: {{ data.ai_guides?.product?.update_time }}</div>
          </div>

          <!-- 中央全息AI脑图 (放大作为4个指南背景) -->
          <div class="ai-brain-center">
            <HolographicBrainCore theme="cyan" />
          </div>

          <!-- 左下：设备指南 (人工点检+台账) -->
          <div class="ai-card ai-card-green">
            <div class="ai-card-head">
              <span class="ai-card-title" style="color:#4ade80;">🛠️ {{ data.ai_guides?.equipment?.title || '设备指南' }}</span>
              <el-button size="small" type="success" plain @click="userStore.openManualMaint('equipment')" style="height:19px;padding:0 6px;font-size:10px;">
                +人工点检
              </el-button>
            </div>
            <ul class="ai-card-list">
              <li v-for="(line, i) in data.ai_guides?.equipment?.items || []" :key="i">{{ line }}</li>
            </ul>
            <div class="ai-card-time">来源: 非IoT设备人工点检台账</div>
          </div>

          <!-- 右下：生产进度 (达成率) -->
          <div class="ai-card">
            <div class="ai-card-head">
              <span class="ai-card-title">📈 {{ data.ai_guides?.progress?.title || '生产进度 (达成率)' }}</span>
              <span class="ai-feedback">👍 👎</span>
            </div>
            <ul class="ai-card-list">
              <li v-for="(line, i) in data.ai_guides?.progress?.items || []" :key="i">{{ line }}</li>
            </ul>
            <div class="ai-card-time">更新: {{ data.ai_guides?.progress?.update_time }}</div>
          </div>
        </div>

        <!-- 底部：班组报表中心（日 / 周 / 月 · 仅限本车间权限范围） -->
        <div class="ai-advice-box exec-report-hub">
          <div class="ai-advice-head">
            <span style="color: #00f0ff;">📊 班组生产报表中心（日 / 周 / 月 · 本车间权限范围）</span>
            <div class="advice-actions">
              <el-button size="small" type="warning" plain @click="wipModalVisible = true">📦 WIP报表</el-button>
              <el-button size="small" type="info" plain @click="invModalVisible = true">🏭 物料库存</el-button>
              <el-button size="small" type="primary" plain @click="openPlmLink">🔗 PLM</el-button>
              <el-button size="small" type="primary" @click="goPage('/dispatch')">⚡ 派工台({{ data.rings?.pending_dispatch_count ?? 0 }})</el-button>
            </div>
          </div>
          <div class="report-three-cols">
            <div v-for="col in REPORT_PERIOD_COLUMNS" :key="col.period" class="report-col">
              <div class="report-col-head" :class="`col-head-${col.period}`">
                <span>{{ col.icon }} {{ col.title }}</span>
                <span class="col-tag">{{ col.badge }}</span>
              </div>
              <div class="report-links">
                <div
                  v-for="item in REPORT_CATALOG"
                  :key="`${col.period}-${item.code}`"
                  class="report-link-item"
                  @click="openExecReport(item.code, col.period)"
                >
                  <span class="rl-name">{{ item.icon }} {{ item.prefix }}{{ col.suffix }}</span>
                  <span class="rl-arrow">查看 &gt;</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- ===== 右列 ===== -->
      <div class="col-right">
        <!-- R1: 制程不良 TOP10 -->
        <div class="cyber-panel panel-flex panel-r1">
          <div class="cyber-panel-header">
            <span class="cyber-panel-title">制程不良TOP10</span>
            <el-button size="small" type="primary" plain @click="userStore.openManualMaint('defect')" style="height:20px;padding:0 6px;font-size:10.5px;">
              +不良登记
            </el-button>
          </div>
          <div class="panel-body">
            <div class="period-tabs mb-4">
              <span :class="{ active: defectPeriod === 'today' }" @click="switchPeriod('today')">当天</span>
              <span :class="{ active: defectPeriod === '1m' }" @click="switchPeriod('1m')">1个月内</span>
              <span :class="{ active: defectPeriod === '3m' }" @click="switchPeriod('3m')">3个月内</span>
              <span :class="{ active: defectPeriod === '6m' }" @click="switchPeriod('6m')">半年内</span>
            </div>
            <div class="table-flex-wrap">
              <el-table :data="data.top_defects || []" size="small" height="100%" stripe>
                <el-table-column prop="rank" label="序" width="36" align="center" />
                <el-table-column prop="defect_name" label="不良项目" min-width="95" show-overflow-tooltip />
                <el-table-column prop="defect_rate" label="不良率" width="58" align="center" />
                <el-table-column prop="defect_qty" label="数量" width="46" align="center" />
                <el-table-column label="原因" width="46" align="center">
                  <template #default="{ row }">
                    <el-button
                      type="primary"
                      link
                      size="small"
                      @click="showDetailModal('不良原因分析 - ' + row.defect_name, `不良代码：${row.defect_code}\n发生日期：${row.record_date}\n根本原因：${row.root_cause}\n改进措施：${row.action_taken}`)"
                    >
                      查看
                    </el-button>
                  </template>
                </el-table-column>
              </el-table>
            </div>
          </div>
        </div>

        <!-- R2: 设备预警 (非完全IoT人工点检维护) -->
        <div class="cyber-panel panel-flex panel-r2">
          <div class="cyber-panel-header">
            <span class="cyber-panel-title">设备预警 (人工维护)</span>
            <el-button size="small" type="success" plain @click="userStore.openManualMaint('equipment')" style="height:20px;padding:0 6px;font-size:10.5px;">
              🛠️ 维护台账
            </el-button>
          </div>
          <div class="panel-body">
            <div ref="eqChartRef" class="eq-donut-chart"></div>
            <div class="eq-warn-boxes">
              <div class="warn-box warn-repair" @click="userStore.openManualMaint('equipment')">
                <div class="wb-head">◆ 维修预警 (人工报修)</div>
                <div class="wb-main" v-if="(data.equipment_summary?.repairing || 0) === 0" style="color: #4ade80;">
                  当前无维修设备
                </div>
                <div class="wb-main" v-else style="color: #f87171;">
                  {{ data.equipment_summary.repairing }} 台维修中 ({{ data.equipment_summary.est_repair_hours }}h)
                </div>
                <div class="wb-sub">点击登记故障/恢复</div>
              </div>

              <div class="warn-box warn-maint" @click="userStore.openManualMaint('equipment')">
                <div class="wb-head" style="color: #fbbf24;">◆ 保养/点检预警</div>
                <div class="wb-split">
                  <div>
                    <div class="wb-num" style="color: #fbbf24;">{{ data.equipment_summary?.maint_due ?? 0 }}</div>
                    <div class="wb-lbl">待保养</div>
                  </div>
                  <div class="wb-divider"></div>
                  <div>
                    <div class="wb-num" style="color: #4ade80;">{{ data.equipment_summary?.inspected ?? 0 }}</div>
                    <div class="wb-lbl">已点检</div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 通用详情弹窗 -->
    <el-dialog v-model="detailVisible" :title="detailTitle" width="460px" append-to-body>
      <div style="white-space: pre-wrap; line-height: 1.75; color: #e2e8f0;">{{ detailText }}</div>
      <template #footer>
        <el-button type="primary" @click="detailVisible = false">关闭</el-button>
      </template>
    </el-dialog>

    <AttendanceDetailModal
      v-model="attModalVisible"
      :initial-tab="attModalTab"
      :metrics="data.pedestal_details"
      :scope-title="data.context?.workshop_code || data.context?.team_name || '本车间'"
    />

    <ExecutiveReportModal
      v-model="execReportVisible"
      :initial-type="execReportType"
      :initial-period="execReportPeriod"
      :default-workshop="data.context?.workshop_code || userStore.activeWorkshopCode || ''"
    />

    <WipReportModal
      v-model:visible="wipModalVisible"
      :default-workshop="data.context?.workshop_code || userStore.activeWorkshopCode || ''"
    />

    <MaterialInventoryModal
      v-model:visible="invModalVisible"
      :default-workshop="data.context?.workshop_code || userStore.activeWorkshopCode || ''"
    />
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, watch, nextTick } from 'vue'
import { useRouter } from 'vue-router'
import axios from 'axios'
import dayjs from 'dayjs'
import * as echarts from 'echarts'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/store/user'
import AlertMarqueeBar from './AlertMarqueeBar.vue'
import AttendanceDetailModal from './AttendanceDetailModal.vue'
import ExecutiveReportModal from './ExecutiveReportModal.vue'
import WipReportModal from './WipReportModal.vue'
import MaterialInventoryModal from './MaterialInventoryModal.vue'

const wipModalVisible = ref(false)
const invModalVisible = ref(false)
const openPlmLink = () => {
  window.open('http://plm.microport.com.cn/Windchill/', '_blank', 'noopener,noreferrer')
}

const attModalVisible = ref(false)
const attModalTab = ref<'attended' | 'all' | 'leave' | 'focus'>('attended')
const openAttDetail = (tab: 'attended' | 'all' | 'leave' | 'focus') => {
  attModalTab.value = tab
  attModalVisible.value = true
}

type ExecReportType = 'production' | 'efficiency' | 'attendance' | 'anomaly' | 'compliance'
type ExecReportPeriod = 'day' | 'week' | 'month'
const REPORT_CATALOG: Array<{ code: ExecReportType; prefix: string; icon: string }> = [
  { code: 'production', prefix: '生产', icon: '📦' },
  { code: 'efficiency', prefix: '效率', icon: '⚡' },
  { code: 'attendance', prefix: '出勤', icon: '👥' },
  { code: 'anomaly', prefix: '异常', icon: '🚨' },
  { code: 'compliance', prefix: '资质', icon: '🛡️' },
]
const REPORT_PERIOD_COLUMNS: Array<{ period: ExecReportPeriod; title: string; suffix: string; badge: string; icon: string }> = [
  { period: 'day', title: '日报', suffix: '日报', badge: 'DAY', icon: '☀️' },
  { period: 'week', title: '周报', suffix: '周报', badge: 'WEEK', icon: '📅' },
  { period: 'month', title: '月报', suffix: '月报', badge: 'MONTH', icon: '📈' },
]
const execReportVisible = ref(false)
const execReportType = ref<ExecReportType>('production')
const execReportPeriod = ref<ExecReportPeriod>('day')
const openExecReport = (type: ExecReportType, period: ExecReportPeriod) => {
  execReportType.value = type
  execReportPeriod.value = period
  execReportVisible.value = true
}
import HolographicBrainCore from './HolographicBrainCore.vue'

const router = useRouter()
const userStore = useUserStore()

const loading = ref(false)
const data = ref<any>({})
const selectedTeam = ref(userStore.activeTeamCode || '')
const anomalyTab = ref('person')
const anomalyScope = ref('all')
const defectPeriod = ref('1m')

const canBackToManager = computed(() =>
  ['WORKSHOP_MANAGER', 'PLANT_DIRECTOR', 'SYS_ADMIN', 'EXECUTIVE_VIEWER', 'DATA_ADMIN'].includes(userStore.userInfo?.role || '')
)
const canBackToDirector = computed(() =>
  ['PLANT_DIRECTOR', 'SYS_ADMIN', 'EXECUTIVE_VIEWER', 'DATA_ADMIN'].includes(userStore.userInfo?.role || '')
)
const backToManager = () => {
  userStore.setViewScope({
    role: 'WORKSHOP_MANAGER',
    workshopCode: data.value?.context?.workshop_code || userStore.activeWorkshopCode || '',
  })
}
const backToDirector = () => {
  userStore.setViewScope({ role: 'PLANT_DIRECTOR' })
}

const canSwitchTeam = computed(() => {
  const teams = data.value?.context?.available_teams || data.value?.context?.managed_teams || []
  return teams.length >= 2
})

const teamOptions = computed(() => {
  const teams = data.value?.context?.available_teams || data.value?.context?.managed_teams || []
  return teams.map((t: any) => ({ label: t.team_name, value: t.team_code }))
})

const detailVisible = ref(false)
const detailTitle = ref('')
const detailText = ref('')

const eqChartRef = ref<HTMLElement | null>(null)
let eqChart: echarts.ECharts | null = null

const fetchData = async () => {
  loading.value = true
  try {
    const res = await axios.get('/api/v1/cockpit/team-leader', {
      params: {
        workshop_code: userStore.activeWorkshopCode || '',
        team_code: selectedTeam.value,
        employee_id: userStore.userInfo?.employee_id || '',
        date: dayjs().format('YYYY-MM-DD'),
        period: defectPeriod.value,
        anomaly_tab: anomalyTab.value,
        anomaly_scope: anomalyScope.value
      }
    })
    data.value = res.data || {}
    if (data.value?.context?.team_code && selectedTeam.value !== data.value.context.team_code) {
      selectedTeam.value = data.value.context.team_code
    }
    if (data.value?.context?.workshop_code && !userStore.activeWorkshopCode) {
      userStore.setViewScope({ workshopCode: data.value.context.workshop_code })
    }
    await nextTick()
    renderEqChart()
  } catch (e) {
    ElMessage.error('获取班组长看板数据失败')
  } finally {
    loading.value = false
  }
}

const renderEqChart = () => {
  if (!eqChartRef.value) return
  if (!eqChart) {
    eqChart = echarts.init(eqChartRef.value)
  }
  const dist = data.value.equipment_summary?.distribution || []
  eqChart.setOption({
    tooltip: { trigger: 'item', backgroundColor: '#071636', borderColor: '#00d4ff', textStyle: { color: '#e2e8f0' } },
    legend: {
      type: 'scroll',
      orient: 'vertical',
      right: 4,
      top: 'middle',
      textStyle: { color: '#cbd5e1', fontSize: 10.5 },
      itemWidth: 10,
      itemHeight: 7
    },
    series: [
      {
        name: '设备台账分布',
        type: 'pie',
        radius: ['46%', '74%'],
        center: ['27%', '50%'],
        label: {
          show: true,
          position: 'center',
          formatter: () => `总计\n${data.value.equipment_summary?.total || 0}台`,
          color: '#ffffff',
          fontSize: 11,
          fontWeight: 'bold'
        },
        labelLine: { show: false },
        data: dist.length ? dist : [{ name: '中包设备', value: 10 }]
      }
    ]
  })
}

const onTeamChange = (val: string) => {
  userStore.setViewScope({ teamCode: val })
  fetchData()
}

const switchAnomalyTab = (tab: string) => {
  anomalyTab.value = tab
  fetchData()
}

const switchAnomalyScope = (scope: string) => {
  anomalyScope.value = scope
  fetchData()
}

const switchPeriod = (p: string) => {
  defectPeriod.value = p
  fetchData()
}

const showDetailModal = (title: string, text: string) => {
  detailTitle.value = title
  detailText.value = text
  detailVisible.value = true
}

const goPage = (path: string) => {
  router.push(path)
}

const quickConfirmWo = async () => {
  const wo = data.value.quick_work_order
  if (!wo) return
  const emps = wo.recommended_ids?.length ? wo.recommended_ids : ['404201195', '404245800']
  try {
    await axios.post(`/api/v1/prod/work-orders/${wo.work_order_code}/confirm-dispatch`, { employees: emps })
    ElMessage.success(`工单 ${wo.work_order_code} 一键派工成功！`)
    fetchData()
  } catch (e) {
    ElMessage.error('快捷派工失败')
  }
}

const pushAdviceToDingTalk = async () => {
  const adviceLines = data.value.ai_guides?.advice?.items || []
  try {
    const res = await axios.post('/api/v1/prod/dingtalk-push', {
      employee_ids: ['404256402', '404191243'],
      message: '【甲丁AI生产建议】\n' + adviceLines.join('\n')
    })
    ElMessage.success(res.data?.message || '已通过钉钉推送生产建议！')
  } catch (e) {
    ElMessage.info('已记录钉钉推送请求（若内网未连钉钉中台请检查系统设置）')
  }
}

const handleResize = () => {
  eqChart?.resize()
}

watch(
  () => userStore.activeTeamCode,
  (val) => {
    if (val && val !== selectedTeam.value) {
      selectedTeam.value = val
      fetchData()
    }
  }
)

onMounted(() => {
  fetchData()
  window.addEventListener('resize', handleResize)
})

onUnmounted(() => {
  window.removeEventListener('resize', handleResize)
  eqChart?.dispose()
})
</script>

<style scoped>
.tl-cockpit {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  overflow: hidden;
}

.mb-6 { margin-bottom: 6px; }
.mb-4 { margin-bottom: 4px; }

.top-kpi-row {
  flex-shrink: 0;
  display: grid;
  grid-template-columns: minmax(290px, 1.05fr) minmax(350px, 1.35fr) minmax(320px, 1.15fr);
  gap: 8px;
  align-items: center;
}

.pedestals-group {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 4px;
  width: 100%;
}

.center-context-box {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.ai-prompt-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
}

.ai-robot-avatar {
  width: 32px;
  height: 32px;
  border-radius: 50%;
  background: #103478;
  border: 2px solid #00f0ff;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 16px;
  box-shadow: 0 0 10px rgba(0, 240, 255, 0.55);
  flex-shrink: 0;
}

.ai-prompt-bubble {
  flex: 1;
  min-width: 0;
  padding: 4px 10px;
  background: linear-gradient(90deg, #172554, #0f2d66);
  border: 1px solid #38bdf8;
  border-radius: 4px;
  font-size: clamp(11px, 0.75vw, 12px);
  color: #e0f2fe;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 6px;
}

.bubble-txt {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ai-click-hint {
  color: #00f0ff;
  flex-shrink: 0;
}

.line-selector-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  padding: 3px 10px;
  background: rgba(10, 32, 78, 0.85);
  border: 1px solid #1d4ed8;
  border-radius: 4px;
  font-size: 11.5px;
  color: #93c5fd;
  white-space: nowrap;
}

.line-selector-bar strong {
  color: #ffffff;
}

.rings-group {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 4px;
}

.ring-card {
  display: flex;
  align-items: center;
  gap: 5px;
  cursor: pointer;
  padding: 2px;
  border-radius: 4px;
  min-width: 0;
}
.ring-card:hover {
  background: rgba(0, 168, 255, 0.14);
}

.ring-circle {
  width: 40px;
  height: 40px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 15px;
  font-weight: 800;
  font-style: italic;
  background: #07193e;
  flex-shrink: 0;
}
.ring-cyan { border: 2.5px solid #00f0ff; color: #00f0ff; box-shadow: 0 0 8px rgba(0, 240, 255, 0.35); }
.ring-amber { border: 2.5px solid #fbbf24; color: #fbbf24; }
.ring-blue { border: 2.5px solid #38bdf8; color: #38bdf8; }
.ring-red { border: 2.5px solid #f87171; color: #f87171; }

.ring-meta { min-width: 0; }
.ring-title {
  font-size: clamp(10px, 0.68vw, 11px);
  color: #bae6fd;
  line-height: 1.15;
}
.ring-link {
  font-size: 10px;
  color: #38bdf8;
}

/* Main 3-Column Single-Page Grid */
.main-grid {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(290px, 26%) minmax(420px, 1fr) minmax(300px, 27%);
  gap: 8px;
}

.col-left, .col-right {
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.panel-flex {
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.panel-l1 { flex: 0.95; }
.panel-l2 { flex: 1.45; }
.panel-l3 { flex: 0.85; }
.panel-r1 { flex: 1.15; }
.panel-r2 { flex: 1; }

.panel-body {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  padding: 6px 8px;
  overflow: hidden;
}

.table-flex-wrap {
  flex: 1;
  min-height: 0;
  overflow: hidden;
}

.mini-tabs, .filter-pills, .period-tabs {
  display: flex;
  gap: 5px;
  flex-shrink: 0;
}

.mini-tabs span, .filter-pills span, .period-tabs span {
  padding: 1px 8px;
  font-size: 10.5px;
  border-radius: 2px;
  background: #081c42;
  border: 1px solid #1e4b94;
  color: #93c5fd;
  cursor: pointer;
}

.mini-tabs span.active, .filter-pills span.active, .period-tabs span.active {
  background: #00a8ff;
  border-color: #00f0ff;
  color: #ffffff;
  font-weight: bold;
}

.filter-pills span, .period-tabs span {
  flex: 1;
  text-align: center;
}

/* Workstation Grid */
.station-legend {
  display: flex;
  justify-content: space-between;
  font-size: 10px;
  color: #cbd5e1;
  margin-bottom: 4px;
  flex-shrink: 0;
}

.station-grid {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  grid-auto-rows: minmax(36px, auto);
  align-content: start;
  gap: 4px;
  padding-right: 2px;
  scrollbar-width: thin;
  scrollbar-color: rgba(0, 212, 255, 0.5) rgba(6, 21, 57, 0.4);
}
.station-grid::-webkit-scrollbar {
  width: 4px;
}
.station-grid::-webkit-scrollbar-thumb {
  background: rgba(0, 212, 255, 0.5);
  border-radius: 2px;
}

.station-cell {
  padding: 2px 3px;
  min-height: 36px;
  background: #0a224e;
  border: 1px solid #2563eb;
  border-radius: 2px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  text-align: center;
  cursor: pointer;
  min-width: 0;
}
.station-cell:hover { border-color: #00f0ff; }
.station-cell.tag-key { border-color: #38bdf8; background: #10326e; }
.station-cell.tag-new { border-color: #4ade80; background: #143629; }
.station-cell.tag-focus { border-color: #eab308; background: #2d2a18; }
.station-cell.tag-support { border-color: #00d4ff; background: #0c2c5c; }
.station-cell.tag-gap { border-color: #f87171; background: #3b1822; }

.st-code {
  font-size: 10px;
  font-weight: 700;
  color: #e2e8f0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.st-emp {
  font-size: 10px;
  color: #93c5fd;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.quick-dispatch-strip {
  position: relative;
  z-index: 2;
  margin-top: 4px;
  padding: 4px 6px;
  background: #0d2b64;
  border: 1px solid #00d4ff;
  border-radius: 3px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  flex-shrink: 0;
}
.qd-info { min-width: 0; }
.qd-title { font-size: 10.5px; color: #e0f2fe; font-weight: bold; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.qd-sub { font-size: 10px; color: #93c5fd; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

/* Center Column AI Production Guide */
.col-center {
  display: flex;
  flex-direction: column;
  min-height: 0;
  padding: 6px 10px;
}

.ai-header-ribbon {
  flex-shrink: 0;
  align-self: center;
  padding: 2px 38px;
  background: #0d2b64;
  border: 1.5px solid #00f0ff;
  clip-path: polygon(8% 0, 92% 0, 100% 100%, 0% 100%);
  color: #ffffff;
  font-size: clamp(13px, 1vw, 15px);
  font-weight: 900;
  font-style: italic;
  letter-spacing: 2px;
  margin-bottom: 6px;
}

.ai-quadrant-grid {
  position: relative;
  flex: 1.45;
  min-height: 0;
  display: grid;
  grid-template-columns: 1fr 1fr;
  grid-template-rows: 1fr 1fr;
  gap: 8px 10px;
  margin-bottom: 8px;
}

.ai-brain-center {
  position: absolute;
  left: 50%;
  top: 50%;
  transform: translate(-50%, -50%);
  width: 92%;
  max-width: 560px;
  height: 98%;
  z-index: 1;
  pointer-events: none;
}

.ai-card {
  position: relative;
  z-index: 2;
  background: rgba(7, 23, 58, 0.68);
  backdrop-filter: blur(2px);
  border: 1px solid rgba(0, 212, 255, 0.72);
  border-radius: 4px;
  padding: 6px 8px;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.ai-card-green {
  border-color: #10b981;
}

.ai-card-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 3px;
  flex-shrink: 0;
}

.ai-card-title {
  font-size: clamp(11.5px, 0.8vw, 13px);
  font-weight: 700;
  color: #00f0ff;
}

.ai-feedback {
  font-size: 10.5px;
  color: #64748b;
  cursor: pointer;
}

.ai-card-list {
  margin: 0;
  padding-left: 13px;
  font-size: clamp(10.5px, 0.72vw, 11.5px);
  line-height: 1.42;
  color: #e2e8f0;
  flex: 1;
  overflow-y: auto;
}

.ai-card-time {
  font-size: 9.5px;
  color: #64748b;
  text-align: right;
  margin-top: 2px;
  flex-shrink: 0;
}

.ai-advice-box {
  flex: 0.78;
  min-height: 0;
  background: rgba(8, 28, 66, 0.94);
  border: 1.5px solid #00f0ff;
  border-radius: 4px;
  padding: 6px 10px;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.ai-advice-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  padding-bottom: 4px;
  border-bottom: 1px solid #1e4b94;
  font-size: clamp(12px, 0.85vw, 13.5px);
  font-weight: bold;
  color: #ffffff;
  flex-shrink: 0;
}

.advice-actions {
  display: flex;
  gap: 5px;
}

.ai-advice-lines {
  margin-top: 4px;
  font-size: clamp(10.5px, 0.74vw, 11.5px);
  line-height: 1.45;
  color: #dbeafe;
  flex: 1;
  overflow-y: auto;
}

.ai-advice-lines p {
  margin: 0 0 3px 0;
}

.ai-disclaimer {
  flex-shrink: 0;
  text-align: center;
  font-size: 10px;
  color: #64748b;
  margin-top: 4px;
}

/* Equipment Chart & Warning Boxes */
.eq-donut-chart {
  flex: 1;
  min-height: 95px;
  width: 100%;
}

.eq-warn-boxes {
  flex-shrink: 0;
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px;
  margin-top: 4px;
}

.warn-box {
  padding: 5px 6px;
  border-radius: 4px;
  background: #06283d;
  border: 1px solid #00d4ff;
  cursor: pointer;
  text-align: center;
}
.warn-maint {
  background: #1a222d;
  border-color: #f59e0b;
}

.wb-head { font-size: 10.5px; font-weight: bold; color: #2dd4bf; margin-bottom: 2px; }
.wb-main { font-size: 12px; font-weight: bold; margin: 4px 0 2px; }
.wb-sub { font-size: 10px; color: #7dd3fc; }
.wb-split { display: flex; justify-content: space-around; align-items: center; }
.wb-num { font-size: 16px; font-weight: 800; line-height: 1.1; }
.wb-lbl { font-size: 10px; color: #cbd5e1; }
.wb-divider { width: 1px; height: 22px; background: #475569; }

@media (max-width: 1180px) {
  .tl-cockpit {
    height: auto;
    overflow: visible;
  }
  .top-kpi-row, .main-grid {
    grid-template-columns: 1fr;
  }
  .ai-brain-center {
    display: none;
  }
  .ai-quadrant-grid {
    gap: 8px;
  }
}
.exec-report-hub { display: flex; flex-direction: column; min-height: 0; }
.report-three-cols { margin-top: 6px; display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; flex: 1; min-height: 0; overflow-y: auto; }
.report-col { background: rgba(6, 22, 54, 0.85); border: 1px solid rgba(56, 189, 248, 0.35); border-radius: 6px; padding: 6px 8px; display: flex; flex-direction: column; gap: 5px; }
.report-col-head { display: flex; justify-content: space-between; align-items: center; font-size: 12px; font-weight: 700; padding-bottom: 4px; border-bottom: 1px dashed rgba(148, 163, 184, 0.3); }
.col-head-day { color: #38bdf8; }
.col-head-week { color: #4ade80; }
.col-head-month { color: #fde047; }
.col-tag { font-size: 10px; padding: 1px 5px; border-radius: 3px; background: rgba(148, 163, 184, 0.16); color: #cbd5e1; }
.report-links { display: flex; flex-direction: column; gap: 4px; }
.report-link-item { display: flex; justify-content: space-between; align-items: center; padding: 4px 7px; border-radius: 4px; background: rgba(14, 42, 92, 0.65); border: 1px solid transparent; color: #e2e8f0; font-size: 11.5px; cursor: pointer; transition: all 0.18s; }
.report-link-item:hover { border-color: #00f0ff; background: rgba(30, 64, 135, 0.92); color: #ffffff; transform: translateX(2px); }
.rl-arrow { font-size: 10.5px; color: #7dd3fc; }
</style>
