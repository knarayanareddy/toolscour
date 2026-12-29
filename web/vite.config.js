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
const devHost = process.env.VITE_DEV_HOST || '127.0.0.1'
const allowedHosts = process.env.VITE_ALLOWED_HOSTS
  ? process.env.VITE_ALLOWED_HOSTS.split(',').map((host) => host.trim()).filter(Boolean)
  : ['localhost', '127.0.0.1']

export default defineConfig({
  plugins: [react(), dropRawCorpus()],
  // Base path set to relative so it works out-of-the-box on github.io/<repo>/ subpaths
  base: './',
  server: {
    host: devHost,
    port: 5173,
    allowedHosts
  },
  // `vite preview` serves the production build with the same explicit host allowlist.
  preview: {
    host: devHost,
    port: 4175,
    strictPort: true,
    allowedHosts
  }
})
