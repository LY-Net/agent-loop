<script setup lang="ts">
import { Refresh } from '@element-plus/icons-vue'
import type { EChartsOption } from 'echarts'
import { ElMessage } from 'element-plus'
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { adminApi } from '@/api/admin'
import BaseChart from '@/components/BaseChart.vue'
import MetricCard from '@/components/MetricCard.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusTag from '@/components/StatusTag.vue'
import type { DashboardData } from '@/types/admin'
import { compactNumber, formatDuration, formatPercent, formatTime } from '@/utils/format'

const router = useRouter()
const loading = ref(false)
const hours = ref(168)
const data = ref<DashboardData>()

const trendOption = computed<EChartsOption>(() => ({
  tooltip: { trigger: 'axis' },
  legend: { top: 0, right: 0, data: ['总请求', '成功', '失败'] },
  grid: { top: 50, left: 15, right: 15, bottom: 8, containLabel: true },
  xAxis: { type: 'category', data: data.value?.trace_trend.map((item) => item.date.slice(5)) || [], axisLine: { lineStyle: { color: '#e7eaf0' } }, axisTick: { show: false } },
  yAxis: { type: 'value', minInterval: 1, splitLine: { lineStyle: { color: '#eef1f6' } } },
  series: [
    { name: '总请求', type: 'line', smooth: true, symbol: 'none', lineStyle: { width: 3, color: '#446cf4' }, areaStyle: { color: '#446cf420' }, data: data.value?.trace_trend.map((item) => item.total) || [] },
    { name: '成功', type: 'line', smooth: true, symbol: 'none', lineStyle: { width: 2, color: '#24ad80' }, data: data.value?.trace_trend.map((item) => item.successful) || [] },
    { name: '失败', type: 'line', smooth: true, symbol: 'none', lineStyle: { width: 2, color: '#ed6671' }, data: data.value?.trace_trend.map((item) => item.failed) || [] },
  ],
}))

const statusOption = computed<EChartsOption>(() => ({
  tooltip: { trigger: 'item' },
  legend: { bottom: 0, icon: 'circle' },
  series: [{
    type: 'pie', radius: ['52%', '73%'], center: ['50%', '43%'], label: { show: false },
    itemStyle: { borderColor: '#fff', borderWidth: 3, borderRadius: 5 },
    data: Object.entries(data.value?.trace_status || {}).map(([name, value]) => ({ name, value })),
    color: ['#3fb68b', '#e75e6b', '#efad45', '#667eea', '#9aa4b7'],
  }],
}))

async function load() {
  loading.value = true
  try { data.value = await adminApi.dashboard(hours.value) }
  catch (error) { ElMessage.error(error instanceof Error ? error.message : '加载总览失败') }
  finally { loading.value = false }
}

onMounted(load)
</script>

<template>
  <div v-loading="loading">
    <PageHeader title="运行总览" description="聚合 Agent 执行质量、资源状态与评测表现。">
      <el-select v-model="hours" style="width: 130px" @change="load"><el-option label="最近 24 小时" :value="24" /><el-option label="最近 7 天" :value="168" /><el-option label="最近 30 天" :value="720" /></el-select>
      <el-button :icon="Refresh" @click="load">刷新</el-button>
    </PageHeader>

    <div v-if="data" class="metrics-grid">
      <MetricCard label="Agent 请求" :value="compactNumber(data.summary.trace_count)" :hint="`${data.summary.successful_traces} 次成功`" tone="blue" />
      <MetricCard label="执行成功率" :value="formatPercent(data.summary.success_rate)" :hint="`${data.summary.failed_traces} 次失败`" tone="green" />
      <MetricCard label="平均耗时" :value="formatDuration(data.summary.average_duration_ms)" hint="端到端执行耗时" tone="orange" />
      <MetricCard label="LLM Token" :value="compactNumber(data.summary.total_tokens)" hint="观测窗口内累计" tone="purple" />
      <MetricCard label="活跃工具" :value="data.summary.active_tool_count" :hint="`${data.summary.tool_server_count} 个工具服务`" tone="green" />
      <MetricCard label="RAG 文档" :value="data.summary.rag_document_count" :hint="`${data.summary.rag_chunk_count} 个分块`" tone="blue" />
      <MetricCard label="评测运行" :value="data.summary.evaluation_run_count" :hint="`通过率 ${formatPercent(data.summary.evaluation_pass_rate)}`" tone="purple" />
      <MetricCard label="异常请求" :value="data.summary.failed_traces" hint="建议从 Trace 定位" tone="orange" />
    </div>

    <div v-if="data" class="two-column">
      <section class="panel"><div class="panel__header"><h3>执行趋势</h3><span class="text-muted">{{ data.period.hours }} 小时</span></div><div class="panel__body"><BaseChart :option="trendOption" /></div></section>
      <section class="panel"><div class="panel__header"><h3>Trace 状态分布</h3></div><div class="panel__body"><BaseChart :option="statusOption" /></div></section>
    </div>

    <div v-if="data" class="two-column">
      <section class="panel">
        <div class="panel__header"><h3>最近执行</h3><el-button link type="primary" @click="router.push('/traces')">查看全部</el-button></div>
        <el-table :data="data.recent_traces" style="width:100%">
          <el-table-column label="消息" min-width="240"><template #default="scope"><div class="truncate">{{ scope.row.message || '—' }}</div><span class="mono text-muted">{{ scope.row.trace_id.slice(0, 8) }}</span></template></el-table-column>
          <el-table-column label="状态" width="110"><template #default="scope"><StatusTag :status="scope.row.status" /></template></el-table-column>
          <el-table-column label="耗时" width="100"><template #default="scope">{{ formatDuration(scope.row.duration_ms) }}</template></el-table-column>
          <el-table-column label="时间" width="150"><template #default="scope">{{ formatTime(scope.row.started_at) }}</template></el-table-column>
        </el-table>
      </section>
      <section class="panel">
        <div class="panel__header"><h3>最近评测</h3><el-button link type="primary" @click="router.push('/evaluations')">进入评测中心</el-button></div>
        <div class="panel__body stack">
          <div v-for="run in data.latest_evaluation_runs" :key="run.evaluation_run_id" style="display:flex;justify-content:space-between;gap:16px;border-bottom:1px solid #eef1f5;padding:10px 0">
            <div class="truncate"><strong>{{ run.name }}</strong><div class="text-muted" style="font-size:12px;margin-top:5px">{{ run.model_name || '未标注模型' }} · {{ formatTime(run.created_at) }}</div></div>
            <el-tag effect="plain">{{ formatPercent(run.pass_rate) }}</el-tag>
          </div>
          <el-empty v-if="!data.latest_evaluation_runs.length" description="暂无评测运行" :image-size="70" />
        </div>
      </section>
    </div>
  </div>
</template>
