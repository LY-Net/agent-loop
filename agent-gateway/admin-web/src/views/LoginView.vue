<script setup lang="ts">
import { Lock, Right } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { auth } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const token = ref('')
const loading = ref(false)

async function submit() {
  if (!token.value.trim()) return ElMessage.warning('请输入管理令牌')
  loading.value = true
  try {
    if (!await auth.login(token.value)) return ElMessage.error('令牌无效或服务不可用')
    ElMessage.success('身份验证成功')
    await router.replace(String(route.query.redirect || '/dashboard'))
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  if (await auth.initialize()) router.replace('/dashboard')
})
</script>

<template>
  <div class="login-page">
    <section class="login-visual">
      <div class="brand__mark">AG</div>
      <h1>看见每一次<br>Agent 决策。</h1>
      <p>统一观测执行链路、评测质量、工具状态与知识库运行情况，让 Agent 系统从黑盒变成可运营的基础设施。</p>
    </section>
    <section class="login-card-wrap">
      <div class="login-card">
        <span class="eyebrow">SECURE CONSOLE</span>
        <h2>欢迎回来</h2>
        <p>输入后端配置的 ADMIN_API_TOKEN 进入管理后台。</p>
        <el-form @submit.prevent="submit">
          <el-form-item>
            <el-input v-model="token" size="large" type="password" show-password :prefix-icon="Lock" placeholder="管理令牌" @keyup.enter="submit" />
          </el-form-item>
          <el-button type="primary" size="large" :icon="Right" :loading="loading" @click="submit">进入控制台</el-button>
        </el-form>
        <p style="margin-top: 22px; font-size: 12px">令牌仅保存在当前浏览器会话中。</p>
      </div>
    </section>
  </div>
</template>
