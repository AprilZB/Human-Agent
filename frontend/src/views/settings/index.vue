<template>
  <div class="settings-container">
    <el-card shadow="hover" class="settings-card">
      <el-tabs v-model="activeTab" @tab-change="handleTabChange">
        <!-- Tab 0: 用户与角色权限管理 -->
        <el-tab-pane label="用户与角色管理" name="users_roles">
          <UserRoleManagement />
        </el-tab-pane>

        <!-- Tab 1: SAP 数据中台同步管控 -->
        <el-tab-pane label="SAP 中台数据同步" name="sap_sync">
          <SapSyncPanel />
        </el-tab-pane>

        <!-- Tab 1b: 统一异常预警中心 -->
        <el-tab-pane label="异常预警中心" name="alert_center">
          <AlertWarningPanel />
        </el-tab-pane>

        <!-- Tab 1c: 出勤日报与邮件推送 -->
        <el-tab-pane label="出勤日报与邮件推送" name="attendance_email">
          <AttendanceEmailPanel />
        </el-tab-pane>

        <!-- Tab 1d: 盖雅 (Gaia) 排班假勤与加班对接 -->
        <el-tab-pane label="盖雅 (Gaia) 考勤对接" name="gaia_sync">
          <GaiaSyncPanel />
        </el-tab-pane>

        <!-- Tab 2: APHR 人事系统对接与同步 -->
        <el-tab-pane label="人事系统 (APHR) 对接与同步" name="aphr">
          <!-- 顶部状态卡片行 -->
          <el-row :gutter="16" class="mb-16">
            <el-col :span="8">
              <el-card shadow="never" class="status-card">
                <template #header>
                  <div class="card-header-flex">
                    <span class="font-bold">APHR 接口连接状态</span>
                    <el-tag :type="connStatus.tested ? (connStatus.success ? 'success' : 'danger') : 'info'" size="small">
                      {{ connStatus.tested ? (connStatus.success ? '连通正常' : '连接失败') : '未测试' }}
                    </el-tag>
                  </div>
                </template>
                <div class="status-metric">
                  <div class="metric-item">
                    <span class="metric-label">接口地址：</span>
                    <span class="metric-val text-ellipsis" :title="aphrForm.APHR_BASE_URL">{{ aphrForm.APHR_BASE_URL }}</span>
                  </div>
                  <div class="metric-item">
                    <span class="metric-label">响应延迟：</span>
                    <span class="metric-val">{{ connStatus.tested && connStatus.success ? `${connStatus.latency_ms} ms` : '-' }}</span>
                  </div>
                  <div class="metric-item">
                    <span class="metric-label">APHR 员工库总数：</span>
                    <span class="metric-val text-blue font-bold">{{ connStatus.tested && connStatus.success ? `${connStatus.total_employees} 人` : '-' }}</span>
                  </div>
                </div>
                <div class="card-actions">
                  <el-button type="primary" plain size="small" :loading="testLoading" @click="handleTestConnection">测试连接</el-button>
                </div>
              </el-card>
            </el-col>

            <el-col :span="8">
              <el-card shadow="never" class="status-card">
                <template #header>
                  <div class="card-header-flex">
                    <span class="font-bold">定时同步调度器</span>
                    <el-tag :type="aphrForm.APHR_SYNC_ENABLED ? 'success' : 'warning'" size="small">
                      {{ aphrForm.APHR_SYNC_ENABLED ? '自动同步运行中' : '已暂停' }}
                    </el-tag>
                  </div>
                </template>
                <div class="status-metric">
                  <div class="metric-item">
                    <span class="metric-label">自动同步开关：</span>
                    <el-switch v-model="aphrForm.APHR_SYNC_ENABLED" active-text="开启" inactive-text="关闭" @change="handleSaveConfig(false)" />
                  </div>
                  <div class="metric-item">
                    <span class="metric-label">同步策略：</span>
                    <span class="metric-val">每天 {{ aphrForm.APHR_DAILY_SYNC_TIME }} 定时同步（含上岗证技能）</span>
                  </div>
                  <div class="metric-item">
                    <span class="metric-label">下次自动同步：</span>
                    <span class="metric-val text-gray">{{ schedulerNextRun || '暂未计划' }}</span>
                  </div>
                </div>
                <div class="card-actions">
                  <el-button type="success" size="small" :loading="syncLoading" @click="handleManualSync">立即同步</el-button>
                </div>
              </el-card>
            </el-col>

            <el-col :span="8">
              <el-card shadow="never" class="status-card">
                <template #header>
                  <div class="card-header-flex">
                    <span class="font-bold">最近同步记录</span>
                    <el-tag :type="lastReport.status === 'SUCCESS' ? 'success' : (lastReport.status === 'FAILED' ? 'danger' : 'info')" size="small">
                      {{ lastReport.status === 'SUCCESS' ? '同步成功' : (lastReport.status === 'FAILED' ? '同步失败' : '无记录') }}
                    </el-tag>
                  </div>
                </template>
                <div class="status-metric">
                  <div class="metric-item">
                    <span class="metric-label">执行时间：</span>
                    <span class="metric-val">{{ aphrForm.APHR_LAST_SYNC_TIME || '-' }}</span>
                  </div>
                  <div class="metric-item">
                    <span class="metric-label">拉取统计：</span>
                    <span class="metric-val">
                      抓取 <b>{{ lastReport.total_fetched || 0 }}</b> | 
                      新增 <b class="text-green">{{ lastReport.inserted || 0 }}</b> | 
                      更新 <b class="text-blue">{{ lastReport.updated || 0 }}</b>
                    </span>
                  </div>
                  <div class="metric-item">
                    <span class="metric-label">执行耗时：</span>
                    <span class="metric-val">{{ lastReport.duration_sec ? `${lastReport.duration_sec} 秒` : '-' }}</span>
                  </div>
                </div>
                <div class="card-actions">
                  <el-button type="info" plain size="small" @click="fetchAphrEmployees">刷新员工列表</el-button>
                </div>
              </el-card>
            </el-col>
          </el-row>

          <!-- 中部：对接连接与同步配置表单 -->
          <el-card shadow="never" class="mb-16">
            <template #header>
              <div class="card-header-flex">
                <span class="font-bold">APHR 接口连接与同步配置</span>
                <el-button type="primary" size="small" :loading="saveLoading" @click="handleSaveConfig(true)">保存配置</el-button>
              </div>
            </template>
            <el-form :model="aphrForm" label-width="120px">
              <el-row :gutter="20">
                <el-col :span="8">
                  <el-form-item label="APHR 接口地址">
                    <el-input v-model="aphrForm.APHR_BASE_URL" placeholder="http://10.11.100.151:8092" />
                  </el-form-item>
                </el-col>
                <el-col :span="5">
                  <el-form-item label="接口账号">
                    <el-input v-model="aphrForm.APHR_USERNAME" placeholder="admin" />
                  </el-form-item>
                </el-col>
                <el-col :span="5">
                  <el-form-item label="接口密钥">
                    <el-input v-model="aphrForm.APHR_PASSWORD" type="password" show-password placeholder="admin123" />
                  </el-form-item>
                </el-col>
                <el-col :span="6">
                  <el-form-item label="每日同步时间">
                    <el-time-select
                      v-model="aphrForm.APHR_DAILY_SYNC_TIME"
                      start="00:00"
                      step="00:30"
                      end="23:30"
                      placeholder="每天定时同步时间"
                      style="width: 100%"
                    />
                  </el-form-item>
                </el-col>
              </el-row>
            </el-form>
          </el-card>

          <!-- 底部：已同步员工数据看板 -->
          <el-card shadow="never">
            <template #header>
              <div class="card-header-flex">
                <span class="font-bold">系统内已同步员工基础数据 (共 {{ empTotal }} 人)</span>
                <div class="search-box">
                  <el-select v-model="empStatusFilter" placeholder="在职状态" clearable style="width: 110px" class="mr-10" @change="fetchAphrEmployees">
                    <el-option label="在职" value="在职" />
                    <el-option label="离职" value="离职" />
                  </el-select>
                  <el-input v-model="empKeyword" placeholder="工号/姓名/部门/上级/职位" clearable style="width: 240px" class="mr-10" @keyup.enter="fetchAphrEmployees" />
                  <el-button type="primary" size="small" @click="fetchAphrEmployees">查询</el-button>
                  <el-button size="small" @click="resetSearch">重置</el-button>
                </div>
              </div>
            </template>
            <el-table :data="empList" v-loading="empLoading" border stripe style="width: 100%" height="340px">
              <el-table-column prop="employee_id" label="工号" width="120" fixed />
              <el-table-column prop="name" label="姓名" width="100" fixed />
              <el-table-column prop="department_name" label="所属部门" width="170" show-overflow-tooltip />
              <el-table-column prop="position" label="岗位/职位" width="130" show-overflow-tooltip />
              <el-table-column prop="status" label="在职状态" width="95" align="center">
                <template #default="scope">
                  <el-tag size="small" :type="scope.row.status === '在职' ? 'success' : 'info'">
                    {{ scope.row.status || '在职' }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column prop="direct_manager_name" label="直属上级" width="105">
                <template #default="scope">
                  <span>{{ scope.row.direct_manager_name || '-' }}</span>
                </template>
              </el-table-column>
              <el-table-column prop="department_head_name" label="部门负责人" width="110">
                <template #default="scope">
                  <el-tag v-if="scope.row.department_head_name && scope.row.department_head_name !== '无'" size="small" type="warning" effect="plain">
                    {{ scope.row.department_head_name }}
                  </el-tag>
                  <span v-else style="color: #909399">-</span>
                </template>
              </el-table-column>
              <el-table-column prop="workshop_code" label="所属车间" width="145" show-overflow-tooltip>
                <template #default="scope">
                  <template v-if="scope.row.workshop_code">
                    <el-tag
                      v-for="ws in String(scope.row.workshop_code).split(',').filter(Boolean)"
                      :key="ws"
                      size="small"
                      type="success"
                      class="mr-5"
                      style="margin-bottom: 2px;"
                    >{{ ws }}</el-tag>
                  </template>
                  <span v-else style="color: #909399; font-size: 12px">-</span>
                </template>
              </el-table-column>
              <el-table-column prop="health_cert_status" label="健康证状态" width="110" align="center">
                <template #default="scope">
                  <el-tag size="small" :type="scope.row.health_cert_status === '有效' ? 'success' : 'danger'">
                    {{ scope.row.health_cert_status || '无健康证' }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column prop="work_cert_status" label="上岗证状态" width="110" align="center">
                <template #default="scope">
                  <el-tag size="small" :type="scope.row.work_cert_status === '有效' ? 'success' : (scope.row.work_cert_status === '过期' ? 'danger' : 'info')">
                    {{ scope.row.work_cert_status || '无上岗证' }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column prop="skill_details" label="上岗证技能（本系统岗位名称 / 岗位性质）" min-width="280">
                <template #default="scope">
                  <template v-if="scope.row.skill_details && scope.row.skill_details.length > 0">
                    <template v-if="groupSkillsByWorkshop(scope.row.skill_details).length <= 1">
                      <el-tag
                        v-for="(sk, idx) in scope.row.skill_details"
                        :key="`${sk.workshop_name}-${sk.position_name}-${idx}`"
                        size="small"
                        :type="sk.position_nature === '关键' ? 'danger' : 'primary'"
                        effect="plain"
                        class="mr-5"
                        style="margin-bottom: 4px;"
                      >
                        {{ sk.position_name }} · {{ sk.position_nature }}
                      </el-tag>
                    </template>
                    <div v-else class="multi-ws-skill-groups">
                      <div
                        v-for="grp in groupSkillsByWorkshop(scope.row.skill_details)"
                        :key="grp.workshop"
                        class="ws-skill-row"
                      >
                        <el-tag size="small" type="success" class="mr-5 ws-group-label">{{ grp.workshop || '未指定车间' }}</el-tag>
                        <el-tag
                          v-for="(sk, idx) in grp.skills"
                          :key="`${grp.workshop}-${sk.position_name}-${idx}`"
                          size="small"
                          :type="sk.position_nature === '关键' ? 'danger' : 'primary'"
                          effect="plain"
                          class="mr-5"
                          style="margin-bottom: 3px;"
                        >
                          {{ sk.position_name }} · {{ sk.position_nature }}
                        </el-tag>
                      </div>
                    </div>
                  </template>
                  <span v-else style="color: #909399; font-size: 12px">无技能</span>
                </template>
              </el-table-column>
              <el-table-column prop="created_at" label="入库/同步时间" width="170" />
            </el-table>
            <div class="pagination-box">
              <el-pagination v-model:current-page="empPage" v-model:page-size="empSize" :total="empTotal" layout="total, prev, pager, next" @current-change="fetchAphrEmployees" />
            </div>
          </el-card>

          <!-- APHR 员工考勤高时效同步面板 -->
          <el-card shadow="never" style="margin-top: 16px;">
            <template #header>
              <div class="card-header-flex">
                <span class="font-bold">APHR 员工考勤高时效同步（全公司全员 · 5段错峰调度）</span>
                <div style="display: flex; align-items: center; gap: 10px;">
                  <el-switch
                    v-model="attSyncStatus.enabled"
                    active-text="定时开启"
                    inactive-text="已暂停"
                    @change="toggleAttSyncEnabled"
                  />
                  <el-tag :type="attSyncStatus.last_sync_status === 'SUCCESS' ? 'success' : (attSyncStatus.last_sync_status === 'FAILED' ? 'danger' : 'info')" size="small">
                    {{ attSyncStatus.last_sync_status || 'PENDING' }}
                  </el-tag>
                </div>
              </div>
            </template>
            <div style="display: flex; flex-wrap: wrap; align-items: center; gap: 12px; margin-bottom: 10px;">
              <el-date-picker
                v-model="attSyncRange"
                type="daterange"
                range-separator="至"
                start-placeholder="开始日期"
                end-placeholder="结束日期"
                value-format="YYYY-MM-DD"
                size="small"
                style="width: 240px;"
              />
              <el-button type="primary" size="small" :loading="attSyncing" @click="runAttSync('recent')">立即同步近2天</el-button>
              <el-button type="success" plain size="small" :loading="attSyncing" @click="runAttSync('range')">按所选区间同步</el-button>
              <el-button type="warning" plain size="small" :loading="attSyncing" @click="runAttSync('current_month')">一键回补本月考勤</el-button>
              <el-button size="small" @click="fetchAttSyncStatus">刷新状态</el-button>
            </div>
            <div style="font-size: 12.5px; color: #94a3b8; line-height: 1.7;">
              <div><b>分时段策略：</b>{{ attSyncStatus.schedule_desc || '-' }}</div>
              <div>
                <b>最近同步：</b>{{ attSyncStatus.last_sync_time || '尚未执行' }}
                <span v-if="attSyncStatus.last_sync_report?.upserted !== undefined" style="margin-left: 12px;">
                  区间 {{ attSyncStatus.last_sync_report.start_date }} ~ {{ attSyncStatus.last_sync_report.end_date }}，拉取 {{ attSyncStatus.last_sync_report.fetched }} 条，入库 {{ attSyncStatus.last_sync_report.upserted }} 条（耗时 {{ attSyncStatus.last_sync_report.duration_sec }}s）
                </span>
                <span v-if="attSyncStatus.next_run_time" style="margin-left: 12px;">| 下次执行：{{ attSyncStatus.next_run_time }}</span>
              </div>
            </div>
          </el-card>
        </el-tab-pane>

        <!-- Tab 2: 全局系统参数 -->
        <el-tab-pane label="全局系统参数" name="params">
          <div class="header">
            <el-button type="primary" @click="fetchConfigs">刷新配置</el-button>
          </div>
          <el-table :data="configs" v-loading="loading" border stripe>
            <el-table-column prop="config_key" label="配置项 (Key)" width="250" />
            <el-table-column label="配置值 (Value)">
              <template #default="scope">
                <el-input v-model="scope.row.config_value" @change="saveConfig(scope.row)" />
              </template>
            </el-table-column>
            <el-table-column prop="description" label="说明" />
          </el-table>
        </el-tab-pane>

        <!-- Tab 3: 考勤规则配置 -->
        <el-tab-pane label="考勤规则配置" name="attendance">
          <div class="header">
            <el-button type="primary" @click="openAddRuleDialog">新增班次规则</el-button>
            <el-button type="success" plain @click="fetchRules">刷新规则</el-button>
          </div>
          <el-table :data="rules" v-loading="loading" border stripe>
            <el-table-column prop="shift_code" label="班次代码" width="120" />
            <el-table-column prop="shift_name" label="班次名称" width="150" />
            <el-table-column prop="start_time" label="上班时间" width="100" />
            <el-table-column prop="end_time" label="下班时间" width="100" />
            <el-table-column prop="is_cross_day" label="是否跨天" width="100">
              <template #default="scope">{{ scope.row.is_cross_day ? '是' : '否' }}</template>
            </el-table-column>
            <el-table-column prop="meal_break_hours" label="扣除就餐(小时)" width="120" />
            <el-table-column prop="standard_work_hours" label="标准工时(小时)" width="120" />
            <el-table-column prop="is_overtime_counted" label="计入加班" width="100">
              <template #default="scope">{{ scope.row.is_overtime_counted ? '是' : '否' }}</template>
            </el-table-column>
            <el-table-column label="操作" width="150" fixed="right">
              <template #default="scope">
                <el-button type="primary" link @click="editRule(scope.row)">编辑</el-button>
                <el-button type="danger" link @click="deleteRule(scope.row.shift_code)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>
        <!-- Tab 4: 钉钉工作通知对接与测试 -->
        <el-tab-pane label="钉钉工作通知与异常流程" name="dingtalk">
          <!-- 生产异常流程同步与知识库归档管控卡片 -->
          <el-card shadow="never" class="mb-16">
            <template #header>
              <div class="card-header-flex">
                <span class="font-bold">钉钉《生产异常汇报》流程同步 & 走马灯 / 知识库自动归档（每 1 小时自动同步）</span>
                <div>
                  <el-button size="small" type="success" :loading="dtAnomSyncing" @click="triggerDtAnomSync('incremental')">立即增量同步</el-button>
                  <el-button size="small" type="warning" plain :loading="dtAnomSyncing" @click="triggerDtAnomSync('full')">全量重算归档</el-button>
                  <el-button size="small" plain @click="fetchDtAnomStatus">刷新统计</el-button>
                </div>
              </div>
            </template>
            <el-row :gutter="16">
              <el-col :span="4"><div class="metric-item"><span class="metric-label">累计同步流程：</span><b class="text-blue">{{ dtAnomStatus.local_total }} 条</b></div></el-col>
              <el-col :span="4"><div class="metric-item"><span class="metric-label">处理中(RUNNING)：</span><b style="color:#E6A23C">{{ dtAnomStatus.running_total }} 条</b></div></el-col>
              <el-col :span="4"><div class="metric-item"><span class="metric-label">走马灯活跃(7天+滞留)：</span><b style="color:#F56C6C">{{ dtAnomStatus.marquee_active_count }} 条</b></div></el-col>
              <el-col :span="5"><div class="metric-item"><span class="metric-label">已归档知识库(06目录)：</span><b class="text-green">{{ dtAnomStatus.kb_archived_total }} 篇</b></div></el-col>
              <el-col :span="7"><div class="metric-item"><span class="metric-label">下次自动同步：</span><span class="text-gray">{{ dtAnomStatus.next_run_time || '每小时整点' }}</span></div></el-col>
            </el-row>
          </el-card>

          <!-- 顶部状态卡片行 -->
          <el-row :gutter="16" class="mb-16">
            <el-col :span="8">
              <el-card shadow="never" class="status-card">
                <template #header>
                  <div class="card-header-flex">
                    <span class="font-bold">钉钉中台服务状态</span>
                    <el-tag :type="dtConn.tested ? (dtConn.success ? 'success' : 'danger') : 'info'" size="small">
                      {{ dtConn.tested ? (dtConn.success ? '服务连通正常' : '连接异常') : '待检测' }}
                    </el-tag>
                  </div>
                </template>
                <div class="status-metric">
                  <div class="metric-item">
                    <span class="metric-label">服务 Base URL：</span>
                    <span class="metric-val text-ellipsis" :title="dtConn.url">{{ dtConn.url }}</span>
                  </div>
                  <div class="metric-item">
                    <span class="metric-label">接口文档：</span>
                    <a href="http://10.11.100.154:8089/api/docs" target="_blank" style="color: #409EFF; text-decoration: none;">
                      http://10.11.100.154:8089/api/docs ↗
                    </a>
                  </div>
                  <div class="metric-item">
                    <span class="metric-label">响应延迟：</span>
                    <span class="metric-val">{{ dtConn.tested && dtConn.success ? `${dtConn.latency_ms} ms` : '-' }}</span>
                  </div>
                </div>
                <div class="card-actions">
                  <el-button type="primary" plain size="small" :loading="dtConnLoading" @click="testDtConnection">检测服务连通</el-button>
                </div>
              </el-card>
            </el-col>

            <el-col :span="8">
              <el-card shadow="never" class="status-card">
                <template #header>
                  <div class="card-header-flex">
                    <span class="font-bold">测试员工 1：张勃</span>
                    <el-tag type="primary" size="small">工号: 404256402</el-tag>
                  </div>
                </template>
                <div class="status-metric">
                  <div class="metric-item">
                    <span class="metric-label">所属部门：</span>
                    <span class="metric-val">企划部 / 智能制造部</span>
                  </div>
                  <div class="metric-item">
                    <span class="metric-label">钉钉 UserID：</span>
                    <span class="metric-val font-bold text-blue">1636684046776099</span>
                  </div>
                  <div class="metric-item">
                    <span class="metric-label">绑定手机：</span>
                    <span class="metric-val">15957270693</span>
                  </div>
                </div>
                <div class="card-actions">
                  <el-button type="primary" size="small" :loading="dtSending" @click="sendSingleTest('404256402', '张勃')">
                    向张勃推送测试消息
                  </el-button>
                </div>
              </el-card>
            </el-col>

            <el-col :span="8">
              <el-card shadow="never" class="status-card">
                <template #header>
                  <div class="card-header-flex">
                    <span class="font-bold">测试员工 2：李丽丽</span>
                    <el-tag type="success" size="small">工号: 404191243</el-tag>
                  </div>
                </template>
                <div class="status-metric">
                  <div class="metric-item">
                    <span class="metric-label">所属部门：</span>
                    <span class="metric-val">百通-生产部</span>
                  </div>
                  <div class="metric-item">
                    <span class="metric-label">钉钉 UserID：</span>
                    <span class="metric-val font-bold text-green">311642243526055534</span>
                  </div>
                  <div class="metric-item">
                    <span class="metric-label">绑定手机：</span>
                    <span class="metric-val">15905838558</span>
                  </div>
                </div>
                <div class="card-actions">
                  <el-button type="success" size="small" :loading="dtSending" @click="sendSingleTest('404191243', '李丽丽')">
                    向李丽丽推送测试消息
                  </el-button>
                </div>
              </el-card>
            </el-col>
          </el-row>

          <!-- 中部：按工号发送钉钉工作通知表单 -->
          <el-card shadow="never" class="mb-16">
            <template #header>
              <div class="card-header-flex">
                <span class="font-bold">自定义工号解析与工作消息发送</span>
                <div>
                  <el-button size="small" @click="dtSendForm.employee_id = '404256402'; resolveDtUser()">填入张勃 (404256402)</el-button>
                  <el-button size="small" @click="dtSendForm.employee_id = '404191243'; resolveDtUser()">填入李丽丽 (404191243)</el-button>
                </div>
              </div>
            </template>
            <el-form :model="dtSendForm" label-width="120px">
              <el-row :gutter="20">
                <el-col :span="12">
                  <el-form-item label="员工工号">
                    <div style="display: flex; width: 100%; gap: 10px;">
                      <el-input v-model="dtSendForm.employee_id" placeholder="输入员工工号，如 404256402" clearable />
                      <el-button type="primary" plain :loading="userResolveLoading" @click="resolveDtUser">解析钉钉身份</el-button>
                    </div>
                  </el-form-item>
                </el-col>
                <el-col :span="12">
                  <el-form-item label="消息标题">
                    <el-input v-model="dtSendForm.title" placeholder="通知标题" />
                  </el-form-item>
                </el-col>
              </el-row>

              <!-- 解析出的用户信息展示 -->
              <div v-if="resolvedUser" class="resolved-user-box mb-16">
                <span class="font-bold mr-10">已解析人员：</span>
                <el-tag type="primary" class="mr-10">{{ resolvedUser.name }}</el-tag>
                <span class="mr-10"><b>部门:</b> {{ resolvedUser.department || '-' }}</span>
                <span class="mr-10"><b>职位:</b> {{ resolvedUser.position || '-' }}</span>
                <span class="mr-10"><b>手机:</b> {{ resolvedUser.mobile || '-' }}</span>
                <span class="mr-10"><b>钉钉 UserID:</b> <code style="color: #409EFF">{{ resolvedUser.dingtalkUserId }}</code></span>
              </div>

              <el-form-item label="消息正文">
                <el-input v-model="dtSendForm.message" type="textarea" :rows="3" placeholder="请输入工作通知详细内容" />
              </el-form-item>

              <el-form-item>
                <el-button type="primary" :loading="dtSending" @click="handleCustomSend">发送钉钉工作通知</el-button>
                <el-button type="warning" plain :loading="dtSending" @click="handleBatchSendAll">一键同时向张勃和李丽丽发送</el-button>
              </el-form-item>
            </el-form>
          </el-card>

          <!-- 底部：推送执行记录 -->
          <el-card shadow="never">
            <template #header>
              <div class="card-header-flex">
                <span class="font-bold">钉钉工作通知发送记录 (最近 {{ pushResults.length }} 条)</span>
                <el-button size="small" link type="danger" v-if="pushResults.length > 0" @click="pushResults = []">清空记录</el-button>
              </div>
            </template>
            <el-table :data="pushResults" border stripe style="width: 100%" height="240px">
              <el-table-column prop="time" label="发送时间" width="110" align="center" />
              <el-table-column prop="employee_id" label="员工工号" width="120" />
              <el-table-column prop="name" label="姓名" width="100">
                <template #default="scope">
                  <span>{{ scope.row.name || '-' }}</span>
                </template>
              </el-table-column>
              <el-table-column prop="department" label="所属部门" width="150" show-overflow-tooltip />
              <el-table-column prop="dingtalkUserId" label="钉钉 UserID" width="180">
                <template #default="scope">
                  <code>{{ scope.row.dingtalkUserId || '-' }}</code>
                </template>
              </el-table-column>
              <el-table-column prop="message" label="消息内容" min-width="220" show-overflow-tooltip />
              <el-table-column prop="success" label="推送结果" width="100" align="center">
                <template #default="scope">
                  <el-tag :type="scope.row.success ? 'success' : 'danger'" size="small">
                    {{ scope.row.success ? '发送成功' : '失败' }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="任务号 / 接口回执" min-width="160" show-overflow-tooltip>
                <template #default="scope">
                  <span v-if="scope.row.detail?.workflow_result?.response?.task_id" style="color: #67C23A">
                    Task ID: {{ scope.row.detail.workflow_result.response.task_id }}
                  </span>
                  <span v-else-if="scope.row.detail?.post_result?.errcode === 0" style="color: #409EFF">
                    POST: success (errcode 0)
                  </span>
                  <span v-else-if="scope.row.error" style="color: #F56C6C">
                    {{ scope.row.error }}
                  </span>
                  <span v-else style="color: #909399">-</span>
                </template>
              </el-table-column>
            </el-table>
          </el-card>
        </el-tab-pane>

        <!-- Tab 5: AI 大模型配置 (vLLM) —— 仅后台管理员/厂长可切换，普通用户不可更改 -->
        <el-tab-pane label="AI 大模型配置 (vLLM)" name="llm">
          <el-alert
            type="info"
            :closable="false"
            show-icon
            class="mb-16"
            title="后台统一控制大模型推理引擎（普通看板用户及班组长/车间经理无权更改，默认启用 14B 模型）"
          />

          <el-row :gutter="16" class="mb-16">
            <el-col :span="10">
              <el-card shadow="never" class="status-card">
                <template #header>
                  <div class="card-header-flex">
                    <span class="font-bold">当前全局生效模型</span>
                    <el-tag :type="llmTestStatus.tested ? (llmTestStatus.success ? 'success' : 'danger') : 'primary'" size="small">
                      {{ llmTestStatus.tested ? (llmTestStatus.success ? '直连可用' : '连接异常') : '已启用' }}
                    </el-tag>
                  </div>
                </template>
                <div class="status-metric">
                  <div class="metric-item">
                    <span class="metric-label">模型档位：</span>
                    <span class="metric-val font-bold" style="color:#00f0ff;">{{ llmForm.active_profile }}</span>
                  </div>
                  <div class="metric-item">
                    <span class="metric-label">模型 ID：</span>
                    <span class="metric-val">{{ llmForm.model_name }}</span>
                  </div>
                  <div class="metric-item">
                    <span class="metric-label">API 地址：</span>
                    <span class="metric-val text-ellipsis" :title="llmForm.api_base">{{ llmForm.api_base }}</span>
                  </div>
                  <div class="metric-item">
                    <span class="metric-label">最近测试延迟：</span>
                    <span class="metric-val">{{ llmTestStatus.tested && llmTestStatus.success ? `${llmTestStatus.latency_ms} ms` : '-' }}</span>
                  </div>
                  <div class="metric-item" v-if="llmTestStatus.reply_preview">
                    <span class="metric-label">模型响应示例：</span>
                    <span class="metric-val text-green">{{ llmTestStatus.reply_preview }}</span>
                  </div>
                </div>
                <div class="card-actions">
                  <el-button type="primary" plain size="small" :loading="llmTestLoading" @click="handleTestLlm">测试模型连通</el-button>
                </div>
              </el-card>
            </el-col>

            <el-col :span="14">
              <el-card shadow="never" class="status-card">
                <template #header>
                  <div class="card-header-flex">
                    <span class="font-bold">切换默认大模型 (仅后台管理员/总监可操作)</span>
                    <el-button type="primary" size="small" :loading="llmSaveLoading" @click="handleSaveLlm">保存并全局生效</el-button>
                  </div>
                </template>

                <el-form label-width="110px">
                  <el-form-item label="快捷模型选择">
                    <el-radio-group v-model="llmForm.active_profile" @change="onPresetChange" class="llm-preset-group">
                      <el-radio
                        v-for="p in llmPresets"
                        :key="p.key"
                        :value="p.key"
                        border
                        class="llm-preset-radio"
                      >
                        <div class="font-bold">{{ p.label }}</div>
                        <div class="preset-desc">{{ p.description }}</div>
                      </el-radio>
                    </el-radio-group>
                  </el-form-item>
                  <el-row :gutter="12">
                    <el-col :span="14">
                      <el-form-item label="vLLM API 地址">
                        <el-input v-model="llmForm.api_base" placeholder="http://10.11.68.243:8001/v1" />
                      </el-form-item>
                    </el-col>
                    <el-col :span="10">
                      <el-form-item label="模型 ID">
                        <el-input v-model="llmForm.model_name" placeholder="qwen2.5-14b" />
                      </el-form-item>
                    </el-col>
                  </el-row>
                </el-form>
              </el-card>
            </el-col>
          </el-row>

          <!-- 下部：全场景大模型提示词全景清单与多次运行迭代调优工作台 -->
          <LlmPromptManager ref="promptManagerRef" />
        </el-tab-pane>

        <!-- Tab 6: 知识库底座配置 (MinIO / OCR / Dify RAG) -->
        <el-tab-pane label="知识库底座 (MinIO / OCR / Dify)" name="kb_infra">
          <div class="header" style="display:flex;justify-content:space-between;align-items:center;">
            <span style="color:#93c5fd;font-size:13px;">
              统一配置 10 万级知识库的对象存储（MinIO）、图文识别（PaddleOCR）与向量检索引擎（Dify RAG）
            </span>
            <el-button type="primary" size="small" :loading="kbInfraSaveLoading" @click="handleSaveKbInfra">
              保存全部底座配置
            </el-button>
          </div>

          <el-row :gutter="16">
            <!-- MinIO -->
            <el-col :span="8">
              <el-card shadow="never" class="status-card">
                <template #header>
                  <div class="card-header-flex">
                    <span class="font-bold">1. MinIO 对象存储</span>
                    <el-switch v-model="kbInfraForm.MINIO_ENABLED" active-text="启用" inactive-text="本地回退" />
                  </div>
                </template>
                <el-form label-position="top" size="small">
                  <el-form-item label="MinIO S3 API 地址 (Endpoint)">
                    <el-input v-model="kbInfraForm.MINIO_ENDPOINT" placeholder="如 10.11.100.244:9000" />
                  </el-form-item>
                  <el-form-item label="存储桶名称 (Bucket)">
                    <el-input v-model="kbInfraForm.MINIO_BUCKET" placeholder="accupath" />
                  </el-form-item>
                  <el-form-item label="目录前缀 (Prefix)">
                    <el-input v-model="kbInfraForm.MINIO_PREFIX" placeholder="human-agent/knowledge-base" />
                  </el-form-item>
                  <el-form-item label="Access Key">
                    <el-input v-model="kbInfraForm.MINIO_ACCESS_KEY" placeholder="admin" />
                  </el-form-item>
                  <el-form-item label="Secret Key">
                    <el-input v-model="kbInfraForm.MINIO_SECRET_KEY" type="password" show-password placeholder="MinIO 密钥" />
                  </el-form-item>
                </el-form>
                <div class="card-actions">
                  <el-button type="primary" plain size="small" :loading="kbTestLoading.minio" @click="handleTestKbInfra('minio')">
                    测试 MinIO 连通
                  </el-button>
                </div>
              </el-card>
            </el-col>

            <!-- PaddleOCR -->
            <el-col :span="8">
              <el-card shadow="never" class="status-card">
                <template #header>
                  <div class="card-header-flex">
                    <span class="font-bold">2. 本地 PaddleOCR 服务</span>
                    <el-switch v-model="kbInfraForm.OCR_ENABLED" active-text="启用" inactive-text="关闭" />
                  </div>
                </template>
                <el-form label-position="top" size="small">
                  <el-form-item label="PaddleOCR 识别接口地址">
                    <el-input v-model="kbInfraForm.OCR_SERVICE_URL" placeholder="http://10.11.100.238:8081/ocr" />
                  </el-form-item>
                  <div style="font-size:12px;color:#93c5fd;line-height:1.6;margin-top:8px;">
                    • 自动支持现场不良图、设备点检图（`fileType=1`）与扫描版 PDF（`fileType=0`）。<br/>
                    • 识别结果自动写入知识文档索引，供全文与 Dify RAG 检索。
                  </div>
                </el-form>
                <div class="card-actions">
                  <el-button type="success" plain size="small" :loading="kbTestLoading.ocr" @click="handleTestKbInfra('ocr')">
                    测试 OCR 连通
                  </el-button>
                </div>
              </el-card>
            </el-col>

            <!-- Dify RAG -->
            <el-col :span="8">
              <el-card shadow="never" class="status-card">
                <template #header>
                  <div class="card-header-flex">
                    <span class="font-bold">3. Dify RAG 向量知识库</span>
                    <el-switch v-model="kbInfraForm.DIFY_RAG_ENABLED" active-text="启用" inactive-text="本地SQL" />
                  </div>
                </template>
                <el-form label-position="top" size="small">
                  <el-form-item label="Dify 服务地址">
                    <el-input v-model="kbInfraForm.DIFY_BASE_URL" placeholder="http://10.11.100.155:8082" />
                  </el-form-item>
                  <el-form-item label="共享知识库 Dataset ID">
                    <el-input v-model="kbInfraForm.DIFY_DATASET_ID" placeholder="在 Dify 知识库 URL 中复制" />
                  </el-form-item>
                  <el-form-item label="Dataset API Key">
                    <el-input v-model="kbInfraForm.DIFY_DATASET_API_KEY" type="password" show-password placeholder="dataset-xxxxxx" />
                  </el-form-item>
                </el-form>
                <div class="card-actions">
                  <el-button type="warning" plain size="small" :loading="kbTestLoading.dify" @click="handleTestKbInfra('dify')">
                    测试 Dify 连通
                  </el-button>
                </div>
              </el-card>
            </el-col>
          </el-row>
        </el-tab-pane>
      </el-tabs>
    </el-card>

    <!-- 考勤规则新增/编辑弹窗 -->
    <el-dialog :title="dialogTitle" v-model="dialogVisible" width="500px">
      <el-form :model="form" label-width="120px">
        <el-form-item label="班次代码">
          <el-input v-model="form.shift_code" :disabled="isEdit" />
        </el-form-item>
        <el-form-item label="班次名称">
          <el-input v-model="form.shift_name" />
        </el-form-item>
        <el-form-item label="上班时间">
          <el-time-picker v-model="form.start_time" format="HH:mm:ss" value-format="HH:mm:ss" />
        </el-form-item>
        <el-form-item label="下班时间">
          <el-time-picker v-model="form.end_time" format="HH:mm:ss" value-format="HH:mm:ss" />
        </el-form-item>
        <el-form-item label="是否跨天">
          <el-switch v-model="form.is_cross_day" />
        </el-form-item>
        <el-form-item label="扣除就餐(小时)">
          <el-input-number v-model="form.meal_break_hours" :step="0.5" />
        </el-form-item>
        <el-form-item label="标准工时(小时)">
          <el-input-number v-model="form.standard_work_hours" :step="0.5" />
        </el-form-item>
        <el-form-item label="计入加班">
          <el-switch v-model="form.is_overtime_counted" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="saveRule">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import axios from 'axios'
import { ElMessage, ElMessageBox, ElNotification } from 'element-plus'
import { useUserStore } from '@/store/user'
import UserRoleManagement from './UserRoleManagement.vue'
import SapSyncPanel from './SapSyncPanel.vue'
import AlertWarningPanel from './AlertWarningPanel.vue'
import AttendanceEmailPanel from './AttendanceEmailPanel.vue'
import GaiaSyncPanel from './GaiaSyncPanel.vue'
import LlmPromptManager from './LlmPromptManager.vue'

const userStore = useUserStore()
const promptManagerRef = ref<InstanceType<typeof LlmPromptManager> | null>(null)
const activeTab = ref('users_roles')
const loading = ref(false)

// ================= APHR 人事系统对接 =================
const aphrForm = reactive({
  APHR_BASE_URL: 'http://10.11.100.151:8092',
  APHR_USERNAME: 'admin',
  APHR_PASSWORD: 'admin123',
  APHR_SYNC_ENABLED: true,
  APHR_SYNC_INTERVAL_MIN: '1440',
  APHR_DAILY_SYNC_TIME: '06:30',
  APHR_LAST_SYNC_TIME: '',
  APHR_LAST_SYNC_STATUS: 'PENDING'
})

const lastReport = ref<any>({})
const schedulerNextRun = ref('')
const testLoading = ref(false)
const syncLoading = ref(false)
const saveLoading = ref(false)

const connStatus = reactive({
  tested: false,
  success: false,
  latency_ms: 0,
  total_employees: 0,
  error: ''
})

const empList = ref<any[]>([])
const empTotal = ref(0)
const empPage = ref(1)
const empSize = ref(10)
const empKeyword = ref('')
const empStatusFilter = ref('')
const empLoading = ref(false)

const groupSkillsByWorkshop = (details: any[]) => {
  if (!Array.isArray(details) || details.length === 0) return []
  const map = new Map<string, any[]>()
  for (const sk of details) {
    const ws = sk.workshop_name || ''
    if (!map.has(ws)) map.set(ws, [])
    map.get(ws)!.push(sk)
  }
  return Array.from(map.entries()).map(([workshop, skills]) => ({ workshop, skills }))
}

const fetchAphrConfig = async () => {
  try {
    const res = await axios.get('/api/v1/aphr/config')
    const cfg = res.data.config || {}
    aphrForm.APHR_BASE_URL = cfg.APHR_BASE_URL || 'http://10.11.100.151:8092'
    aphrForm.APHR_USERNAME = cfg.APHR_USERNAME || 'admin'
    aphrForm.APHR_PASSWORD = cfg.APHR_PASSWORD || 'admin123'
    aphrForm.APHR_SYNC_ENABLED = String(cfg.APHR_SYNC_ENABLED).toLowerCase() === 'true'
    aphrForm.APHR_SYNC_INTERVAL_MIN = String(cfg.APHR_SYNC_INTERVAL_MIN || '1440')
    aphrForm.APHR_DAILY_SYNC_TIME = String(cfg.APHR_DAILY_SYNC_TIME || '06:30')
    aphrForm.APHR_LAST_SYNC_TIME = cfg.APHR_LAST_SYNC_TIME || ''
    aphrForm.APHR_LAST_SYNC_STATUS = cfg.APHR_LAST_SYNC_STATUS || ''
    
    if (cfg.APHR_LAST_SYNC_REPORT) {
      try {
        lastReport.value = JSON.parse(cfg.APHR_LAST_SYNC_REPORT)
      } catch {
        lastReport.value = {}
      }
    }
    schedulerNextRun.value = res.data.next_run_time || ''
  } catch (error) {
    ElMessage.error('获取 APHR 配置失败')
  }
}

const handleTestConnection = async () => {
  testLoading.value = true
  try {
    const res = await axios.post('/api/v1/aphr/test', {
      base_url: aphrForm.APHR_BASE_URL,
      username: aphrForm.APHR_USERNAME,
      password: aphrForm.APHR_PASSWORD
    })
    connStatus.tested = true
    connStatus.success = res.data.success
    connStatus.latency_ms = res.data.latency_ms || 0
    connStatus.total_employees = res.data.total_employees || 0
    ElNotification({
      title: 'APHR 连接测试成功',
      message: `连通正常 (延迟: ${connStatus.latency_ms}ms)，员工总数: ${connStatus.total_employees} 人`,
      type: 'success'
    })
  } catch (error: any) {
    connStatus.tested = true
    connStatus.success = false
    const errMsg = error.response?.data?.error || error.message || '连接失败'
    ElNotification({
      title: 'APHR 连接失败',
      message: errMsg,
      type: 'error'
    })
  } finally {
    testLoading.value = false
  }
}

const handleSaveConfig = async (showNotice = true) => {
  saveLoading.value = true
  try {
    await axios.post('/api/v1/aphr/config', {
      ...aphrForm,
      APHR_SYNC_ENABLED: String(aphrForm.APHR_SYNC_ENABLED)
    })
    if (showNotice) {
      ElMessage.success('APHR 配置与调度设置已保存')
    }
    fetchAphrConfig()
  } catch (error) {
    ElMessage.error('保存 APHR 配置失败')
  } finally {
    saveLoading.value = false
  }
}

const handleManualSync = async () => {
  syncLoading.value = true
  try {
    const res = await axios.post('/api/v1/aphr/sync', {
      APHR_BASE_URL: aphrForm.APHR_BASE_URL,
      APHR_USERNAME: aphrForm.APHR_USERNAME,
      APHR_PASSWORD: aphrForm.APHR_PASSWORD
    })
    lastReport.value = res.data
    aphrForm.APHR_LAST_SYNC_TIME = res.data.sync_time
    aphrForm.APHR_LAST_SYNC_STATUS = res.data.status
    ElMessageBox.alert(
      `<b>同步状态:</b> <span style="color: green">成功完成</span><br/>` +
      `<b>抓取员工总数:</b> ${res.data.total_fetched || 0} 人<br/>` +
      `<b>本地新增人数:</b> <span style="color: green">${res.data.inserted || 0}</span> 人<br/>` +
      `<b>本地更新人数:</b> <span style="color: #409EFF">${res.data.updated || 0}</span> 人<br/>` +
      `<b>有效上岗证技能:</b> <span style="color: #E6A23C">${res.data.skills_synced_rows || 0}</span> 条（覆盖 ${res.data.employees_with_skills || 0} 人，其中跨多车间 ${res.data.multi_workshop_employees || 0} 人）<br/>` +
      `<b>同步耗时:</b> ${res.data.duration_sec || 0} 秒`,
      'APHR 员工数据同步报告',
      { dangerouslyUseHTMLString: true, type: 'success' }
    )
    fetchAphrEmployees()
  } catch (error: any) {
    const errMsg = error.response?.data?.error || error.message || '同步异常'
    ElMessageBox.alert(`同步失败原因: ${errMsg}`, '同步失败', { type: 'error' })
  } finally {
    syncLoading.value = false
  }
}

const fetchAphrEmployees = async () => {
  empLoading.value = true
  try {
    const res = await axios.get('/api/v1/aphr/employees', {
      params: {
        page: empPage.value,
        size: empSize.value,
        keyword: empKeyword.value,
        status: empStatusFilter.value
      }
    })
    empList.value = res.data.records || []
    empTotal.value = res.data.total || 0
  } catch (error) {
    ElMessage.error('拉取员工数据失败')
  } finally {
    empLoading.value = false
  }
}

const resetSearch = () => {
  empKeyword.value = ''
  empStatusFilter.value = ''
  empPage.value = 1
  fetchAphrEmployees()
}

// ================= 全局系统参数 =================
const configs = ref<any[]>([])
const fetchConfigs = async () => {
  loading.value = true
  try {
    const res = await axios.get('/api/v1/configs')
    configs.value = res.data
  } catch (error) {
    ElMessage.error('获取配置失败')
  } finally {
    loading.value = false
  }
}

const saveConfig = async (row: any) => {
  try {
    await axios.put(
      '/api/v1/configs/' + row.config_key,
      { config_value: row.config_value },
      { headers: { 'X-User-Role': userStore.userInfo?.role || '' } }
    )
    ElMessage.success('保存成功')
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.error || '保存失败')
  }
}

// ================= 考勤规则配置 =================
const rules = ref<any[]>([])
const dialogVisible = ref(false)
const dialogTitle = ref('新增班次')
const isEdit = ref(false)
const form = ref<any>({})

const fetchRules = async () => {
  loading.value = true
  try {
    const res = await axios.get('/api/v1/attendance-rules')
    rules.value = res.data
  } catch (error) {
    ElMessage.error('获取规则失败')
  } finally {
    loading.value = false
  }
}

const openAddRuleDialog = () => {
  isEdit.value = false
  dialogTitle.value = '新增班次'
  form.value = {
    shift_code: '',
    shift_name: '',
    start_time: '08:00:00',
    end_time: '20:00:00',
    is_cross_day: false,
    meal_break_hours: 1.25,
    standard_work_hours: 8.0,
    is_overtime_counted: true
  }
  dialogVisible.value = true
}

const editRule = (row: any) => {
  isEdit.value = true
  dialogTitle.value = '编辑班次'
  form.value = { ...row }
  dialogVisible.value = true
}

const saveRule = async () => {
  try {
    await axios.post('/api/v1/attendance-rules', form.value)
    ElMessage.success('保存成功')
    dialogVisible.value = false
    fetchRules()
  } catch (error) {
    ElMessage.error('保存失败')
  }
}

const deleteRule = async (code: string) => {
  try {
    await ElMessageBox.confirm('确认删除该班次规则吗?', '提示', { type: 'warning' })
    await axios.delete('/api/v1/attendance-rules/' + code)
    ElMessage.success('删除成功')
    fetchRules()
  } catch (error) {
    if (error !== 'cancel') {
      ElMessage.error('删除失败')
    }
  }
}

// ================= 钉钉工作通知对接 =================
const dtConn = reactive({
  tested: false,
  success: false,
  latency_ms: 0,
  url: 'http://10.11.100.154:8089',
  message: ''
})
const dtConnLoading = ref(false)

const dtSendForm = reactive({
  employee_id: '404256402',
  title: '【甲丁智能体】生产工作通知',
  message: '【派工提醒】您已被分配至生产任务工单：WO-13551286-01，工序：中包装，请按时出勤开工。'
})

const resolvedUser = ref<any>(null)
const userResolveLoading = ref(false)
const dtSending = ref(false)
const dtAnomSyncing = ref(false)
const dtAnomStatus = reactive({
  local_total: 0,
  running_total: 0,
  completed_total: 0,
  kb_archived_total: 0,
  marquee_active_count: 0,
  last_sync_time: '',
  next_run_time: '',
})

const fetchDtAnomStatus = async () => {
  try {
    const res = await axios.get('/api/v1/dingtalk/anomalies/status')
    Object.assign(dtAnomStatus, res.data || {})
  } catch {
    // ignore
  }
}

const triggerDtAnomSync = async (mode: 'incremental' | 'full') => {
  dtAnomSyncing.value = true
  try {
    const res = await axios.post('/api/v1/dingtalk/anomalies/sync', { mode }, { timeout: 120000 })
    const d = res.data
    ElNotification({
      title: '钉钉生产异常同步完成',
      message: `拉取 ${d.fetched} 条（新增 ${d.inserted} / 更新 ${d.updated}），本次归档知识库 ${d.archived_this_run} 篇，耗时 ${d.duration_sec}s`,
      type: 'success',
    })
    fetchDtAnomStatus()
  } catch (error: any) {
    ElMessage.error(error.response?.data?.error || '同步生产异常流程失败')
  } finally {
    dtAnomSyncing.value = false
  }
}
const pushResults = ref<any[]>([])

const testDtConnection = async () => {
  dtConnLoading.value = true
  try {
    const res = await axios.get('/api/v1/dingtalk/test-connection')
    dtConn.tested = true
    dtConn.success = res.data.success
    dtConn.latency_ms = res.data.latency_ms
    dtConn.url = res.data.url
    dtConn.message = res.data.message
    if (res.data.success) {
      ElNotification({
        title: '钉钉服务连接正常',
        message: `服务地址: ${dtConn.url} (延迟: ${dtConn.latency_ms}ms)`,
        type: 'success'
      })
    } else {
      ElNotification({
        title: '钉钉服务连接失败',
        message: res.data.error || '无法连接钉钉服务',
        type: 'error'
      })
    }
  } catch (error: any) {
    dtConn.tested = true
    dtConn.success = false
    ElNotification({
      title: '钉钉服务连接失败',
      message: error.message || '网络异常',
      type: 'error'
    })
  } finally {
    dtConnLoading.value = false
  }
}

const resolveDtUser = async () => {
  if (!dtSendForm.employee_id.trim()) {
    ElMessage.warning('请输入要解析的员工工号')
    return
  }
  userResolveLoading.value = true
  try {
    const res = await axios.get(`/api/v1/dingtalk/user/${dtSendForm.employee_id.trim()}`)
    resolvedUser.value = res.data.user
    ElMessage.success(`成功解析工号 ${dtSendForm.employee_id}：${res.data.user.name}`)
  } catch (error: any) {
    resolvedUser.value = null
    ElMessage.error(error.response?.data?.message || '未查询到该工号对应的钉钉用户')
  } finally {
    userResolveLoading.value = false
  }
}

const sendSingleTest = async (empId: string, empName: string) => {
  dtSending.value = true
  try {
    const res = await axios.post('/api/v1/dingtalk/test', {
      employee_id: empId,
      title: '【测试】钉钉工作消息',
      message: `【甲丁智能体】工号打通测试：${empName}收到中包车间生产派工通知。`
    })
    const item = res.data
    pushResults.value.unshift({
      ...item,
      time: new Date().toLocaleTimeString()
    })
    if (item.success) {
      ElNotification({
        title: `向 ${empName} (${empId}) 推送成功`,
        message: `钉钉 UserID: ${item.dingtalkUserId}，工作流 TaskId: ${item.detail?.workflow_result?.response?.task_id || '已接收'}`,
        type: 'success'
      })
    } else {
      ElNotification({
        title: `向 ${empName} 推送失败`,
        message: item.error || '请检查钉钉接口状态',
        type: 'error'
      })
    }
  } catch (error: any) {
    ElMessage.error('推送请求失败')
  } finally {
    dtSending.value = false
  }
}

const handleCustomSend = async () => {
  if (!dtSendForm.employee_id.trim()) {
    ElMessage.warning('请输入目标员工工号')
    return
  }
  dtSending.value = true
  try {
    const res = await axios.post('/api/v1/dingtalk/test', {
      employee_id: dtSendForm.employee_id.trim(),
      title: dtSendForm.title,
      message: dtSendForm.message
    })
    const item = res.data
    pushResults.value.unshift({
      ...item,
      time: new Date().toLocaleTimeString()
    })
    if (item.success) {
      ElNotification({
        title: `消息已推送至 ${item.name || item.employee_id}`,
        message: `钉钉 UserID: ${item.dingtalkUserId}`,
        type: 'success'
      })
    } else {
      ElNotification({
        title: '推送失败',
        message: item.error || '发送异常',
        type: 'error'
      })
    }
  } catch (error: any) {
    ElMessage.error('推送失败')
  } finally {
    dtSending.value = false
  }
}

const handleBatchSendAll = async () => {
  dtSending.value = true
  try {
    const res = await axios.post('/api/v1/dingtalk/test', {
      employee_id: 'ALL',
      title: dtSendForm.title,
      message: dtSendForm.message
    })
    const results = res.data.results || []
    results.forEach((item: any) => {
      pushResults.value.unshift({
        ...item,
        time: new Date().toLocaleTimeString()
      })
    })
    ElNotification({
      title: '批量推送完成',
      message: `成功: ${res.data.success_count} 人，失败: ${res.data.fail_count} 人`,
      type: res.data.success_count > 0 ? 'success' : 'error'
    })
  } catch (error: any) {
    ElMessage.error('批量推送失败')
  } finally {
    dtSending.value = false
  }
}

const handleTabChange = (tabName: string) => {
  if (tabName === 'aphr') {
    fetchAphrConfig()
    fetchAphrEmployees()
  } else if (tabName === 'params') {
    fetchConfigs()
  } else if (tabName === 'attendance') {
    fetchRules()
  } else if (tabName === 'dingtalk') {
    if (!dtConn.tested) {
      testDtConnection()
    }
  } else if (tabName === 'llm') {
    fetchLlmConfig()
    promptManagerRef.value?.refreshAll()
  } else if (tabName === 'kb_infra') {
    fetchKbInfraConfig()
  }
}

// ================= 知识库底座配置 (MinIO / OCR / Dify) =================
const kbInfraForm = reactive({
  OCR_ENABLED: true,
  OCR_SERVICE_URL: 'http://10.11.100.238:8081/ocr',
  MINIO_ENABLED: false,
  MINIO_ENDPOINT: '',
  MINIO_ACCESS_KEY: 'admin',
  MINIO_SECRET_KEY: '',
  MINIO_BUCKET: 'accupath',
  MINIO_PREFIX: 'human-agent/knowledge-base',
  DIFY_RAG_ENABLED: false,
  DIFY_BASE_URL: 'http://10.11.100.155:8082',
  DIFY_DATASET_ID: '',
  DIFY_DATASET_API_KEY: ''
})
const kbInfraSaveLoading = ref(false)
const kbTestLoading = reactive({ minio: false, ocr: false, dify: false })

const fetchKbInfraConfig = async () => {
  try {
    const res = await axios.get('/api/v1/kb-infra/config')
    const c = res.data.config || {}
    kbInfraForm.OCR_ENABLED = String(c.OCR_ENABLED ?? 'true').toLowerCase() === 'true'
    kbInfraForm.OCR_SERVICE_URL = c.OCR_SERVICE_URL || 'http://10.11.100.238:8081/ocr'
    kbInfraForm.MINIO_ENABLED = String(c.MINIO_ENABLED ?? 'false').toLowerCase() === 'true'
    kbInfraForm.MINIO_ENDPOINT = c.MINIO_ENDPOINT || ''
    kbInfraForm.MINIO_ACCESS_KEY = c.MINIO_ACCESS_KEY || 'admin'
    kbInfraForm.MINIO_SECRET_KEY = c.MINIO_SECRET_KEY || ''
    kbInfraForm.MINIO_BUCKET = c.MINIO_BUCKET || 'accupath'
    kbInfraForm.MINIO_PREFIX = c.MINIO_PREFIX || 'human-agent/knowledge-base'
    kbInfraForm.DIFY_RAG_ENABLED = String(c.DIFY_RAG_ENABLED ?? 'false').toLowerCase() === 'true'
    kbInfraForm.DIFY_BASE_URL = c.DIFY_BASE_URL || 'http://10.11.100.155:8082'
    kbInfraForm.DIFY_DATASET_ID = c.DIFY_DATASET_ID || ''
    kbInfraForm.DIFY_DATASET_API_KEY = c.DIFY_DATASET_API_KEY || ''
  } catch {
    ElMessage.error('获取知识库底座配置失败')
  }
}

const handleSaveKbInfra = async () => {
  kbInfraSaveLoading.value = true
  try {
    const res = await axios.post(
      '/api/v1/kb-infra/config',
      {
        ...kbInfraForm,
        OCR_ENABLED: String(kbInfraForm.OCR_ENABLED),
        MINIO_ENABLED: String(kbInfraForm.MINIO_ENABLED),
        DIFY_RAG_ENABLED: String(kbInfraForm.DIFY_RAG_ENABLED)
      },
      { headers: { 'X-User-Role': userStore.userInfo?.role || '' } }
    )
    ElMessage.success(res.data.message || '知识库底座配置已保存')
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '保存底座配置失败')
  } finally {
    kbInfraSaveLoading.value = false
  }
}

const handleTestKbInfra = async (service: 'minio' | 'ocr' | 'dify') => {
  kbTestLoading[service] = true
  try {
    const res = await axios.post(
      '/api/v1/kb-infra/test',
      { service, config: { ...kbInfraForm } },
      { headers: { 'X-User-Role': userStore.userInfo?.role || '' } }
    )
    if (res.data.success) {
      ElNotification({
        title: `${service.toUpperCase()} 连通正常`,
        message: `${res.data.message || '连接成功'} (${res.data.latency_ms || 0}ms)`,
        type: 'success'
      })
    } else {
      ElNotification({
        title: `${service.toUpperCase()} 连通失败`,
        message: res.data.error || '无法连接服务',
        type: 'error'
      })
    }
  } catch (e: any) {
    ElNotification({
      title: `${service.toUpperCase()} 测试异常`,
      message: e?.response?.data?.error || e.message || '请求失败',
      type: 'error'
    })
  } finally {
    kbTestLoading[service] = false
  }
}

// ================= AI 大模型配置 (vLLM) =================
const llmPresets = ref<any[]>([
  {
    key: 'qwen2.5-14b',
    label: 'Qwen2.5-14B-Instruct-AWQ (默认推荐 · 8001端口)',
    api_base: 'http://10.11.68.243:8001/v1',
    model_name: 'qwen2.5-14b',
    description: '10.11.68.243:8001，8K上下文，推理速度快，适合日常生产问答与智能派工推荐'
  },
  {
    key: 'gemma4-31b',
    label: 'Gemma4-31B-it-AWQ (高精度推理 · 8002端口)',
    api_base: 'http://10.11.68.243:8002/v1',
    model_name: 'gemma4-31b',
    description: '10.11.68.243:8002，8K上下文，参数规模更大，适合复杂工艺根因分析与经营建议'
  }
])

const llmForm = reactive({
  active_profile: 'qwen2.5-14b',
  api_base: 'http://10.11.68.243:8001/v1',
  model_name: 'qwen2.5-14b'
})

const llmSaveLoading = ref(false)
const llmTestLoading = ref(false)
const llmTestStatus = reactive({
  tested: false,
  success: false,
  latency_ms: 0,
  reply_preview: ''
})

const fetchLlmConfig = async () => {
  try {
    const res = await axios.get('/api/v1/llm/config')
    llmForm.active_profile = res.data.active_profile || 'qwen2.5-14b'
    llmForm.api_base = res.data.api_base || 'http://10.11.68.243:8001/v1'
    llmForm.model_name = res.data.model_name || 'qwen2.5-14b'
    if (Array.isArray(res.data.presets) && res.data.presets.length > 0) {
      llmPresets.value = res.data.presets
    }
  } catch (e) {
    ElMessage.error('获取大模型配置失败')
  }
}

const onPresetChange = (key: string) => {
  const found = llmPresets.value.find((p) => p.key === key)
  if (found) {
    llmForm.api_base = found.api_base
    llmForm.model_name = found.model_name
  }
}

const handleSaveLlm = async () => {
  llmSaveLoading.value = true
  try {
    const res = await axios.post(
      '/api/v1/llm/config',
      {
        active_profile: llmForm.active_profile,
        api_base: llmForm.api_base,
        model_name: llmForm.model_name
      },
      { headers: { 'X-User-Role': userStore.userInfo?.role || '' } }
    )
    ElMessage.success(res.data.message || '大模型配置已保存')
    await fetchLlmConfig()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '保存大模型配置失败')
  } finally {
    llmSaveLoading.value = false
  }
}

const handleTestLlm = async () => {
  llmTestLoading.value = true
  try {
    const res = await axios.post(
      '/api/v1/llm/test',
      {
        api_base: llmForm.api_base,
        model_name: llmForm.model_name
      },
      { headers: { 'X-User-Role': userStore.userInfo?.role || '' } }
    )
    llmTestStatus.tested = true
    llmTestStatus.success = !!res.data.success
    llmTestStatus.latency_ms = res.data.latency_ms || 0
    llmTestStatus.reply_preview = res.data.reply_preview || ''
    if (res.data.success) {
      ElNotification({
        title: 'vLLM 模型连通正常',
        message: `模型 ${llmForm.model_name} 响应成功 (${llmTestStatus.latency_ms}ms)`,
        type: 'success'
      })
    } else {
      ElNotification({
        title: 'vLLM 模型连通失败',
        message: res.data.error || '无法连接推理服务',
        type: 'error'
      })
    }
  } catch (e: any) {
    llmTestStatus.tested = true
    llmTestStatus.success = false
    ElNotification({
      title: 'vLLM 模型连通失败',
      message: e?.response?.data?.error || e.message || '请求异常',
      type: 'error'
    })
  } finally {
    llmTestLoading.value = false
    promptManagerRef.value?.refreshAll()
  }
}

const attSyncing = ref(false)
const attSyncRange = ref<string[]>([])
const attSyncStatus = reactive<any>({
  enabled: true,
  schedule_desc: '',
  next_run_time: '',
  last_sync_time: '',
  last_sync_status: 'PENDING',
  last_sync_report: {},
})

const fetchAttSyncStatus = async () => {
  try {
    const res = await axios.get('/api/v1/aphr/attendance-sync/config')
    Object.assign(attSyncStatus, res.data || {})
  } catch {
    // ignore
  }
}

const toggleAttSyncEnabled = async (val: boolean) => {
  try {
    const res = await axios.post('/api/v1/aphr/attendance-sync/config', { enabled: val })
    Object.assign(attSyncStatus, res.data || {})
    ElMessage.success(val ? '已开启 APHR 考勤分时段高时效同步' : '已暂停 APHR 考勤定时同步')
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '切换状态失败')
    fetchAttSyncStatus()
  }
}

const runAttSync = async (mode: 'recent' | 'range' | 'current_month') => {
  const payload: any = { mode }
  if (mode === 'range') {
    if (!attSyncRange.value || attSyncRange.value.length !== 2) {
      ElMessage.warning('请先选择开始与结束日期')
      return
    }
    payload.start_date = attSyncRange.value[0]
    payload.end_date = attSyncRange.value[1]
  } else if (mode === 'recent') {
    payload.days_back = 2
  }
  attSyncing.value = true
  try {
    const res = await axios.post('/api/v1/aphr/attendance-sync/run', payload)
    const d = res.data || {}
    ElMessage.success(`考勤同步完成：${d.start_date} ~ ${d.end_date}，入库 ${d.upserted || 0} 条（耗时 ${d.duration_sec || 0}s）`)
    fetchAttSyncStatus()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.error || '考勤同步失败')
    fetchAttSyncStatus()
  } finally {
    attSyncing.value = false
  }
}

onMounted(() => {
  fetchAphrConfig()
  fetchAttSyncStatus()
  fetchAphrEmployees()
  fetchLlmConfig()
  fetchDtAnomStatus()
})
</script>

<style scoped>
.settings-container {
  padding: 16px;
  height: 100%;
  box-sizing: border-box;
  overflow-y: auto;
}
.settings-card {
  min-height: calc(100vh - 120px);
}
.header {
  margin-bottom: 16px;
}
.mb-16 {
  margin-bottom: 16px;
}
.mr-10 {
  margin-right: 10px;
}
.mr-5 {
  margin-right: 5px;
}
.font-bold {
  font-weight: 600;
}
.text-blue {
  color: #409EFF;
}
.text-green {
  color: #67C23A;
}
.text-gray {
  color: #909399;
}
.card-header-flex {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.status-card {
  background: rgba(8, 28, 66, 0.85);
  border: 1px solid #1e4b94;
}
.status-metric {
  font-size: 13px;
  line-height: 24px;
}
.metric-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 6px;
}
.metric-label {
  color: #93c5fd;
}
.metric-val {
  color: #e2e8f0;
}
.text-ellipsis {
  max-width: 180px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.card-actions {
  margin-top: 12px;
  padding-top: 8px;
  border-top: 1px dashed #1e4b94;
  display: flex;
  justify-content: flex-end;
}
.search-box {
  display: flex;
  align-items: center;
}
.pagination-box {
  margin-top: 12px;
  display: flex;
  justify-content: flex-end;
}
.multi-ws-skill-groups {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.ws-skill-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
}
.ws-group-label {
  font-weight: 600;
  margin-bottom: 3px;
}

.resolved-user-box {
  background: rgba(8, 28, 66, 0.88);
  padding: 8px 16px;
  border-radius: 4px;
  font-size: 13px;
  color: #e2e8f0;
  border-left: 4px solid #00f0ff;
}
.llm-preset-group {
  display: flex;
  flex-direction: column;
  gap: 10px;
  width: 100%;
}
.llm-preset-radio {
  width: 100%;
  height: auto !important;
  padding: 10px 14px !important;
  margin-right: 0 !important;
  background: rgba(6, 21, 57, 0.65);
  border-color: #1e4b94 !important;
}
.llm-preset-radio.is-checked {
  border-color: #00f0ff !important;
  background: rgba(0, 168, 255, 0.16);
}
.preset-desc {
  font-size: 12px;
  color: #93c5fd;
  margin-top: 2px;
  white-space: normal;
  line-height: 1.4;
}
</style>
