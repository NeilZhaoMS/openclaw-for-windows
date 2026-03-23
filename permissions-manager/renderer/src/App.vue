<template>
  <div class="app-root">
    <PermissionsView />
  </div>
</template>

<script setup lang="ts">
import PermissionsView from "./views/PermissionsView.vue";
</script>

<style scoped>
.app-root {
  height: 100%;
  overflow: auto;
}
</style>
