import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const apiTarget = env.VITE_API_TARGET || 'http://127.0.0.1:8000'
  const wsTarget = apiTarget.replace(/^http/, 'ws')

  return {
    plugins: [react(), tailwindcss()],
    server: {
      host: '0.0.0.0',
      port: 5173,
      proxy: {
        '/api': apiTarget,
        '/static': apiTarget,
        '/ws': {
          target: wsTarget,
          ws: true,
          configure: (proxy) => {
            proxy.on('error', () => {})
            proxy.on('proxyReqWs', (_proxyReq, _req, socket) => {
              socket.on('error', () => {})
            })
          },
        },
      },
    },
  }
})
