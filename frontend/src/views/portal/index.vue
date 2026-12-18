<template>
  <div class="self-portal">
    <el-card shadow="never" class="portal-header-card mb-16">
      <div class="profile-row">
        <div class="avatar-circle">{{ (user?.name || '员').slice(0, 1) }}</div>
        <div class="profile-meta">
          <div class="profile-name">
            {{ user?.name || '员工' }}
            <el-tag size="small" type="success" effect="plain">{{ user?.role_name || '员工自助' }}</el-tag>
          </div>
          <div class="profile-sub">
            工号：{{ user?.employee_id || '-' }} ｜ 域账号：{{ user?.username || '-' }} ｜ 部门：{{ user?.department_name || '-' }} ｜ 岗位：{{ user?.position || '-' }}
          </div>
        </div>
      </div>
    </el-card>

    <el-row :gutter="16">
      <el-col :span="8">
        <el-card shadow="hover" class="portal-card">
          <template #header>
            <div class="card-title">📦 我的产量</div>
          </template>
          <div class="card-body">
            <p class="card-desc">个人当日/当月完工产量、良率与工序报工明细。</p>
            <el-tag type="info" effect="plain">员工自助模块已预留 · 待接入报工数据</el-tag>
          </div>
        </el-card>
      </el-col>

      <el-col :span="8">
        <el-card shadow="hover" class="portal-card">
          <template #header>
            <div class="card-title">🕒 我的出勤</div>
          </template>
          <div class="card-body">
            <p class="card-desc">个人排班、打卡记录、工时与加班统计明细。</p>
            <el-tag type="info" effect="plain">员工自助模块已预留 · 待接入考勤数据</el-tag>
          </div>
        </el-card>
      </el-col>

      <el-col :span="8">
        <el-card shadow="hover" class="portal-card">
          <template #header>
            <div class="card-title">⭐ 我的绩效</div>
          </template>
          <div class="card-body">
            <p class="card-desc">个人每日技能考评得分、月度绩效排名与成长轨迹。</p>
            <el-tag type="info" effect="plain">员工自助模块已预留 · 待接入考评数据</el-tag>
          </div>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useUserStore } from '@/store/user'

const userStore = useUserStore()
const user = computed(() => userStore.userInfo)
</script>

<style scoped>
.self-portal {
  padding: 12px;
}

.mb-16 {
  margin-bottom: 16px;
}

.portal-header-card {
  background: rgba(10, 29, 68, 0.72);
  border: 1px solid rgba(0, 212, 255, 0.35);
}

.profile-row {
  display: flex;
  align-items: center;
  gap: 16px;
}

.avatar-circle {
  width: 52px;
  height: 52px;
  border-radius: 50%;
  background: linear-gradient(135deg, #00d4ff, #2563eb);
  color: #03091a;
  font-size: 22px;
  font-weight: 800;
  display: flex;
  align-items: center;
  justify-content: center;
}

.profile-name {
  font-size: 18px;
  font-weight: 700;
  color: #ffffff;
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 6px;
}

.profile-sub {
  font-size: 13px;
  color: #93c5fd;
}

.portal-card {
  background: rgba(10, 29, 68, 0.65);
  border: 1px solid rgba(59, 130, 246, 0.35);
  min-height: 180px;
}

.card-title {
  font-size: 15px;
  font-weight: 700;
  color: #e0f2fe;
}

.card-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.card-desc {
  margin: 0;
  font-size: 13px;
  color: #cbd5e1;
  line-height: 1.6;
}
</style>
