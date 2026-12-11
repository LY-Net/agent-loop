<script setup lang="ts">
import {
  Aim, ChatDotRound, Collection, DataAnalysis, Expand, Fold, Grid, Menu as MenuIcon, Setting, SwitchButton,
} from '@element-plus/icons-vue'
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { auth } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const collapsed = ref(false)
const menu = [
  { path: '/dashboard', label: '运行总览', icon: Grid },
  { path: '/chat', label: 'Agent 对话', icon: ChatDotRound },
  { path: '/traces', label: '链路追踪', icon: Aim },
  { path: '/evaluations', label: '评测中心', icon: DataAnalysis },
  { path: '/tools', label: '工具管理', icon: MenuIcon },
  { path: '/rag', label: '知识库', icon: Collection },
  { path: '/system', label: '系统配置', icon: Setting },
]
const title = computed(() => String(route.meta.title || 'Agent Gateway'))

function logout() {
  auth.logout()
  router.replace('/login')
}
</script>

<template>
  <div class="admin-shell" :class="{ 'is-collapsed': collapsed }">
    <aside class="sidebar">
      <div class="brand"><div class="brand__mark">AG</div><div class="brand__copy"><strong>Agent Gateway</strong><span>Control Center</span></div></div>
      <el-menu :default-active="route.path" router :collapse="collapsed" class="nav-menu">
        <el-menu-item v-for="item in menu" :key="item.path" :index="item.path">
          <el-icon><component :is="item.icon" /></el-icon><template #title>{{ item.label }}</template>
        </el-menu-item>
      </el-menu>
      <div class="sidebar__footer"><span class="health-dot" />Gateway Console</div>
    </aside>
    <section class="workspace">
      <header class="topbar">
        <button class="collapse-button" @click="collapsed = !collapsed"><el-icon><component :is="collapsed ? Expand : Fold" /></el-icon></button>
        <div><span class="eyebrow">AGENT OPERATIONS</span><h2>{{ title }}</h2></div>
        <div class="topbar__right"><el-tag size="small" type="primary" effect="light">超级管理员</el-tag><el-tag size="small" effect="plain">{{ auth.state.environment || 'unknown' }}</el-tag><el-button text :icon="SwitchButton" @click="logout">退出</el-button></div>
      </header>
      <main class="content"><router-view /></main>
    </section>
  </div>
</template>
