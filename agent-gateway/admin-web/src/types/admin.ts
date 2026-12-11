export type JsonObject = Record<string, unknown>

export interface PageResponse<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

export interface AdminSession {
  authenticated: boolean
  auth_enabled: boolean
  role: 'super_admin'
  environment: string
}

export interface AgentChatResponse {
  success: boolean
  request_id: string
  trace_id: string
  session_id: string
  message: string
  data: JsonObject | null
  error: string | null
}

export interface DashboardData {
  period: { hours: number; started_from: string; ended_at: string }
  summary: {
    trace_count: number
    successful_traces: number
    failed_traces: number
    success_rate: number
    average_duration_ms: number | null
    total_tokens: number
    tool_server_count: number
    active_tool_count: number
    rag_document_count: number
    rag_chunk_count: number
    evaluation_run_count: number
    evaluation_pass_rate: number | null
  }
  trace_status: Record<string, number>
  server_status: Record<string, number>
  tool_status: Record<string, number>
  trace_trend: Array<{ date: string; total: number; successful: number; failed: number }>
  recent_traces: Array<{
    trace_id: string
    status: string
    message: string
    duration_ms: number | null
    started_at: string
  }>
  latest_evaluation_runs: Array<{
    evaluation_run_id: string
    name: string
    model_name: string | null
    prompt_version: string | null
    pass_rate: number | null
    created_at: string
  }>
}

export interface TraceListItem {
  trace_id: string
  request_id: string
  user_id: string
  session_id: string
  status: string
  message: string
  intent: string | null
  execution_status: string | null
  duration_ms: number | null
  error_message: string | null
  started_at: string
  ended_at: string | null
}

export interface TraceDetail {
  trace: JsonObject & { trace_id: string; status: string; duration_ms?: number | null }
  runs: Array<JsonObject & { run_id: string; agent_name: string; status: string }>
  spans: Array<JsonObject & {
    span_id: string
    span_name: string
    span_type: string
    status: string
    duration_ms?: number | null
  }>
  events: Array<JsonObject & { event_id: string; event_type: string; created_at: string }>
}

export interface EvaluationDataset {
  dataset_id: string
  name: string
  version: string
  description: string
  status: string
  metadata: JsonObject
  created_at: string
  updated_at: string
}

export interface EvaluationCase {
  case_id: string
  dataset_id: string
  case_key: string
  name: string
  user_input: string
  expected_output: JsonObject
  tags: string[]
  weight: number
  pass_threshold: number
  created_at: string
}

export interface EvaluationRun {
  evaluation_run_id: string
  dataset_id: string
  name: string
  status: string
  model_name: string | null
  prompt_version: string | null
  config: JsonObject
  metrics: JsonObject
  total_cases: number
  completed_cases: number
  passed_cases: number
  error_message: string | null
  started_at: string
  ended_at: string | null
  duration_ms: number | null
  created_at: string
  results?: Array<JsonObject & { result_id: string; passed: boolean; score: number }>
}

export interface ToolServer {
  server_id: string
  name: string
  provider_type: string
  server_url: string | null
  description: string
  status: string
  authentication_ref: string | null
  connection_config: JsonObject
}

export interface AdminTool {
  tool_id: string
  server_id: string | null
  provider_type: string
  name: string
  description: string
  capabilities: string[]
  keywords: string[]
  status: string
  schema_version: string | null
  updated_at: string
}

export interface RagDocument {
  document_id: string
  title: string
  source: string
  status: string
  chunk_count: number
  metadata: JsonObject
  created_at: string
  updated_at: string
}

export interface RagSearchResult {
  document_id: string
  title: string
  source: string
  chunk_index: number
  content: string
  distance: number | null
  similarity: number | null
  rrf_score: number | null
  vector_rank: number | null
  keyword_rank: number | null
  matched_by: string[]
}
