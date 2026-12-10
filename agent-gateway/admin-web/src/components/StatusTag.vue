<script setup lang="ts">
import type { TagProps } from 'element-plus'

const props = defineProps<{ status?: string | null }>()
const map: Record<string, TagProps['type']> = {
  success: 'success', completed: 'success', connected: 'success', active: 'success', ready: 'success',
  failed: 'danger', error: 'danger', deleted: 'danger',
  running: 'primary', pending: 'warning', unavailable: 'warning',
  disabled: 'info', disconnected: 'info', archived: 'info',
}
</script>

<template>
  <el-tag :type="map[props.status || ''] || 'info'" effect="light" round>{{ props.status || 'unknown' }}</el-tag>
</template>
