<template>
  <el-dialog
    v-model="userStore.aiChatOpen"
    width="940px"
    title="🤖 甲丁AI智能助手 — 精准业务问答"
    destroy-on-close
    class="cyber-copilot-dialog"
  >
    <div class="copilot-layout">
      <!-- 左侧：当前人员独立会话历史 + 快捷问题 + 知识库入口 -->
      <div class="copilot-sidebar">
        <div class="user-isolation-badge">
          <span>👤 {{ currentUserName }}</span>
          <small>工号: {{ currentUserId }} · 对话独立隔离</small>
        </div>

        <div class="sidebar-btn-row">
          <el-button type="primary" size="small" class="new-chat-btn" @click="resetChat(false)">
            + 新建问答
          </el-button>
          <el-button type="info" plain size="small" @click="goKnowledgeCenter" title="查看并整理企业知识库目录">
            📚 知识库
          </el-button>
        </div>

        <div class="sidebar-section-title">我的历史对话（仅本人可见）</div>
        <div class="history-list">
          <div
            v-for="s in sessions"
            :key="s.session_uid"
            class="history-item"
            :class="{ active: activeSessionUid === s.session_uid }"
            @click="loadSession(s.session_uid)"
          >
            <div class="hi-title" :title="s.title">{{ s.title }}</div>
            <div class="hi-meta">
              <span>{{ s.updated_at?.slice(5, 16) }}</span>
              <span v-if="s.is_archived" class="hi-archived">已归档</span>
            </div>
          </div>
          <div v-if="sessions.length === 0" class="history-empty">暂无本人历史对话</div>
        </div>

        <div class="sidebar-section-title">快捷精准提问</div>
        <div class="preset-list">
          <div
            v-for="(q, i) in presetQuestions"
            :key="i"
            class="preset-item"
            @click="askPreset(q)"
          >
            ● {{ q }}
          </div>
        </div>
      </div>

      <!-- 右侧对话区 -->
      <div class="copilot-main">
        <div class="chat-top-toolbar">
          <span class="toolbar-info">
            <template v-if="activeSessionUid">
              会话归档路径：<code class="kb-path-code">{{ activeFilePath || 'knowledge_base/01_AI对话记录/' }}</code>
            </template>
            <template v-else>
              每次问答自动按本人账号归档至企业知识库 `01_AI对话记录/`
            </template>
          </span>
          <el-dropdown v-if="activeSessionUid" trigger="click" @command="handleArchiveSession">
            <el-button size="small" type="success" plain>
              🔖 归档沉淀至知识库
            </el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="STATION_SKILL">沉淀至：02_岗位技能知识</el-dropdown-item>
                <el-dropdown-item command="DEFECT_SOLUTION">沉淀至：03_不良操作方案知识</el-dropdown-item>
                <el-dropdown-item command="EQUIPMENT_MAINT">沉淀至：04_设备运维知识</el-dropdown-item>
                <el-dropdown-item divided command="ARCHIVE">归档至：05_归档库</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>

        <div class="chat-messages" ref="msgBoxRef">
          <div
            v-for="(m, idx) in messages"
            :key="idx"
            class="msg-row"
            :class="m.role"
          >
            <div class="msg-bubble">
              <div class="msg-meta" v-if="m.role === 'assistant'">
                🤖 甲丁智能体 <span class="source-tag" v-if="m.source">{{ m.source }}</span>
              </div>
              <div class="msg-text" v-html="formatMsg(m.content)"></div>
              <div v-if="m.images && m.images.length > 0" class="chat-ref-images">
                <div class="ref-img-title">🖼️ 知识库参考图例（点击放大）：</div>
                <div class="ref-img-row">
                  <div v-for="(img, iIdx) in m.images" :key="iIdx" class="ref-img-card">
                    <el-image
                      :src="img.url"
                      :preview-src-list="m.images.map((x) => x.url)"
                      :initial-index="iIdx"
                      fit="cover"
                      preview-teleported
                      class="ref-img-thumb"
                    />
                    <div class="ref-img-cap" :title="img.caption">{{ img.caption }}</div>
                  </div>
                </div>
              </div>
            </div>
          </div>
          <div v-if="loading" class="msg-row assistant">
            <div class="msg-bubble">
              <span class="typing-text">正在连接甲丁大模型并实时检索 SAP报工 / APHR / 盖雅考勤 / 人工台账及企业知识库...</span>
            </div>
          </div>
        </div>

        <div class="chat-input-bar">
          <el-input
            v-model="inputText"
            type="textarea"
            :rows="2"
            placeholder="输入问题，例如：今日中包车间良率与达成率如何？哪些员工加班接近上限？待派工工单推荐谁？"
            @keyup.enter.exact.prevent="sendQuestion"
          />
          <el-button type="primary" :loading="loading" class="send-btn" @click="sendQuestion">
            发送
          </el-button>
        </div>
      </div>
    </div>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, computed, watch, nextTick } from 'vue'
import { useRouter } from 'vue-router'
import axios from 'axios'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/store/user'

interface ChatMsg {
  role: 'user' | 'assistant'
  content: string
  source?: string
  images?: Array<{ url: string; caption: string; doc_title?: string }>
}

const router = useRouter()
const userStore = useUserStore()
const loading = ref(false)
const inputText = ref('')
const msgBoxRef = ref<HTMLElement | null>(null)

const currentUserId = computed(
  () => userStore.userInfo?.employee_id || userStore.userInfo?.username || ''
)
const currentUserName = computed(() => userStore.userInfo?.name || '用户')

const sessions = ref<any[]>([])
const activeSessionUid = ref<string | null>(null)
const activeFilePath = ref<string>('')

const presetQuestions = [
  '当前车间良率(FPY)与达成率如何？',
  '哪些员工本月加班接近36H？考勤情况如何？',
  '当前待派工工单推荐谁上岗？',
  '设备人工点检与待保养情况汇总',
  '当月制程不良TOP3是什么及改进建议？'
]

const buildGreeting = (): ChatMsg[] => [
  {
    role: 'assistant',
    content: `您好，**${currentUserName.value}**！我是**数字员工 + 甲丁智能体**现场AI助手。您的所有对话记录仅按工号 \`${currentUserId.value}\` 独立保存，绝不与他人混淆，并自动归档至知识库目录。`,
    source: '在线就绪'
  }
]

const messages = ref<ChatMsg[]>(buildGreeting())

const fetchMySessions = async () => {
  try {
    const res = await axios.get('/api/v1/knowledge/sessions', {
      params: { user_id: currentUserId.value }
    })
    sessions.value = res.data.sessions || []
  } catch {
    sessions.value = []
  }
}

const loadSession = async (sessionUid: string) => {
  try {
    const res = await axios.get(`/api/v1/knowledge/sessions/${sessionUid}`, {
      params: { user_id: currentUserId.value }
    })
    activeSessionUid.value = sessionUid
    activeFilePath.value = res.data.session?.file_path || ''
    messages.value = (res.data.messages || []).map((m: any) => ({
      role: m.role,
      content: m.content,
      source: m.source
    }))
    await scrollToBottom()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '读取本人对话记录失败')
  }
}

const resetChat = (clearSessions = false) => {
  activeSessionUid.value = null
  activeFilePath.value = ''
  if (clearSessions) {
    sessions.value = []
  }
  messages.value = buildGreeting()
}

// 切换登录人员时，强制清空上下文并重新拉取仅属于当前用户的会话记录
watch(
  () => currentUserId.value,
  () => {
    resetChat(true)
    if (userStore.aiChatOpen) {
      fetchMySessions()
    }
  }
)

watch(
  () => userStore.aiChatOpen,
  (open) => {
    if (open) {
      fetchMySessions()
    }
  }
)

const scrollToBottom = async () => {
  await nextTick()
  if (msgBoxRef.value) {
    msgBoxRef.value.scrollTop = msgBoxRef.value.scrollHeight
  }
}

const formatMsg = (txt: string) => {
  return txt
    .replace(/\*\*(.*?)\*\*/g, '<strong style="color:#00f0ff;">$1</strong>')
    .replace(/\n/g, '<br/>')
}

const askPreset = (q: string) => {
  inputText.value = q
  sendQuestion()
}

const goKnowledgeCenter = () => {
  userStore.aiChatOpen = false
  router.push('/knowledge')
}

const handleArchiveSession = async (targetCategory: string) => {
  if (!activeSessionUid.value) return
  try {
    const res = await axios.post(`/api/v1/knowledge/sessions/${activeSessionUid.value}/archive`, {
      user_id: currentUserId.value,
      target_category: targetCategory
    })
    ElMessage.success(`已归档至知识库：${res.data.doc?.file_path || ''}`)
    fetchMySessions()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '归档失败')
  }
}

const sendQuestion = async () => {
  const q = inputText.value.trim()
  if (!q || loading.value) return
  messages.value.push({ role: 'user', content: q })
  inputText.value = ''
  loading.value = true
  await scrollToBottom()

  try {
    const res = await axios.post('/api/v1/cockpit/ai-chat', {
      question: q,
      workshop_code: userStore.activeWorkshopCode || '中包车间',
      role: userStore.viewRole,
      user_id: currentUserId.value,
      user_name: currentUserName.value,
      session_uid: activeSessionUid.value
    })
    if (res.data.session_uid) {
      activeSessionUid.value = res.data.session_uid
    }
    if (res.data.file_path) {
      activeFilePath.value = res.data.file_path
    }
    messages.value.push({
      role: 'assistant',
      content: res.data.answer || '暂未获取到有效数据。',
      source: res.data.source || '实时业务库',
      images: res.data.images || []
    })
    fetchMySessions()
  } catch {
    messages.value.push({
      role: 'assistant',
      content: '查询实时数据服务失败，请确认后端服务运行正常。'
    })
  } finally {
    loading.value = false
    await scrollToBottom()
  }
}
</script>

<style scoped>
.copilot-layout {
  display: flex;
  height: 520px;
  gap: 14px;
}

.copilot-sidebar {
  width: 245px;
  flex-shrink: 0;
  background: #050e24;
  border: 1px solid #153268;
  border-radius: 4px;
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-height: 0;
}

.user-isolation-badge {
  background: rgba(0, 168, 255, 0.12);
  border: 1px solid rgba(0, 240, 255, 0.35);
  border-radius: 4px;
  padding: 6px 8px;
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: 12px;
  font-weight: bold;
  color: #e0f2fe;
}
.user-isolation-badge small {
  font-weight: normal;
  font-size: 10.5px;
  color: #4ade80;
}

.sidebar-btn-row {
  display: flex;
  gap: 6px;
}

.new-chat-btn {
  flex: 1;
  background: linear-gradient(90deg, #0088ff, #00d4ff);
  border: none;
  font-weight: bold;
}

.sidebar-section-title {
  font-size: 11.5px;
  color: #7dd3fc;
  margin-top: 4px;
  font-weight: bold;
}

.history-list {
  flex: 1;
  min-height: 90px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding-right: 2px;
}

.history-item {
  padding: 6px 8px;
  border-radius: 4px;
  background: rgba(8, 28, 66, 0.72);
  border: 1px solid rgba(30, 75, 148, 0.6);
  cursor: pointer;
  transition: all 0.2s;
}
.history-item:hover,
.history-item.active {
  border-color: #00f0ff;
  background: rgba(0, 168, 255, 0.2);
}
.hi-title {
  font-size: 12px;
  color: #e2e8f0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.hi-meta {
  display: flex;
  justify-content: space-between;
  font-size: 10px;
  color: #93c5fd;
  margin-top: 2px;
}
.hi-archived {
  color: #4ade80;
}
.history-empty {
  font-size: 11px;
  color: #64748b;
  text-align: center;
  padding: 10px 0;
}

.preset-list {
  display: flex;
  flex-direction: column;
  gap: 5px;
  max-height: 170px;
  overflow-y: auto;
}

.preset-item {
  font-size: 11.5px;
  color: #93c5fd;
  padding: 6px 8px;
  border-radius: 4px;
  background: rgba(11, 34, 80, 0.55);
  border: 1px solid rgba(30, 75, 148, 0.5);
  cursor: pointer;
  line-height: 1.35;
  transition: all 0.2s;
}

.preset-item:hover {
  border-color: #00f0ff;
  color: #ffffff;
  background: rgba(0, 168, 255, 0.2);
}

.copilot-main {
  flex: 1;
  display: flex;
  flex-direction: column;
  background: #050f28;
  border: 1px solid #1e4b94;
  border-radius: 4px;
  padding: 10px 12px;
  min-width: 0;
}

.chat-top-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  padding-bottom: 8px;
  margin-bottom: 8px;
  border-bottom: 1px solid rgba(30, 75, 148, 0.65);
}
.toolbar-info {
  font-size: 11px;
  color: #93c5fd;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.kb-path-code {
  color: #00f0ff;
  background: rgba(0, 212, 255, 0.1);
  padding: 1px 5px;
  border-radius: 3px;
}

.chat-messages {
  flex: 1;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-right: 6px;
}

.msg-row {
  display: flex;
}
.msg-row.user {
  justify-content: flex-end;
}
.msg-row.assistant {
  justify-content: flex-start;
}

.msg-bubble {
  max-width: 85%;
  padding: 10px 14px;
  border-radius: 6px;
  font-size: 13px;
  line-height: 1.65;
}

.msg-row.user .msg-bubble {
  background: linear-gradient(135deg, #1d4ed8, #0284c7);
  color: #ffffff;
}

.msg-row.assistant .msg-bubble {
  background: #0b2250;
  border: 1px solid #00a8ff;
  color: #e2e8f0;
}

.msg-meta {
  font-size: 12px;
  font-weight: bold;
  color: #00f0ff;
  margin-bottom: 4px;
  display: flex;
  align-items: center;
  gap: 8px;
}

.source-tag {
  font-size: 10px;
  font-weight: normal;
  color: #93c5fd;
  background: rgba(0, 212, 255, 0.12);
  padding: 1px 6px;
  border-radius: 3px;
}

.typing-text {
  color: #7dd3fc;
  font-style: italic;
}

.chat-input-bar {
  margin-top: 12px;
  display: flex;
  gap: 10px;
  align-items: stretch;
}

.send-btn {
  width: 82px;
  height: auto;
  font-weight: bold;
}

.chat-ref-images {
  margin-top: 8px;
  padding-top: 6px;
  border-top: 1px dashed rgba(0, 212, 255, 0.35);
}
.ref-img-title {
  font-size: 11px;
  color: #7dd3fc;
  margin-bottom: 5px;
}
.ref-img-row {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.ref-img-card {
  width: 96px;
}
.ref-img-thumb {
  width: 96px;
  height: 62px;
  border-radius: 4px;
  border: 1px solid #00a8ff;
  cursor: zoom-in;
}
.ref-img-cap {
  font-size: 10px;
  color: #cbd5e1;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
</style>
