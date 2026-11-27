// Uploads the documented hosted pack media manifest to the R2 bucket under
// bundled/<packId>/<path>, where functions/packs/[[path]].ts serves it from.
//
//   node scripts/upload-pack-media.mjs --dry-run
//   CLOUDFLARE_ACCOUNT_ID=... node scripts/upload-pack-media.mjs [--bucket spidex-packs] [--jobs 32] [--force]
//
// The input is data/media/pack-media-release.json, built by
// `python3 scripts/check_pack_media.py --write-manifest`. Every local file is
// sha256-checked against that manifest before any network write; ignored files
// that are not referenced by the packs are not uploaded.
//
// Bundled media is immutable. Clients cache every pack URL and, on a pack
// update, fetch only URLs they do not already hold, so changing a file's bytes
// under an unchanged name never reaches them. Rename the file whenever its
// content changes (admin replaces do this automatically with a content hash).
// The uploader therefore refuses to overwrite an existing object whose bytes
// differ; --force overrides that, and is only right for a file nobody has
// fetched yet.
//
// Talks to the Cloudflare R2 object API directly (one wrangler process per
// file is ~50x slower). Auth: CLOUDFLARE_API_TOKEN when set, otherwise the
// token from `wrangler login`, refreshed through wrangler when it expires.
//
// Resumable: uploaded files are recorded (path, size, mtime) in
// .wrangler/pack-media-uploaded.json and skipped on the next run. Each run also
// writes an atomic local receipt at data/media/pack-media-upload-receipt.json
// (override with --receipt). The receipt is an audit artifact; it contains no
// credentials.
import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { mkdirSync, readFileSync, renameSync, statSync, writeFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { dirname, join } from 'node:path'
import { overwriteDecision } from './lib/pack-media-guard.mjs'

const arg = (name, fallback) => {
  const i = process.argv.indexOf(`--${name}`)
  return i > 0 ? process.argv[i + 1] : fallback
}
const bucket = arg('bucket', 'spidex-packs')
const jobs = Number(arg('jobs', '32'))
const manifestPath = arg('manifest', 'data/media/pack-media-release.json')
const receiptPath = arg('receipt', 'data/media/pack-media-upload-receipt.json')
const force = process.argv.includes('--force')
const dryRun = process.argv.includes('--dry-run')
const account = process.env.CLOUDFLARE_ACCOUNT_ID
const statePath = '.wrangler/pack-media-uploaded.json'

const TYPES = {
  '.json': 'application/json', '.ndjson': 'application/x-ndjson',
  '.webp': 'image/webp', '.svg': 'image/svg+xml', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
  '.png': 'image/png', '.gif': 'image/gif', '.avif': 'image/avif',
  '.mp3': 'audio/mpeg', '.ogg': 'audio/ogg', '.opus': 'audio/opus', '.wav': 'audio/wav', '.m4a': 'audio/mp4',
}
const typeOf = (p) => TYPES[p.slice(p.lastIndexOf('.')).toLowerCase()]
const sha256 = (bytes) => createHash('sha256').update(bytes).digest('hex')
const safeRel = (rel) => rel && rel.split('/').every((part) => part && part !== '.' && part !== '..')

function documentedFiles() {
  const doc = JSON.parse(readFileSync(manifestPath, 'utf8'))
  if (doc.version !== 1 || doc.prefix !== 'bundled' || !Array.isArray(doc.objects)) {
    throw new Error(`${manifestPath} is not a version-1 bundled media manifest`)
  }
  if (!process.argv.includes('--bucket') && doc.bucket !== bucket) {
    throw new Error(`${manifestPath} targets ${doc.bucket}, not ${bucket}`)
  }
  const files = []
  const errors = []
  const seen = new Set()
  for (const obj of doc.objects) {
    const label = obj.key || `${obj.pack}/${obj.path}`
    if (!obj.pack || !safeRel(obj.path) || obj.key !== `bundled/${obj.pack}/${obj.path}`) {
      errors.push(`${label}: invalid pack/path/key`)
      continue
    }
    if (seen.has(obj.key)) errors.push(`${label}: duplicate object`)
    seen.add(obj.key)
    const file = join('public/packs', obj.pack, obj.path)
    const type = typeOf(file)
    try {
      if (!type || type !== obj.contentType) throw new Error(`content type mismatch for ${label}`)
      const bytes = readFileSync(file)
      if (bytes.length !== obj.bytes) throw new Error(`${label}: local bytes ${bytes.length} != manifest ${obj.bytes}`)
      if (sha256(bytes) !== obj.sha256) throw new Error(`${label}: local sha256 does not match manifest`)
      files.push({ path: file, key: obj.key, type, bytes: obj.bytes, sha256: obj.sha256 })
    } catch (err) {
      errors.push(err.message)
    }
  }
  if (errors.length) {
    throw new Error(`media manifest validation failed (${errors.length}): ${errors.slice(0, 10).join('; ')}`)
  }
  return files
}

// --- auth ---------------------------------------------------------------
const wranglerConfig = () => {
  const base = process.env.XDG_CONFIG_HOME
    ? join(process.env.XDG_CONFIG_HOME, '.wrangler')
    : process.platform === 'darwin'
      ? join(homedir(), 'Library/Preferences/.wrangler')
      : join(homedir(), '.config/.wrangler')
  return join(base, 'config/default.toml')
}
function readToken({ refresh = false } = {}) {
  if (process.env.CLOUDFLARE_API_TOKEN) return process.env.CLOUDFLARE_API_TOKEN
  // `wrangler whoami` refreshes an expired OAuth token as a side effect.
  if (refresh) execFileSync('npx', ['wrangler', 'whoami'], { stdio: 'ignore' })
  const m = readFileSync(wranglerConfig(), 'utf8').match(/^oauth_token\s*=\s*"([^"]+)"/m)
  if (!m) throw new Error('no wrangler OAuth token; run `npx wrangler login` or set CLOUDFLARE_API_TOKEN')
  return m[1]
}
let token
let refreshing = null
const refreshToken = () => (refreshing ??= Promise.resolve().then(() => {
  token = readToken({ refresh: true })
  refreshing = null
}))

const objectUrl = (key) =>
  `https://api.cloudflare.com/client/v4/accounts/${account}/r2/buckets/${bucket}/objects/${key
    .split('/')
    .map(encodeURIComponent)
    .join('/')}`

/** Bytes stored under `key`, or null when the object does not exist. */
async function existingBytes(key) {
  for (let attempt = 1; ; attempt++) {
    const res = await fetch(objectUrl(key), { headers: { Authorization: `Bearer ${token}` } })
    if (res.status === 404) return null
    if (res.ok) return new Uint8Array(await res.arrayBuffer())
    if (res.status === 401 || res.status === 403) await refreshToken()
    if (attempt >= 4) throw new Error(`HTTP ${res.status} ${(await res.text()).slice(0, 200)}`)
    await new Promise((r) => setTimeout(r, 500 * 2 ** attempt))
  }
}

async function put(key, file, type) {
  const url = objectUrl(key)
  for (let attempt = 1; ; attempt++) {
    const res = await fetch(url, {
      method: 'PUT',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': type },
      body: readFileSync(file),
    })
    if (res.ok) return
    if (res.status === 401 || res.status === 403) await refreshToken()
    if (attempt >= 4) throw new Error(`HTTP ${res.status} ${(await res.text()).slice(0, 200)}`)
    await new Promise((r) => setTimeout(r, 500 * 2 ** attempt))
  }
}

// --- work ---------------------------------------------------------------
const files = documentedFiles()
const totalBytes = files.reduce((sum, file) => sum + file.bytes, 0)
if (dryRun) {
  console.log(`dry run: ${files.length} documented media files (${totalBytes} bytes) match ${manifestPath}; no network or credentials used`)
  process.exit(0)
}
if (!account) throw new Error('CLOUDFLARE_ACCOUNT_ID is required')
token = readToken({ refresh: true })

let state = {}
try {
  state = JSON.parse(readFileSync(statePath, 'utf8'))
} catch {
  // Missing or torn: re-uploading a file only overwrites it with itself.
}
const stamp = (p) => {
  const s = statSync(p)
  return `${s.size}:${s.mtimeMs}`
}
const todo = files.filter((file) => state[file.path] !== stamp(file.path))
console.log(`${files.length} documented media files (${totalBytes} bytes), ${todo.length} to upload to r2://${bucket}/bundled/`)

const receiptObjects = new Map(files.map((file) => [file.key, {
  path: file.path,
  sha256: file.sha256,
  bytes: file.bytes,
  status: state[file.path] === stamp(file.path) ? 'skipped-local-state' : 'pending',
}]))
const receipt = {
  version: 1,
  started: new Date().toISOString(),
  bucket,
  prefix: 'bundled',
  manifest: manifestPath,
  objectCount: files.length,
  totalBytes,
  objects: [],
}

let done = 0
let failed = 0
let lastSave = Date.now()
const save = () => {
  mkdirSync('.wrangler', { recursive: true })
  // Write-then-rename, so a killed run never leaves a torn state file.
  writeFileSync(`${statePath}.tmp`, JSON.stringify(state))
  renameSync(`${statePath}.tmp`, statePath)
}
const saveReceipt = () => {
  receipt.finished = new Date().toISOString()
  receipt.objects = [...receiptObjects.values()].sort((a, b) => a.path.localeCompare(b.path))
  mkdirSync(dirname(receiptPath), { recursive: true })
  writeFileSync(`${receiptPath}.tmp`, JSON.stringify(receipt, null, 2) + '\n')
  renameSync(`${receiptPath}.tmp`, receiptPath)
}

async function worker() {
  for (let file = todo.shift(); file; file = todo.shift()) {
    const audit = receiptObjects.get(file.key)
    try {
      const local = new Uint8Array(readFileSync(file.path))
      const decision = overwriteDecision(await existingBytes(file.key), local, force)
      if (decision === 'refuse') {
        throw new Error(`${file.key} already exists with different content; rename the file (bundled media is immutable) or pass --force`)
      }
      if (decision === 'upload') await put(file.key, file.path, file.type)
      state[file.path] = stamp(file.path)
      audit.status = decision === 'upload' ? 'uploaded' : 'verified-identical'
      done++
    } catch (err) {
      failed++
      audit.status = 'failed'
      audit.error = err.message
      console.error(`failed ${file.path}: ${err.message}`)
    }
    if (Date.now() - lastSave > 5000) {
      save()
      saveReceipt()
      lastSave = Date.now()
      console.log(`processed ${done}, failed ${failed}, left ${todo.length}`)
    }
  }
}

await Promise.all(Array.from({ length: jobs }, worker))
save()
saveReceipt()
console.log(`done: processed ${done}, failed ${failed}; receipt ${receiptPath}`)
process.exit(failed ? 1 : 0)
