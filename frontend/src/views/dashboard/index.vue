<template>
  <div class="dashboard-router-wrapper">
    <PlantDirectorCockpit v-if="userStore.viewRole === 'PLANT_DIRECTOR'" />
    <WorkshopManagerCockpit v-else-if="userStore.viewRole === 'WORKSHOP_MANAGER'" />
    <TeamLeaderCockpit v-else />
  </div>
</template>

<script setup lang="ts">
import { useUserStore } from '@/store/user'
import TeamLeaderCockpit from '@/components/cockpit/TeamLeaderCockpit.vue'
import WorkshopManagerCockpit from '@/components/cockpit/WorkshopManagerCockpit.vue'
import PlantDirectorCockpit from '@/components/cockpit/PlantDirectorCockpit.vue'

const userStore = useUserStore()
</script>

<style scoped>
.dashboard-router-wrapper {
  flex: 1;
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
</style>
