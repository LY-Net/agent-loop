<script setup lang="ts">
import { Plus, Refresh } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, onMounted, reactive, ref, watch } from 'vue'

import { adminApi } from '@/api/admin'
import { getApiError } from '@/api/client'
import JsonViewer from '@/components/JsonViewer.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusTag from '@/components/StatusTag.vue'
import type { EvaluationCase, EvaluationDataset, EvaluationRun, JsonObject } from '@/types/admin'
import { formatDuration, formatPercent, formatTime } from '@/utils/format'

const loading = ref(false)
const datasets = ref<EvaluationDataset[]>([])
const cases = ref<EvaluationCase[]>([])
const runs = ref<EvaluationRun[]>([])
const selectedDataset = ref('')
const selectedRuns = ref<EvaluationRun[]>([])
const activeTab = ref('datasets')
const datasetDialog = ref(false)
const caseDialog = ref(false)
const runDialog = ref(false)
const detailDrawer = ref(false)
const compareDrawer = ref(false)
const runDetail = ref<EvaluationRun>()
const comparison = ref<JsonObject>()
const datasetForm = reactive({ name: '', version: '1.0.0', description: '' })
const caseForm = reactive({ case_key: '', name: '', user_input: '', expected_output: '{\n  "requires_completion": true\n}', tags: '', weight: 1, pass_threshold: 1 })
const runForm = reactive({ name: '', model_name: '', prompt_version: '', cases: '[\n  { "case_id": "", "trace_id": "" }\n]' })
const currentDataset = computed(() => datasets.value.find((item) => item.dataset_id === selectedDataset.value))

async function loadDatasets() {
  datasets.value = await adminApi.datasets()
  if (!selectedDataset.value && datasets.value.length) selectedDataset.value = datasets.value[0].dataset_id
}
async function loadRelated() {
  const [caseRows, runRows] = await Promise.all([
    selectedDataset.value ? adminApi.cases(selectedDataset.value) : Promise.resolve([]),
    adminApi.runs(selectedDataset.value || undefined),
  ])
  cases.value = caseRows
  runs.value = runRows
  selectedRuns.value = []
}
async function load() {
  loading.value = true
  try { await loadDatasets(); await loadRelated() }
  catch (error) { ElMessage.error(getApiError(error)) }
  finally { loading.value = false }
}
watch(selectedDataset, () => { if (!loading.value) loadRelated().catch((error) => ElMessage.error(getApiError(error))) })

async function createDataset() {
  try {
    const created = await adminApi.createDataset({ ...datasetForm, metadata: {} })
    datasetDialog.value = false
    Object.assign(datasetForm, { name: '', version: '1.0.0', description: '' })
    await loadDatasets(); selectedDataset.value = created.dataset_id
    ElMessage.success('数据集已创建')
  } catch (error) { ElMessage.error(getApiError(error)) }
}
async function archiveDataset(row: EvaluationDataset) {
  try {
    await ElMessageBox.confirm(`确认归档数据集“${row.name}”吗？`, '归档确认', { type: 'warning' })
    await adminApi.archiveDataset(row.dataset_id); await loadDatasets(); ElMessage.success('已归档')
  } catch (error) { if (error !== 'cancel') ElMessage.error(getApiError(error)) }
}
async function createCase() {
  try {
    const expected = JSON.parse(caseForm.expected_output) as JsonObject
    await adminApi.createCase(selectedDataset.value, {
      case_key: caseForm.case_key, name: caseForm.name, user_input: caseForm.user_input,
      expected_output: expected, tags: caseForm.tags.split(',').map((item) => item.trim()).filter(Boolean),
      weight: caseForm.weight, pass_threshold: caseForm.pass_threshold,
    })
    caseDialog.value = false
    Object.assign(caseForm, { case_key: '', name: '', user_input: '', expected_output: '{\n  "requires_completion": true\n}', tags: '', weight: 1, pass_threshold: 1 })
    await loadRelated(); ElMessage.success('评测用例已创建')
  } catch (error) { ElMessage.error(error instanceof SyntaxError ? '期望输出不是有效 JSON' : getApiError(error)) }
}
async function createRun() {
  try {
    const caseInputs = JSON.parse(runForm.cases) as unknown[]
    await adminApi.createRun({ dataset_id: selectedDataset.value, name: runForm.name, model_name: runForm.model_name || null, prompt_version: runForm.prompt_version || null, config: {}, require_all_cases: true, cases: caseInputs })
    runDialog.value = false
    await loadRelated(); ElMessage.success('评测运行已创建')
  } catch (error) { ElMessage.error(error instanceof SyntaxError ? '用例观测不是有效 JSON' : getApiError(error)) }
}
async function showRun(row: EvaluationRun) {
  detailDrawer.value = true
  try { runDetail.value = await adminApi.run(row.evaluation_run_id) }
  catch (error) { ElMessage.error(getApiError(error)) }
}
async function compare() {
  if (selectedRuns.value.length !== 2) return ElMessage.warning('请恰好选择 2 个评测运行')
  try { comparison.value = await adminApi.compareRuns(selectedRuns.value.map((item) => item.evaluation_run_id)); compareDrawer.value = true }
  catch (error) { ElMessage.error(getApiError(error)) }
}

onMounted(load)
</script>

<template>
  <div v-loading="loading">
    <PageHeader title="评测中心" description="管理基准数据集、结构化用例，并对比不同模型与提示词版本的效果。">
      <el-button :icon="Refresh" @click="load">刷新</el-button>
      <el-button type="primary" :icon="Plus" @click="datasetDialog = true">新建数据集</el-button>
    </PageHeader>
    <section class="panel">
      <div class="toolbar">
        <span class="text-muted">当前数据集</span>
        <el-select v-model="selectedDataset" filterable placeholder="请选择数据集" style="width:300px"><el-option v-for="item in datasets" :key="item.dataset_id" :label="`${item.name} · ${item.version}`" :value="item.dataset_id"><span>{{ item.name }}</span><span style="float:right;color:#98a2b3">{{ item.version }}</span></el-option></el-select>
        <StatusTag v-if="currentDataset" :status="currentDataset.status" />
        <span v-if="currentDataset" class="text-muted">{{ currentDataset.description }}</span>
      </div>
      <el-tabs v-model="activeTab" style="padding:0 20px">
        <el-tab-pane label="数据集" name="datasets">
          <el-table :data="datasets"><el-table-column prop="name" label="名称" min-width="180" /><el-table-column prop="version" label="版本" width="110" /><el-table-column prop="description" label="描述" min-width="260" show-overflow-tooltip /><el-table-column label="状态" width="110"><template #default="scope"><StatusTag :status="scope.row.status" /></template></el-table-column><el-table-column label="更新时间" width="160"><template #default="scope">{{ formatTime(scope.row.updated_at) }}</template></el-table-column><el-table-column label="操作" width="120"><template #default="scope"><el-button link type="warning" :disabled="scope.row.status === 'archived'" @click="archiveDataset(scope.row)">归档</el-button></template></el-table-column></el-table>
        </el-tab-pane>
        <el-tab-pane :label="`用例（${cases.length}）`" name="cases">
          <div style="text-align:right;margin-bottom:12px"><el-button type="primary" :disabled="!selectedDataset" :icon="Plus" @click="caseDialog = true">新建用例</el-button></div>
          <el-table :data="cases"><el-table-column label="用例" min-width="210"><template #default="scope"><strong>{{ scope.row.name }}</strong><div class="mono text-muted">{{ scope.row.case_key }}</div></template></el-table-column><el-table-column prop="user_input" label="用户输入" min-width="280" show-overflow-tooltip /><el-table-column label="标签" width="200"><template #default="scope"><el-tag v-for="tag in scope.row.tags" :key="tag" size="small" style="margin-right:4px">{{ tag }}</el-tag></template></el-table-column><el-table-column label="阈值" width="100"><template #default="scope">{{ formatPercent(scope.row.pass_threshold) }}</template></el-table-column><el-table-column label="期望输出" width="110"><template #default="scope"><el-popover width="500" trigger="click"><JsonViewer :value="scope.row.expected_output" /><template #reference><el-button link type="primary">查看 JSON</el-button></template></el-popover></template></el-table-column></el-table>
        </el-tab-pane>
        <el-tab-pane :label="`运行（${runs.length}）`" name="runs">
          <div style="display:flex;justify-content:flex-end;gap:10px;margin-bottom:12px"><el-button :disabled="selectedRuns.length !== 2" @click="compare">对比所选（{{ selectedRuns.length }}/2）</el-button><el-button type="primary" :disabled="!cases.length" :icon="Plus" @click="runDialog = true">创建评测运行</el-button></div>
          <el-table :data="runs" @selection-change="selectedRuns = $event"><el-table-column type="selection" width="48" /><el-table-column label="运行" min-width="200"><template #default="scope"><strong>{{ scope.row.name }}</strong><div class="mono text-muted">{{ scope.row.evaluation_run_id.slice(0, 12) }}</div></template></el-table-column><el-table-column label="状态" width="110"><template #default="scope"><StatusTag :status="scope.row.status" /></template></el-table-column><el-table-column prop="model_name" label="模型" min-width="150" /><el-table-column prop="prompt_version" label="Prompt" width="130" /><el-table-column label="通过率" width="110"><template #default="scope">{{ formatPercent(scope.row.metrics.pass_rate as number | undefined) }}</template></el-table-column><el-table-column label="用例" width="100"><template #default="scope">{{ scope.row.passed_cases }}/{{ scope.row.total_cases }}</template></el-table-column><el-table-column label="耗时" width="110"><template #default="scope">{{ formatDuration(scope.row.duration_ms) }}</template></el-table-column><el-table-column label="时间" width="155"><template #default="scope">{{ formatTime(scope.row.created_at) }}</template></el-table-column><el-table-column label="操作" width="80"><template #default="scope"><el-button link type="primary" @click="showRun(scope.row)">详情</el-button></template></el-table-column></el-table>
        </el-tab-pane>
      </el-tabs>
    </section>

    <el-dialog v-model="datasetDialog" title="新建评测数据集" width="520px"><el-form label-position="top"><el-form-item label="名称" required><el-input v-model="datasetForm.name" /></el-form-item><el-form-item label="版本" required><el-input v-model="datasetForm.version" /></el-form-item><el-form-item label="描述"><el-input v-model="datasetForm.description" type="textarea" :rows="3" /></el-form-item></el-form><template #footer><el-button @click="datasetDialog=false">取消</el-button><el-button type="primary" :disabled="!datasetForm.name || !datasetForm.version" @click="createDataset">创建</el-button></template></el-dialog>
    <el-dialog v-model="caseDialog" title="新建评测用例" width="720px"><el-form label-position="top"><div style="display:grid;grid-template-columns:1fr 1fr;gap:12px"><el-form-item label="用例 Key" required><el-input v-model="caseForm.case_key" /></el-form-item><el-form-item label="名称" required><el-input v-model="caseForm.name" /></el-form-item></div><el-form-item label="用户输入" required><el-input v-model="caseForm.user_input" type="textarea" :rows="3" /></el-form-item><el-form-item label="期望输出 JSON" required><el-input v-model="caseForm.expected_output" type="textarea" :rows="8" class="mono" /></el-form-item><el-form-item label="标签（英文逗号分隔）"><el-input v-model="caseForm.tags" /></el-form-item><div style="display:grid;grid-template-columns:1fr 1fr;gap:12px"><el-form-item label="权重"><el-input-number v-model="caseForm.weight" :min="0.1" :max="100" /></el-form-item><el-form-item label="通过阈值"><el-input-number v-model="caseForm.pass_threshold" :min="0" :max="1" :step="0.1" /></el-form-item></div></el-form><template #footer><el-button @click="caseDialog=false">取消</el-button><el-button type="primary" :disabled="!caseForm.case_key || !caseForm.name || !caseForm.user_input" @click="createCase">创建</el-button></template></el-dialog>
    <el-dialog v-model="runDialog" title="创建评测运行" width="720px"><el-alert type="info" :closable="false" title="每个 cases 项必须提供 case_id，并且只提供 trace_id 或 observation 之一。" style="margin-bottom:16px" /><el-form label-position="top"><el-form-item label="运行名称" required><el-input v-model="runForm.name" /></el-form-item><div style="display:grid;grid-template-columns:1fr 1fr;gap:12px"><el-form-item label="模型"><el-input v-model="runForm.model_name" /></el-form-item><el-form-item label="Prompt 版本"><el-input v-model="runForm.prompt_version" /></el-form-item></div><el-form-item label="用例观测 JSON" required><el-input v-model="runForm.cases" type="textarea" :rows="10" class="mono" /></el-form-item></el-form><template #footer><el-button @click="runDialog=false">取消</el-button><el-button type="primary" :disabled="!runForm.name" @click="createRun">运行评测</el-button></template></el-dialog>
    <el-drawer v-model="detailDrawer" title="评测运行详情" size="min(900px, 92vw)"><template v-if="runDetail"><el-descriptions :column="3" border class="drawer-section"><el-descriptions-item label="名称">{{ runDetail.name }}</el-descriptions-item><el-descriptions-item label="状态"><StatusTag :status="runDetail.status" /></el-descriptions-item><el-descriptions-item label="通过">{{ runDetail.passed_cases }}/{{ runDetail.total_cases }}</el-descriptions-item></el-descriptions><div class="drawer-section"><h3>汇总指标</h3><JsonViewer :value="runDetail.metrics" /></div><div class="drawer-section"><h3>逐用例结果</h3><el-table :data="runDetail.results"><el-table-column prop="result_id" label="Result ID" min-width="220" /><el-table-column label="通过" width="90"><template #default="scope"><StatusTag :status="scope.row.passed ? 'success' : 'failed'" /></template></el-table-column><el-table-column prop="score" label="得分" width="90" /><el-table-column label="详情" width="100"><template #default="scope"><el-popover width="600" trigger="click"><JsonViewer :value="scope.row" /><template #reference><el-button link>查看</el-button></template></el-popover></template></el-table-column></el-table></div></template></el-drawer>
    <el-drawer v-model="compareDrawer" title="评测运行对比" size="min(820px, 92vw)"><el-alert type="info" :closable="false" title="第一条运行作为基线，delta_from_baseline 展示其他运行相对变化。" style="margin-bottom:16px" /><JsonViewer :value="comparison" max-height="calc(100vh - 180px)" /></el-drawer>
  </div>
</template>
