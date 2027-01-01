<template>
  <div class="mgr-cockpit" v-loading="loading" element-loading-background="rgba(3, 9, 26, 0.72)">
    <AlertMarqueeBar :alerts="data.alerts || []" title="车间全局预警" class="mb-6" />

    <!-- 顶部指标行 -->
    <div class="top-kpi-row mb-6">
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

      <div class="center-context-box">
        <div class="ai-prompt-bar" @click="userStore.aiChatOpen = true">
          <div class="ai-robot-avatar">🤖</div>
          <div class="ai-prompt-bubble">
            <span class="bubble-txt">想对比车间各班组达成率、良率差异或跨班组人力调配方案？</span>
            <strong class="ai-click-hint">[AI车间分析]</strong>
          </div>
        </div>
        <div class="line-selector-bar">
          <span style="display: inline-flex; align-items: center; gap: 8px;">
            <el-button
              v-if="canBackToDirector"
              size="small"
              type="warning"
              plain
              style="height: 24px; padding: 0 8px; font-size: 11.5px;"
              @click="backToDirector"
            >
              ← 返回总监视图
            </el-button>
            <span>
              车间:
              <el-select v-model="selectedWorkshop" filterable size="small" style="width: 150px; margin-left: 4px;" @change="onWorkshopChange">
                <el-option
                  v-for="w in data.workshop_options || []"
                  :key="w.workshop_code"
                  :label="`${w.workshop_name} (${w.headcount}人)`"
                  :value="w.workshop_code"
                />
              </el-select>
            </span>
          </span>
          <span>
            下钻班组:
            <el-select v-model="drillTeam" placeholder="切换班组长视图" size="small" style="width: 155px; margin-left: 4px;" @change="drillToTeam">
              <el-option
                v-for="t in data.teams || []"
                :key="t.team_code"
                :label="t.team_name"
                :value="t.team_code"
              />
            </el-select>
          </span>
        </div>
      </div>

      <div class="rings-group">
        <div class="ring-card" @click="goPage('/report/production')">
          <div class="ring-circle ring-pct ring-green">{{ data.rings?.achievement_rate != null ? `${data.rings.achievement_rate}%` : '-' }}</div>
          <div class="ring-meta">
            <div class="ring-title">车间达成率</div>
            <div class="ring-link">明细 &gt;</div>
          </div>
        </div>
        <div class="ring-card" @click="goPage('/report/production')">
          <div class="ring-circle ring-pct ring-cyan">{{ data.rings?.fpy != null ? `${data.rings.fpy}%` : '-' }}</div>
          <div class="ring-meta">
            <div class="ring-title">综合良率</div>
            <div class="ring-link">分析 &gt;</div>
          </div>
        </div>
        <div class="ring-card">
          <div class="ring-circle ring-amber">{{ data.rings?.lagging_teams ?? 0 }}</div>
          <div class="ring-meta">
            <div class="ring-title">滞后班组</div>
            <div class="ring-link" style="color: #fbbf24;">督办 &gt;</div>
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

    <!-- 主体三栏一屏 -->
    <div class="main-grid">
      <!-- 左列：班组作战赛马榜 + 班组负荷对比 -->
      <div class="col-left">
        <div class="cyber-panel panel-flex" style="flex: 1.25;">
          <div class="cyber-panel-header">
            <span class="cyber-panel-title">车间各班组实时作战看板</span>
          </div>
          <div class="panel-body team-cards-list">
            <div
              v-for="(t, idx) in data.teams || []"
              :key="t.team_code"
              class="team-race-card"
              :class="{ 'is-warning': t.status === 'warning' }"
              @click="drillToTeam(t.team_code)"
            >
              <div class="tr-top">
                <span class="tr-name">{{ idx + 1 }}. {{ t.team_name }} ({{ t.leader_name }})</span>
                <el-button size="small" :type="t.status === 'warning' ? 'warning' : 'primary'" style="height:20px;padding:0 6px;font-size:10.5px;">
                  下钻 &gt;
                </el-button>
              </div>
              <div class="tr-metrics">
                <span>出勤: <strong :style="{ color: t.actual_count < t.headcount ? '#fbbf24' : '#4ade80' }">{{ t.actual_count }}/{{ t.headcount }}</strong></span>
                <span>达成: <strong :style="{ color: t.achievement_rate < 90 ? '#fbbf24' : '#4ade80' }">{{ t.achievement_rate }}%</strong></span>
                <span>FPY: <strong style="color:#00f0ff">{{ t.fpy }}%</strong></span>
              </div>
              <div class="tr-note">{{ t.note }}</div>
            </div>
          </div>
        </div>

        <div class="cyber-panel panel-flex" style="flex: 0.9;">
          <div class="cyber-panel-header">
            <span class="cyber-panel-title">各班组加班工时与人力负荷</span>
          </div>
          <div class="panel-body">
            <div class="load-list">
              <div v-for="t in data.teams || []" :key="t.team_code" class="load-row">
                <div class="load-label">{{ t.team_name }} ({{ t.ot_avg }}H)</div>
                <el-progress
                  :percentage="t.ot_load_pct"
                  :stroke-width="8"
                  :color="t.ot_load_pct > 75 ? '#f59e0b' : (t.ot_load_pct < 58 ? '#4ade80' : '#00d4ff')"
                  style="flex: 1;"
                />
              </div>
            </div>

            <div class="cross-dispatch-box">
              <div class="cd-title">📌 跨组调度建议：外包组 → 中包二组支援1人(3H)</div>
              <el-button size="small" type="primary" @click="approveCrossTeam" style="height:24px;padding:0 10px;font-size:11px;">
                ✅ 一键批准调配
              </el-button>
            </div>
          </div>
        </div>
      </div>

      <!-- 中列：AI 车间运营指南 -->
      <div class="col-center cyber-panel">
        <div class="ai-header-ribbon">
          <span>AI 车间运营指南</span>
        </div>

        <div class="ai-quadrant-grid">
          <div class="ai-card">
            <div class="ai-card-head">
              <span class="ai-card-title">👥 班组协同与人力指南</span>
            </div>
            <p class="ai-p">{{ data.ai_guides?.team_coord }}</p>
          </div>
          <div class="ai-card">
            <div class="ai-card-head">
              <span class="ai-card-title">📦 车间质量与FPY指南</span>
            </div>
            <p class="ai-p">{{ data.ai_guides?.quality }}</p>
          </div>

          <div class="ai-brain-center">
            <HolographicBrainCore theme="cyan" />
          </div>

          <div class="ai-card ai-card-green">
            <div class="ai-card-head">
              <span class="ai-card-title" style="color:#4ade80;">🛠️ 车间设备与点检总览</span>
            </div>
            <p class="ai-p">{{ data.ai_guides?.equipment }}</p>
          </div>
          <div class="ai-card">
            <div class="ai-card-head">
              <span class="ai-card-title">📈 车间订单交付进度</span>
            </div>
            <p class="ai-p">{{ data.ai_guides?.delivery }}</p>
          </div>
        </div>

        <div class="ai-advice-box exec-report-hub">
          <div class="ai-advice-head">
            <span style="color: #00f0ff;">📊 车间经营报表中心（日 / 周 / 月 · 管辖车间权限范围）</span>
            <div class="advice-actions">
              <el-button size="small" type="warning" plain @click="wipModalVisible = true">📦 WIP报表</el-button>
              <el-button size="small" type="info" plain @click="invModalVisible = true">🏭 物料库存</el-button>
              <el-button size="small" type="primary" :disabled="!(data.teams && data.teams.length)" @click="drillToTeam(data.teams[0].team_code)">🔍 下钻班组长</el-button>
              <el-button size="small" type="success" @click="userStore.openManualMaint('equipment')">🛠️ 录入设备台账</el-button>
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

      <!-- 右列：各班组良率走势 & 车间设备人工点检闭环 -->
      <div class="col-right">
        <div class="cyber-panel panel-flex" style="flex: 1.05;">
          <div class="cyber-panel-header">
            <span class="cyber-panel-title">各班组良率(FPY)与近7日趋势</span>
          </div>
          <div class="panel-body">
            <el-table :data="data.teams || []" size="small" stripe style="flex-shrink: 0;">
              <el-table-column prop="team_name" label="班组" min-width="95" show-overflow-tooltip />
              <el-table-column prop="achievement_rate" label="达成率" width="60" align="center">
                <template #default="{ row }">{{ row.achievement_rate != null ? `${row.achievement_rate}%` : '-' }}</template>
              </el-table-column>
              <el-table-column prop="fpy" label="FPY" width="62" align="center">
                <template #default="{ row }">
                  <span style="color:#00f0ff;font-weight:bold;">{{ row.fpy != null ? `${row.fpy}%` : '-' }}</span>
                </template>
              </el-table-column>
              <el-table-column prop="score_avg" label="考评" width="54" align="center">
                <template #default="{ row }">{{ row.score_avg != null ? row.score_avg : '-' }}</template>
              </el-table-column>
            </el-table>
            <div ref="trendChartRef" class="trend-chart"></div>
          </div>
        </div>

        <div class="cyber-panel panel-flex" style="flex: 1;">
          <div class="cyber-panel-header">
            <span class="cyber-panel-title">车间设备人工点检闭环</span>
            <el-button size="small" type="success" plain @click="userStore.openManualMaint('equipment')" style="height:20px;padding:0 6px;font-size:10.5px;">
              台账管理
            </el-button>
          </div>
          <div class="panel-body">
            <div class="eq-stat-row">
              <div class="eq-stat-box">
                <div class="es-num" style="color:#4ade80;">{{ data.equipment_summary?.inspected ?? 0 }}/{{ data.equipment_summary?.total ?? 0 }}</div>
                <div class="es-lbl">今日已点检</div>
              </div>
              <div class="eq-stat-box">
                <div class="es-num" style="color:#fbbf24;">{{ data.equipment_summary?.maint_due ?? 0 }}</div>
                <div class="es-lbl">待保养确认</div>
              </div>
              <div class="eq-stat-box">
                <div class="es-num" style="color:#00f0ff;">{{ data.equipment_summary?.repairing ?? 0 }}</div>
                <div class="es-lbl">故障维修</div>
              </div>
            </div>
            <div class="table-flex-wrap">
              <el-table :data="data.equipment_summary?.checklist || []" size="small" height="100%" stripe>
                <el-table-column prop="equipment_code" label="编号" width="80" />
                <el-table-column prop="equipment_name" label="设备名称" min-width="95" show-overflow-tooltip />
                <el-table-column prop="inspector_name" label="责任人" width="60" />
                <el-table-column label="状态" width="68" align="center">
                  <template #default="{ row }">
                    <el-tag size="small" :type="row.status === 'RUNNING' && row.today_inspected ? 'success' : 'warning'">
                      {{ row.status === 'MAINT_DUE' ? '待保养' : (row.today_inspected ? '已点检' : '待点检') }}
                    </el-tag>
                  </template>
                </el-table-column>
              </el-table>
            </div>
          </div>
        </div>
      </div>
    </div>

    <AttendanceDetailModal
      v-model="attModalVisible"
      :initial-tab="attModalTab"
      :metrics="data.pedestal_details"
      :scope-title="data.workshop_code || '本车间'"
    />

    <ExecutiveReportModal
      v-model="execReportVisible"
      :initial-type="execReportType"
      :initial-period="execReportPeriod"
      :default-workshop="selectedWorkshop || data.workshop_code || ''"
    />

    <WipReportModal
      v-model:visible="wipModalVisible"
      :default-workshop="selectedWorkshop || data.workshop_code || ''"
    />

    <MaterialInventoryModal
      v-model:visible="invModalVisible"
      :default-workshop="selectedWorkshop || data.workshop_code || ''"
    />
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, nextTick } from 'vue'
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
const selectedWorkshop = ref(userStore.activeWorkshopCode || '')
const drillTeam = ref('')

const canBackToDirector = computed(() =>
  ['PLANT_DIRECTOR', 'SYS_ADMIN', 'EXECUTIVE_VIEWER', 'DATA_ADMIN'].includes(userStore.userInfo?.role || '')
)
const backToDirector = () => {
  userStore.setViewScope({ role: 'PLANT_DIRECTOR' })
}

const trendChartRef = ref<HTMLElement | null>(null)
let trendChart: echarts.ECharts | null = null

const fetchData = async () => {
  loading.value = true
  try {
    const res = await axios.get('/api/v1/cockpit/workshop-manager', {
      params: { workshop_code: selectedWorkshop.value, date: dayjs().format('YYYY-MM-DD') }
    })
    data.value = res.data || {}
    if (data.value?.workshop_code && selectedWorkshop.value !== data.value.workshop_code) {
      selectedWorkshop.value = data.value.workshop_code
      userStore.setViewScope({ workshopCode: data.value.workshop_code })
    }
    await nextTick()
    renderTrendChart()
  } catch (e) {
    ElMessage.error('获取车间经理驾驶舱数据失败')
  } finally {
    loading.value = false
  }
}

const renderTrendChart = () => {
  if (!trendChartRef.value) return
  if (!trendChart) trendChart = echarts.init(trendChartRef.value)
  const list = data.value.fpy_trend || []
  trendChart.setOption({
    grid: { top: 14, bottom: 20, left: 38, right: 12 },
    tooltip: { trigger: 'axis', backgroundColor: '#071636', borderColor: '#00d4ff', textStyle: { color: '#e2e8f0' } },
    xAxis: {
      type: 'category',
      data: list.map((i: any) => i.day),
      axisLabel: { color: '#93c5fd', fontSize: 10 },
      axisLine: { lineStyle: { color: '#1e4b94' } }
    },
    yAxis: {
      type: 'value',
      min: 97,
      max: 100,
      axisLabel: { color: '#93c5fd', fontSize: 10, formatter: '{value}%' },
      splitLine: { lineStyle: { color: 'rgba(30,75,148,0.4)' } }
    },
    series: [
      {
        name: '车间FPY良率',
        type: 'line',
        smooth: true,
        data: list.map((i: any) => i.fpy),
        lineStyle: { color: '#00f0ff', width: 2.5 },
        itemStyle: { color: '#00f0ff' },
        areaStyle: {
          color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: 'rgba(0, 240, 255, 0.35)' },
            { offset: 1, color: 'rgba(0, 240, 255, 0.02)' }
          ])
        }
      }
    ]
  })
}

const onWorkshopChange = (ws: string) => {
  userStore.setViewScope({ workshopCode: ws })
  fetchData()
}

const drillToTeam = (teamCode: string) => {
  if (!teamCode) return
  userStore.setViewScope({
    role: 'TEAM_LEADER',
    workshopCode: selectedWorkshop.value,
    teamCode
  })
}

const goPage = (path: string) => router.push(path)
const handleResize = () => trendChart?.resize()

onMounted(() => {
  fetchData()
  window.addEventListener('resize', handleResize)
})

onUnmounted(() => {
  window.removeEventListener('resize', handleResize)
  trendChart?.dispose()
})
</script>

<style scoped>
.mgr-cockpit {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  overflow: hidden;
}
.mb-6 { margin-bottom: 6px; }

.top-kpi-row {
  flex-shrink: 0;
  display: grid;
  grid-template-columns: minmax(290px, 1.05fr) minmax(350px, 1.35fr) minmax(320px, 1.15fr);
  gap: 8px;
  align-items: center;
}
.pedestals-group { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 4px; width: 100%; }
.center-context-box { display: flex; flex-direction: column; gap: 4px; min-width: 0; }

.ai-prompt-bar { display: flex; align-items: center; gap: 8px; cursor: pointer; }
.ai-robot-avatar {
  width: 32px; height: 32px; border-radius: 50%; background: #103478; border: 2px solid #00f0ff;
  display: flex; align-items: center; justify-content: center; font-size: 16px; flex-shrink: 0;
}
.ai-prompt-bubble {
  flex: 1; min-width: 0; padding: 4px 10px; background: linear-gradient(90deg, #172554, #0f2d66);
  border: 1px solid #38bdf8; border-radius: 4px; font-size: clamp(11px, 0.75vw, 12px); color: #e0f2fe;
  display: flex; justify-content: space-between; align-items: center; gap: 6px;
}
.bubble-txt { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ai-click-hint { color: #00f0ff; flex-shrink: 0; }
.line-selector-bar {
  display: flex; align-items: center; justify-content: space-between; gap: 6px;
  padding: 3px 10px; background: rgba(10, 32, 78, 0.85); border: 1px solid #1d4ed8;
  border-radius: 4px; font-size: 11.5px; color: #93c5fd; white-space: nowrap;
}

.rings-group { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 4px; }
.ring-card { display: flex; align-items: center; gap: 5px; cursor: pointer; min-width: 0; }
.ring-circle {
  width: 44px; height: 44px; border-radius: 50%; display: flex; align-items: center; justify-content: center;
  font-size: 15px; font-weight: 800; background: #07193e; flex-shrink: 0;
}
.ring-circle.ring-pct { font-size: 11px; }
.ring-green { border: 2.5px solid #4ade80; color: #4ade80; }
.ring-cyan { border: 2.5px solid #00f0ff; color: #00f0ff; }
.ring-amber { border: 2.5px solid #fbbf24; color: #fbbf24; }
.ring-red { border: 2.5px solid #f87171; color: #f87171; }
.ring-meta { min-width: 0; }
.ring-title { font-size: clamp(10px, 0.68vw, 11px); color: #bae6fd; line-height: 1.15; }
.ring-link { font-size: 10px; color: #38bdf8; }

.main-grid {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(290px, 26%) minmax(420px, 1fr) minmax(300px, 27%);
  gap: 8px;
}
.col-left, .col-right { min-height: 0; display: flex; flex-direction: column; gap: 6px; }
.panel-flex { display: flex; flex-direction: column; min-height: 0; }
.panel-body { flex: 1; min-height: 0; display: flex; flex-direction: column; padding: 6px 8px; overflow: hidden; }
.table-flex-wrap { flex: 1; min-height: 0; overflow: hidden; }

.team-cards-list { display: flex; flex-direction: column; justify-content: space-between; gap: 5px; overflow-y: auto; }
.team-race-card {
  padding: 5px 8px; border-radius: 4px; background: rgba(11, 37, 89, 0.72);
  border: 1px solid #1e4b94; cursor: pointer; transition: all 0.2s;
}
.team-race-card:hover { border-color: #00f0ff; transform: translateX(2px); }
.team-race-card.is-warning { background: rgba(39, 28, 36, 0.85); border-color: #f59e0b; }
.tr-top { display: flex; justify-content: space-between; align-items: center; margin-bottom: 2px; }
.tr-name { font-size: 12px; font-weight: bold; color: #00f0ff; }
.team-race-card.is-warning .tr-name { color: #fbbf24; }
.tr-metrics { display: flex; justify-content: space-between; font-size: 11px; color: #cbd5e1; }
.tr-note { font-size: 10.5px; color: #93c5fd; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

.load-list { flex: 1; display: flex; flex-direction: column; justify-content: space-evenly; }
.load-row { display: flex; align-items: center; gap: 8px; }
.load-label { width: 132px; font-size: 11px; color: #cbd5e1; flex-shrink: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.cross-dispatch-box {
  margin-top: 4px; padding: 6px 8px; background: rgba(8, 28, 66, 0.85);
  border: 1px solid #2563eb; border-radius: 4px; flex-shrink: 0;
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
}
.cd-title { font-size: 11px; font-weight: bold; color: #00f0ff; }

.col-center { display: flex; flex-direction: column; min-height: 0; padding: 6px 10px; }
.ai-header-ribbon {
  flex-shrink: 0; align-self: center; padding: 2px 38px; background: #0d2b64; border: 1.5px solid #00f0ff;
  clip-path: polygon(8% 0, 92% 0, 100% 100%, 0% 100%);
  color: #ffffff; font-size: clamp(13px, 1vw, 15px); font-weight: 900; font-style: italic; margin-bottom: 6px;
}
.ai-quadrant-grid {
  position: relative; flex: 1.45; min-height: 0; display: grid;
  grid-template-columns: 1fr 1fr; grid-template-rows: 1fr 1fr; gap: 8px 10px; margin-bottom: 8px;
}
.ai-brain-center {
  position: absolute; left: 50%; top: 50%; transform: translate(-50%, -50%);
  width: 92%; max-width: 560px; height: 98%; pointer-events: none; z-index: 1;
}
.ai-card {
  position: relative; z-index: 2; background: rgba(7, 23, 58, 0.68); backdrop-filter: blur(2px);
  border: 1px solid rgba(0, 212, 255, 0.72);
  border-radius: 4px; padding: 6px 8px; min-height: 0; display: flex; flex-direction: column; overflow: hidden;
}
.ai-card-green { border-color: #10b981; }
.ai-card-head { margin-bottom: 4px; flex-shrink: 0; }
.ai-card-title { font-size: clamp(11.5px, 0.8vw, 13px); font-weight: bold; color: #00f0ff; }
.ai-p { font-size: clamp(10.5px, 0.74vw, 11.5px); line-height: 1.5; color: #e2e8f0; margin: 0; overflow-y: auto; flex: 1; }

.ai-advice-box {
  flex: 0.75; min-height: 0; background: rgba(8, 28, 66, 0.94); border: 1.5px solid #00f0ff; border-radius: 4px;
  padding: 6px 10px; display: flex; flex-direction: column; overflow: hidden;
}
.ai-advice-head {
  display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 6px;
  padding-bottom: 4px; border-bottom: 1px solid #1e4b94; font-size: clamp(12px, 0.85vw, 13.5px); font-weight: bold; color: #ffffff; flex-shrink: 0;
}
.advice-actions { display: flex; gap: 5px; }
.ai-advice-lines { margin-top: 4px; font-size: clamp(10.5px, 0.74vw, 11.5px); line-height: 1.55; color: #dbeafe; overflow-y: auto; flex: 1; }
.ai-advice-lines p { margin: 0; }

.trend-chart { flex: 1; min-height: 100px; width: 100%; margin-top: 4px; }
.eq-stat-row { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; margin-bottom: 6px; flex-shrink: 0; }
.eq-stat-box {
  padding: 5px; text-align: center; background: #06283d; border: 1px solid #1e4b94; border-radius: 4px;
}
.es-num { font-size: 16px; font-weight: 800; }
.es-lbl { font-size: 10px; color: #bae6fd; margin-top: 1px; }

@media (max-width: 1180px) {
  .mgr-cockpit { height: auto; overflow: visible; }
  .top-kpi-row, .main-grid { grid-template-columns: 1fr; }
  .ai-brain-center { display: none; }
  .ai-quadrant-grid { gap: 8px; }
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
