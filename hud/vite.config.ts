import { defineConfig, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'

// Só no build: em desenvolvimento o Vite injeta scripts inline para o hot reload
const contentSecurityPolicy: Plugin = {
  name: 'jarvis-csp',
  apply: 'build',
  transformIndexHtml: () => [
    {
      tag: 'meta',
      injectTo: 'head-prepend',
      attrs: {
        'http-equiv': 'Content-Security-Policy',
        content:
          "default-src 'self'; font-src 'self' data:; connect-src ws://127.0.0.1:*; object-src 'none'; base-uri 'none'; form-action 'none'",
      },
    },
  ],
}

export default defineConfig({
  plugins: [react(), contentSecurityPolicy],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
  },
  base: './',
})
