import { api } from './client'
import type {
  AgentChatResponse,
  AdminSession,
  AdminTool,
  DashboardData,
  EvaluationCase,
  EvaluationDataset,
  EvaluationRun,
  JsonObject,
  PageResponse,
  RagDocument,
  RagSearchResult,
  ToolServer,
  TraceDetail,
  TraceListItem,
} from '@/types/admin'

export const adminApi = {
  session: () => api.get<AdminSession>('/admin/session').then(({ data }) => data),
  chatWithAgent: (payload: { session_id: string | null; message: string; metadata?: JsonObject }) => api.post<AgentChatResponse>(
    '/admin/agent/chat',
    payload,
    { timeout: 180_000 },
  ).then(({ data }) => data),
  dashboard: (hours = 168) => api.get<DashboardData>('/admin/dashboard', { params: { hours } }).then(({ data }) => data),
  systemConfig: () => api.get<JsonObject>('/admin/system/config').then(({ data }) => data),

  traces: (params: JsonObject) => api.get<PageResponse<TraceListItem>>('/traces', { params }).then(({ data }) => data),
  trace: (id: string) => api.get<TraceDetail>(`/traces/${id}`).then(({ data }) => data),

  datasets: () => api.get<EvaluationDataset[]>('/evaluations/datasets').then(({ data }) => data),
  createDataset: (payload: JsonObject) => api.post<EvaluationDataset>('/evaluations/datasets', payload).then(({ data }) => data),
  archiveDataset: (id: string) => api.post<EvaluationDataset>(`/evaluations/datasets/${id}/archive`).then(({ data }) => data),
  cases: (datasetId: string) => api.get<EvaluationCase[]>(`/evaluations/datasets/${datasetId}/cases`).then(({ data }) => data),
  createCase: (datasetId: string, payload: JsonObject) => api.post<EvaluationCase>(`/evaluations/datasets/${datasetId}/cases`, payload).then(({ data }) => data),
  runs: (datasetId?: string) => api.get<EvaluationRun[]>('/evaluations/runs', { params: { dataset_id: datasetId || undefined } }).then(({ data }) => data),
  createRun: (payload: JsonObject) => api.post<EvaluationRun>('/evaluations/runs', payload).then(({ data }) => data),
  run: (id: string) => api.get<EvaluationRun>(`/evaluations/runs/${id}`).then(({ data }) => data),
  compareRuns: (runIds: string[]) => api.post<JsonObject>('/evaluations/runs/compare', { run_ids: runIds }).then(({ data }) => data),

  servers: () => api.get<{ data: ToolServer[] }>('/tool-servers').then(({ data }) => data.data),
  createServer: (payload: JsonObject) => api.post('/tool-servers', payload).then(({ data }) => data),
  serverAction: (id: string, action: 'connect' | 'sync' | 'disconnect') => api.post(`/tool-servers/${id}/${action}`).then(({ data }) => data),
  tools: (params: JsonObject) => api.get<PageResponse<AdminTool>>('/admin/tools', { params }).then(({ data }) => data),
  setToolStatus: (id: string, status: string) => api.patch(`/admin/tools/${id}/status`, { status }).then(({ data }) => data),
  discoverTools: (payload: JsonObject) => api.post('/tool-discovery/search', payload).then(({ data }) => data.data),

  ragDocuments: (params: JsonObject) => api.get<PageResponse<RagDocument>>('/admin/rag/documents', { params }).then(({ data }) => data),
  ingestRag: (payload: JsonObject) => api.post('/rag/documents', payload).then(({ data }) => data),
  deleteRag: (id: string) => api.delete(`/rag/documents/${encodeURIComponent(id)}`).then(({ data }) => data),
  searchRag: (query: string, topK: number) => api.post<{ query: string; results: RagSearchResult[] }>('/rag/search', { query, top_k: topK }).then(({ data }) => data),
}
