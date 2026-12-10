<script setup lang="ts">
defineProps<{ value: unknown; maxHeight?: string }>()
</script>

<template>
  <pre class="json-viewer" :style="{ maxHeight: maxHeight || '360px' }">{{ JSON.stringify(value, null, 2) }}</pre>
</template>
