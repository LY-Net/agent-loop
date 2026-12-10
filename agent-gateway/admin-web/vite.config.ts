import { fileURLToPath, URL } from 'node:url'

import vue from '@vitejs/plugin-vue'
import { defineConfig, loadEnv } from 'vite'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '.', '')
  const gatewayTarget = env.ADMIN_GATEWAY_TARGET || 'http://127.0.0.1:8080'

  return {
    plugins: [vue()],
    resolve: {
      alias: {
        '@': fileURLToPath(new URL('./src', import.meta.url)),
      },
    },
    server: {
      host: '0.0.0.0',
      port: 5173,
      proxy: {
        '/admin': gatewayTarget,
        '/traces': gatewayTarget,
        '/evaluations': gatewayTarget,
        '/tool-servers': gatewayTarget,
        '/tool-discovery': gatewayTarget,
        '/rag': gatewayTarget,
        '/health': gatewayTarget,
      },
    },
    build: {
      target: 'es2022',
      sourcemap: false,
      chunkSizeWarningLimit: 1200,
      rollupOptions: {
        output: {
          manualChunks: {
            vue: ['vue', 'vue-router'],
            element: ['element-plus'],
            charts: ['echarts'],
          },
        },
      },
    },
  }
})
