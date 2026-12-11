<script setup lang="ts">
import { ChatDotRound, Delete, Link, Promotion, RefreshRight } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { nextTick, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { adminApi } from '@/api/admin'
import { getApiError } from '@/api/client'
import JsonViewer from '@/components/JsonViewer.vue'
import PageHeader from '@/components/PageHeader.vue'
import type { JsonObject } from '@/types/admin'

type ChatRole = 'user' | 'assistant'

interface ChatMessage {
  id: string
  role: ChatRole
  content: string
  createdAt: string
  traceId?: string
  success?: boolean
  error?: string | null
  data?: JsonObject | null
}

interface StoredConversation {
  sessionId: string
  messages: ChatMessage[]
}

const STORAGE_KEY = 'agent-gateway-admin-conversation'

function createUuid(): string {
  const cryptoApi = globalThis.crypto

  if (typeof cryptoApi?.randomUUID === 'function') {
    return cryptoApi.randomUUID()
  }

  const bytes = new Uint8Array(16)
  if (typeof cryptoApi?.getRandomValues === 'function') {
    cryptoApi.getRandomValues(bytes)
  } else {
    for (let index = 0; index < bytes.length; index += 1) {
      bytes[index] = Math.floor(Math.random() * 256)
    }
  }

  bytes[6] = (bytes[6] & 0x0f) | 0x40
  bytes[8] = (bytes[8] & 0x3f) | 0x80
  const value = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('')
  return `${value.slice(0, 8)}-${value.slice(8, 12)}-${value.slice(12, 16)}-${value.slice(16, 20)}-${value.slice(20)}`
}

const router = useRouter()
const input = ref('')
const sending = ref(false)
const composing = ref(false)
const sessionId = ref<string>(createUuid())
const messages = ref<ChatMessage[]>([])
const scrollRoot = ref<HTMLElement>()
const suggestions = [
  '总结最近失败的 Agent 执行可能有哪些原因',
  '帮我规划一个需要调用现有工具完成的任务',
  '根据知识库回答当前系统的能力边界',
]

function persist() {
  const value: StoredConversation = {
    sessionId: sessionId.value,
    messages: messages.value.slice(-100),
  }
  sessionStorage.setItem(STORAGE_KEY, JSON.stringify(value))
}

function restore() {
  const raw = sessionStorage.getItem(STORAGE_KEY)
  if (!raw) return
  try {
    const stored = JSON.parse(raw) as StoredConversation
    if (stored.sessionId && Array.isArray(stored.messages)) {
      sessionId.value = stored.sessionId
      messages.value = stored.messages
    }
  } catch {
    sessionStorage.removeItem(STORAGE_KEY)
  }
}

async function scrollToBottom() {
  await nextTick()
  scrollRoot.value?.scrollTo({ top: scrollRoot.value.scrollHeight, behavior: 'smooth' })
}

async function send(preset?: string) {
  const content = (preset ?? input.value).trim()
  if (!content || sending.value) return

  messages.value.push({
    id: createUuid(),
    role: 'user',
    content,
    createdAt: new Date().toISOString(),
  })
  input.value = ''
  sending.value = true
  persist()
  await scrollToBottom()

  try {
    const response = await adminApi.chatWithAgent({
      session_id: sessionId.value,
      message: content,
      metadata: { channel: 'admin_chat' },
    })
    sessionId.value = response.session_id
    messages.value.push({
      id: createUuid(),
      role: 'assistant',
      content: response.message || response.error || 'Agent 未返回文本内容。',
      createdAt: new Date().toISOString(),
      traceId: response.trace_id,
      success: response.success,
      error: response.error,
      data: response.data,
    })
  } catch (error) {
    messages.value.push({
      id: createUuid(),
      role: 'assistant',
      content: `调用失败：${getApiError(error)}`,
      createdAt: new Date().toISOString(),
      success: false,
      error: getApiError(error),
    })
  } finally {
    sending.value = false
    persist()
    await scrollToBottom()
  }
}

function handleKeydown(event: KeyboardEvent) {
  if (event.key !== 'Enter' || event.shiftKey || composing.value) return
  event.preventDefault()
  send()
}

async function newConversation() {
  if (messages.value.length) {
    try {
      await ElMessageBox.confirm('新建对话会清除当前浏览器中的消息记录，是否继续？', '新建对话', { type: 'warning' })
    } catch { return }
  }
  sessionId.value = createUuid()
  messages.value = []
  input.value = ''
  persist()
}

async function clearConversation() {
  if (!messages.value.length) return
  try {
    await ElMessageBox.confirm('确认清空当前对话记录吗？', '清空记录', { type: 'warning' })
    messages.value = []
    persist()
    ElMessage.success('当前对话已清空')
  } catch { /* 用户取消 */ }
}

function openTrace(traceId: string) {
  router.push({ path: '/traces', query: { trace_id: traceId } })
}

onMounted(() => { restore(); scrollToBottom() })
</script>

<template>
  <div class="chat-page">
    <PageHeader title="Agent 对话" description="以超级管理员身份直接调用 Agent；每次回答都可下钻到对应执行链路。">
      <el-button :icon="Delete" :disabled="!messages.length || sending" @click="clearConversation">清空</el-button>
      <el-button type="primary" plain :icon="RefreshRight" :disabled="sending" @click="newConversation">新建对话</el-button>
    </PageHeader>

    <section class="chat-shell panel">
      <div class="chat-context">
        <div><span class="health-dot" /><strong>Agent 在线</strong></div>
        <span class="mono text-muted">Session {{ sessionId.slice(0, 12) }}</span>
      </div>

      <div ref="scrollRoot" class="chat-messages">
        <div v-if="!messages.length" class="chat-welcome">
          <div class="chat-welcome__icon"><el-icon><ChatDotRound /></el-icon></div>
          <h2>今天想让 Agent 做什么？</h2>
          <p>Agent 会使用当前系统的意图识别、RAG 和工具调用能力处理请求。</p>
          <div class="chat-suggestions">
            <button v-for="item in suggestions" :key="item" @click="send(item)">{{ item }}<el-icon><Promotion /></el-icon></button>
          </div>
        </div>

        <article v-for="message in messages" :key="message.id" class="chat-message" :class="`chat-message--${message.role}`">
          <div class="chat-avatar">{{ message.role === 'user' ? '我' : 'AG' }}</div>
          <div class="chat-bubble" :class="{ 'is-error': message.success === false }">
            <div class="chat-content">{{ message.content }}</div>
            <div v-if="message.role === 'assistant'" class="chat-meta">
              <span>{{ message.success === false ? '执行失败' : 'Agent 回复' }}</span>
              <el-button v-if="message.traceId" link size="small" :icon="Link" @click="openTrace(message.traceId)">查看 Trace</el-button>
              <el-popover v-if="message.data" trigger="click" width="560"><JsonViewer :value="message.data" max-height="360px" /><template #reference><el-button link size="small">执行数据</el-button></template></el-popover>
            </div>
          </div>
        </article>

        <article v-if="sending" class="chat-message chat-message--assistant">
          <div class="chat-avatar">AG</div>
          <div class="chat-bubble"><div class="typing"><i /><i /><i /></div><span class="text-muted">Agent 正在思考并执行任务…</span></div>
        </article>
      </div>

      <div class="chat-composer">
        <textarea v-model="input" rows="1" maxlength="10000" placeholder="输入消息，Enter 发送，Shift + Enter 换行" :disabled="sending" @keydown="handleKeydown" @compositionstart="composing=true" @compositionend="composing=false" />
        <button :disabled="!input.trim() || sending" aria-label="发送消息" @click="send()"><el-icon><Promotion /></el-icon></button>
        <div class="chat-composer__hint"><span>当前身份：超级管理员</span><span>{{ input.length }}/10000</span></div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.chat-page { height: calc(100vh - 134px); min-height: 620px; display: flex; flex-direction: column; }
.chat-shell { min-height: 0; flex: 1; display: flex; flex-direction: column; overflow: hidden; }
.chat-context { min-height: 54px; padding: 0 20px; display: flex; align-items: center; justify-content: space-between; gap: 16px; border-bottom: 1px solid var(--border); background: #fbfcff; }
.chat-context > div { display: flex; align-items: center; gap: 10px; font-size: 13px; }
.chat-messages { flex: 1; min-height: 0; overflow-y: auto; padding: 30px max(24px, calc((100% - 900px) / 2)); scroll-behavior: smooth; }
.chat-welcome { min-height: 100%; display: flex; flex-direction: column; align-items: center; justify-content: center; text-align: center; }
.chat-welcome__icon { width: 64px; height: 64px; display: grid; place-items: center; border-radius: 20px; color: #fff; font-size: 28px; background: linear-gradient(135deg, #446cf4, #6f8dff); box-shadow: 0 15px 35px #446cf440; }
.chat-welcome h2 { margin: 22px 0 8px; font-size: 25px; }.chat-welcome p { margin: 0; color: var(--muted); }
.chat-suggestions { width: min(680px, 100%); margin-top: 28px; display: grid; gap: 10px; }
.chat-suggestions button { padding: 14px 17px; display: flex; align-items: center; justify-content: space-between; gap: 20px; border: 1px solid var(--border); border-radius: 12px; color: #38425a; background: #fff; cursor: pointer; text-align: left; transition: .2s; }
.chat-suggestions button:hover { border-color: #9bb0ff; transform: translateY(-1px); box-shadow: 0 8px 24px #446cf414; }
.chat-message { display: flex; align-items: flex-start; gap: 12px; margin-bottom: 24px; }.chat-message--user { flex-direction: row-reverse; }
.chat-avatar { width: 36px; height: 36px; flex: 0 0 auto; display: grid; place-items: center; border-radius: 11px; background: #152341; color: #fff; font-size: 12px; font-weight: 800; }
.chat-message--user .chat-avatar { background: #446cf4; }
.chat-bubble { max-width: min(760px, calc(100% - 52px)); padding: 14px 16px; border: 1px solid var(--border); border-radius: 4px 15px 15px; background: #fff; box-shadow: 0 4px 18px #17213a0a; }
.chat-message--user .chat-bubble { border: 0; border-radius: 15px 4px 15px 15px; color: #fff; background: #446cf4; }.chat-bubble.is-error { border-color: #f1b4b9; background: #fff6f7; }
.chat-content { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.75; }
.chat-meta { margin-top: 10px; padding-top: 8px; display: flex; align-items: center; gap: 6px; border-top: 1px solid #eef1f5; color: var(--muted); font-size: 11px; }
.typing { display: inline-flex; gap: 4px; margin-right: 9px; }.typing i { width: 6px; height: 6px; border-radius: 50%; background: #6f82ad; animation: pulse 1.1s infinite; }.typing i:nth-child(2) { animation-delay: .15s; }.typing i:nth-child(3) { animation-delay: .3s; }
.chat-composer { position: relative; margin: 0 max(24px, calc((100% - 900px) / 2)) 22px; padding: 12px 55px 30px 16px; border: 1px solid #ccd4e3; border-radius: 16px; background: #fff; box-shadow: 0 10px 35px #15234112; }
.chat-composer:focus-within { border-color: #7792f8; box-shadow: 0 10px 35px #446cf41c; }
.chat-composer textarea { width: 100%; min-height: 48px; max-height: 150px; resize: vertical; border: 0; outline: 0; color: #182034; line-height: 1.6; }
.chat-composer > button { position: absolute; right: 12px; bottom: 25px; width: 38px; height: 38px; display: grid; place-items: center; border: 0; border-radius: 11px; color: #fff; background: #446cf4; cursor: pointer; }.chat-composer > button:disabled { opacity: .35; cursor: not-allowed; }
.chat-composer__hint { position: absolute; left: 16px; right: 62px; bottom: 8px; display: flex; justify-content: space-between; color: #98a2b3; font-size: 10px; }
@keyframes pulse { 0%, 60%, 100% { opacity: .35; transform: translateY(0); } 30% { opacity: 1; transform: translateY(-3px); } }
@media (max-width: 760px) { .chat-page { height: calc(100vh - 114px); min-height: 520px; }.chat-context .mono { display: none; }.chat-messages { padding: 20px 14px; }.chat-composer { margin: 0 12px 12px; }.chat-bubble { max-width: calc(100% - 46px); } }
</style>
