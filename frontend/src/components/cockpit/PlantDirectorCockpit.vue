<template>
  <div class="dir-cockpit" v-loading="loading" element-loading-background="rgba(3, 9, 26, 0.72)">
    <AlertMarqueeBar :alerts="data.alerts || []" title="事业部战略播报" class="mb-6" />

    <!-- 顶部战略指标行 -->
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
          <div class="ai-robot-avatar" style="border-color: #facc15;">🤖</div>
          <div class="ai-prompt-bubble" style="border-color: #facc15;">
            <span class="bubble-txt">想了解全厂各车间订单准时交付率(OTD)、人效指数与合规概况？</span>
            <strong style="color: #facc15; flex-shrink: 0;">[AI经营问答]</strong>
          </div>
        </div>
        <div class="line-selector-bar" style="border-color: rgba(250, 204, 21, 0.55);">
          <span style="display: inline-flex; align-items: center; gap: 4px;">
            事业部:
            <el-select
              v-model="selectedBu"
              placeholder="全部事业部"
              clearable
              size="small"
              style="width: 195px;"
              @change="fetchData"
            >
              <el-option
                v-for="bu in data.business_unit_options || []"
                :key="bu"
                :label="bu"
                :value="bu"
              />
            </el-select>
          </span>
          <div class="drill-selects">
            <span>穿透:</span>
            <el-select v-model="drillWs" filterable placeholder="选择车间(经理)" size="small" style="width: 155px;" @change="drillToManager">
              <el-option
                v-for="w in data.workshops || []"
                :key="w.workshop_code"
                :label="`${w.workshop_name} (${w.headcount}人)`"
                :value="w.workshop_code"
              />
            </el-select>
          </div>
        </div>
      </div>

      <div class="rings-group">
        <div class="ring-card">
          <div class="ring-circle ring-pct ring-green">{{ data.rings?.plant_achievement_rate != null ? `${data.rings.plant_achievement_rate}%` : '-' }}</div>
          <div class="ring-meta">
            <div class="ring-title">全厂达成</div>
          </div>
        </div>
        <div class="ring-card">
          <div class="ring-circle ring-pct ring-cyan">{{ data.rings?.plant_fpy != null ? `${data.rings.plant_fpy}%` : '-' }}</div>
          <div class="ring-meta">
            <div class="ring-title">直通良率</div>
          </div>
        </div>
        <div class="ring-card">
          <div class="ring-circle ring-pct ring-blue">{{ data.rings?.otd_rate != null ? `${data.rings.otd_rate}%` : '-' }}</div>
          <div class="ring-meta">
            <div class="ring-title">交付 OTD</div>
          </div>
        </div>
        <div class="ring-card">
          <div class="ring-circle ring-pct ring-purple">{{ data.hr_compliance?.work_cert_rate != null ? `${data.hr_compliance.work_cert_rate}%` : '-' }}</div>
          <div class="ring-meta">
            <div class="ring-title">上岗证率</div>
          </div>
        </div>
      </div>
    </div>

    <!-- 主体三栏一屏 -->
    <div class="main-grid">
      <!-- 左列：事业部核心车间总览 + 人效与考评合规分布 -->
      <div class="col-left">
        <div class="cyber-panel cyber-panel-gold panel-flex" style="flex: 1.05;">
          <div class="cyber-panel-header">
            <span class="cyber-panel-title">核心车间运行总览 (点击进入经理视角)</span>
          </div>
          <div class="panel-body">
            <div class="table-flex-wrap">
              <el-table :data="data.workshops || []" size="small" height="100%" stripe @row-click="(r: any) => drillToManager(r.workshop_code)" style="cursor: pointer;">
                <el-table-column prop="workshop_name" label="车间" min-width="92" show-overflow-tooltip>
                  <template #default="{ row }">
                    <strong style="color: #00f0ff;">{{ row.workshop_name }}</strong>
                  </template>
                </el-table-column>
                <el-table-column prop="manager_name" label="负责人" width="60" show-overflow-tooltip />
                <el-table-column prop="attendance" label="出勤/人数" width="68" align="center" />
                <el-table-column prop="work_cert_rate" label="上岗证" width="56" align="center">
                  <template #default="{ row }">
                    <span :style="{ color: row.work_cert_rate < 80 ? '#fbbf24' : '#4ade80', fontWeight: 'bold' }">
                      {{ row.work_cert_rate }}%
                    </span>
                  </template>
                </el-table-column>
                <el-table-column prop="equipment_count" label="设备" width="46" align="center">
                  <template #default="{ row }">
                    <span :style="{ color: row.equipment_count > 0 ? '#38bdf8' : '#64748b' }">{{ row.equipment_count }}</span>
                  </template>
                </el-table-column>
                <el-table-column label="穿透" width="48" align="center">
                  <template #default="{ row }">
                    <el-button type="primary" link size="small" @click.stop="drillToManager(row.workshop_code)">进入</el-button>
                  </template>
                </el-table-column>
              </el-table>
            </div>
          </div>
        </div>

        <div class="cyber-panel cyber-panel-gold panel-flex" style="flex: 1;">
          <div class="cyber-panel-header">
            <span class="cyber-panel-title">全厂人效、资质与月度考评</span>
          </div>
          <div class="panel-body hr-body">
            <div>
              <div class="sub-sec-title">1. 全厂员工月度考评得分分布 (基准80分)</div>
              <div class="grade-dist-grid">
                <div class="gd-box gd-s">
                  <div class="gd-tier">S级 (≥95)</div>
                  <div class="gd-cnt">{{ data.hr_compliance?.grade_dist?.S ?? 0 }} 人</div>
                </div>
                <div class="gd-box gd-a">
                  <div class="gd-tier">A级 (85-94)</div>
                  <div class="gd-cnt">{{ data.hr_compliance?.grade_dist?.A ?? 0 }} 人</div>
                </div>
                <div class="gd-box gd-b">
                  <div class="gd-tier">B级 (80-84)</div>
                  <div class="gd-cnt">{{ data.hr_compliance?.grade_dist?.B ?? 0 }} 人</div>
                </div>
                <div class="gd-box gd-c">
                  <div class="gd-tier">C级 (&lt;80)</div>
                  <div class="gd-cnt">{{ data.hr_compliance?.grade_dist?.C ?? 0 }} 人</div>
                </div>
              </div>
            </div>

            <div>
              <div class="sub-sec-title">2. 盖雅考勤同步与工时概览</div>
              <div class="ot-bar-track">
                <div class="ot-seg-safe" style="flex: 1;"></div>
              </div>
              <div class="ot-legend">
                <span style="color:#4ade80;">● 已同步考勤人数: {{ data.hr_compliance?.overtime_dist?.safe ?? 0 }}人</span>
                <span style="color:#94a3b8;">（当前无月36H加班红线限制）</span>
              </div>
            </div>

            <div class="cert-summary">
              健康证有效率：<strong style="color:#4ade80;">{{ data.hr_compliance?.health_cert_rate ?? 0 }}%</strong>
              &nbsp;|&nbsp;
              上岗证有效率：<strong style="color:#38bdf8;">{{ data.hr_compliance?.work_cert_rate ?? 0 }}%</strong>
            </div>
          </div>
        </div>
      </div>

      <!-- 中列：AI 事业部战略大脑 -->
      <div class="col-center cyber-panel cyber-panel-gold">
        <div class="ai-header-ribbon gold-ribbon">
          <span>AI 事业部战略大脑</span>
        </div>

        <div class="ai-quadrant-grid">
          <div class="ai-card">
            <div class="ai-card-head"><span class="ai-card-title">👥 组织与人效指南</span></div>
            <p class="ai-p">{{ data.ai_guides?.org }}</p>
          </div>
          <div class="ai-card">
            <div class="ai-card-head"><span class="ai-card-title">💎 全厂质量与成本指南</span></div>
            <p class="ai-p">{{ data.ai_guides?.quality }}</p>
          </div>

          <div class="ai-brain-center">
            <HolographicBrainCore theme="gold" />
          </div>

          <div class="ai-card ai-card-green">
            <div class="ai-card-head"><span class="ai-card-title" style="color:#4ade80;">🏭 设备资产与维保体系</span></div>
            <p class="ai-p">{{ data.ai_guides?.equipment }}</p>
          </div>
          <div class="ai-card">
            <div class="ai-card-head"><span class="ai-card-title">🚀 主计划与交付指南</span></div>
            <p class="ai-p">{{ data.ai_guides?.delivery }}</p>
          </div>
        </div>

        <div class="ai-advice-box exec-report-hub" style="border-color: rgba(250, 204, 21, 0.7);">
          <div class="ai-advice-head">
            <span style="color: #fde047;">📊 总监经营报表中心（日 / 周 / 月 · 支持按事业部与车间筛选）</span>
            <div class="advice-actions">
              <el-button size="small" type="warning" plain @click="wipModalVisible = true">📦 WIP报表</el-button>
              <el-button size="small" type="info" plain @click="invModalVisible = true">🏭 物料库存</el-button>
              <el-button size="small" type="primary" :disabled="!(data.workshops && data.workshops.length)" @click="drillToManager(data.workshops[0].workshop_code)">🏭 下钻：车间经理</el-button>
              <el-button size="small" type="success" :disabled="!(data.workshops && data.workshops.length)" @click="drillToTeam(data.workshops[0].workshop_code)">👷 下钻：班组长</el-button>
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

      <!-- 右列：五大车间对比柱状图 & 全域系统互联状态 -->
      <div class="col-right">
        <div class="cyber-panel cyber-panel-gold panel-flex" style="flex: 1;">
          <div class="cyber-panel-header">
            <span class="cyber-panel-title">全厂核心车间在职人数与持证率 (TOP 10)</span>
          </div>
          <div class="panel-body">
            <div ref="wsChartRef" class="ws-bar-chart"></div>
          </div>
        </div>

        <div class="cyber-panel cyber-panel-gold panel-flex" style="flex: 1.05;">
          <div class="cyber-panel-header">
            <span class="cyber-panel-title">全域系统互联与数据中台状态</span>
          </div>
          <div class="panel-body integration-list">
            <div v-for="(item, idx) in data.integrations || []" :key="idx" class="int-card">
              <div class="int-head">
                <span class="int-name">● {{ item.name }}</span>
                <el-tag size="small" type="success">{{ item.status }}</el-tag>
              </div>
              <div class="int-desc">{{ item.desc }}</div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <AttendanceDetailModal
      v-model="attModalVisible"
      :initial-tab="attModalTab"
      :metrics="data.pedestal_details"
      :scope-title="selectedBu || '全部事业部（正式生产车间）'"
    />

    <ExecutiveReportModal
      v-model="execReportVisible"
      :initial-type="execReportType"
      :initial-period="execReportPeriod"
    />

    <WipReportModal
      v-model:visible="wipModalVisible"
      :default-business-unit="selectedBu || ''"
    />

    <MaterialInventoryModal
      v-model:visible="invModalVisible"
    />
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted, nextTick } from 'vue'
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

// 可扩展报表目录：后期新增报表只需在此数组追加配置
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

const userStore = useUserStore()
const loading = ref(false)
const data = ref<any>({})
const selectedBu = ref('')
const drillWs = ref('')

const wsChartRef = ref<HTMLElement | null>(null)
let wsChart: echarts.ECharts | null = null

const fetchData = async () => {
  loading.value = true
  try {
    const res = await axios.get('/api/v1/cockpit/plant-director', {
      params: {
        date: dayjs().format('YYYY-MM-DD'),
        business_unit: selectedBu.value || undefined,
      }
    })
    data.value = res.data || {}
    await nextTick()
    renderWsChart()
  } catch (e) {
    ElMessage.error('获取总监全局驾驶舱数据失败')
  } finally {
    loading.value = false
  }
}

const renderWsChart = () => {
  if (!wsChartRef.value) return
  if (!wsChart) wsChart = echarts.init(wsChartRef.value)
  const list = (data.value.workshops || []).slice(0, 10)
  wsChart.setOption({
    tooltip: { trigger: 'axis', backgroundColor: '#071636', borderColor: '#facc15', textStyle: { color: '#e2e8f0' } },
    legend: {
      top: 0,
      textStyle: { color: '#cbd5e1', fontSize: 10.5 }
    },
    grid: { top: 28, bottom: 32, left: 38, right: 38 },
    xAxis: {
      type: 'category',
      data: list.map((w: any) => w.workshop_name.replace('生产车间', '').replace('车间', '')),
      axisLabel: { color: '#93c5fd', fontSize: 10, rotate: 20 },
      axisLine: { lineStyle: { color: '#1e4b94' } }
    },
    yAxis: [
      {
        type: 'value',
        name: '人数',
        nameTextStyle: { color: '#93c5fd', fontSize: 10 },
        axisLabel: { color: '#93c5fd', fontSize: 10 },
        splitLine: { lineStyle: { color: 'rgba(30,75,148,0.4)' } }
      },
      {
        type: 'value',
        min: 0,
        max: 100,
        axisLabel: { color: '#4ade80', fontSize: 10, formatter: '{value}%' },
        splitLine: { show: false }
      }
    ],
    series: [
      {
        name: '在职人数',
        type: 'bar',
        barWidth: 12,
        yAxisIndex: 0,
        itemStyle: { color: '#00d4ff', borderRadius: [3, 3, 0, 0] },
        data: list.map((w: any) => w.headcount)
      },
      {
        name: '上岗证有效率(%)',
        type: 'line',
        yAxisIndex: 1,
        smooth: true,
        itemStyle: { color: '#4ade80' },
        lineStyle: { color: '#4ade80', width: 2 },
        data: list.map((w: any) => w.work_cert_rate)
      }
    ]
  })
}

const drillToManager = (workshopCode: string) => {
  if (!workshopCode) return
  userStore.setViewScope({ role: 'WORKSHOP_MANAGER', workshopCode })
}

const drillToTeam = (workshopCode: string) => {
  if (!workshopCode) return
  userStore.setViewScope({ role: 'TEAM_LEADER', workshopCode, teamCode: '' })
}

const handleResize = () => wsChart?.resize()

onMounted(() => {
  fetchData()
  window.addEventListener('resize', handleResize)
})

onUnmounted(() => {
  window.removeEventListener('resize', handleResize)
  wsChart?.dispose()
})
</script>

<style scoped>
.dir-cockpit {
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
  width: 32px; height: 32px; border-radius: 50%; background: #103478; border: 2px solid #facc15;
  display: flex; align-items: center; justify-content: center; font-size: 16px; flex-shrink: 0;
}
.ai-prompt-bubble {
  flex: 1; min-width: 0; padding: 4px 10px; background: linear-gradient(90deg, #172554, #0f2d66);
  border: 1px solid #facc15; border-radius: 4px; font-size: clamp(11px, 0.75vw, 12px); color: #fef08a;
  display: flex; justify-content: space-between; align-items: center; gap: 6px;
}
.bubble-txt { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.line-selector-bar {
  display: flex; align-items: center; justify-content: space-between; gap: 6px;
  padding: 3px 10px; background: rgba(10, 32, 78, 0.85); border: 1px solid #1d4ed8;
  border-radius: 4px; font-size: 11.5px; color: #93c5fd; white-space: nowrap;
}
.drill-selects { display: flex; align-items: center; gap: 6px; }

.rings-group { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 4px; }
.ring-card { display: flex; align-items: center; gap: 5px; min-width: 0; }
.ring-circle {
  width: 44px; height: 44px; border-radius: 50%; display: flex; align-items: center; justify-content: center;
  font-size: 11px; font-weight: 800; background: #07193e; flex-shrink: 0;
}
.ring-green { border: 2.5px solid #4ade80; color: #4ade80; }
.ring-cyan { border: 2.5px solid #00f0ff; color: #00f0ff; }
.ring-blue { border: 2.5px solid #38bdf8; color: #38bdf8; }
.ring-purple { border: 2.5px solid #c084fc; color: #c084fc; }
.ring-meta { min-width: 0; }
.ring-title { font-size: clamp(10px, 0.68vw, 11px); color: #bae6fd; line-height: 1.15; }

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

.hr-body { justify-content: space-between; gap: 6px; overflow-y: auto; }
.sub-sec-title { font-size: 11.5px; font-weight: bold; color: #93c5fd; margin-bottom: 5px; }
.grade-dist-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; }
.gd-box { padding: 5px 2px; border-radius: 4px; text-align: center; border: 1px solid; }
.gd-s { background: #0b2559; border-color: #00f0ff; color: #00f0ff; }
.gd-a { background: #062e22; border-color: #10b981; color: #4ade80; }
.gd-b { background: #0f2942; border-color: #38bdf8; color: #38bdf8; }
.gd-c { background: #2c1618; border-color: #f87171; color: #f87171; }
.gd-tier { font-size: 10px; font-weight: bold; }
.gd-cnt { font-size: 12px; font-weight: 800; margin-top: 2px; color: #ffffff; }

.ot-bar-track { display: flex; height: 11px; border-radius: 6px; overflow: hidden; background: #1e293b; }
.ot-seg-safe { background: #10b981; }
.ot-seg-warn { background: #f59e0b; }
.ot-seg-crit { background: #ef4444; }
.ot-legend { display: flex; justify-content: space-between; font-size: 10.5px; margin-top: 4px; }
.cert-summary { font-size: 11.5px; color: #e2e8f0; }

.col-center { display: flex; flex-direction: column; min-height: 0; padding: 6px 10px; }
.ai-header-ribbon {
  flex-shrink: 0; align-self: center; padding: 2px 38px; background: #0d2b64; border: 1.5px solid #facc15;
  clip-path: polygon(8% 0, 92% 0, 100% 100%, 0% 100%);
  color: #fde047; font-size: clamp(13px, 1vw, 15px); font-weight: 900; font-style: italic; margin-bottom: 6px;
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
  flex: 0.75; min-height: 0; background: rgba(8, 28, 66, 0.94); border: 1.5px solid #facc15; border-radius: 4px;
  padding: 6px 10px; display: flex; flex-direction: column; overflow: hidden;
}
.ai-advice-head {
  display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 6px;
  padding-bottom: 4px; border-bottom: 1px solid #1e4b94; font-size: clamp(12px, 0.85vw, 13.5px); font-weight: bold; flex-shrink: 0;
}
.advice-actions { display: flex; gap: 5px; }
.ai-advice-lines { margin-top: 4px; font-size: clamp(10.5px, 0.74vw, 11.5px); line-height: 1.55; color: #dbeafe; overflow-y: auto; flex: 1; }
.ai-advice-lines p { margin: 0; }

.exec-report-hub {
  display: flex;
  flex-direction: column;
  min-height: 0;
}
.report-three-cols {
  margin-top: 6px;
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}
.report-col {
  background: rgba(6, 22, 54, 0.85);
  border: 1px solid rgba(56, 189, 248, 0.35);
  border-radius: 6px;
  padding: 6px 8px;
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.report-col-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 12px;
  font-weight: 700;
  padding-bottom: 4px;
  border-bottom: 1px dashed rgba(148, 163, 184, 0.3);
}
.col-head-day { color: #38bdf8; }
.col-head-week { color: #4ade80; }
.col-head-month { color: #fde047; }
.col-tag {
  font-size: 10px;
  padding: 1px 5px;
  border-radius: 3px;
  background: rgba(148, 163, 184, 0.16);
  color: #cbd5e1;
}
.report-links {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.report-link-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 4px 7px;
  border-radius: 4px;
  background: rgba(14, 42, 92, 0.65);
  border: 1px solid transparent;
  color: #e2e8f0;
  font-size: 11.5px;
  cursor: pointer;
  transition: all 0.18s;
}
.report-link-item:hover {
  border-color: #fde047;
  background: rgba(30, 64, 135, 0.92);
  color: #ffffff;
  transform: translateX(2px);
}
.rl-arrow {
  font-size: 10.5px;
  color: #7dd3fc;
}

.ws-bar-chart { flex: 1; min-height: 120px; width: 100%; }
.integration-list { display: flex; flex-direction: column; justify-content: space-between; gap: 5px; overflow-y: auto; }
.int-card {
  padding: 6px 8px; border-radius: 4px; background: rgba(8, 28, 66, 0.82); border: 1px solid #1e4b94;
}
.int-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 2px; }
.int-name { font-size: 11.5px; font-weight: bold; color: #00f0ff; }
.int-desc { font-size: 10.5px; color: #cbd5e1; line-height: 1.35; }

@media (max-width: 1180px) {
  .dir-cockpit { height: auto; overflow: visible; }
  .top-kpi-row, .main-grid { grid-template-columns: 1fr; }
  .ai-brain-center { display: none; }
  .ai-quadrant-grid { gap: 8px; }
}
</style>
