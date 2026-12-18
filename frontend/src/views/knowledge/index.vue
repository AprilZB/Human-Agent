<template>
  <div class="kb-page">
    <!-- 顶部目录说明与全局操作栏 -->
    <div class="kb-topbar cyber-panel">
      <div class="kb-top-left">
        <span class="kb-heading">📚 企业知识库目录与归档中心</span>
        <span class="kb-root-tag">物理目录: <code>{{ kbRoot || 'knowledge_base/' }}</code></span>
        <el-tag size="small" type="success" effect="dark">
          当前人员: {{ currentUserName }} ({{ currentUserId }}) · AI对话记录仅本人可见
        </el-tag>
      </div>
      <div class="kb-top-actions">
        <el-input
          v-model="keyword"
          placeholder="搜索知识标题、标签或正文..."
          clearable
          size="small"
          style="width: 230px"
          @keyup.enter="handleSearch"
          @clear="handleSearch"
        />
        <el-button size="small" type="primary" @click="handleSearch">搜索</el-button>
        <el-button size="small" type="warning" :loading="organizing" @click="handleOrganize">🗂️ 导出目录索引</el-button>
        <el-button size="small" type="success" @click="openNewDocDialog">+ 新建图文知识</el-button>
      </div>
    </div>

    <!-- 主体三栏：目录分类树 | 分页文档清单 | Markdown + 图库放大预览 -->
    <div class="kb-main-grid">
      <!-- 1. 左侧目录树 -->
      <div class="cyber-panel kb-cat-pane">
        <div class="pane-header">// 知识库分类目录</div>
        <div
          class="cat-item"
          :class="{ active: activeCategory === 'ALL' }"
          @click="selectCategory('ALL')"
        >
          <div class="cat-title">📁 全部知识文档</div>
          <span class="cat-badge">{{ totalAllCategories }}</span>
        </div>
        <div
          v-for="cat in categories"
          :key="cat.key"
          class="cat-item"
          :class="{ active: activeCategory === cat.key }"
          @click="selectCategory(cat.key)"
        >
          <div>
            <div class="cat-title">📂 {{ cat.dir }}</div>
            <div class="cat-sub">{{ cat.label }}</div>
          </div>
          <span class="cat-badge">{{ cat.count }}</span>
        </div>
      </div>

      <!-- 2. 中部文件列表（支持 10 万级后端分页） -->
      <div class="cyber-panel kb-list-pane" v-loading="loading">
        <div class="pane-header">
          <span>// 文件列表 (共 {{ totalDocs }} 条)</span>
          <span v-if="activeCategory === 'AI_CHAT'" style="color:#4ade80;font-size:11px;">仅显示本人对话</span>
        </div>
        <div class="doc-list-scroll">
          <div
            v-for="doc in docs"
            :key="doc.doc_uid"
            class="doc-card"
            :class="{ active: selectedDocUid === doc.doc_uid }"
            @click="selectDoc(doc.doc_uid)"
          >
            <div class="doc-card-head">
              <el-tag size="small" :type="catTagType(doc.category)">{{ doc.category_label }}</el-tag>
              <span class="doc-time">{{ doc.updated_at?.slice(0, 16) }}</span>
            </div>
            <div class="doc-card-title">{{ doc.title }}</div>
            <div class="doc-card-summary">{{ doc.summary }}</div>
            <div class="doc-card-path">📄 {{ doc.file_path }}</div>
          </div>
          <div v-if="docs.length === 0" class="doc-empty">当前目录下暂无匹配知识文档</div>
        </div>
        <div class="kb-pagination">
          <el-pagination
            small
            background
            layout="prev, pager, next"
            :current-page="page"
            :page-size="pageSize"
            :total="totalDocs"
            @current-change="handlePageChange"
          />
        </div>
      </div>

      <!-- 3. 右侧文档正文（懒加载详情 + 高清图库放大预览） -->
      <div class="cyber-panel kb-detail-pane" v-loading="detailLoading">
        <template v-if="selectedDoc">
          <div class="detail-head">
            <div class="detail-title-wrap">
              <div class="detail-title">{{ selectedDoc.title }}</div>
              <div class="detail-meta">
                <span>编号: <code>{{ selectedDoc.doc_uid }}</code></span>
                <span>路径: <code>knowledge_base/{{ selectedDoc.file_path }}</code></span>
                <span>维护/提问人: {{ selectedDoc.owner_user_name || '系统' }}</span>
              </div>
              <div class="detail-tags">
                <el-tag v-for="t in selectedDoc.tags || []" :key="t" size="small" effect="plain" class="mr-5">{{ t }}</el-tag>
              </div>
            </div>
            <div class="detail-actions">
              <el-button size="small" type="primary" plain @click="openEditDocDialog(selectedDoc)">编辑/配图</el-button>
              <el-dropdown trigger="click" @command="handleMoveArchive">
                <el-button size="small" type="warning">归档 / 整理分类</el-button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item command="STATION_SKILL">整理到：02_岗位技能知识</el-dropdown-item>
                    <el-dropdown-item command="DEFECT_SOLUTION">整理到：03_不良操作方案知识</el-dropdown-item>
                    <el-dropdown-item command="EQUIPMENT_MAINT">整理到：04_设备运维知识</el-dropdown-item>
                    <el-dropdown-item command="ANOMALY_WORKFLOW">整理到：06_生产异常流程归档</el-dropdown-item>
                    <el-dropdown-item divided command="ARCHIVE">归档封存：05_归档库</el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </div>
          </div>

          <!-- 文档关联图片画廊（点击可全屏放大/缩放/切换） -->
          <div v-if="docImages.length > 0" class="doc-gallery-bar">
            <div class="gallery-title">🖼️ 文档现场配图（点击放大查看细节，共 {{ docImages.length }} 张）：</div>
            <div class="gallery-grid">
              <div v-for="(img, idx) in docImages" :key="idx" class="gallery-item">
                <el-image
                  :src="img.url"
                  :preview-src-list="docImages.map((i) => i.url)"
                  :initial-index="idx"
                  fit="cover"
                  preview-teleported
                  class="gallery-thumb"
                />
                <div class="gallery-caption" :title="img.caption">{{ img.caption }}</div>
              </div>
            </div>
          </div>

          <div class="detail-content" v-html="renderMarkdown(selectedDoc.content_md)"></div>
        </template>
        <div v-else class="doc-empty">请在左侧选择一条知识文档查看详情</div>
      </div>
    </div>

    <!-- 新建/编辑知识文档弹窗（支持现场图片/PDF上传 + 自动 PaddleOCR 识字） -->
    <el-dialog v-model="docDialogVisible" :title="editingDocUid ? '编辑知识文档' : '新建图文知识文档'" width="760px">
      <el-form :model="docForm" label-width="105px">
        <el-form-item label="知识标题">
          <el-input v-model="docForm.title" placeholder="例如：自动贴标机偏移排查SOP" />
        </el-form-item>
        <el-form-item label="所属目录分类">
          <el-select v-model="docForm.category" style="width: 100%">
            <el-option label="02_岗位技能知识" value="STATION_SKILL" />
            <el-option label="03_不良操作方案知识" value="DEFECT_SOLUTION" />
            <el-option label="04_设备运维知识" value="EQUIPMENT_MAINT" />
            <el-option label="05_归档库" value="ARCHIVE" />
            <el-option label="06_生产异常流程归档" value="ANOMALY_WORKFLOW" />
          </el-select>
        </el-form-item>
        <el-form-item label="关键词标签">
          <el-input v-model="docForm.tagsText" placeholder="多个标签请用逗号分隔，如：中包装, 贴标, 外盒损伤" />
        </el-form-item>
        <el-form-item label="配图 / PDF OCR">
          <div class="upload-ocr-bar">
            <input
              ref="fileInputRef"
              type="file"
              accept="image/*,.pdf"
              style="display: none"
              @change="handleAssetFileSelected"
            />
            <el-button size="small" type="success" :loading="uploadingAsset" @click="triggerFileUpload">
              📷 上传现场图片 / PDF（自动调 10.11.100.238 OCR 识字）
            </el-button>
            <span class="upload-tip">支持在正文框内直接 Ctrl+V 粘贴截图，自动存入对象存储并 OCR 提取文字</span>
          </div>
        </el-form-item>
        <el-form-item label="Markdown 正文">
          <el-input
            v-model="docForm.content_md"
            type="textarea"
            :rows="11"
            placeholder="支持 Markdown 格式编写岗位技能、不良处置步骤、设备运维手册，可直接 Ctrl+V 粘贴截图..."
            @paste="handleTextareaPaste"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="docDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="savingDoc" @click="saveDoc">保存并同步知识库</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, watch, onMounted } from 'vue'
import axios from 'axios'
import { ElMessage, ElNotification } from 'element-plus'
import { useUserStore } from '@/store/user'

const userStore = useUserStore()
const currentUserId = computed(() => userStore.userInfo?.employee_id || userStore.userInfo?.name || '404201195')
const currentUserName = computed(() => userStore.userInfo?.name || '')

const kbRoot = ref('')
const activeCategory = ref('ALL')
const keyword = ref('')
const page = ref(1)
const pageSize = ref(15)
const totalDocs = ref(0)
const categories = ref<any[]>([])
const docs = ref<any[]>([])
const selectedDocUid = ref<string | null>(null)
const selectedDoc = ref<any>(null)
const loading = ref(false)
const detailLoading = ref(false)
const organizing = ref(false)

const totalAllCategories = computed(() => categories.value.reduce((acc, c) => acc + Number(c.count || 0), 0))

const docImages = computed(() => {
  const md = selectedDoc.value?.content_md || ''
  const list: Array<{ caption: string; url: string }> = []
  const re = /!\[([^\]]*)\]\(([^)]+)\)/g
  let m: RegExpExecArray | null
  while ((m = re.exec(md)) !== null) {
    list.push({ caption: m[1] || '现场配图', url: m[2] })
  }
  return list
})

const fetchDocDetail = async (docUid: string) => {
  detailLoading.value = true
  try {
    const res = await axios.get(`/api/v1/knowledge/docs/${docUid}`, {
      params: { user_id: currentUserId.value }
    })
    selectedDoc.value = res.data
    selectedDocUid.value = docUid
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '加载文档正文失败')
  } finally {
    detailLoading.value = false
  }
}

const fetchDocs = async () => {
  loading.value = true
  try {
    const res = await axios.get('/api/v1/knowledge/docs', {
      params: {
        user_id: currentUserId.value,
        category: activeCategory.value,
        keyword: keyword.value,
        page: page.value,
        page_size: pageSize.value
      }
    })
    kbRoot.value = res.data.kb_root || ''
    categories.value = res.data.categories || []
    docs.value = res.data.docs || []
    totalDocs.value = Number(res.data.total || 0)

    if (docs.value.length > 0) {
      const targetUid = docs.value.some((d) => d.doc_uid === selectedDocUid.value)
        ? (selectedDocUid.value as string)
        : docs.value[0].doc_uid
      await fetchDocDetail(targetUid)
    } else {
      selectedDocUid.value = null
      selectedDoc.value = null
    }
  } catch {
    ElMessage.error('加载知识库目录失败')
  } finally {
    loading.value = false
  }
}

const selectCategory = (cat: string) => {
  activeCategory.value = cat
  page.value = 1
  fetchDocs()
}

const handleSearch = () => {
  page.value = 1
  fetchDocs()
}

const handlePageChange = (newPage: number) => {
  page.value = newPage
  fetchDocs()
}

const selectDoc = (docUid: string) => {
  fetchDocDetail(docUid)
}

const catTagType = (cat: string) => {
  if (cat === 'AI_CHAT') return 'primary'
  if (cat === 'STATION_SKILL') return 'success'
  if (cat === 'DEFECT_SOLUTION') return 'danger'
  if (cat === 'EQUIPMENT_MAINT') return 'warning'
  if (cat === 'ANOMALY_WORKFLOW') return 'danger'
  return 'info'
}

const renderMarkdown = (md: string) => {
  const escaped = (md || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
  return escaped
    .replace(/!\[([^\]]*)\]\(([^)]+)\)/g, '<div style="margin:8px 0;"><img src="$2" alt="$1" style="max-width:100%;max-height:260px;border-radius:4px;border:1px solid #1e4b94;" /><div style="font-size:11px;color:#93c5fd;">图注：$1</div></div>')
    .replace(/^### (.*)$/gm, '<h4 style="color:#38bdf8;margin:10px 0 4px;">$1</h4>')
    .replace(/^## (.*)$/gm, '<h3 style="color:#00f0ff;margin:12px 0 6px;">$1</h3>')
    .replace(/^# (.*)$/gm, '<h2 style="color:#ffffff;border-bottom:1px solid #1e4b94;padding-bottom:4px;">$1</h2>')
    .replace(/^&gt; (.*)$/gm, '<div style="border-left:3px solid #00f0ff;padding:2px 8px;color:#bae6fd;background:rgba(0,212,255,0.08);margin:3px 0;">$1</div>')
    .replace(/\*\*(.*?)\*\*/g, '<strong style="color:#fde047;">$1</strong>')
    .replace(/`([^`]+)`/g, '<code style="background:rgba(0,212,255,0.12);color:#7dd3fc;padding:1px 5px;border-radius:3px;">$1</code>')
    .replace(/^- (.*)$/gm, '<div style="padding-left:10px;">• $1</div>')
    .replace(/\n/g, '<br/>')
}

const handleOrganize = async () => {
  organizing.value = true
  try {
    const res = await axios.post('/api/v1/knowledge/organize')
    ElMessage.success(res.data.message || '知识库整理完成')
    fetchDocs()
  } catch {
    ElMessage.error('整理归档失败')
  } finally {
    organizing.value = false
  }
}

const handleMoveArchive = async (targetCategory: string) => {
  if (!selectedDoc.value) return
  try {
    const res = await axios.post(`/api/v1/knowledge/docs/${selectedDoc.value.doc_uid}/archive`, {
      user_id: currentUserId.value,
      target_category: targetCategory
    })
    ElMessage.success(`已整理归档至 ${res.data.doc?.file_path || ''}`)
    fetchDocs()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '归档操作失败')
  }
}

// 新建/编辑文档 + 图片上传与自动 OCR
const docDialogVisible = ref(false)
const savingDoc = ref(false)
const uploadingAsset = ref(false)
const editingDocUid = ref<string | null>(null)
const fileInputRef = ref<HTMLInputElement | null>(null)
const docForm = reactive({
  title: '',
  category: 'STATION_SKILL',
  tagsText: '',
  content_md: ''
})

const openNewDocDialog = () => {
  editingDocUid.value = null
  docForm.title = ''
  docForm.category =
    activeCategory.value !== 'ALL' && activeCategory.value !== 'AI_CHAT' ? activeCategory.value : 'STATION_SKILL'
  docForm.tagsText = ''
  docForm.content_md = '# 标题\n\n## 1. 适用范围\n\n## 2. 标准操作与处理步骤\n'
  docDialogVisible.value = true
}

const openEditDocDialog = (doc: any) => {
  editingDocUid.value = doc.doc_uid
  docForm.title = doc.title
  docForm.category = doc.category === 'AI_CHAT' ? 'ARCHIVE' : doc.category
  docForm.tagsText = (doc.tags || []).join(', ')
  docForm.content_md = doc.content_md
  docDialogVisible.value = true
}

const triggerFileUpload = () => {
  fileInputRef.value?.click()
}

const uploadFileAndInsert = async (file: File) => {
  uploadingAsset.value = true
  try {
    const fd = new FormData()
    fd.append('file', file)
    fd.append('caption', file.name.replace(/\.[^.]+$/, ''))
    fd.append('user_id', currentUserId.value)
    if (editingDocUid.value) fd.append('doc_uid', editingDocUid.value)
    fd.append('run_ocr', 'true')

    const res = await axios.post('/api/v1/knowledge/assets/upload', fd, {
      headers: { 'Content-Type': 'multipart/form-data' }
    })
    const asset = res.data.asset
    let snippet = `\n\n${asset.markdown_image}\n`
    if (asset.ocr_text) {
      const quoted = asset.ocr_text
        .split('\n')
        .filter((l: string) => l.trim())
        .slice(0, 12)
        .map((l: string) => `> ${l}`)
        .join('\n')
      snippet += `\n> **PaddleOCR 自动提取文本**（存储：${asset.storage_type}，耗时 ${asset.ocr_latency_ms}ms）：\n${quoted}\n`
    }
    docForm.content_md = (docForm.content_md || '') + snippet
    ElNotification({
      title: '图片上传与 OCR 完成',
      message: asset.ocr_success
        ? `已存至 ${asset.storage_type}，OCR 提取 ${asset.ocr_lines?.length || 0} 行文字 (${asset.ocr_latency_ms}ms)`
        : `已存至 ${asset.storage_type}，图片链接已插入正文`,
      type: 'success'
    })
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '上传附件失败')
  } finally {
    uploadingAsset.value = false
  }
}

const handleAssetFileSelected = async (evt: Event) => {
  const input = evt.target as HTMLInputElement
  const file = input.files?.[0]
  if (file) {
    await uploadFileAndInsert(file)
    input.value = ''
  }
}

const handleTextareaPaste = async (evt: ClipboardEvent) => {
  const items = evt.clipboardData?.items
  if (!items) return
  for (let i = 0; i < items.length; i++) {
    if (items[i].type.startsWith('image/')) {
      const file = items[i].getAsFile()
      if (file) {
        evt.preventDefault()
        await uploadFileAndInsert(file)
        break
      }
    }
  }
}

const saveDoc = async () => {
  if (!docForm.title.trim() || !docForm.content_md.trim()) {
    ElMessage.warning('请填写标题和正文内容')
    return
  }
  savingDoc.value = true
  try {
    const tags = docForm.tagsText
      .split(/[,，]+/)
      .map((s) => s.trim())
      .filter(Boolean)
    const res = await axios.post('/api/v1/knowledge/docs', {
      doc_uid: editingDocUid.value,
      title: docForm.title,
      category: docForm.category,
      tags,
      content_md: docForm.content_md,
      user_id: currentUserId.value,
      user_name: currentUserName.value
    })
    ElMessage.success('知识文档已保存并同步知识库')
    docDialogVisible.value = false
    if (res.data.doc?.doc_uid) {
      selectedDocUid.value = res.data.doc.doc_uid
    }
    fetchDocs()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '保存失败')
  } finally {
    savingDoc.value = false
  }
}

watch(
  () => currentUserId.value,
  () => {
    selectedDocUid.value = null
    selectedDoc.value = null
    page.value = 1
    fetchDocs()
  }
)

onMounted(fetchDocs)
</script>

<style scoped>
.kb-page {
  height: 100%;
  padding: 10px 12px;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: 10px;
  overflow: hidden;
}

.kb-topbar {
  padding: 8px 12px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  flex-shrink: 0;
}

.kb-top-left {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.kb-heading {
  font-size: 15px;
  font-weight: 800;
  color: #00f0ff;
}
.kb-root-tag {
  font-size: 11.5px;
  color: #93c5fd;
}
.kb-root-tag code {
  color: #7dd3fc;
  background: rgba(0, 212, 255, 0.1);
  padding: 1px 6px;
  border-radius: 3px;
}
.kb-top-actions {
  display: flex;
  align-items: center;
  gap: 6px;
}

.kb-main-grid {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: 235px 330px 1fr;
  gap: 10px;
}

.kb-cat-pane,
.kb-list-pane,
.kb-detail-pane {
  display: flex;
  flex-direction: column;
  min-height: 0;
  padding: 10px;
}

.pane-header {
  font-size: 13px;
  font-weight: bold;
  color: #00f0ff;
  padding-bottom: 6px;
  margin-bottom: 8px;
  border-bottom: 1px solid #1e4b94;
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-shrink: 0;
}

.cat-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 10px;
  margin-bottom: 6px;
  border-radius: 4px;
  background: rgba(8, 28, 66, 0.65);
  border: 1px solid rgba(30, 75, 148, 0.6);
  cursor: pointer;
  transition: all 0.2s;
}
.cat-item:hover,
.cat-item.active {
  border-color: #00f0ff;
  background: rgba(0, 168, 255, 0.18);
}
.cat-title {
  font-size: 12.5px;
  font-weight: bold;
  color: #e2e8f0;
}
.cat-sub {
  font-size: 11px;
  color: #93c5fd;
}
.cat-badge {
  background: #0f3a80;
  color: #00f0ff;
  border-radius: 10px;
  padding: 1px 8px;
  font-size: 11px;
  font-weight: bold;
}

.doc-list-scroll {
  flex: 1;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-right: 3px;
}
.kb-pagination {
  margin-top: 8px;
  padding-top: 6px;
  border-top: 1px solid rgba(30, 75, 148, 0.5);
  display: flex;
  justify-content: center;
  flex-shrink: 0;
}
.doc-card {
  padding: 8px 10px;
  border-radius: 4px;
  background: rgba(8, 28, 66, 0.72);
  border: 1px solid #1e4b94;
  cursor: pointer;
  transition: all 0.2s;
}
.doc-card:hover,
.doc-card.active {
  border-color: #00f0ff;
  background: rgba(0, 168, 255, 0.18);
}
.doc-card-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 4px;
}
.doc-time {
  font-size: 10.5px;
  color: #93c5fd;
}
.doc-card-title {
  font-size: 13px;
  font-weight: bold;
  color: #ffffff;
  margin-bottom: 4px;
}
.doc-card-summary {
  font-size: 11.5px;
  color: #cbd5e1;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  line-height: 1.4;
}
.doc-card-path {
  font-size: 10px;
  color: #38bdf8;
  margin-top: 4px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.detail-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  padding-bottom: 10px;
  margin-bottom: 8px;
  border-bottom: 1px solid #1e4b94;
  flex-shrink: 0;
}
.detail-title {
  font-size: 16px;
  font-weight: 800;
  color: #00f0ff;
}
.detail-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  font-size: 11px;
  color: #93c5fd;
  margin: 4px 0 6px;
}
.detail-meta code {
  background: rgba(0, 212, 255, 0.14);
  color: #4ade80;
  padding: 2px 6px;
  border-radius: 3px;
}
.detail-actions {
  display: flex;
  gap: 6px;
  flex-shrink: 0;
}

.doc-gallery-bar {
  flex-shrink: 0;
  margin-bottom: 8px;
  padding: 8px;
  background: rgba(6, 21, 57, 0.8);
  border: 1px solid rgba(0, 212, 255, 0.35);
  border-radius: 4px;
}
.gallery-title {
  font-size: 11.5px;
  color: #7dd3fc;
  margin-bottom: 6px;
  font-weight: bold;
}
.gallery-grid {
  display: flex;
  gap: 10px;
  overflow-x: auto;
}
.gallery-item {
  width: 110px;
  flex-shrink: 0;
}
.gallery-thumb {
  width: 110px;
  height: 70px;
  border-radius: 4px;
  border: 1px solid #1e4b94;
  cursor: zoom-in;
}
.gallery-caption {
  font-size: 10.5px;
  color: #cbd5e1;
  margin-top: 2px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.detail-content {
  flex: 1;
  overflow-y: auto;
  font-size: 13px;
  line-height: 1.7;
  color: #e2e8f0;
  padding: 6px 8px;
  background: rgba(5, 16, 42, 0.65);
  border-radius: 4px;
  border: 1px solid rgba(30, 75, 148, 0.5);
}

.upload-ocr-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.upload-tip {
  font-size: 11.5px;
  color: #93c5fd;
}

.doc-empty {
  color: #64748b;
  text-align: center;
  margin-top: 40px;
  font-size: 13px;
}
.mr-5 {
  margin-right: 5px;
}
</style>
