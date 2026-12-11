import { createRouter, createWebHistory } from 'vue-router'

import { auth } from '@/stores/auth'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/login', name: 'login', component: () => import('@/views/LoginView.vue'), meta: { public: true } },
    {
      path: '/',
      component: () => import('@/layout/AdminLayout.vue'),
      redirect: '/dashboard',
      children: [
        { path: 'dashboard', name: 'dashboard', component: () => import('@/views/DashboardView.vue'), meta: { title: '运行总览' } },
        { path: 'chat', name: 'chat', component: () => import('@/views/AgentChatView.vue'), meta: { title: 'Agent 对话' } },
        { path: 'traces', name: 'traces', component: () => import('@/views/TracesView.vue'), meta: { title: '链路追踪' } },
        { path: 'evaluations', name: 'evaluations', component: () => import('@/views/EvaluationsView.vue'), meta: { title: '评测中心' } },
        { path: 'tools', name: 'tools', component: () => import('@/views/ToolsView.vue'), meta: { title: '工具管理' } },
        { path: 'rag', name: 'rag', component: () => import('@/views/RagView.vue'), meta: { title: '知识库' } },
        { path: 'system', name: 'system', component: () => import('@/views/SystemView.vue'), meta: { title: '系统配置' } },
      ],
    },
    { path: '/:pathMatch(.*)*', component: () => import('@/views/NotFoundView.vue'), meta: { public: true } },
  ],
})

router.beforeEach(async (to) => {
  if (to.meta.public) return true
  const authenticated = await auth.initialize()
  return authenticated ? true : { name: 'login', query: { redirect: to.fullPath } }
})

export default router
