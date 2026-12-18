<template>
  <div class="cyber-marquee-bar">
    <div class="cyber-marquee-badge">
      <el-icon><BellFilled /></el-icon>
      <span>{{ title }}</span>
    </div>

    <!-- 紧凑分类下拉筛选器（大幅节省横向空间） -->
    <div class="marquee-filter-compact" v-if="categoryStats.length > 1">
      <el-popover
        v-model:visible="filterPopoverVisible"
        trigger="click"
        placement="bottom-start"
        :width="290"
        popper-class="marquee-cat-popover"
      >
        <template #reference>
          <span
            class="filter-trigger"
            :class="{ filtered: activeCategory !== 'ALL' }"
            title="按异常分类筛选"
          >
            <span
              class="pill-dot"
              v-if="activeCategoryInfo.color"
              :style="{ background: activeCategoryInfo.color }"
            ></span>
            <span class="trigger-label">{{ activeCategoryInfo.label }}</span>
            <span class="pill-cnt">{{ activeCategoryInfo.count }}</span>
            <el-icon
              v-if="activeCategory !== 'ALL'"
              class="trigger-clear"
              title="恢复全部"
              @click.stop="selectCategory('ALL')"
            ><Close /></el-icon>
            <el-icon v-else class="trigger-arrow"><ArrowDown /></el-icon>
          </span>
        </template>

        <div class="popover-cat-header">
          <span>按异常类别筛选</span>
          <span class="popover-cat-total">共 {{ (alerts || []).length }} 条</span>
        </div>
        <div class="popover-cat-grid">
          <span
            v-for="cat in categoryStats"
            :key="cat.key"
            class="filter-pill"
            :class="{ active: activeCategory === cat.key }"
            @click="selectCategory(cat.key)"
          >
            <span class="pill-dot" v-if="cat.color" :style="{ background: cat.color }"></span>
            <span class="pill-name">{{ cat.label }}</span>
            <span class="pill-cnt">{{ cat.count }}</span>
          </span>
        </div>
      </el-popover>
    </div>

    <div ref="trackRef" class="cyber-marquee-track">
      <div
        v-if="filteredAlerts.length > 0"
        :key="marqueeAnimKey"
        class="cyber-marquee-content"
        :class="{ 'is-scrolling': loopDistance > 0, paused: detailVisible || filterPopoverVisible }"
        :style="marqueeStyle"
      >
        <div class="marquee-loop-unit" :style="{ paddingRight: `${groupGap}px` }">
          <span ref="primaryGroupRef" class="marquee-items-raw">
            <span
              v-for="(item, idx) in filteredAlerts"
              :key="`a-${item.id || idx}`"
              class="marquee-entry"
              @click="openDetail(item)"
            >
              <span class="entry-tag" :style="{ color: item.color || '#38bdf8' }">[{{ item.type }}]</span>
              <span class="entry-text">{{ item.content }}</span>
            </span>
          </span>
        </div>
        <div class="marquee-loop-unit" :style="{ paddingRight: `${groupGap}px` }" aria-hidden="true">
          <span class="marquee-items-raw">
            <span
              v-for="(item, idx) in filteredAlerts"
              :key="`b-${item.id || idx}`"
              class="marquee-entry"
              @click="openDetail(item)"
            >
              <span class="entry-tag" :style="{ color: item.color || '#38bdf8' }">[{{ item.type }}]</span>
              <span class="entry-text">{{ item.content }}</span>
            </span>
          </span>
        </div>
      </div>
      <div v-else class="marquee-empty">
        当前分类暂无异常预警（点击右侧“+发布”可人工发布公告）
      </div>
    </div>

    <el-button
      size="small"
      type="primary"
      link
      class="marquee-add-btn"
      title="发布人工预警/公告"
      @click="userStore.openManualMaint('marquee')"
    >
      +发布
    </el-button>

    <!-- 异常详情弹窗（区分钉钉 8D 生产异常详情 vs 系统公告） -->
    <el-dialog
      v-model="detailVisible"
      :title="isAnomalyDetail ? `生产异常流程 8D 详情 - ${anomalyDetail?.anomaly_type || currentItem?.type || ''}` : `预警详情 - ${currentItem?.type || ''}`"
      :width="isAnomalyDetail ? '820px' : '520px'"
      append-to-body
    >
      <div v-if="isAnomalyDetail" v-loading="detailLoading" class="anomaly-detail-box">
        <template v-if="anomalyDetail">
          <!-- 顶部标签摘要 -->
          <div class="anom-head-tags">
            <el-tag :type="anomalyDetail.status === 'RUNNING' ? 'warning' : (anomalyDetail.status === 'COMPLETED' ? 'success' : 'info')" effect="dark">
              {{ anomalyDetail.status_label }}
            </el-tag>
            <el-tag type="primary" effect="plain">{{ anomalyDetail.anomaly_type }}</el-tag>
            <el-tag v-if="anomalyDetail.anomaly_level" :type="anomalyDetail.anomaly_level === '黑' ? 'danger' : 'warning'" effect="plain">
              等级：{{ anomalyDetail.anomaly_level }}
            </el-tag>
            <el-tag v-if="anomalyDetail.is_recurring === '重复发生'" type="danger" effect="plain">重复发生</el-tag>
            <el-tag v-if="anomalyDetail.kb_archived" type="success" effect="plain">已归档知识库</el-tag>
            <span class="anom-biz-id">流程编号：<code>{{ anomalyDetail.business_id }}</code></span>
          </div>

          <h3 class="anom-title">{{ anomalyDetail.anomaly_theme || anomalyDetail.title }}</h3>

          <!-- 基础信息网格 -->
          <div class="anom-meta-grid">
            <div><span class="meta-k">事业部 / 车间：</span>{{ anomalyDetail.division_name || '-' }} / <b>{{ anomalyDetail.workshop_name || '-' }}</b></div>
            <div><span class="meta-k">异常工序：</span><b>{{ anomalyDetail.process_name_step || '-' }}</b></div>
            <div><span class="meta-k">发起汇报人：</span>{{ anomalyDetail.originator_name || '-' }} <span v-if="anomalyDetail.originator_emp_id">({{ anomalyDetail.originator_emp_id }})</span></div>
            <div><span class="meta-k">责任单位 / 责任人：</span>{{ anomalyDetail.resp_dept || '-' }} / {{ anomalyDetail.resp_name || '-' }}</div>
            <div><span class="meta-k">发起时间：</span>{{ anomalyDetail.create_time || '-' }}</div>
            <div><span class="meta-k">完成时间 / 历时：</span>{{ anomalyDetail.finish_time || '处理中' }}（{{ anomalyDetail.duration_text }}）</div>
            <div><span class="meta-k">影响时长：</span>{{ anomalyDetail.impact_hours !== null && anomalyDetail.impact_hours !== undefined ? `${anomalyDetail.impact_hours} 小时` : '-' }}</div>
            <div v-if="anomalyDetail.order_no || anomalyDetail.material_code || anomalyDetail.equipment_code">
              <span class="meta-k">关联单据/设备：</span>
              订单 {{ anomalyDetail.order_no || '-' }} / 物料 {{ anomalyDetail.material_code || '-' }} / 设备 {{ anomalyDetail.equipment_code || '-' }}
            </div>
          </div>

          <!-- 异常现象描述 -->
          <div class="anom-section">
            <div class="sec-title">异常现象描述</div>
            <div class="sec-body">{{ anomalyDetail.anomaly_desc || '暂无详细描述' }}</div>
          </div>

          <!-- 8D 分析四宫格 -->
          <div class="anom-8d-grid">
            <div class="anom-8d-card">
              <div class="sec-title">初步原因</div>
              <div class="sec-body">{{ anomalyDetail.preliminary_cause || '待分析填写' }}</div>
            </div>
            <div class="anom-8d-card">
              <div class="sec-title">临时应急措施</div>
              <div class="sec-body">{{ anomalyDetail.temp_action || '待填写' }}</div>
            </div>
            <div class="anom-8d-card">
              <div class="sec-title">真因分析（Root Cause）</div>
              <div class="sec-body">{{ anomalyDetail.root_cause || '待分析确认' }}</div>
            </div>
            <div class="anom-8d-card">
              <div class="sec-title">长期预防措施</div>
              <div class="sec-body">{{ anomalyDetail.long_term_action || '待制定' }}</div>
            </div>
          </div>

          <!-- 闭环效果确认 -->
          <div class="anom-section" v-if="anomalyDetail.applicant_confirm || anomalyDetail.qa_confirm">
            <div class="sec-title">闭环效果确认</div>
            <div class="sec-body">
              <div><b>申请人确认：</b>{{ anomalyDetail.applicant_confirm || '-' }}</div>
              <div><b>质量 QA 确认：</b>{{ anomalyDetail.qa_confirm || '-' }}</div>
            </div>
          </div>

          <!-- 现场图片与钉钉附件 -->
          <div class="anom-section" v-if="proxiedPhotos.length || normalizedAttachments.length">
            <div class="sec-title">
              现场图片与钉钉附件
              <span class="media-count-hint">
                <template v-if="proxiedPhotos.length">图片 {{ proxiedPhotos.length }} 张（点击可放大轮播）</template>
                <template v-if="proxiedPhotos.length && normalizedAttachments.length"> ｜ </template>
                <template v-if="normalizedAttachments.length">附件 {{ normalizedAttachments.length }} 个</template>
              </span>
            </div>

            <!-- 多图缩略图画廊（同时包含现场图片与云盘图片附件，本地代理缓存直出） -->
            <div v-if="proxiedPhotos.length" class="photo-gallery-grid">
              <div v-for="(photo, i) in proxiedPhotos" :key="`img-${i}`" class="photo-card">
                <el-image
                  :src="photo.proxyUrl"
                  :preview-src-list="proxiedPhotoUrlList"
                  :initial-index="i"
                  fit="cover"
                  preview-teleported
                  lazy
                  class="photo-thumb"
                >
                  <template #placeholder>
                    <div class="photo-placeholder">加载中...</div>
                  </template>
                  <template #error>
                    <div class="photo-error">图片加载失败</div>
                  </template>
                </el-image>
                <div class="photo-card-bar">
                  <span class="photo-label" :title="photo.label">{{ photo.label }}</span>
                  <a :href="photo.downloadUrl" target="_blank" rel="noopener" class="photo-dl-link">下载原图</a>
                </div>
              </div>
            </div>

            <!-- 钉钉云盘多附件卡片清单 -->
            <div v-if="normalizedAttachments.length" class="att-list-wrap">
              <div v-for="(att, i) in normalizedAttachments" :key="`att-${i}`" class="att-item-card">
                <span class="att-ext-badge" :class="att.extClass">{{ att.extLabel }}</span>
                <div class="att-info">
                  <div class="att-name" :title="att.fileName">{{ att.fileName }}</div>
                  <div class="att-meta">
                    <span v-if="att.sizeText">{{ att.sizeText }}</span>
                    <span v-if="att.fileId">FileID: {{ att.fileId }}</span>
                  </div>
                </div>
                <el-button
                  v-if="att.isPdf"
                  size="small"
                  type="info"
                  plain
                  @click="previewAttachment(att)"
                >
                  预览
                </el-button>
                <el-button
                  size="small"
                  type="primary"
                  plain
                  :loading="downloadingFileId === att.fileId"
                  @click="downloadAttachment(att)"
                >
                  下载附件
                </el-button>
              </div>
            </div>
          </div>

          <!-- 审批与系统催办时间轴 -->
          <div class="anom-section" v-if="visibleOps.length > 0">
            <div class="sec-title">审批流与催办记录（共 {{ visibleOps.length }} 条）</div>
            <div class="ops-timeline">
              <div v-for="(op, idx) in visibleOps" :key="idx" class="op-row">
                <span class="op-time">{{ op.date }}</span>
                <span class="op-user">{{ op.user_name || op.userid }}</span>
                <el-tag size="small" effect="plain" :type="op.operation_type === 'ADD_REMARK' ? 'warning' : 'info'">
                  {{ op.operation_label }}{{ op.result_label ? `·${op.result_label}` : '' }}
                </el-tag>
                <span class="op-remark" v-if="op.remark">{{ op.remark }}</span>
              </div>
            </div>
          </div>
        </template>
      </div>

      <!-- 规则引擎预警详情 -->
      <div v-else-if="isRuleAlertDetail" style="line-height: 1.75; color: #e2e8f0;">
        <div class="anom-head-tags">
          <el-tag :type="currentItem?.severity === 'CRITICAL' ? 'danger' : 'warning'" effect="dark">
            {{ currentItem?.status_label || '预警' }}
          </el-tag>
          <el-tag type="primary" effect="plain">{{ currentItem?.type }}</el-tag>
          <el-tag v-if="currentItem?.workshop_code" type="success" effect="plain">{{ currentItem.workshop_code }}</el-tag>
          <el-tag v-if="currentItem?.metric_value" type="warning" effect="plain">实测：{{ currentItem.metric_value }}</el-tag>
          <el-tag v-if="currentItem?.threshold_value" type="info" effect="plain">阈值：{{ currentItem.threshold_value }}</el-tag>
        </div>
        <p><strong style="color: #00f0ff;">预警概述：</strong><br />{{ currentItem?.content }}</p>
        <p style="margin-top: 10px; white-space: pre-wrap;"><strong style="color: #00f0ff;">诊断详情与处置建议：</strong><br />{{ currentItem?.detail }}</p>
      </div>

      <!-- 原有人工公告详情 -->
      <div v-else style="line-height: 1.7; color: #e2e8f0;">
        <p><strong style="color: #00f0ff;">内容概览：</strong><br />{{ currentItem?.content }}</p>
        <p style="margin-top: 10px;"><strong style="color: #00f0ff;">详细信息与处置指引：</strong><br />{{ currentItem?.detail }}</p>
      </div>

      <template #footer>
        <el-button v-if="isAnomalyDetail && anomalyDetail?.kb_archived" type="success" plain @click="goKnowledgeBase">
          查看知识库归档（06_生产异常流程归档）
        </el-button>
        <template v-if="isRuleAlertDetail">
          <el-button v-if="currentItem?.event_id" type="warning" plain @click="quickHandleRuleEvent('ACK')">确认跟进</el-button>
          <el-button v-if="currentItem?.event_id" type="success" plain @click="quickHandleRuleEvent('RESOLVE')">标记已处置</el-button>
          <el-button type="info" plain @click="goAlertCenter">前往异常预警中心</el-button>
        </template>
        <el-button type="primary" @click="detailVisible = false">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch, nextTick, onMounted, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import axios from 'axios'
import { ElMessage } from 'element-plus'
import { BellFilled, ArrowDown, Close } from '@element-plus/icons-vue'
import { useUserStore } from '@/store/user'

const props = defineProps<{
  alerts: any[]
  title?: string
}>()

const router = useRouter()
const userStore = useUserStore()
const activeCategory = ref('ALL')
const filterPopoverVisible = ref(false)
const detailVisible = ref(false)
const detailLoading = ref(false)
const currentItem = ref<any>(null)
const anomalyDetail = ref<any>(null)

// 恒定滚动速度（px/s）：无论 1 条还是 50 条，视觉移动速度完全一致、平滑不晃眼
const MARQUEE_SPEED_PX_PER_SEC = 50
const trackRef = ref<HTMLElement | null>(null)
const primaryGroupRef = ref<HTMLElement | null>(null)
const loopDistance = ref(0)
const loopDuration = ref(0)
const groupGap = ref(80)
let trackResizeObserver: ResizeObserver | null = null

const CAT_ORDER = ['工艺异常', '质量异常', '物料异常', '设备异常', '其它', '人员资质', '考勤合规', '关键岗位', '设备运行', '品质良率']
const CAT_COLORS: Record<string, string> = {
  '工艺异常': '#fbbf24',
  '质量异常': '#f87171',
  '物料异常': '#38bdf8',
  '设备异常': '#fb923c',
  '其它': '#a78bfa',
  '人员资质': '#f43f5e',
  '考勤合规': '#f59e0b',
  '关键岗位': '#ef4444',
  '设备运行': '#fb923c',
  '品质良率': '#c084fc',
  '系统公告': '#4ade80',
}

const getBucketKey = (item: any) => {
  if (item?.source === 'DINGTALK_ANOMALY' || item?.source === 'RULE_ENGINE') {
    const t = String(item.type || '').trim()
    if (!t || t === '-' || !CAT_ORDER.includes(t)) return '其它'
    return t
  }
  return '系统公告'
}

const categoryStats = computed(() => {
  const list = props.alerts || []
  const counts: Record<string, number> = {}
  for (const a of list) {
    const k = getBucketKey(a)
    counts[k] = (counts[k] || 0) + 1
  }
  const result: Array<{ key: string; label: string; count: number; color?: string }> = [
    { key: 'ALL', label: '全部', count: list.length }
  ]
  for (const k of CAT_ORDER) {
    if (counts[k]) {
      result.push({ key: k, label: k.replace('异常', ''), count: counts[k], color: CAT_COLORS[k] })
    }
  }
  if (counts['系统公告']) {
    result.push({ key: '系统公告', label: '公告', count: counts['系统公告'], color: CAT_COLORS['系统公告'] })
  }
  return result
})

const activeCategoryInfo = computed(() => {
  return categoryStats.value.find(c => c.key === activeCategory.value) || categoryStats.value[0] || {
    key: 'ALL',
    label: '全部',
    count: (props.alerts || []).length,
  }
})

const selectCategory = (key: string) => {
  activeCategory.value = key
  filterPopoverVisible.value = false
}

const filteredAlerts = computed(() => {
  const list = props.alerts || []
  if (activeCategory.value === 'ALL') return list
  return list.filter(item => getBucketKey(item) === activeCategory.value)
})

// 仅在切换分类或告警内容发生实质变化时重建动画，避免静默刷新造成跳跃
const marqueeAnimKey = computed(() => {
  const list = filteredAlerts.value
  if (!list.length) return 'empty'
  const firstId = list[0]?.id || list[0]?.content?.slice(0, 12) || ''
  const lastId = list[list.length - 1]?.id || list[list.length - 1]?.content?.slice(0, 12) || ''
  return `${activeCategory.value}:${list.length}:${firstId}:${lastId}`
})

const marqueeStyle = computed(() => ({
  '--marquee-distance': `-${loopDistance.value}px`,
  '--marquee-duration': `${loopDuration.value.toFixed(2)}s`,
}))

const measureMarquee = () => {
  const trackEl = trackRef.value
  const itemsEl = primaryGroupRef.value
  if (!trackEl || !itemsEl || filteredAlerts.value.length === 0) {
    loopDistance.value = 0
    loopDuration.value = 0
    return
  }
  const trackWidth = Math.max(trackEl.clientWidth, 200)
  const itemsWidth = Math.ceil(itemsEl.scrollWidth)
  if (itemsWidth <= 0) {
    loopDistance.value = 0
    loopDuration.value = 0
    return
  }
  // 内容短于轨道（如仅 1 条工艺异常）：尾随一个轨道宽度间隔，保证同屏不重复出现且离开左侧同时从右侧平滑进入
  // 内容长于轨道（如全部 18+ 条）：尾随 80px 紧凑间距，首尾无缝衔接
  const gap = itemsWidth < trackWidth ? Math.max(80, trackWidth) : 80
  const distance = itemsWidth + gap
  groupGap.value = gap
  loopDistance.value = distance
  loopDuration.value = Math.max(distance / MARQUEE_SPEED_PX_PER_SEC, 4)
}

watch(categoryStats, (stats) => {
  if (activeCategory.value !== 'ALL' && !stats.some(s => s.key === activeCategory.value)) {
    activeCategory.value = 'ALL'
  }
})

watch([filteredAlerts, activeCategory], async () => {
  await nextTick()
  measureMarquee()
}, { deep: true })

onMounted(async () => {
  await nextTick()
  measureMarquee()
  if (typeof ResizeObserver !== 'undefined' && trackRef.value) {
    trackResizeObserver = new ResizeObserver(() => {
      measureMarquee()
    })
    trackResizeObserver.observe(trackRef.value)
  }
  if (typeof document !== 'undefined' && (document as any).fonts?.ready) {
    ;(document as any).fonts.ready.then(() => measureMarquee())
  }
})

onBeforeUnmount(() => {
  trackResizeObserver?.disconnect()
  trackResizeObserver = null
})

const isAnomalyDetail = computed(() => currentItem.value?.source === 'DINGTALK_ANOMALY')
const isRuleAlertDetail = computed(() => currentItem.value?.source === 'RULE_ENGINE')

const visibleOps = computed(() => {
  const ops = anomalyDetail.value?.operation_records || []
  return ops.filter((o: any) => o.operation_type !== 'PROCESS_CC')
})

const downloadingFileId = ref<string>('')

const IMAGE_EXTS = new Set(['jpg', 'jpeg', 'png', 'gif', 'webp', 'bmp'])

const getCurrentInstanceId = () =>
  anomalyDetail.value?.instance_id || anomalyDetail.value?.business_id || currentItem.value?.instance_id || ''

const proxiedPhotos = computed(() => {
  const result: Array<{ label: string; proxyUrl: string; downloadUrl: string }> = []
  const urls = anomalyDetail.value?.photo_urls || []
  if (Array.isArray(urls)) {
    urls
      .filter((u: any) => typeof u === 'string' && u.trim().length > 0)
      .forEach((u: string, idx: number) => {
        const clean = u.trim()
        const proxyUrl = `/api/v1/cockpit/anomalies/media-proxy?url=${encodeURIComponent(clean)}`
        result.push({
          label: `图片 ${idx + 1}`,
          proxyUrl,
          downloadUrl: `${proxyUrl}&download=1`,
        })
      })
  }
  // 同时将云盘附件里的图片文件并入画廊直接内嵌预览
  const instId = getCurrentInstanceId()
  const atts = anomalyDetail.value?.attachments || []
  if (instId && Array.isArray(atts)) {
    for (const a of atts) {
      if (!a || typeof a !== 'object' || !a.fileId) continue
      const fileName = String(a.fileName || a.name || '')
      const ext = String(a.fileType || fileName.split('.').pop() || '').toLowerCase()
      if (IMAGE_EXTS.has(ext)) {
        const base = `/api/v1/cockpit/anomalies/${encodeURIComponent(instId)}/attachments/${encodeURIComponent(String(a.fileId))}/download`
        result.push({
          label: fileName || `附件图 ${result.length + 1}`,
          proxyUrl: `${base}?inline=1`,
          downloadUrl: base,
        })
      }
    }
  }
  return result
})

const proxiedPhotoUrlList = computed(() => proxiedPhotos.value.map(p => p.proxyUrl))

const formatBytes = (size: any) => {
  const num = Number(size)
  if (!Number.isFinite(num) || num <= 0) return ''
  if (num < 1024) return `${num} B`
  if (num < 1024 * 1024) return `${(num / 1024).toFixed(1)} KB`
  return `${(num / (1024 * 1024)).toFixed(2)} MB`
}

const normalizedAttachments = computed(() => {
  const list = anomalyDetail.value?.attachments || []
  if (!Array.isArray(list)) return []
  return list
    .filter((a: any) => a && typeof a === 'object')
    .map((a: any) => {
      const fileName = String(a.fileName || a.name || '未命名附件')
      const rawType = String(a.fileType || fileName.split('.').pop() || 'FILE').toLowerCase()
      const extLabel = rawType.slice(0, 4).toUpperCase()
      let extClass = 'ext-default'
      if (['xls', 'xlsx', 'csv'].includes(rawType)) extClass = 'ext-excel'
      else if (['pdf'].includes(rawType)) extClass = 'ext-pdf'
      else if (['doc', 'docx'].includes(rawType)) extClass = 'ext-word'
      else if (IMAGE_EXTS.has(rawType)) extClass = 'ext-img'
      return {
        fileId: String(a.fileId || ''),
        spaceId: String(a.spaceId || ''),
        fileName,
        extLabel,
        extClass,
        isPdf: rawType === 'pdf',
        sizeText: formatBytes(a.fileSize),
      }
    })
})

const previewAttachment = (att: { fileId: string }) => {
  const instId = getCurrentInstanceId()
  if (!instId || !att.fileId) return
  const url = `/api/v1/cockpit/anomalies/${encodeURIComponent(instId)}/attachments/${encodeURIComponent(att.fileId)}/download?inline=1`
  window.open(url, '_blank', 'noopener')
}

const downloadAttachment = async (att: { fileId: string; fileName: string }) => {
  const instId = getCurrentInstanceId()
  if (!instId || !att.fileId) {
    ElMessage.warning('缺少流程实例或附件编号，无法获取下载链接')
    return
  }
  downloadingFileId.value = att.fileId
  try {
    const url = `/api/v1/cockpit/anomalies/${encodeURIComponent(instId)}/attachments/${encodeURIComponent(att.fileId)}/download`
    const resp = await fetch(url)
    if (!resp.ok) {
      let msg = '附件下载失败'
      try {
        const errJson = await resp.json()
        if (errJson?.error) msg = errJson.error
      } catch {
        // ignore
      }
      ElMessage.warning({ message: msg, duration: 6000 })
      return
    }
    const blob = await resp.blob()
    const blobUrl = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = blobUrl
    a.download = att.fileName || `attachment_${att.fileId}`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(blobUrl)
  } catch {
    ElMessage.error('下载附件时发生网络异常')
  } finally {
    downloadingFileId.value = ''
  }
}

const openDetail = async (item: any) => {
  currentItem.value = item
  anomalyDetail.value = null
  detailVisible.value = true
  if (item?.source === 'DINGTALK_ANOMALY' && (item.instance_id || item.business_id)) {
    detailLoading.value = true
    try {
      const res = await axios.get(`/api/v1/cockpit/anomalies/${encodeURIComponent(item.instance_id || item.business_id)}`)
      anomalyDetail.value = res.data
    } catch {
      anomalyDetail.value = {
        anomaly_type: item.type,
        status: item.status,
        status_label: item.status_label,
        anomaly_theme: item.content,
        anomaly_desc: item.detail,
        workshop_name: item.workshop_name,
        process_name_step: item.process_name,
        originator_name: item.originator_name,
        resp_name: item.resp_name,
        duration_text: item.duration_text,
        create_time: item.create_time,
        business_id: item.business_id,
      }
    } finally {
      detailLoading.value = false
    }
  }
}

const goKnowledgeBase = () => {
  detailVisible.value = false
  router.push('/knowledge')
}

const goAlertCenter = () => {
  detailVisible.value = false
  router.push('/settings')
}

const quickHandleRuleEvent = async (action: 'ACK' | 'RESOLVE') => {
  if (!currentItem.value?.event_id) return
  try {
    await axios.post(`/api/v1/alerts/events/${currentItem.value.event_id}/action`, {
      action,
      handled_by: userStore.userInfo?.name || '管理员',
    })
    ElMessage.success(action === 'ACK' ? '已确认跟进该预警' : '已标记该预警为已处置')
    detailVisible.value = false
  } catch {
    ElMessage.error('更新预警状态失败')
  }
}
</script>

<style scoped>
.marquee-filter-compact {
  display: inline-flex;
  align-items: center;
  padding: 0 7px;
  border-right: 1px solid rgba(56, 189, 248, 0.22);
  flex-shrink: 0;
}

.filter-trigger {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 22px;
  padding: 0 8px;
  border-radius: 11px;
  font-size: 11.5px;
  color: #e2e8f0;
  background: rgba(15, 23, 42, 0.72);
  border: 1px solid rgba(56, 189, 248, 0.28);
  cursor: pointer;
  transition: all 0.15s ease;
  user-select: none;
  white-space: nowrap;
}

.filter-trigger:hover {
  border-color: #38bdf8;
  color: #ffffff;
}

.filter-trigger.filtered {
  background: rgba(14, 165, 233, 0.26);
  border-color: #38bdf8;
  color: #ffffff;
  font-weight: 600;
}

.trigger-label {
  max-width: 64px;
  overflow: hidden;
  text-overflow: ellipsis;
}

.trigger-arrow,
.trigger-clear {
  font-size: 11px;
  color: #94a3b8;
  margin-left: 1px;
}

.trigger-clear:hover {
  color: #f87171;
}

.popover-cat-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11.5px;
  color: #94a3b8;
  padding-bottom: 6px;
  margin-bottom: 7px;
  border-bottom: 1px solid rgba(56, 189, 248, 0.18);
}

.popover-cat-total {
  color: #7dd3fc;
  font-weight: 600;
}

.popover-cat-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.filter-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 8px;
  border-radius: 10px;
  font-size: 11.5px;
  color: #cbd5e1;
  background: rgba(15, 23, 42, 0.65);
  border: 1px solid rgba(56, 189, 248, 0.22);
  cursor: pointer;
  transition: all 0.15s ease;
  user-select: none;
}

.filter-pill:hover {
  border-color: #38bdf8;
  color: #ffffff;
}

.filter-pill.active {
  background: rgba(14, 165, 233, 0.3);
  border-color: #38bdf8;
  color: #ffffff;
  font-weight: 600;
}

.pill-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  flex-shrink: 0;
}

.pill-cnt {
  color: #7dd3fc;
  font-weight: 600;
}

.marquee-loop-unit {
  display: inline-flex;
  align-items: center;
  flex-shrink: 0;
  padding-left: 0;
}

.marquee-items-raw {
  display: inline-flex;
  align-items: center;
  white-space: nowrap;
}

.marquee-empty {
  padding-left: 14px;
  font-size: 12px;
  color: #94a3b8;
}

.marquee-entry {
  display: inline-flex;
  align-items: center;
  margin-right: 40px;
  cursor: pointer;
  font-size: 12.5px;
  color: #e2e8f0;
}

.marquee-entry:last-child {
  margin-right: 0;
}

.entry-tag {
  font-weight: 700;
  margin-right: 5px;
}

.entry-text:hover {
  color: #00f0ff;
  text-decoration: underline;
}

.marquee-add-btn {
  flex-shrink: 0;
  padding: 0 9px;
  font-size: 12px;
  color: #38bdf8 !important;
  border-left: 1px solid rgba(56, 189, 248, 0.25);
}

.anomaly-detail-box {
  color: #e2e8f0;
  line-height: 1.65;
  max-height: 68vh;
  overflow-y: auto;
  padding-right: 4px;
}

.anom-head-tags {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 10px;
}

.anom-biz-id {
  margin-left: auto;
  font-size: 12px;
  color: #94a3b8;
}

.anom-title {
  margin: 0 0 12px;
  font-size: 16px;
  color: #ffffff;
}

.anom-meta-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 6px 16px;
  background: rgba(15, 23, 42, 0.65);
  border: 1px solid rgba(56, 189, 248, 0.22);
  border-radius: 6px;
  padding: 10px 14px;
  font-size: 12.5px;
  margin-bottom: 12px;
}

.meta-k {
  color: #7dd3fc;
}

.anom-section {
  background: rgba(15, 23, 42, 0.5);
  border: 1px solid rgba(56, 189, 248, 0.18);
  border-radius: 6px;
  padding: 10px 12px;
  margin-bottom: 10px;
}

.anom-8d-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 10px;
  margin-bottom: 10px;
}

.anom-8d-card {
  background: rgba(15, 23, 42, 0.55);
  border: 1px solid rgba(56, 189, 248, 0.22);
  border-radius: 6px;
  padding: 10px 12px;
}

.sec-title {
  font-size: 12.5px;
  font-weight: 700;
  color: #00f0ff;
  margin-bottom: 4px;
}

.sec-body {
  font-size: 13px;
  white-space: pre-wrap;
  color: #e2e8f0;
}

.ops-timeline {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 180px;
  overflow-y: auto;
}

.op-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 12px;
  padding-bottom: 5px;
  border-bottom: 1px dashed rgba(148, 163, 184, 0.18);
}

.op-time {
  color: #94a3b8;
  font-family: monospace;
}

.op-user {
  font-weight: 600;
  color: #f8fafc;
}

.op-remark {
  color: #fde68a;
}

.media-count-hint {
  margin-left: 8px;
  font-size: 11.5px;
  font-weight: 400;
  color: #94a3b8;
}

.photo-gallery-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(128px, 1fr));
  gap: 10px;
  margin-top: 8px;
}

.photo-card {
  background: rgba(15, 23, 42, 0.85);
  border: 1px solid rgba(56, 189, 248, 0.28);
  border-radius: 6px;
  overflow: hidden;
  transition: border-color 0.15s ease, transform 0.15s ease;
}

.photo-card:hover {
  border-color: #38bdf8;
  transform: translateY(-1px);
}

.photo-thumb {
  width: 100%;
  height: 92px;
  display: block;
  cursor: zoom-in;
  background: rgba(2, 6, 23, 0.7);
}

.photo-placeholder,
.photo-error {
  width: 100%;
  height: 92px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 11.5px;
  color: #94a3b8;
}

.photo-error {
  color: #f87171;
}

.photo-card-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  padding: 4px 8px;
  font-size: 11px;
  color: #94a3b8;
  border-top: 1px solid rgba(56, 189, 248, 0.15);
}

.photo-label {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.photo-dl-link {
  flex-shrink: 0;
  color: #38bdf8;
  text-decoration: none;
}

.photo-dl-link:hover {
  color: #7dd3fc;
  text-decoration: underline;
}

.att-list-wrap {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 10px;
}

.att-item-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 7px 10px;
  background: rgba(15, 23, 42, 0.72);
  border: 1px solid rgba(56, 189, 248, 0.22);
  border-radius: 6px;
}

.att-ext-badge {
  flex-shrink: 0;
  min-width: 42px;
  text-align: center;
  padding: 3px 5px;
  border-radius: 4px;
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.4px;
  background: rgba(56, 189, 248, 0.2);
  color: #7dd3fc;
}

.att-ext-badge.ext-excel {
  background: rgba(34, 197, 94, 0.2);
  color: #4ade80;
}

.att-ext-badge.ext-pdf {
  background: rgba(239, 68, 68, 0.22);
  color: #f87171;
}

.att-ext-badge.ext-word {
  background: rgba(59, 130, 246, 0.24);
  color: #60a5fa;
}

.att-ext-badge.ext-img {
  background: rgba(168, 85, 247, 0.22);
  color: #c084fc;
}

.att-info {
  flex: 1;
  min-width: 0;
}

.att-name {
  font-size: 12.5px;
  color: #f1f5f9;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.att-meta {
  display: flex;
  gap: 10px;
  font-size: 11px;
  color: #94a3b8;
  margin-top: 2px;
}
</style>
