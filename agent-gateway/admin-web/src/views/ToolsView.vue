<script setup lang="ts">
import { Connection, Plus, Refresh, Search } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { onMounted, reactive, ref } from 'vue'

import { adminApi } from '@/api/admin'
import { getApiError } from '@/api/client'
import JsonViewer from '@/components/JsonViewer.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusTag from '@/components/StatusTag.vue'
import type { AdminTool, JsonObject, ToolServer } from '@/types/admin'
import { formatTime } from '@/utils/format'

const loading = ref(false)
const actionId = ref('')
const servers = ref<ToolServer[]>([])
const tools = ref<AdminTool[]>([])
const total = ref(0)
const serverDialog = ref(false)
const discoveryDrawer = ref(false)
const discoveryResult = ref<JsonObject>()
const filters = reactive({ query: '', status: '', provider_type: '', server_id: '', page: 1, limit: 20 })
const serverForm = reactive({ name: '', provider_type: 'mcp', server_url: '', description: '', authentication_ref: '' })
const discovery = reactive({ query: '', capabilities: '', keywords: '', provider_types: [] as string[], top_k: 10 })

async function load() {
  loading.value = true
  try {
    const [serverRows, toolPage] = await Promise.all([
      adminApi.servers(),
      adminApi.tools({ query: filters.query || undefined, status: filters.status || undefined, provider_type: filters.provider_type || undefined, server_id: filters.server_id || undefined, limit: filters.limit, offset: (filters.page - 1) * filters.limit }),
    ])
    servers.value = serverRows
    tools.value = toolPage.items
    total.value = toolPage.total
  } catch (error) { ElMessage.error(getApiError(error)) }
  finally { loading.value = false }
}
function search() { filters.page = 1; load() }
async function createServer() {
  try {
    await adminApi.createServer({
      name: serverForm.name, provider_type: serverForm.provider_type,
      server_url: serverForm.server_url || null, description: serverForm.description,
      authentication_ref: serverForm.authentication_ref || null, connection_config: {},
    })
    serverDialog.value = false
    Object.assign(serverForm, { name: '', provider_type: 'mcp', server_url: '', description: '', authentication_ref: '' })
    await load(); ElMessage.success('工具服务已注册')
  } catch (error) { ElMessage.error(getApiError(error)) }
}
async function runServerAction(server: ToolServer, action: 'connect' | 'sync' | 'disconnect') {
  actionId.value = `${server.server_id}:${action}`
  try { await adminApi.serverAction(server.server_id, action); await load(); ElMessage.success(`${server.name} 操作完成`) }
  catch (error) { ElMessage.error(getApiError(error)) }
  finally { actionId.value = '' }
}
async function toggleTool(row: AdminTool) {
  const status = row.status === 'active' ? 'disabled' : 'active'
  try { await adminApi.setToolStatus(row.tool_id, status); row.status = status; ElMessage.success(`工具已${status === 'active' ? '启用' : '禁用'}`) }
  catch (error) { ElMessage.error(getApiError(error)) }
}
async function discoverTools() {
  if (!discovery.query.trim()) return ElMessage.warning('请输入自然语言需求')
  try {
    discoveryResult.value = await adminApi.discoverTools({
      query: discovery.query,
      capabilities: discovery.capabilities.split(',').map((item) => item.trim()).filter(Boolean),
      keywords: discovery.keywords.split(',').map((item) => item.trim()).filter(Boolean),
      provider_types: discovery.provider_types,
      top_k: discovery.top_k,
    })
  } catch (error) { ElMessage.error(getApiError(error)) }
}

onMounted(load)
</script>

<template>
  <div>
    <PageHeader title="工具管理" description="管理 MCP / Remote 服务、同步工具目录，并验证 Agent 的工具发现效果。">
      <el-button :icon="Connection" @click="discoveryDrawer=true">发现测试</el-button>
      <el-button :icon="Refresh" @click="load">刷新</el-button>
      <el-button type="primary" :icon="Plus" @click="serverDialog=true">注册服务</el-button>
    </PageHeader>

    <div class="three-column">
      <section v-for="server in servers" :key="server.server_id" class="panel" style="padding:20px">
        <div style="display:flex;justify-content:space-between;gap:12px"><div><strong>{{ server.name }}</strong><div class="text-muted" style="font-size:12px;margin-top:5px">{{ server.provider_type.toUpperCase() }}</div></div><StatusTag :status="server.status" /></div>
        <p class="text-muted" style="font-size:13px;min-height:36px">{{ server.description || '暂无描述' }}</p>
        <div class="mono truncate" :title="server.server_url || ''">{{ server.server_url || '内置服务' }}</div>
        <div style="display:flex;gap:6px;margin-top:18px"><el-button size="small" :loading="actionId === `${server.server_id}:connect`" @click="runServerAction(server,'connect')">连接</el-button><el-button size="small" :loading="actionId === `${server.server_id}:sync`" @click="runServerAction(server,'sync')">同步</el-button><el-button size="small" type="danger" plain :loading="actionId === `${server.server_id}:disconnect`" @click="runServerAction(server,'disconnect')">断开</el-button></div>
      </section>
      <section v-if="!servers.length" class="panel empty-state">尚未注册工具服务</section>
    </div>

    <section class="panel" style="margin-top:18px">
      <div class="toolbar">
        <el-input v-model="filters.query" clearable placeholder="搜索工具名称或描述" style="width:230px" :prefix-icon="Search" @keyup.enter="search" />
        <el-select v-model="filters.status" clearable placeholder="状态" style="width:130px"><el-option label="active" value="active" /><el-option label="disabled" value="disabled" /><el-option label="unavailable" value="unavailable" /><el-option label="deleted" value="deleted" /></el-select>
        <el-select v-model="filters.provider_type" clearable placeholder="来源" style="width:130px"><el-option label="builtin" value="builtin" /><el-option label="mcp" value="mcp" /><el-option label="remote" value="remote" /></el-select>
        <el-select v-model="filters.server_id" clearable placeholder="工具服务" style="width:190px"><el-option v-for="server in servers" :key="server.server_id" :label="server.name" :value="server.server_id" /></el-select>
        <el-button type="primary" @click="search">查询</el-button>
      </div>
      <el-table v-loading="loading" :data="tools">
        <el-table-column label="工具" min-width="240"><template #default="scope"><strong>{{ scope.row.name }}</strong><div class="text-muted truncate">{{ scope.row.description || '暂无描述' }}</div></template></el-table-column>
        <el-table-column prop="provider_type" label="来源" width="100" />
        <el-table-column label="能力标签" min-width="220"><template #default="scope"><el-tag v-for="tag in scope.row.capabilities.slice(0,3)" :key="tag" size="small" effect="plain" style="margin-right:4px">{{ tag }}</el-tag><span v-if="scope.row.capabilities.length > 3" class="text-muted">+{{ scope.row.capabilities.length-3 }}</span></template></el-table-column>
        <el-table-column label="状态" width="110"><template #default="scope"><StatusTag :status="scope.row.status" /></template></el-table-column>
        <el-table-column prop="schema_version" label="Schema" width="100" />
        <el-table-column label="更新时间" width="155"><template #default="scope">{{ formatTime(scope.row.updated_at) }}</template></el-table-column>
        <el-table-column label="操作" width="100"><template #default="scope"><el-switch :model-value="scope.row.status === 'active'" :disabled="!['active','disabled'].includes(scope.row.status)" @change="toggleTool(scope.row)" /></template></el-table-column>
      </el-table>
      <div class="pagination-row"><el-pagination v-model:current-page="filters.page" v-model:page-size="filters.limit" :total="total" :page-sizes="[10,20,50,100]" layout="total, sizes, prev, pager, next" @change="load" /></div>
    </section>

    <el-dialog v-model="serverDialog" title="注册工具服务" width="600px"><el-form label-position="top"><el-form-item label="服务名称" required><el-input v-model="serverForm.name" /></el-form-item><el-form-item label="Provider 类型" required><el-radio-group v-model="serverForm.provider_type"><el-radio-button value="mcp">MCP</el-radio-button><el-radio-button value="remote">Remote</el-radio-button><el-radio-button value="builtin">Builtin</el-radio-button></el-radio-group></el-form-item><el-form-item label="服务地址"><el-input v-model="serverForm.server_url" placeholder="https://..." /></el-form-item><el-form-item label="认证引用"><el-input v-model="serverForm.authentication_ref" placeholder="仅保存凭证引用，不保存明文令牌" /></el-form-item><el-form-item label="描述"><el-input v-model="serverForm.description" type="textarea" :rows="3" /></el-form-item></el-form><template #footer><el-button @click="serverDialog=false">取消</el-button><el-button type="primary" :disabled="!serverForm.name" @click="createServer">注册</el-button></template></el-dialog>
    <el-drawer v-model="discoveryDrawer" title="工具发现测试" size="min(720px, 92vw)"><el-form label-position="top"><el-form-item label="自然语言需求" required><el-input v-model="discovery.query" type="textarea" :rows="3" placeholder="例如：查询本周销售额并生成图表" /></el-form-item><div style="display:grid;grid-template-columns:1fr 1fr;gap:12px"><el-form-item label="能力标签（逗号分隔）"><el-input v-model="discovery.capabilities" /></el-form-item><el-form-item label="关键词（逗号分隔）"><el-input v-model="discovery.keywords" /></el-form-item></div><el-form-item label="来源"><el-checkbox-group v-model="discovery.provider_types"><el-checkbox value="builtin">Builtin</el-checkbox><el-checkbox value="mcp">MCP</el-checkbox><el-checkbox value="remote">Remote</el-checkbox></el-checkbox-group></el-form-item><el-form-item label="返回数量"><el-input-number v-model="discovery.top_k" :min="1" :max="100" /></el-form-item><el-button type="primary" :icon="Search" @click="discoverTools">执行发现</el-button></el-form><div v-if="discoveryResult" class="drawer-section" style="margin-top:24px"><h3>发现结果</h3><JsonViewer :value="discoveryResult" max-height="calc(100vh - 430px)" /></div></el-drawer>
  </div>
</template>
