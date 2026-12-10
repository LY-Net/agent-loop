<script setup lang="ts">
import { Delete, Plus, Refresh, Search } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { onMounted, reactive, ref } from 'vue'

import { adminApi } from '@/api/admin'
import { getApiError } from '@/api/client'
import PageHeader from '@/components/PageHeader.vue'
import StatusTag from '@/components/StatusTag.vue'
import type { JsonObject, RagDocument, RagSearchResult } from '@/types/admin'
import { formatTime } from '@/utils/format'

const loading = ref(false)
const rows = ref<RagDocument[]>([])
const total = ref(0)
const ingestDialog = ref(false)
const searchDrawer = ref(false)
const searchLoading = ref(false)
const results = ref<RagSearchResult[]>([])
const filters = reactive({ query: '', status: '', page: 1, limit: 20 })
const form = reactive({ document_id: '', title: '', source: '', content: '', metadata: '{}', chunk_size: 800, chunk_overlap: 120 })
const searchForm = reactive({ query: '', top_k: 5 })

async function load() {
  loading.value = true
  try {
    const data = await adminApi.ragDocuments({ query: filters.query || undefined, status: filters.status || undefined, limit: filters.limit, offset: (filters.page - 1) * filters.limit })
    rows.value = data.items; total.value = data.total
  } catch (error) { ElMessage.error(getApiError(error)) }
  finally { loading.value = false }
}
function searchList() { filters.page = 1; load() }
async function ingest() {
  try {
    const metadata = JSON.parse(form.metadata) as JsonObject
    const result = await adminApi.ingestRag({ document_id: form.document_id, title: form.title, source: form.source, content: form.content, metadata, chunk_size: form.chunk_size, chunk_overlap: form.chunk_overlap })
    ingestDialog.value = false
    Object.assign(form, { document_id: '', title: '', source: '', content: '', metadata: '{}', chunk_size: 800, chunk_overlap: 120 })
    await load(); ElMessage.success(`入库完成，共生成 ${result.chunk_count} 个分块`)
  } catch (error) { ElMessage.error(error instanceof SyntaxError ? '元数据不是有效 JSON' : getApiError(error)) }
}
async function remove(row: RagDocument) {
  try {
    await ElMessageBox.confirm(`确认删除文档“${row.title}”及其全部分块吗？`, '删除确认', { type: 'warning' })
    await adminApi.deleteRag(row.document_id); await load(); ElMessage.success('文档已删除')
  } catch (error) { if (error !== 'cancel') ElMessage.error(getApiError(error)) }
}
async function runSearch() {
  if (!searchForm.query.trim()) return ElMessage.warning('请输入检索问题')
  searchLoading.value = true
  try { results.value = (await adminApi.searchRag(searchForm.query, searchForm.top_k)).results }
  catch (error) { ElMessage.error(getApiError(error)) }
  finally { searchLoading.value = false }
}

onMounted(load)
</script>

<template>
  <div>
    <PageHeader title="知识库" description="维护 RAG 文档与分块，并直接验证向量和关键词混合检索结果。">
      <el-button :icon="Search" @click="searchDrawer=true">检索测试</el-button><el-button :icon="Refresh" @click="load">刷新</el-button><el-button type="primary" :icon="Plus" @click="ingestDialog=true">文档入库</el-button>
    </PageHeader>
    <section class="panel">
      <div class="toolbar"><el-input v-model="filters.query" clearable placeholder="搜索标题、来源或文档 ID" style="width:280px" :prefix-icon="Search" @keyup.enter="searchList" /><el-select v-model="filters.status" clearable placeholder="状态" style="width:130px"><el-option label="ready" value="ready" /><el-option label="processing" value="processing" /><el-option label="failed" value="failed" /></el-select><el-button type="primary" @click="searchList">查询</el-button></div>
      <el-table v-loading="loading" :data="rows">
        <el-table-column label="文档" min-width="280"><template #default="scope"><strong>{{ scope.row.title }}</strong><div class="mono text-muted">{{ scope.row.document_id }}</div></template></el-table-column>
        <el-table-column prop="source" label="来源" min-width="200" show-overflow-tooltip />
        <el-table-column label="状态" width="110"><template #default="scope"><StatusTag :status="scope.row.status" /></template></el-table-column>
        <el-table-column prop="chunk_count" label="分块" width="90" />
        <el-table-column label="元数据" width="110"><template #default="scope"><el-popover width="480" trigger="click"><pre class="json-viewer">{{ JSON.stringify(scope.row.metadata, null, 2) }}</pre><template #reference><el-button link type="primary">查看</el-button></template></el-popover></template></el-table-column>
        <el-table-column label="更新时间" width="155"><template #default="scope">{{ formatTime(scope.row.updated_at) }}</template></el-table-column>
        <el-table-column label="操作" width="90"><template #default="scope"><el-button link type="danger" :icon="Delete" @click="remove(scope.row)">删除</el-button></template></el-table-column>
      </el-table>
      <div class="pagination-row"><el-pagination v-model:current-page="filters.page" v-model:page-size="filters.limit" :total="total" :page-sizes="[10,20,50,100]" layout="total, sizes, prev, pager, next" @change="load" /></div>
    </section>

    <el-dialog v-model="ingestDialog" title="RAG 文档入库" width="760px"><el-form label-position="top"><div style="display:grid;grid-template-columns:1fr 1fr;gap:12px"><el-form-item label="文档 ID" required><el-input v-model="form.document_id" /></el-form-item><el-form-item label="标题" required><el-input v-model="form.title" /></el-form-item></div><el-form-item label="来源"><el-input v-model="form.source" placeholder="URL、文件名或业务来源" /></el-form-item><el-form-item label="正文" required><el-input v-model="form.content" type="textarea" :rows="10" /></el-form-item><el-form-item label="元数据 JSON"><el-input v-model="form.metadata" type="textarea" :rows="3" class="mono" /></el-form-item><div style="display:grid;grid-template-columns:1fr 1fr;gap:12px"><el-form-item label="分块大小"><el-input-number v-model="form.chunk_size" :min="100" :max="4000" /></el-form-item><el-form-item label="重叠字符"><el-input-number v-model="form.chunk_overlap" :min="0" :max="1000" /></el-form-item></div></el-form><template #footer><el-button @click="ingestDialog=false">取消</el-button><el-button type="primary" :disabled="!form.document_id || !form.title || !form.content" @click="ingest">开始入库</el-button></template></el-dialog>
    <el-drawer v-model="searchDrawer" title="RAG 混合检索测试" size="min(780px, 92vw)"><div style="display:flex;gap:10px"><el-input v-model="searchForm.query" type="textarea" :rows="2" placeholder="输入要检索的问题" /><el-input-number v-model="searchForm.top_k" :min="1" :max="100" style="width:120px" /></div><el-button type="primary" :icon="Search" :loading="searchLoading" style="margin:12px 0 20px" @click="runSearch">执行检索</el-button><div class="stack"><article v-for="(item,index) in results" :key="`${item.document_id}:${item.chunk_index}`" class="panel" style="padding:18px"><div style="display:flex;justify-content:space-between;gap:12px"><strong>#{{ index+1 }} {{ item.title }}</strong><el-tag effect="plain">RRF {{ item.rrf_score?.toFixed(4) ?? '—' }}</el-tag></div><div class="text-muted" style="font-size:12px;margin:7px 0">{{ item.document_id }} · chunk {{ item.chunk_index }} · {{ item.matched_by.join(' + ') }}</div><p style="line-height:1.75;white-space:pre-wrap;margin-bottom:0">{{ item.content }}</p></article><el-empty v-if="!results.length" description="输入问题后执行检索" /></div></el-drawer>
  </div>
</template>
