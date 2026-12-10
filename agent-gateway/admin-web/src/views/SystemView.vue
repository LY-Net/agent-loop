<script setup lang="ts">
import { Refresh } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { computed, onMounted, ref } from 'vue'

import { adminApi } from '@/api/admin'
import { getApiError } from '@/api/client'
import JsonViewer from '@/components/JsonViewer.vue'
import PageHeader from '@/components/PageHeader.vue'
import type { JsonObject } from '@/types/admin'

const loading = ref(false)
const config = ref<JsonObject>({})
const labels: Record<string, string> = { application: '应用', llm: '大模型', agent: 'Agent 执行', rag: 'RAG 检索', embedding: '向量模型' }
const sections = computed(() => Object.entries(config.value).map(([key, value]) => ({ key, title: labels[key] || key, values: value as JsonObject })))

function display(value: unknown): string {
  if (typeof value === 'boolean') return value ? '已启用' : '未启用'
  if (value === null || value === undefined || value === '') return '—'
  return String(value)
}
async function load() {
  loading.value = true
  try { config.value = await adminApi.systemConfig() }
  catch (error) { ElMessage.error(getApiError(error)) }
  finally { loading.value = false }
}
onMounted(load)
</script>

<template>
  <div v-loading="loading">
    <PageHeader title="系统配置" description="只读展示当前运行参数与能力开关；敏感凭证不会通过此接口返回。"><el-button :icon="Refresh" @click="load">刷新</el-button></PageHeader>
    <el-alert type="success" :closable="false" show-icon title="安全视图" description="API Key、管理令牌和数据库密码只显示是否已配置，不显示任何明文值。" style="margin-bottom:18px" />
    <div class="three-column">
      <section v-for="section in sections" :key="section.key" class="panel">
        <div class="panel__header"><h3>{{ section.title }}</h3><el-tag effect="plain">{{ section.key }}</el-tag></div>
        <div class="panel__body"><div v-for="(value,key) in section.values" :key="key" style="display:flex;justify-content:space-between;gap:18px;padding:11px 0;border-bottom:1px solid #eef1f5"><span class="text-muted">{{ key }}</span><strong style="text-align:right;overflow-wrap:anywhere">{{ display(value) }}</strong></div></div>
      </section>
    </div>
    <section class="panel" style="margin-top:18px"><div class="panel__header"><h3>完整安全配置快照</h3></div><div class="panel__body"><JsonViewer :value="config" /></div></section>
  </div>
</template>
