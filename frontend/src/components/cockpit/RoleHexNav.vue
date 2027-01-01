<template>
  <div class="role-hex-nav" v-if="showNav">
    <div class="hex-track-line"></div>

    <div
      class="hex-node"
      :class="{ active: userStore.viewRole === 'TEAM_LEADER' }"
      @click="handleSelect('TEAM_LEADER')"
      title="班组长日常驾驶舱"
    >
      <div class="hex-shape">
        <el-icon :size="24"><User /></el-icon>
      </div>
      <div class="hex-label">我是班组长</div>
      <div class="hex-sub" v-if="canDrillDown && userStore.viewRole !== 'TEAM_LEADER'">点击下钻</div>
    </div>

    <div
      v-if="canViewManager"
      class="hex-node"
      :class="{ active: userStore.viewRole === 'WORKSHOP_MANAGER' }"
      @click="handleSelect('WORKSHOP_MANAGER')"
      title="车间经理多班组统筹视图"
    >
      <div class="hex-shape">
        <el-icon :size="24"><OfficeBuilding /></el-icon>
      </div>
      <div class="hex-label">我是经理</div>
      <div class="hex-sub" v-if="userStore.userInfo?.role === 'PLANT_DIRECTOR' && userStore.viewRole !== 'WORKSHOP_MANAGER'">点击切换</div>
    </div>

    <div
      v-if="canViewDirector"
      class="hex-node"
      :class="{ active: userStore.viewRole === 'PLANT_DIRECTOR' }"
      @click="handleSelect('PLANT_DIRECTOR')"
      title="总监/事业部全局战略驾驶舱"
    >
      <div class="hex-shape hex-gold">
        <el-icon :size="24"><Medal /></el-icon>
      </div>
      <div class="hex-label" :class="{ 'gold-text': userStore.viewRole === 'PLANT_DIRECTOR' }">我是总监</div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { User, OfficeBuilding, Medal } from '@element-plus/icons-vue'
import { useUserStore, type CockpitViewRole } from '@/store/user'

const userStore = useUserStore()
const router = useRouter()
const route = useRoute()

const loginRole = computed(() => userStore.userInfo?.role || 'TEAM_LEADER')

const DIRECTOR_ROLES = ['PLANT_DIRECTOR', 'SYS_ADMIN', 'EXECUTIVE_VIEWER', 'DATA_ADMIN']

const showNav = computed(() =>
  ['TEAM_LEADER', 'WORKSHOP_MANAGER', ...DIRECTOR_ROLES].includes(loginRole.value)
)
const canViewManager = computed(() =>
  ['WORKSHOP_MANAGER', ...DIRECTOR_ROLES].includes(loginRole.value)
)
const canViewDirector = computed(() => DIRECTOR_ROLES.includes(loginRole.value))
const canDrillDown = computed(() =>
  ['WORKSHOP_MANAGER', ...DIRECTOR_ROLES].includes(loginRole.value)
)

const handleSelect = (role: CockpitViewRole) => {
  userStore.setViewScope({ role })
  if (route.path !== '/dashboard') {
    router.push('/dashboard')
  }
}
</script>

<style scoped>
.role-hex-nav {
  position: relative;
  width: 78px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 56px;
  padding: 24px 4px;
  background: linear-gradient(180deg, rgba(6, 18, 46, 0.45), rgba(4, 12, 32, 0.8), rgba(6, 18, 46, 0.45));
  border-right: 1px solid rgba(27, 67, 134, 0.55);
  user-select: none;
}

.hex-track-line {
  position: absolute;
  top: 18%;
  bottom: 18%;
  width: 2px;
  background: repeating-linear-gradient(
    to bottom,
    rgba(0, 212, 255, 0.55) 0,
    rgba(0, 212, 255, 0.55) 5px,
    transparent 5px,
    transparent 10px
  );
  z-index: 0;
}

.hex-node {
  position: relative;
  z-index: 2;
  display: flex;
  flex-direction: column;
  align-items: center;
  cursor: pointer;
  opacity: 0.68;
  transition: all 0.25s ease;
}

.hex-node:hover {
  opacity: 0.95;
  transform: scale(1.06);
}

.hex-node.active {
  opacity: 1;
  transform: scale(1.08);
}

.hex-shape {
  width: 54px;
  height: 60px;
  clip-path: polygon(50% 0%, 100% 25%, 100% 75%, 50% 100%, 0% 75%, 0% 25%);
  background: linear-gradient(180deg, #0d2b64, #071636);
  display: flex;
  align-items: center;
  justify-content: center;
  color: #7dd3fc;
  box-shadow: inset 0 0 12px rgba(0, 212, 255, 0.35);
  border: 1px solid #38bdf8;
  transition: all 0.25s;
}

.hex-node.active .hex-shape {
  background: linear-gradient(180deg, rgba(0, 212, 255, 0.45), rgba(29, 78, 216, 0.75));
  color: #ffffff;
  filter: drop-shadow(0 0 10px rgba(0, 240, 255, 0.85));
}

.hex-node.active .hex-shape.hex-gold {
  background: linear-gradient(180deg, rgba(250, 204, 21, 0.45), rgba(180, 83, 9, 0.75));
  color: #fef08a;
  filter: drop-shadow(0 0 10px rgba(250, 204, 21, 0.8));
}

.hex-label {
  margin-top: 8px;
  font-size: 12px;
  font-weight: 600;
  color: #93c5fd;
  text-align: center;
  white-space: nowrap;
}

.hex-node.active .hex-label {
  color: #00f0ff;
  font-weight: 800;
  text-shadow: 0 0 8px rgba(0, 240, 255, 0.55);
}

.hex-node.active .hex-label.gold-text {
  color: #facc15;
  text-shadow: 0 0 8px rgba(250, 204, 21, 0.55);
}

.hex-sub {
  font-size: 10px;
  color: #38bdf8;
  margin-top: 2px;
}
</style>
