<template>
  <div class="user-role-mgmt">
    <el-alert
      type="info"
      :closable="false"
      show-icon
      class="mb-16"
    >
      <template #title>
        权限准入策略：非生产部门人员默认禁止登录，但已为【高层管理者（指标观察员）】预留自动放行口子，管理员也可随时为指定非生产人员开启登录权限并分配角色；【普通员工】角色已预留自助平台能力，未来开启角色登录开关即可开放员工查询个人产量、出勤与绩效。
      </template>
    </el-alert>

    <el-tabs v-model="innerTab" type="border-card" @tab-change="handleInnerTabChange">
      <!-- 子页签 1：用户管理 -->
      <el-tab-pane label="用户管理与登录授权" name="users">
        <!-- 统计概览条 -->
        <div class="stats-bar mb-16">
          <div class="stat-chip">
            <span class="chip-label">APHR 同步总账号</span>
            <span class="chip-val">{{ userStats.total_users }}</span>
          </div>
          <div class="stat-chip">
            <span class="chip-label">在职账号</span>
            <span class="chip-val text-blue">{{ userStats.active_users }}</span>
          </div>
          <div class="stat-chip">
            <span class="chip-label">允许登录</span>
            <span class="chip-val text-green">{{ userStats.login_enabled }}</span>
          </div>
          <div class="stat-chip">
            <span class="chip-label">生产部门 (在职)</span>
            <span class="chip-val text-cyan">{{ userStats.production_active }}</span>
          </div>
          <div class="stat-chip">
            <span class="chip-label">非生产部门 (在职)</span>
            <span class="chip-val text-amber">{{ userStats.non_production_active }}</span>
          </div>
          <div class="stat-chip">
            <span class="chip-label">人工授权锁定</span>
            <span class="chip-val text-purple">{{ userStats.locked_users }}</span>
          </div>
        </div>

        <!-- 筛选与操作栏 -->
        <div class="toolbar mb-16">
          <div class="toolbar-filters">
            <el-input
              v-model="userQuery.keyword"
              placeholder="搜索姓名 / 域账号 / 工号 / 部门 / 岗位"
              clearable
              style="width: 240px"
              @keyup.enter="handleUserSearch"
              @clear="handleUserSearch"
            />
            <el-select v-model="userQuery.role" placeholder="系统角色" clearable style="width: 170px" @change="handleUserSearch">
              <el-option v-for="r in roles" :key="r.role_code" :label="r.role_name" :value="r.role_code" />
            </el-select>
            <el-select v-model="userQuery.can_login" placeholder="登录权限" clearable style="width: 120px" @change="handleUserSearch">
              <el-option label="允许登录" value="true" />
              <el-option label="禁止登录" value="false" />
            </el-select>
            <el-select v-model="userQuery.is_production_dept" placeholder="部门分类" clearable style="width: 125px" @change="handleUserSearch">
              <el-option label="生产部门" value="true" />
              <el-option label="非生产部门" value="false" />
            </el-select>
            <el-select v-model="userQuery.is_active" placeholder="在职状态" clearable style="width: 110px" @change="handleUserSearch">
              <el-option label="在职启用" value="true" />
              <el-option label="离职停用" value="false" />
            </el-select>
            <el-button type="primary" @click="handleUserSearch">查询</el-button>
          </div>
          <div class="toolbar-actions">
            <el-button type="warning" plain :loading="reclassifying" @click="handleReclassify">
              按规则重算未锁定账号
            </el-button>
            <el-button type="success" @click="openCreateUserDialog">新增用户</el-button>
          </div>
        </div>

        <!-- 用户表格 -->
        <el-table :data="users" v-loading="usersLoading" border stripe size="small" style="width: 100%">
          <el-table-column prop="username" label="域账号" width="125" show-overflow-tooltip />
          <el-table-column prop="name" label="姓名" width="95" />
          <el-table-column prop="employee_id" label="工号" width="105" />
          <el-table-column prop="department_name" label="所属部门" min-width="190" show-overflow-tooltip />
          <el-table-column prop="position" label="岗位" width="120" show-overflow-tooltip />
          <el-table-column label="直属上级" width="95" show-overflow-tooltip>
            <template #default="{ row }">
              <span>{{ row.direct_manager_name || '-' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="部门负责人" width="105" show-overflow-tooltip>
            <template #default="{ row }">
              <el-tag v-if="row.department_head_name" size="small" type="warning" effect="plain">
                {{ row.department_head_name }}
              </el-tag>
              <span v-else class="text-muted">-</span>
            </template>
          </el-table-column>
          <el-table-column label="部门分类" width="95" align="center">
            <template #default="{ row }">
              <el-tag :type="row.is_production_dept ? 'success' : 'info'" size="small" effect="plain">
                {{ row.is_production_dept ? '生产部门' : '非生产' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="系统角色" width="155">
            <template #default="{ row }">
              <el-tag :type="roleTagType(row.role)" size="small">
                {{ row.role_name || row.role }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="允许登录" width="90" align="center">
            <template #default="{ row }">
              <el-switch
                :model-value="row.can_login"
                :disabled="row.username === 'admin' || !row.is_active"
                size="small"
                @change="(val: boolean) => handleToggleCanLogin(row, val)"
              />
            </template>
          </el-table-column>
          <el-table-column label="同步锁定" width="85" align="center">
            <template #default="{ row }">
              <el-tag v-if="row.role_locked" type="warning" size="small" effect="plain">人工锁定</el-tag>
              <span v-else class="text-muted">自动</span>
            </template>
          </el-table-column>
          <el-table-column label="状态" width="75" align="center">
            <template #default="{ row }">
              <el-tag :type="row.is_active ? 'success' : 'danger'" size="small">
                {{ row.is_active ? '在职' : '停用' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="155" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" size="small" @click="openEditUserDialog(row)">授权/编辑</el-button>
              <el-button link type="warning" size="small" @click="handleResetPwd(row)">重置密码</el-button>
            </template>
          </el-table-column>
        </el-table>

        <div class="pagination-wrap">
          <el-pagination
            v-model:current-page="userQuery.page"
            v-model:page-size="userQuery.size"
            :page-sizes="[15, 30, 50, 100]"
            :total="userTotal"
            layout="total, sizes, prev, pager, next"
            @size-change="fetchUsers"
            @current-change="fetchUsers"
          />
        </div>
      </el-tab-pane>

      <!-- 子页签 2：角色与权限管理 -->
      <el-tab-pane label="角色与权限管理" name="roles">
        <div class="toolbar mb-16">
          <div class="role-tip">
            <span>内置角色支持调整权限范围与登录开关；开启 <b>普通员工 (EMPLOYEE)</b> 的“角色登录开关”即可面向全员开放员工自助工作台。</span>
          </div>
          <div class="toolbar-actions">
            <el-button type="primary" @click="openCreateRoleDialog">新增自定义角色</el-button>
          </div>
        </div>

        <el-table :data="roles" v-loading="rolesLoading" border stripe size="small" style="width: 100%">
          <el-table-column prop="role_code" label="角色编码" width="160" />
          <el-table-column prop="role_name" label="角色名称" width="175" />
          <el-table-column label="数据范围" width="105" align="center">
            <template #default="{ row }">
              <el-tag size="small" effect="plain" type="info">{{ scopeLabel(row.data_scope) }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="角色登录开关" width="115" align="center">
            <template #default="{ row }">
              <el-switch
                :model-value="row.allow_login"
                :disabled="row.role_code === 'SYS_ADMIN'"
                size="small"
                @change="(val: boolean) => handleToggleRoleLogin(row, val)"
              />
            </template>
          </el-table-column>
          <el-table-column label="功能与自助权限" min-width="260">
            <template #default="{ row }">
              <div class="perm-tags">
                <el-tag
                  v-for="p in row.menu_permissions"
                  :key="p"
                  size="small"
                  :type="p.startsWith('self:') ? 'success' : 'primary'"
                  effect="plain"
                >
                  {{ permLabel(p) }}
                </el-tag>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="在职人数 (可登录)" width="140" align="center">
            <template #default="{ row }">
              <el-button link type="primary" size="small" @click="openRoleMembersDialog(row)">
                <span>{{ row.active_user_count }}</span>
                <span class="text-green">&nbsp;({{ row.login_enabled_count }})</span>
              </el-button>
            </template>
          </el-table-column>
          <el-table-column prop="description" label="说明" min-width="200" show-overflow-tooltip />
          <el-table-column label="操作" width="175" fixed="right">
            <template #default="{ row }">
              <el-button link type="success" size="small" @click="openRoleMembersDialog(row)">成员管理</el-button>
              <el-button link type="primary" size="small" @click="openEditRoleDialog(row)">编辑</el-button>
              <el-button
                v-if="!row.is_system"
                link
                type="danger"
                size="small"
                @click="handleDeleteRole(row)"
              >
                删除
              </el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>
    </el-tabs>

    <!-- 新增/编辑用户弹窗 -->
    <el-dialog
      v-model="userDialogVisible"
      :title="userDialogMode === 'create' ? '新增系统用户' : `编辑用户权限 - ${userForm.name} (${userForm.username})`"
      width="500px"
      append-to-body
    >
      <el-form :model="userForm" label-width="96px">
        <el-form-item v-if="userDialogMode === 'create'" label="域账号" required>
          <el-input v-model="userForm.username" placeholder="如 zhangb9" />
        </el-form-item>
        <el-form-item label="姓名" required>
          <el-input v-model="userForm.name" />
        </el-form-item>
        <el-form-item v-if="userDialogMode === 'create'" label="工号">
          <el-input v-model="userForm.employee_id" placeholder="选填，默认同域账号" />
        </el-form-item>
        <el-form-item label="系统角色" required>
          <el-select v-model="userForm.role" style="width: 100%">
            <el-option
              v-for="r in roles"
              :key="r.role_code"
              :label="`${r.role_name} (${r.role_code})`"
              :value="r.role_code"
            />
          </el-select>
        </el-form-item>
        <el-form-item v-if="userForm.role === 'PLANT_DIRECTOR'" label="管辖事业部">
          <el-select
            v-model="userForm.managed_business_units"
            multiple
            filterable
            allow-create
            default-first-option
            placeholder="留空默认查看全部事业部；可多选绑定特定事业部"
            style="width: 100%"
          >
            <el-option label="球囊导管事业部" value="球囊导管事业部" />
            <el-option label="百通" value="百通" />
          </el-select>
        </el-form-item>
        <el-form-item label="管辖车间">
          <el-input v-model="userForm.workshop_code" placeholder="如 中包装车间 / 全厂事业部" />
        </el-form-item>
        <el-form-item label="所属部门">
          <el-input v-model="userForm.department_name" />
        </el-form-item>
        <el-form-item label="允许登录">
          <el-switch v-model="userForm.can_login" active-text="允许登录本系统" inactive-text="禁止登录" />
        </el-form-item>
        <el-form-item v-if="userDialogMode === 'edit'" label="锁定角色同步">
          <el-switch
            v-model="userForm.role_locked"
            active-text="锁定（APHR 同步不覆盖）"
            inactive-text="随 APHR 岗位自动判定"
          />
        </el-form-item>
        <el-form-item v-if="userDialogMode === 'edit'" label="账号状态">
          <el-switch v-model="userForm.is_active" active-text="启用" inactive-text="停用" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="userDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="userSubmitting" @click="submitUserForm">保存</el-button>
      </template>
    </el-dialog>

    <!-- 新增/编辑角色弹窗 -->
    <el-dialog
      v-model="roleDialogVisible"
      :title="roleDialogMode === 'create' ? '新增自定义角色' : `编辑角色 - ${roleForm.role_name}`"
      width="560px"
      append-to-body
    >
      <el-form :model="roleForm" label-width="100px">
        <el-form-item label="角色编码" required>
          <el-input
            v-model="roleForm.role_code"
            :disabled="roleDialogMode === 'edit'"
            placeholder="大写英文下划线，如 QUALITY_VIEWER"
          />
        </el-form-item>
        <el-form-item label="角色名称" required>
          <el-input v-model="roleForm.role_name" placeholder="如 品质看板观察员" />
        </el-form-item>
        <el-form-item label="数据可见范围">
          <el-select v-model="roleForm.data_scope" style="width: 100%">
            <el-option label="全厂 / 跨部门全局 (ALL)" value="ALL" />
            <el-option label="所属车间范围 (WORKSHOP)" value="WORKSHOP" />
            <el-option label="所属班组范围 (TEAM)" value="TEAM" />
            <el-option label="仅本人数据 / 员工自助 (SELF)" value="SELF" />
          </el-select>
        </el-form-item>
        <el-form-item label="开放登录">
          <el-switch
            v-model="roleForm.allow_login"
            :disabled="roleForm.role_code === 'SYS_ADMIN'"
            active-text="允许该角色登录"
            inactive-text="暂不开放登录"
          />
        </el-form-item>
        <el-form-item label="权限配置">
          <el-checkbox-group v-model="roleForm.menu_permissions" class="perm-checkbox-grid">
            <el-checkbox v-for="p in permissionCatalog" :key="p.code" :label="p.code">
              {{ p.label }}
            </el-checkbox>
          </el-checkbox-group>
        </el-form-item>
        <el-form-item label="角色说明">
          <el-input v-model="roleForm.description" type="textarea" :rows="2" />
        </el-form-item>
      </el-form>
      <template #footer>
        <div class="role-dialog-footer">
          <el-button
            v-if="roleDialogMode === 'edit'"
            type="success"
            plain
            @click="switchToRoleMembersFromEdit"
          >
            管理角色成员 ({{ roleForm.active_user_count ?? 0 }}人)
          </el-button>
          <div>
            <el-button @click="roleDialogVisible = false">取消</el-button>
            <el-button type="primary" :loading="roleSubmitting" @click="submitRoleForm">保存</el-button>
          </div>
        </div>
      </template>
    </el-dialog>

    <!-- 角色成员管理弹窗 -->
    <el-dialog
      v-model="memberDialogVisible"
      :title="`角色成员管理 - ${activeMemberRole.role_name} (${activeMemberRole.role_code})`"
      width="min(960px, 92vw)"
      top="6vh"
      append-to-body
    >
      <div class="member-add-bar mb-16">
        <el-select
          v-model="memberAddUserIds"
          multiple
          filterable
          remote
          reserve-keyword
          clearable
          collapse-tags
          collapse-tags-tooltip
          :max-collapse-tags="3"
          :remote-method="searchCandidateUsers"
          :loading="candidateLoading"
          placeholder="搜索姓名 / 工号 / 域账号 / 部门添加成员（支持多选）"
          style="flex: 1"
          @focus="() => { if (candidateUsers.length === 0) searchCandidateUsers('') }"
        >
          <el-option
            v-for="u in candidateUsers"
            :key="u.id"
            :label="`${u.name} (${u.employee_id || u.username})`"
            :value="u.id"
            :disabled="u.role === activeMemberRole.role_code"
          >
            <div class="candidate-opt">
              <span>
                <strong>{{ u.name }}</strong>
                <span class="text-muted"> · {{ u.employee_id || u.username }} · {{ u.department_name || '未分配部门' }}</span>
              </span>
              <el-tag size="small" :type="roleTagType(u.role)" effect="plain">
                {{ u.role === activeMemberRole.role_code ? '已在当前角色' : (u.role_name || u.role) }}
              </el-tag>
            </div>
          </el-option>
        </el-select>
        <el-button type="primary" :loading="memberAdding" :disabled="memberAddUserIds.length === 0" @click="handleAddRoleMembers">
          添加成员 ({{ memberAddUserIds.length }})
        </el-button>
      </div>

      <div class="toolbar mb-12">
        <div class="toolbar-filters">
          <el-input
            v-model="memberQuery.keyword"
            placeholder="筛选当前角色成员：姓名 / 工号 / 域账号 / 部门"
            clearable
            style="width: 280px"
            @keyup.enter="handleMemberSearch"
            @clear="handleMemberSearch"
          />
          <el-select v-model="memberQuery.is_active" style="width: 115px" @change="handleMemberSearch">
            <el-option label="仅看在职" value="true" />
            <el-option label="全部成员" value="all" />
            <el-option label="已离职/停用" value="false" />
          </el-select>
          <el-button type="primary" plain @click="handleMemberSearch">查询</el-button>
        </div>
        <span class="text-muted">当前共 {{ memberTotal }} 名成员</span>
      </div>

      <el-table :data="roleMembers" v-loading="membersLoading" border stripe size="small" max-height="420px" style="width: 100%">
        <el-table-column prop="username" label="域账号" width="115" show-overflow-tooltip />
        <el-table-column prop="name" label="姓名" width="90" />
        <el-table-column prop="employee_id" label="工号" width="105" />
        <el-table-column prop="department_name" label="所属部门" min-width="170" show-overflow-tooltip />
        <el-table-column prop="position" label="岗位" width="115" show-overflow-tooltip />
        <el-table-column label="允许登录" width="85" align="center">
          <template #default="{ row }">
            <el-switch
              :model-value="row.can_login"
              :disabled="row.username === 'admin' || !row.is_active"
              size="small"
              @change="(val: boolean) => handleToggleCanLogin(row, val)"
            />
          </template>
        </el-table-column>
        <el-table-column label="同步锁定" width="85" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.role_locked" type="warning" size="small" effect="plain">人工锁定</el-tag>
            <span v-else class="text-muted">自动</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="95" align="center" fixed="right">
          <template #default="{ row }">
            <el-button
              v-if="activeMemberRole.role_code !== 'EMPLOYEE'"
              link
              type="danger"
              size="small"
              :disabled="row.username === 'admin' && activeMemberRole.role_code === 'SYS_ADMIN'"
              @click="handleRemoveRoleMember(row)"
            >
              移出角色
            </el-button>
            <span v-else class="text-muted">基础角色</span>
          </template>
        </el-table-column>
      </el-table>

      <div class="pagination-wrap">
        <el-pagination
          v-model:current-page="memberQuery.page"
          v-model:page-size="memberQuery.size"
          :page-sizes="[10, 20, 50, 100]"
          :total="memberTotal"
          layout="total, sizes, prev, pager, next"
          @size-change="handleMemberSearch"
          @current-change="fetchRoleMembers"
        />
      </div>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import axios from 'axios'
import { ElMessage, ElMessageBox } from 'element-plus'

const innerTab = ref<'users' | 'roles'>('users')

// 用户列表状态
const usersLoading = ref(false)
const reclassifying = ref(false)
const users = ref<any[]>([])
const userTotal = ref(0)
const userStats = reactive({
  total_users: 0,
  active_users: 0,
  login_enabled: 0,
  production_active: 0,
  non_production_active: 0,
  locked_users: 0
})

const userQuery = reactive({
  page: 1,
  size: 15,
  keyword: '',
  role: '',
  can_login: '',
  is_production_dept: '',
  is_active: 'true'
})

// 角色列表状态
const rolesLoading = ref(false)
const roles = ref<any[]>([])
const permissionCatalog = ref<Array<{ code: string; label: string; group: string }>>([])

const scopeLabel = (scope: string) => {
  const map: Record<string, string> = {
    ALL: '全厂全局',
    WORKSHOP: '本车间',
    TEAM: '本班组',
    SELF: '仅本人'
  }
  return map[scope] || scope
}

const permLabel = (code: string) => {
  const found = permissionCatalog.value.find((p) => p.code === code)
  return found ? found.label : code
}

const roleTagType = (roleCode: string) => {
  if (roleCode === 'SYS_ADMIN') return 'danger'
  if (roleCode === 'PLANT_DIRECTOR' || roleCode === 'EXECUTIVE_VIEWER') return 'warning'
  if (roleCode === 'WORKSHOP_MANAGER' || roleCode === 'TEAM_LEADER') return 'primary'
  if (roleCode === 'DATA_ADMIN') return 'success'
  return 'info'
}

const fetchRoles = async () => {
  rolesLoading.value = true
  try {
    const res = await axios.get('/api/v1/auth/roles')
    roles.value = res.data.roles || []
    permissionCatalog.value = res.data.permission_catalog || []
  } catch (e: any) {
    ElMessage.error(e.response?.data?.detail || '获取角色列表失败')
  } finally {
    rolesLoading.value = false
  }
}

const fetchUsers = async () => {
  usersLoading.value = true
  try {
    const res = await axios.get('/api/v1/auth/users', { params: userQuery })
    users.value = res.data.records || []
    userTotal.value = res.data.total || 0
    if (res.data.stats) {
      Object.assign(userStats, res.data.stats)
    }
  } catch (e: any) {
    ElMessage.error(e.response?.data?.detail || '获取用户列表失败')
  } finally {
    usersLoading.value = false
  }
}

const handleUserSearch = () => {
  userQuery.page = 1
  fetchUsers()
}

const handleInnerTabChange = (tab: any) => {
  if (tab === 'roles') {
    fetchRoles()
  } else {
    fetchUsers()
  }
}

const handleToggleCanLogin = async (row: any, val: boolean) => {
  try {
    await axios.put(`/api/v1/auth/users/${row.id}`, {
      can_login: val,
      role_locked: true
    })
    row.can_login = val
    row.role_locked = true
    ElMessage.success(`已${val ? '开通' : '关闭'} ${row.name} 的登录权限`)
    fetchUsers()
  } catch (e: any) {
    ElMessage.error(e.response?.data?.detail || '更新登录权限失败')
  }
}

const handleResetPwd = async (row: any) => {
  try {
    await ElMessageBox.confirm(
      `确认将 ${row.name} (${row.username}) 的登录密码重置为默认密码 Accu@1126？`,
      '重置密码确认',
      { type: 'warning' }
    )
    const res = await axios.post(`/api/v1/auth/users/${row.id}/reset-password`)
    ElMessage.success(res.data.message || '密码重置成功')
  } catch (e: any) {
    if (e !== 'cancel') {
      ElMessage.error(e.response?.data?.detail || '重置密码失败')
    }
  }
}

const handleReclassify = async () => {
  try {
    await ElMessageBox.confirm(
      '将按最新规则（生产部门管理人员 + 高层管理者开放登录，非生产部门默认禁止）重算所有【未人工锁定】的账号。人工授权锁定的账号不受影响。是否继续？',
      '规则重算确认',
      { type: 'warning' }
    )
    reclassifying.value = true
    const res = await axios.post('/api/v1/auth/users/reclassify')
    ElMessage.success(`重算完成：更新 ${res.data.updated} 人，保留锁定 ${res.data.skipped_locked} 人`)
    fetchUsers()
    fetchRoles()
  } catch (e: any) {
    if (e !== 'cancel') {
      ElMessage.error(e.response?.data?.detail || '规则重算失败')
    }
  } finally {
    reclassifying.value = false
  }
}

// 用户弹窗
const userDialogVisible = ref(false)
const userDialogMode = ref<'create' | 'edit'>('edit')
const userSubmitting = ref(false)
const userForm = reactive<any>({
  id: null,
  username: '',
  name: '',
  employee_id: '',
  role: 'TEAM_LEADER',
  workshop_code: '',
  managed_business_units: [] as string[],
  department_name: '',
  can_login: true,
  role_locked: true,
  is_active: true
})

const openCreateUserDialog = () => {
  userDialogMode.value = 'create'
  Object.assign(userForm, {
    id: null,
    username: '',
    name: '',
    employee_id: '',
    role: 'EXECUTIVE_VIEWER',
    workshop_code: '',
    managed_business_units: [],
    department_name: '',
    can_login: true,
    role_locked: true,
    is_active: true
  })
  userDialogVisible.value = true
}

const openEditUserDialog = (row: any) => {
  userDialogMode.value = 'edit'
  const mbuList = String(row.managed_business_units || '')
    .split(',')
    .map((s: string) => s.trim())
    .filter(Boolean)
  Object.assign(userForm, {
    id: row.id,
    username: row.username,
    name: row.name,
    employee_id: row.employee_id,
    role: row.role,
    workshop_code: row.workshop_code || '',
    managed_business_units: mbuList,
    department_name: row.department_name || '',
    can_login: row.can_login,
    role_locked: row.role_locked,
    is_active: row.is_active
  })
  userDialogVisible.value = true
}

const submitUserForm = async () => {
  if (!userForm.name || (userDialogMode.value === 'create' && !userForm.username)) {
    ElMessage.warning('请填写域账号与姓名')
    return
  }
  userSubmitting.value = true
  try {
    if (userDialogMode.value === 'create') {
      await axios.post('/api/v1/auth/users', userForm)
      ElMessage.success('用户创建成功（默认密码 Accu@1126）')
    } else {
      await axios.put(`/api/v1/auth/users/${userForm.id}`, {
        name: userForm.name,
        role: userForm.role,
        workshop_code: userForm.workshop_code,
        managed_business_units: userForm.managed_business_units,
        department_name: userForm.department_name,
        can_login: userForm.can_login,
        role_locked: userForm.role_locked,
        is_active: userForm.is_active
      })
      ElMessage.success('用户权限已保存')
    }
    userDialogVisible.value = false
    fetchUsers()
    fetchRoles()
  } catch (e: any) {
    ElMessage.error(e.response?.data?.detail || '保存失败')
  } finally {
    userSubmitting.value = false
  }
}

// 角色弹窗
const roleDialogVisible = ref(false)
const roleDialogMode = ref<'create' | 'edit'>('create')
const roleSubmitting = ref(false)
const roleForm = reactive<any>({
  role_code: '',
  role_name: '',
  description: '',
  data_scope: 'SELF',
  menu_permissions: [],
  allow_login: true
})

const openCreateRoleDialog = () => {
  roleDialogMode.value = 'create'
  Object.assign(roleForm, {
    role_code: '',
    role_name: '',
    description: '',
    data_scope: 'ALL',
    menu_permissions: ['dashboard', 'knowledge'],
    allow_login: true
  })
  roleDialogVisible.value = true
}

const openEditRoleDialog = (row: any) => {
  roleDialogMode.value = 'edit'
  Object.assign(roleForm, {
    role_code: row.role_code,
    role_name: row.role_name,
    description: row.description || '',
    data_scope: row.data_scope || 'SELF',
    menu_permissions: [...(row.menu_permissions || [])],
    allow_login: row.allow_login,
    active_user_count: row.active_user_count ?? 0
  })
  roleDialogVisible.value = true
}

const switchToRoleMembersFromEdit = () => {
  const targetRole = roles.value.find((r) => r.role_code === roleForm.role_code) || {
    role_code: roleForm.role_code,
    role_name: roleForm.role_name,
    allow_login: roleForm.allow_login
  }
  roleDialogVisible.value = false
  openRoleMembersDialog(targetRole)
}

// ================= 角色成员管理 =================
const memberDialogVisible = ref(false)
const membersLoading = ref(false)
const memberAdding = ref(false)
const candidateLoading = ref(false)
const activeMemberRole = reactive<any>({
  role_code: '',
  role_name: '',
  allow_login: true
})
const roleMembers = ref<any[]>([])
const memberTotal = ref(0)
const memberQuery = reactive({
  page: 1,
  size: 20,
  keyword: '',
  is_active: 'true'
})
const memberAddUserIds = ref<number[]>([])
const candidateUsers = ref<any[]>([])

const fetchRoleMembers = async () => {
  if (!activeMemberRole.role_code) return
  membersLoading.value = true
  try {
    const res = await axios.get(`/api/v1/auth/roles/${activeMemberRole.role_code}/members`, {
      params: memberQuery
    })
    roleMembers.value = res.data.records || []
    memberTotal.value = res.data.total || 0
  } catch (e: any) {
    ElMessage.error(e.response?.data?.detail || '获取角色成员失败')
  } finally {
    membersLoading.value = false
  }
}

const handleMemberSearch = () => {
  memberQuery.page = 1
  fetchRoleMembers()
}

const searchCandidateUsers = async (query: string) => {
  candidateLoading.value = true
  try {
    const res = await axios.get('/api/v1/auth/users', {
      params: { keyword: query, is_active: 'true', page: 1, size: 30 }
    })
    candidateUsers.value = res.data.records || []
  } catch {
    candidateUsers.value = []
  } finally {
    candidateLoading.value = false
  }
}

const openRoleMembersDialog = (row: any) => {
  activeMemberRole.role_code = row.role_code
  activeMemberRole.role_name = row.role_name
  activeMemberRole.allow_login = row.allow_login
  memberQuery.page = 1
  memberQuery.keyword = ''
  memberQuery.is_active = 'true'
  memberAddUserIds.value = []
  candidateUsers.value = []
  memberDialogVisible.value = true
  fetchRoleMembers()
}

const handleAddRoleMembers = async () => {
  if (memberAddUserIds.value.length === 0) return
  memberAdding.value = true
  try {
    const res = await axios.post(`/api/v1/auth/roles/${activeMemberRole.role_code}/members`, {
      user_ids: memberAddUserIds.value,
      enable_login: activeMemberRole.allow_login
    })
    ElMessage.success(res.data.message || '成员添加成功')
    memberAddUserIds.value = []
    await Promise.all([fetchRoleMembers(), fetchRoles(), fetchUsers()])
    searchCandidateUsers('')
  } catch (e: any) {
    ElMessage.error(e.response?.data?.detail || '添加成员失败')
  } finally {
    memberAdding.value = false
  }
}

const handleRemoveRoleMember = async (row: any) => {
  try {
    await ElMessageBox.confirm(
      `确认将【${row.name} (${row.username})】移出角色【${activeMemberRole.role_name}】？（移出后回退为普通员工并锁定同步）`,
      '移出角色成员',
      { type: 'warning' }
    )
    const res = await axios.delete(`/api/v1/auth/roles/${activeMemberRole.role_code}/members/${row.id}`)
    ElMessage.success(res.data.message || '已移出角色')
    await Promise.all([fetchRoleMembers(), fetchRoles(), fetchUsers()])
  } catch (e: any) {
    if (e !== 'cancel') {
      ElMessage.error(e.response?.data?.detail || '移出失败')
    }
  }
}

const submitRoleForm = async () => {
  if (!roleForm.role_code || !roleForm.role_name) {
    ElMessage.warning('请填写角色编码与名称')
    return
  }
  roleSubmitting.value = true
  try {
    if (roleDialogMode.value === 'create') {
      await axios.post('/api/v1/auth/roles', roleForm)
      ElMessage.success('角色创建成功')
    } else {
      await axios.put(`/api/v1/auth/roles/${roleForm.role_code}`, roleForm)
      ElMessage.success('角色配置已更新')
    }
    roleDialogVisible.value = false
    fetchRoles()
  } catch (e: any) {
    ElMessage.error(e.response?.data?.detail || '保存角色失败')
  } finally {
    roleSubmitting.value = false
  }
}

const handleToggleRoleLogin = async (row: any, val: boolean) => {
  try {
    await axios.put(`/api/v1/auth/roles/${row.role_code}`, { allow_login: val })
    row.allow_login = val
    ElMessage.success(`已${val ? '开启' : '关闭'}角色【${row.role_name}】的登录开关`)
  } catch (e: any) {
    ElMessage.error(e.response?.data?.detail || '更新失败')
  }
}

const handleDeleteRole = async (row: any) => {
  try {
    await ElMessageBox.confirm(`确认删除自定义角色【${row.role_name}】？`, '删除角色', { type: 'warning' })
    await axios.delete(`/api/v1/auth/roles/${row.role_code}`)
    ElMessage.success('角色已删除')
    fetchRoles()
  } catch (e: any) {
    if (e !== 'cancel') {
      ElMessage.error(e.response?.data?.detail || '删除失败')
    }
  }
}

onMounted(async () => {
  await fetchRoles()
  await fetchUsers()
})
</script>

<style scoped>
.mb-16 {
  margin-bottom: 16px;
}

.mb-12 {
  margin-bottom: 12px;
}

.role-dialog-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
}

.member-add-bar {
  display: flex;
  align-items: center;
  gap: 10px;
}

.candidate-opt {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  gap: 8px;
}

.stats-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}

.stat-chip {
  flex: 1;
  min-width: 130px;
  padding: 10px 14px;
  border-radius: 6px;
  background: rgba(15, 35, 76, 0.45);
  border: 1px solid rgba(59, 130, 246, 0.3);
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.chip-label {
  font-size: 12px;
  color: #93c5fd;
}

.chip-val {
  font-size: 20px;
  font-weight: 700;
  color: #e2e8f0;
}

.text-blue { color: #60a5fa; }
.text-green { color: #4ade80; }
.text-cyan { color: #22d3ee; }
.text-amber { color: #fbbf24; }
.text-purple { color: #c084fc; }
.text-muted { color: #94a3b8; font-size: 12px; }

.toolbar {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
}

.toolbar-filters,
.toolbar-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.role-tip {
  font-size: 13px;
  color: #93c5fd;
}

.perm-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.perm-checkbox-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 6px 12px;
}

.pagination-wrap {
  margin-top: 14px;
  display: flex;
  justify-content: flex-end;
}
</style>
