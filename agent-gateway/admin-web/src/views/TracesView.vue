<script setup lang="ts">
import { Refresh, Search } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'

import { adminApi } from '@/api/admin'
import { getApiError } from '@/api/client'
import JsonViewer from '@/components/JsonViewer.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusTag from '@/components/StatusTag.vue'
import type { TraceDetail, TraceListItem } from '@/types/admin'
import { formatDuration, formatTime } from '@/utils/format'

const loading = ref(false)
const route = useRoute()
const detailLoading = ref(false)
const drawer = ref(false)
const rows = ref<TraceListItem[]>([])
const total = ref(0)
const detail = ref<TraceDetail>()
const timeRange = ref<[Date, Date]>()
const filters = reactive({ query: '', status: '', user_id: '', session_id: '', page: 1, limit: 20 })

async function load() {
  loading.value = true
  try {
    const data = await adminApi.traces({
      query: filters.query || undefined,
      status: filters.status || undefined,
      user_id: filters.user_id || undefined,
      session_id: filters.session_id || undefined,
      started_from: timeRange.value?.[0]?.toISOString(),
      started_to: timeRange.value?.[1]?.toISOString(),
      limit: filters.limit,
      offset: (filters.page - 1) * filters.limit,
    })
    rows.value = data.items
    total.value = data.total
  } catch (error) { ElMessage.error(getApiError(error)) }
  finally { loading.value = false }
}

function search() { filters.page = 1; load() }
function reset() {
  Object.assign(filters, { query: '', status: '', user_id: '', session_id: '', page: 1 })
  timeRange.value = undefined
  load()
}
async function openDetail(row: TraceListItem) {
  await openTrace(row.trace_id)
}
async function openTrace(traceId: string) {
  drawer.value = true
  detailLoading.value = true
  detail.value = undefined
  try { detail.value = await adminApi.trace(traceId) }
  catch (error) { ElMessage.error(getApiError(error)) }
  finally { detailLoading.value = false }
}

onMounted(async () => {
  await load()
  const traceId = route.query.trace_id
  if (typeof traceId === 'string' && traceId) await openTrace(traceId)
})
</script>

<template>
  <div>
    <PageHeader title="链路追踪" description="检索 Agent 请求并下钻查看 Run、Span、事件与完整输入输出。">
      <el-button :icon="Refresh" @click="load">刷新</el-button>
    </PageHeader>
    <section class="panel">
      <div class="toolbar">
        <el-input v-model="filters.query" clearable placeholder="搜索用户消息" style="width:220px" :prefix-icon="Search" @keyup.enter="search" />
        <el-select v-model="filters.status" clearable placeholder="执行状态" style="width:130px"><el-option label="success" value="success" /><el-option label="failed" value="failed" /><el-option label="running" value="running" /></el-select>
        <el-input v-model="filters.user_id" clearable placeholder="用户 ID" style="width:150px" />
        <el-input v-model="filters.session_id" clearable placeholder="会话 ID" style="width:150px" />
        <el-date-picker v-model="timeRange" type="datetimerange" range-separator="至" start-placeholder="开始时间" end-placeholder="结束时间" style="width:350px" />
        <el-button type="primary" @click="search">查询</el-button><el-button @click="reset">重置</el-button>
      </div>
      <el-table v-loading="loading" :data="rows" row-key="trace_id" @row-dblclick="openDetail">
        <el-table-column label="Trace / 消息" min-width="280"><template #default="scope"><div class="truncate" style="font-weight:600">{{ scope.row.message || '（空消息）' }}</div><span class="mono text-muted">{{ scope.row.trace_id }}</span></template></el-table-column>
        <el-table-column prop="intent" label="意图" min-width="150" show-overflow-tooltip />
        <el-table-column label="状态" width="110"><template #default="scope"><StatusTag :status="scope.row.status" /></template></el-table-column>
        <el-table-column prop="execution_status" label="执行结果" width="120" />
        <el-table-column label="用户 / 会话" min-width="170"><template #default="scope"><div>{{ scope.row.user_id }}</div><span class="text-muted mono">{{ scope.row.session_id }}</span></template></el-table-column>
        <el-table-column label="耗时" width="100"><template #default="scope">{{ formatDuration(scope.row.duration_ms) }}</template></el-table-column>
        <el-table-column label="开始时间" width="155"><template #default="scope">{{ formatTime(scope.row.started_at) }}</template></el-table-column>
        <el-table-column label="操作" fixed="right" width="90"><template #default="scope"><el-button link type="primary" @click="openDetail(scope.row)">详情</el-button></template></el-table-column>
      </el-table>
      <div class="pagination-row"><el-pagination v-model:current-page="filters.page" v-model:page-size="filters.limit" :total="total" :page-sizes="[10,20,50,100]" layout="total, sizes, prev, pager, next" @change="load" /></div>
    </section>

    <el-drawer v-model="drawer" title="Trace 执行详情" size="min(920px, 92vw)">
      <div v-loading="detailLoading">
        <template v-if="detail">
          <el-descriptions :column="3" border class="drawer-section">
            <el-descriptions-item label="Trace ID" :span="2"><span class="mono">{{ detail.trace.trace_id }}</span></el-descriptions-item>
            <el-descriptions-item label="状态"><StatusTag :status="detail.trace.status" /></el-descriptions-item>
            <el-descriptions-item label="耗时">{{ formatDuration(detail.trace.duration_ms as number | null) }}</el-descriptions-item>
            <el-descriptions-item label="Run 数">{{ detail.runs.length }}</el-descriptions-item>
            <el-descriptions-item label="Span 数">{{ detail.spans.length }}</el-descriptions-item>
          </el-descriptions>
          <div class="drawer-section"><h3>执行跨度</h3><el-timeline>
            <el-timeline-item v-for="span in detail.spans" :key="span.span_id" :type="span.status === 'success' ? 'success' : span.status === 'failed' ? 'danger' : 'primary'" :timestamp="`${span.span_type} · ${formatDuration(span.duration_ms as number | null)}`">
              <div style="display:flex;align-items:center;gap:10px"><strong>{{ span.span_name }}</strong><StatusTag :status="span.status" /></div>
              <el-collapse style="margin-top:8px"><el-collapse-item title="输入 / 输出"><JsonViewer :value="span" /></el-collapse-item></el-collapse>
            </el-timeline-item>
          </el-timeline></div>
          <div class="drawer-section"><h3>事件（{{ detail.events.length }}）</h3><el-table :data="detail.events" max-height="300"><el-table-column prop="event_type" label="事件" width="200" /><el-table-column label="时间" width="160"><template #default="scope">{{ formatTime(scope.row.created_at) }}</template></el-table-column><el-table-column label="数据"><template #default="scope"><JsonViewer :value="scope.row" max-height="150px" /></template></el-table-column></el-table></div>
          <div class="drawer-section"><h3>原始 Trace 数据</h3><JsonViewer :value="detail.trace" /></div>
        </template>
      </div>
    </el-drawer>
  </div>
</template>
