// What the filer must know about where their tax data goes, and the checks that keep files private on disk.
//
// The engine itself is local: it opens no network connections (tests/no_network.test.mjs runs every tool with the
// network and child processes blocked) and stores nothing between calls. What it cannot protect is the chat: every
// number the filer types, and everything the assistant reads from their files, goes to the AI company and is kept under
// that account's settings. So the first answer of every session carries PRIVACY_NOTICE, and tax_privacy repeats it.
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'

export const PRIVACY_AS_OF = '2026-12-12'
export const PRIVACY_NOTICE = {
  headline: 'Your tax numbers stay on this computer while the tools work on them, but anything you type or let the assistant read is sent to the AI company and kept under your account\'s settings. Check those settings before sharing tax details.',
  what_stays_local: [
    'The tax engine runs on this computer. It opens no network connections and keeps nothing between calls (tested: every tool runs with the network blocked).',
    'Filled forms and receipts are written only to the folder you name, readable by your user account only.',
    'Imports keep dollar amounts and skip names, SSNs, addresses and account numbers.',
    'Names, SSNs, address and bank numbers go on the forms through a private page on this computer (tax_add_identity): you type them there, they go straight into finished copies of the forms, and the assistant is told only which boxes were filled.',
  ],
  what_leaves_this_computer: [
    'Every message you type and every tool result the assistant reads (your amounts, payers, employers) goes to the AI company running the chat.',
    'If the assistant opens a file (a PDF, a CSV) it reads the whole file into the chat, including names and SSNs printed on it. Prefer the import tools, which read files locally and return only amounts.',
  ],
  check_your_settings: [
    { app: 'Claude (Free, Pro, Max, including Claude Code on those plans)', where: 'Settings > Privacy (claude.ai/settings/data-privacy-controls)',
      what: 'If "Help improve Claude" is on, chats can be used for training and kept up to five years; off, they are kept about 30 days after you delete them. Turn it off before sharing tax details, and delete the chat when done.',
      source: 'https://www.anthropic.com/news/updates-to-our-consumer-terms' },
    { app: 'Claude for Work (Team, Enterprise), the API, cloud platforms', where: 'Your organization\'s admin settings',
      what: 'Not used for training by default, but your organization sets how long chats are kept and who can see them (admins, audit logs, exports). Using a work account puts your tax data under your employer\'s retention rules: use a personal account.',
      source: 'https://www.anthropic.com/news/updates-to-our-consumer-terms' },
    { app: 'ChatGPT and Codex (personal plans)', where: 'Settings > Data Controls > "Improve the model for everyone"',
      what: 'Turn it off to keep chats out of training. A Temporary Chat is deleted from OpenAI\'s systems within 30 days and isn\'t used for training. Saved memories can hold details across chats: turn memory off or delete what it saved.',
      source: 'https://help.openai.com/en/articles/7730893-data-controls-faq' },
    { app: 'ChatGPT Business, Enterprise, Edu', where: 'Your workspace admin settings',
      what: 'Your organization controls retention and access. Use a personal account for your own taxes.',
      source: 'https://help.openai.com/en/articles/7730893-data-controls-faq' },
    { app: 'Any assistant', where: '-',
      what: 'Deleting a chat removes it from your view first; copies can be kept longer for safety review or when a court orders data preserved. Assume anything shared may be kept.' },
  ],
  habits: [
    'Never type or paste SSNs, names, addresses, bank or account numbers, or prior-year AGI and PINs into the chat: use the private identity page (tax_add_identity) for the forms.',
    'Keep the finished forms (they hold your SSN) in their own folder and block AI tools from it. Claude Code: permissions.deny "Read(<folder>/**)" and "Edit(<folder>/**)" in ~/.claude/settings.json, with the sandbox on so shell commands are blocked too (PRIVACY.md).',
    'Don\'t let the assistant open tax PDFs directly; use tax_import_forms / tax_import_prior_return, which read files on this computer and pass back amounts only.',
    'Keep filled forms out of synced folders (iCloud Drive, Desktop and Documents when iCloud syncs them, Dropbox, OneDrive, Google Drive, Box).',
    'Never give any assistant your tax software, IRS or bank passwords.',
  ],
  as_of: PRIVACY_AS_OF,
  note: 'Settings and retention periods change; the links say what is current.',
}
export const PRIVACY_SHORT = 'Privacy: the engine is local, but what you type goes to the AI company. Check your training and retention settings (tax_privacy has the details), and never share SSNs, names or account numbers.'

// Folders that cloud services sync. Matched against the real path, case-insensitive.
const SYNCED = [
  [/\/Library\/Mobile Documents\//i, 'iCloud Drive'], [/\/iCloud Drive\b/i, 'iCloud Drive'], [/\/Library\/CloudStorage\//i, 'a cloud storage provider (Dropbox, OneDrive, Google Drive or Box)'],
  [/\/Dropbox\b/i, 'Dropbox'], [/\/OneDrive\b/i, 'OneDrive'], [/\/Google ?Drive\b|\/My Drive\b|\/GoogleDrive/i, 'Google Drive'], [/\/Box( Sync)?\b/i, 'Box'],
  [/\/pCloud|\/Sync\b|\/MEGA\b|\/Nextcloud\b|\/ownCloud\b/i, 'a sync service'],
]
/** Returns a reason when outDir sits in a folder a cloud service probably syncs, else null. */
export function syncedFolder(dir) {
  let real = path.resolve(dir)
  // resolve the nearest existing parent through symlinks (iCloud Desktop & Documents are links on some Macs)
  for (let p = real; ; p = path.dirname(p)) {
    if (fs.existsSync(p)) { real = path.join(fs.realpathSync(p), path.relative(p, real)); break }
    if (p === path.dirname(p)) break
  }
  for (const [re, what] of SYNCED) if (re.test(real)) return `${real} is inside ${what}, which copies files to the cloud.`
  const home = os.homedir()
  if (process.platform === 'darwin' && [path.join(home, 'Desktop'), path.join(home, 'Documents')].some(d => real === d || real.startsWith(d + path.sep)))
    return `${real} is in Desktop or Documents, which iCloud copies to the cloud when "Desktop & Documents Folders" is on (System Settings > Apple Account > iCloud > Drive).`
  return null
}

/** Make outDir (owner-only) and refuse a synced folder unless the filer agreed. */
export function prepareOutDir(outDir, { allowSyncedFolder = false } = {}) {
  const why = syncedFolder(outDir)
  if (why && !allowSyncedFolder) throw new Error(`Refusing to write tax forms here: ${why} Pick a folder that isn't synced (for example ~/tax-private), or, only if the filer says they accept that copy, pass allowSyncedFolder: true.`)
  const existed = fs.existsSync(outDir)
  fs.mkdirSync(outDir, { recursive: true, mode: 0o700 })
  if (!existed) fs.chmodSync(outDir, 0o700)
  return why
}
/** Write a file readable by its owner only. */
export function writePrivate(file, bytes) {
  fs.writeFileSync(file, bytes, { mode: 0o600 })
  fs.chmodSync(file, 0o600)   // an existing file keeps its old mode otherwise
}
