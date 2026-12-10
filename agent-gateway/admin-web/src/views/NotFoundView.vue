<script setup lang="ts">
import { useRouter } from 'vue-router'
const router = useRouter()
</script>
<template><div style="min-height:100vh;display:grid;place-items:center;text-align:center"><div><h1 style="font-size:72px;margin:0">404</h1><p class="text-muted">页面不存在或已被移动</p><el-button type="primary" @click="router.push('/')">返回控制台</el-button></div></div></template>
