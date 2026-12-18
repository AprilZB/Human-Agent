<template>
  <el-dialog
    v-model="userStore.manualMaintOpen"
    width="920px"
    title="🛠️ 非完全IoT现场人工数据维护中心（实时联动大屏）"
    destroy-on-close
  >
    <el-tabs v-model="userStore.manualMaintTab">
      <!-- Tab 1: 设备状态与人工点检维保 -->
      <el-tab-pane label="🛠️ 设备状态与人工点检" name="equipment">
        <div class="tab-tip">
          针对尚未全面接入IoT传感器的产线设备，班组长/设备员可在此快速完成<strong>早班人工点检、故障报修登记、保养完成确认</strong>，提交后大屏【设备指南】与【设备预警】立即更新。
        </div>
        <el-table :data="equipments" border stripe height="250px" v-loading="eqLoading" class="mb-14">
          <el-table-column prop="equipment_code" label="设备编号" width="110" />
          <el-table-column prop="equipment_name" label="设备名称" width="150" />
          <el-table-column prop="category" label="类别" width="110" />
          <el-table-column label="运行状态" width="110" align="center">
            <template #default="{ row }">
              <el-tag
                size="small"
                :type="row.status === 'RUNNING' ? 'success' : (row.status === 'MAINT_DUE' ? 'warning' : 'danger')"
              >
                {{ statusLabel(row.status) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="今日点检" width="95" align="center">
            <template #default="{ row }">
              <span :style="{ color: row.today_inspected ? '#4ade80' : '#fbbf24', fontWeight: 'bold' }">
                {{ row.today_inspected ? '✔ 已点检' : '○ 待点检' }}
              </span>
            </template>
          </el-table-column>
          <el-table-column prop="inspector_name" label="责任人" width="85" />
          <el-table-column prop="next_maint_date" label="下次保养" width="105" />
          <el-table-column label="快捷操作" min-width="210" fixed="right">
            <template #default="{ row }">
              <el-button size="small" type="success" link @click="quickEqAction(row, 'inspect')">点检正常</el-button>
              <el-button size="small" type="primary" link @click="quickEqAction(row, 'complete_maint')" v-if="row.status === 'MAINT_DUE'">确认保养</el-button>
              <el-button size="small" type="danger" link @click="quickEqAction(row, 'repair')" v-if="row.status !== 'REPAIRING'">故障报修</el-button>
              <el-button size="small" type="warning" link @click="quickEqAction(row, 'resolve')" v-if="row.status === 'REPAIRING'">维修恢复</el-button>
            </template>
          </el-table-column>
        </el-table>

        <!-- 快捷维护表单 -->
        <div class="quick-form-box">
          <div class="form-box-title">➕ 快速登记设备点检 / 报修 / 保养记录</div>
          <el-row :gutter="12">
            <el-col :span="7">
              <el-select v-model="eqForm.equipment_code" filterable allow-create default-first-option placeholder="选择或输入新设备编号" style="width: 100%">
                <el-option
                  v-for="e in equipments"
                  :key="e.equipment_code"
                  :label="`${e.equipment_code} ${e.equipment_name}`"
                  :value="e.equipment_code"
                />
              </el-select>
            </el-col>
            <el-col :span="6">
              <el-select v-model="eqForm.action" placeholder="维护类型" style="width: 100%">
                <el-option label="例行人工点检(正常)" value="inspect" />
                <el-option label="故障报修登记" value="repair" />
                <el-option label="故障修复完成" value="resolve" />
                <el-option label="周期保养完成" value="complete_maint" />
                <el-option label="设为待保养预警" value="set_maint_due" />
              </el-select>
            </el-col>
            <el-col :span="5">
              <el-input v-model="eqForm.inspector_name" placeholder="点检/维保人" />
            </el-col>
            <el-col :span="6">
              <el-input-number v-model="eqForm.est_repair_hours" :min="0" :step="0.5" placeholder="预计维修(H)" style="width: 100%" />
            </el-col>
          </el-row>
          <el-row :gutter="12" class="mt-10">
            <el-col :span="18">
              <el-input v-model="eqForm.remark" placeholder="维护情况备注（如：早班气压与热封温度核查正常 / 传感器清洁完成）" />
            </el-col>
            <el-col :span="6">
              <el-button type="primary" style="width: 100%" @click="submitEqForm">💾 保存并刷新大屏</el-button>
            </el-col>
          </el-row>
        </div>
      </el-tab-pane>

      <!-- Tab 2: 制程不良人工抽检补录 -->
      <el-tab-pane label="⚠️ 制程不良人工录入" name="defect">
        <div class="tab-tip">
          除 SAP 报工自动统计的报废数外，班组长/IPQC 可在此人工补录巡检发现的制程不良原因与改进措施，实时更新【制程不良TOP10】及直通良率 FPY。
        </div>
        <el-form :model="defectForm" label-width="110px">
          <el-row :gutter="16">
            <el-col :span="12">
              <el-form-item label="选择不良项目">
                <el-select v-model="defectForm.defect_code" filterable allow-create placeholder="选择或输入不良项目" style="width: 100%" @change="onSelectDefect">
                  <el-option
                    v-for="r in defectReasons"
                    :key="r.defect_code"
                    :label="`${r.defect_code} - ${r.defect_name}`"
                    :value="r.defect_code"
                  />
                </el-select>
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="不良名称">
                <el-input v-model="defectForm.defect_name" placeholder="如：外盒折痕/标签偏移" />
              </el-form-item>
            </el-col>
          </el-row>
          <el-row :gutter="16">
            <el-col :span="8">
              <el-form-item label="不良数量">
                <el-input-number v-model="defectForm.defect_qty" :min="1" style="width: 100%" />
              </el-form-item>
            </el-col>
            <el-col :span="8">
              <el-form-item label="抽检/批量总数">
                <el-input-number v-model="defectForm.total_inspected_qty" :min="10" :step="100" style="width: 100%" />
              </el-form-item>
            </el-col>
            <el-col :span="8">
              <el-form-item label="登记人">
                <el-input v-model="defectForm.recorded_by" />
              </el-form-item>
            </el-col>
          </el-row>
          <el-form-item label="原因分析">
            <el-input v-model="defectForm.root_cause" placeholder="例如：装盒机导向轨间距偏紧 / 新员工贴标定位偏斜" />
          </el-form-item>
          <el-form-item label="纠正预防措施">
            <el-input v-model="defectForm.action_taken" placeholder="例如：已调整间距并开展现场SOP复训" />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" @click="submitDefect">💾 提交不良记录并刷新大屏</el-button>
          </el-form-item>
        </el-form>
      </el-tab-pane>

      <!-- Tab 3: 工位状态与特别关注标注 -->
      <el-tab-pane label="👷 工位分布与人员标注" name="station">
        <div class="tab-tip">
          人工配置工位属性（关键岗 / 支援岗 / 新人 / 缺口 / 特别关注）及当前顶岗人员，大屏【人员岗位关注】矩阵即时同步高亮。
        </div>
        <el-form :model="stationForm" label-width="110px">
          <el-row :gutter="16">
            <el-col :span="12">
              <el-form-item label="工位编号">
                <el-input v-model="stationForm.station_code" placeholder="输入工位编号（如 ST01）" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="关注标签">
                <el-select v-model="stationForm.station_tag" style="width: 100%">
                  <el-option label="正常在岗 (NORMAL)" value="NORMAL" />
                  <el-option label="关键岗位 (*KEY)" value="KEY" />
                  <el-option label="跨组支援岗 (SUPPORT)" value="SUPPORT" />
                  <el-option label="新员工上岗 (NEW)" value="NEW" />
                  <el-option label="人员缺口 (GAP)" value="GAP" />
                  <el-option label="特别关注 (FOCUS)" value="FOCUS" />
                </el-select>
              </el-form-item>
            </el-col>
          </el-row>
          <el-row :gutter="16">
            <el-col :span="12">
              <el-form-item label="当前人员姓名">
                <el-input v-model="stationForm.current_employee_name" placeholder="输入当前在岗员工姓名" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="工位备注说明">
                <el-input v-model="stationForm.remark" placeholder="备注说明" />
              </el-form-item>
            </el-col>
          </el-row>
          <el-form-item>
            <el-button type="primary" @click="submitStation">💾 更新工位分布状态</el-button>
          </el-form-item>
        </el-form>
      </el-tab-pane>

      <!-- Tab 4: 走马灯预警公告发布 -->
      <el-tab-pane label="📢 走马灯预警发布" name="marquee">
        <div class="tab-tip">
          班组长或车间经理可在此人工发布临时调度公告或异常预警，立即在系统顶部【异常预警走马灯】中滚动展示。
        </div>
        <el-form :model="marqueeForm" label-width="110px">
          <el-row :gutter="16">
            <el-col :span="12">
              <el-form-item label="预警分类">
                <el-select v-model="marqueeForm.alert_type" style="width: 100%">
                  <el-option label="生产" value="生产" />
                  <el-option label="设备" value="设备" />
                  <el-option label="品质" value="品质" />
                  <el-option label="考勤" value="考勤" />
                  <el-option label="紧急" value="紧急" />
                </el-select>
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="发布人">
                <el-input v-model="marqueeForm.created_by" />
              </el-form-item>
            </el-col>
          </el-row>
          <el-form-item label="走马灯摘要">
            <el-input v-model="marqueeForm.content" placeholder="输入简明滚动预警内容" />
          </el-form-item>
          <el-form-item label="详情弹窗内容">
            <el-input v-model="marqueeForm.detail" type="textarea" :rows="3" placeholder="点击走马灯条目时显示的详细处置指引" />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" @click="submitMarquee">📢 立即发布至走马灯</el-button>
          </el-form-item>
        </el-form>
      </el-tab-pane>
    </el-tabs>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, reactive, watch } from 'vue'
import axios from 'axios'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/store/user'

const emit = defineEmits(['updated'])
const userStore = useUserStore()

const equipments = ref<any[]>([])
const eqLoading = ref(false)
const defectReasons = ref<any[]>([])

const eqForm = reactive({
  equipment_code: '',
  action: 'inspect',
  inspector_name: '',
  est_repair_hours: 0,
  remark: ''
})

const defectForm = reactive({
  defect_code: '',
  defect_name: '',
  defect_qty: 1,
  total_inspected_qty: 100,
  recorded_by: '',
  root_cause: '',
  action_taken: ''
})

const stationForm = reactive({
  station_code: '',
  station_tag: 'NORMAL',
  current_employee_name: '',
  remark: ''
})

const marqueeForm = reactive({
  alert_type: '生产',
  created_by: '',
  content: '',
  detail: ''
})

const statusLabel = (s: string) => {
  if (s === 'RUNNING') return '正常运行'
  if (s === 'MAINT_DUE') return '待保养预警'
  if (s === 'REPAIRING') return '故障维修中'
  return s
}

const loadAll = async () => {
  eqLoading.value = true
  const currentUser = userStore.userInfo?.name || ''
  if (!eqForm.inspector_name) eqForm.inspector_name = currentUser
  if (!defectForm.recorded_by) defectForm.recorded_by = currentUser
  if (!marqueeForm.created_by) marqueeForm.created_by = currentUser
  try {
    const [eqRes, defRes] = await Promise.all([
      axios.get('/api/v1/cockpit/equipment', {
        params: { workshop_code: userStore.activeWorkshopCode || '' }
      }),
      axios.get('/api/v1/cockpit/defect/reasons')
    ])
    equipments.value = eqRes.data || []
    defectReasons.value = defRes.data || []
  } catch (e) {
    ElMessage.error('加载设备台账失败')
  } finally {
    eqLoading.value = false
  }
}

watch(
  () => userStore.manualMaintOpen,
  (open) => {
    if (open) loadAll()
  }
)

const quickEqAction = async (row: any, action: string) => {
  try {
    await axios.post('/api/v1/cockpit/equipment/maintain', {
      equipment_code: row.equipment_code,
      action,
      workshop_code: userStore.activeWorkshopCode || '',
      team_code: userStore.activeTeamCode || '',
      inspector_name: userStore.userInfo?.name || '',
      est_repair_hours: action === 'repair' ? 0.5 : 0
    })
    ElMessage.success('设备台账已更新')
    await loadAll()
    emit('updated')
  } catch (e) {
    ElMessage.error('更新失败')
  }
}

const submitEqForm = async () => {
  if (!eqForm.equipment_code) {
    ElMessage.warning('请选择或输入设备编号')
    return
  }
  try {
    await axios.post('/api/v1/cockpit/equipment/maintain', {
      ...eqForm,
      workshop_code: userStore.activeWorkshopCode || '',
      team_code: userStore.activeTeamCode || ''
    })
    ElMessage.success('设备人工维护记录已保存！')
    await loadAll()
    emit('updated')
  } catch (e) {
    ElMessage.error('保存失败')
  }
}

const onSelectDefect = (code: string) => {
  const found = defectReasons.value.find((r) => r.defect_code === code)
  if (found) defectForm.defect_name = found.defect_name
}

const submitDefect = async () => {
  try {
    await axios.post('/api/v1/cockpit/defect/record', {
      ...defectForm,
      workshop_code: userStore.activeWorkshopCode || '',
      team_code: userStore.activeTeamCode || ''
    })
    ElMessage.success('制程不良记录已登记！')
    emit('updated')
  } catch (e) {
    ElMessage.error('登记失败')
  }
}

const submitStation = async () => {
  if (!stationForm.station_code) {
    ElMessage.warning('请填写工位编号')
    return
  }
  try {
    await axios.post('/api/v1/cockpit/station/update', {
      ...stationForm,
      workshop_code: userStore.activeWorkshopCode || '',
      team_code: userStore.activeTeamCode || ''
    })
    ElMessage.success('工位状态已保存！')
    emit('updated')
  } catch (e) {
    ElMessage.error('更新失败')
  }
}

const submitMarquee = async () => {
  if (!marqueeForm.content.trim()) {
    ElMessage.warning('请输入预警内容')
    return
  }
  try {
    await axios.post('/api/v1/cockpit/marquee', marqueeForm)
    ElMessage.success('已发布到顶部异常走马灯！')
    marqueeForm.content = ''
    marqueeForm.detail = ''
    emit('updated')
  } catch (e) {
    ElMessage.error('发布失败')
  }
}
</script>

<style scoped>
.tab-tip {
  padding: 8px 12px;
  background: rgba(0, 168, 255, 0.12);
  border-left: 3px solid #00f0ff;
  border-radius: 3px;
  font-size: 12.5px;
  color: #bae6fd;
  margin-bottom: 14px;
}
.mb-14 {
  margin-bottom: 14px;
}
.mt-10 {
  margin-top: 10px;
}
.quick-form-box {
  background: rgba(5, 16, 38, 0.85);
  border: 1px solid #1e4b94;
  border-radius: 4px;
  padding: 12px 14px;
}
.form-box-title {
  font-size: 13px;
  font-weight: bold;
  color: #4ade80;
  margin-bottom: 10px;
}
</style>
