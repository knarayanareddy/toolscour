import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { existsSync, rmSync, statSync } from 'node:fs'
import { resolve, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

const rootDir = dirname(fileURLToPath(import.meta.url))

/**
 * The canonical corpus (web/public/repos.json) is the pipeline's source of
 * truth, but the frontend never fetches it — it reads the Tier-1 packed
 * index and lazy-loads Tier-2 domain shards. Vite would still copy the raw
 * multi-MB file into dist on every build, inflating the Pages artifact for
 * no benefit. Keep the file where the pipeline expects it and drop it from
 * the published bundle.
 */
const dropRawCorpus = () => ({
  name: 'drop-raw-corpus',
  apply: 'build',
  closeBundle() {
    const raw = resolve(rootDir, 'dist/repos.json')
    if (existsSync(raw)) {
      const mb = (statSync(raw).size / 1e6).toFixed(1)
      rmSync(raw)
      console.log(`[drop-raw-corpus] removed ${mb} MB raw corpus from dist (pipeline source, not served)`)
    }
  }
})

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react(), dropRawCorpus()],
  // Base path set to relative so it works out-of-the-box on github.io/<repo>/ subpaths
  base: './',
  server: {
    host: '0.0.0.0',
    port: 5173,
    allowedHosts: true // Allow all preview hosts (*.e2b.app)
  },
  // `vite preview` serves the production build; it needs the same host/origin
  // allowances as dev, otherwise proxied preview hosts (e.g. *.e2b.app) get
  // "Blocked request. This host is not allowed."
  preview: {
    host: '0.0.0.0',
    port: 4175,
    strictPort: true,
    allowedHosts: true
  }
})
