import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';

const webRoot = decodeURIComponent(new URL('.', import.meta.url).pathname).replace(/^\/(?=[A-Za-z]:\/)/, '');

export default defineConfig(({ mode }) => ({
  build: {
    rollupOptions: {
      output: {
        assetFileNames: asset => asset.originalFileNames.some(path => path.includes('food-examples/'))
          ? 'assets/food-examples/[name]-[hash][extname]'
          : 'assets/[name]-[hash][extname]',
      },
    },
  },
  plugins: [react(), {
    name: 'eatlog-card-gallery',
    apply: 'serve',
    configureServer(server) {
      if (mode === 'development' || mode === 'test') return;
      server.middlewares.use((request, response, next) => {
        const path = 'url' in request && typeof request.url === 'string' ? request.url.split('?')[0] : undefined;
        if (path === '/dev/ai-card-gallery' || path?.startsWith('/src/dev/')) {
          response.statusCode = 404;
          response.end();
        } else {
          next();
        }
      });
    },
    transformIndexHtml(html, context) {
      if (mode !== 'development' && mode !== 'test') return html;
      if (context.originalUrl?.split('?')[0] !== '/dev/ai-card-gallery') return html;
      return html.replace('/src/main.tsx', '/src/dev/card-gallery.tsx')
        .replace('<head>', '<head><meta http-equiv="Content-Security-Policy" content="default-src &apos;self&apos;; script-src &apos;self&apos; &apos;unsafe-inline&apos;; style-src &apos;self&apos; &apos;unsafe-inline&apos;; font-src &apos;self&apos; data:; connect-src &apos;none&apos;; form-action &apos;none&apos;; img-src &apos;self&apos; data:">');
    },
  }],
  server: {
    port: 5173,
    strictPort: true,
    proxy: { '/api': { target: loadEnv(mode, webRoot, '').EATLOG_API_PROXY_TARGET || 'http://127.0.0.1:8000', changeOrigin: true, rewrite: (path) => path.replace(/^\/api/, '') } },
  },
}));
