<script setup lang="ts">
defineProps<{ label: string; value: string | number; hint?: string; tone?: 'blue' | 'green' | 'purple' | 'orange' }>()
</script>

<template>
  <div class="metric-card" :class="`metric-card--${tone || 'blue'}`">
    <span>{{ label }}</span>
    <strong>{{ value }}</strong>
    <small v-if="hint">{{ hint }}</small>
  </div>
</template>
