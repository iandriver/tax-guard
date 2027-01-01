# Privacy and data security

Last updated 2026-12-12. Not tax advice.

## In short

The tax engine runs on your computer and sends nothing anywhere. The chat you use it from does not run on your
computer: everything you type, and everything the assistant reads, goes to the AI company and is kept under your
account's settings. Check those settings before you share tax details.

## What stays on your computer

- The engine (the rules, the math, the IRS documents) runs locally. It opens no network connections, starts no
  other programs (except your web browser, to show the identity page below) and keeps nothing between calls. `tests/no_network.test.mjs` runs every tool with the network
  blocked, other programs forbidden and file writes limited to one folder, and fails if anything tries.
- Filled forms, the explanation page and the receipt are written only to the folder you name. The folder and files
  are readable by your user account only (permissions 700 and 600).
- Folders that sync to the cloud are refused: iCloud Drive, Desktop and Documents on a Mac (iCloud can sync them),
  Dropbox, OneDrive, Google Drive, Box and similar. You can override this only by saying so yourself.
- Imports read your files on your computer and pass back dollar amounts only. They skip names, SSNs, addresses and
  account numbers. Issuer names are kept for Schedule B. Issuer tax IDs are masked.
- Draft forms never contain your name, SSN, address, bank numbers or signature. You add those on a private page
  (next section), or by hand.

## Checking your answers before forms are filled

Questions such as "do you have any other income?" decide whether the return is complete, and an assistant could
answer them for you. So before any form is filled, `tax_confirm_answers` opens a page on your own computer
(127.0.0.1) listing every yes/no answer, your filing status, and each unusual number marked as checked, in plain
words. You mark each one Right or Wrong. The form filler only works with the code that page gives back, and that
code stops working if any answer changes afterwards or the tool restarts. The page works once and closes after 15
minutes. It can't open in a cloud or remote session; there, the filled forms come with a page listing every answer
for you to read before signing.

This stops the assistant from answering for you in the chat. It can't stop a program running as you on your own
computer.

## Adding your name, SSN, address and bank numbers

After the drafts are filled, the assistant can run `tax_add_identity`. It opens a page in your web browser that is
served by the tool on your own computer. You type your details there; they go straight into finished copies of the
forms and never pass through the chat.

```
  You type here                                      The assistant sees only this
  ┌────────────────────────────┐                     ┌──────────────────────────────────┐
  │ page at 127.0.0.1 (this    │ ─► finished forms   │ "Form 1040: your SSN, street     │
  │ computer only), works once │    in a separate    │  address, dependent 1 SSN ..."   │
  └────────────────────────────┘    private folder   └──────────────────────────────────┘
```

How the page protects what you type:

- It listens on 127.0.0.1, an address that other computers can't reach, at a link with a long random code in it.
- It won't start in a cloud or remote session (Claude Code on the web, Codespaces, SSH, a server with no screen):
  your browser couldn't reach the page there, and the link would only reach the assistant. Type names and SSNs
  into the PDFs by hand instead. If you really are on your own computer, set TAX_GUARD_LOCAL_BROWSER=1.
- It works once. It closes after you submit, after 15 minutes, or after repeated wrong guesses at the link.
- A form post must come from the page itself (one-time code and origin check), so another website open in your
  browser can't send it data or read it. Requests with any other host name are refused.
- Nothing is logged or saved except inside the finished PDFs. The receipt and every answer to the assistant list
  which boxes were filled, never their contents, and never a hash of them (a 9-digit SSN's hash can be reversed by
  trying all billion numbers).
- SSNs and bank numbers are typed twice to catch typos; routing numbers are checked with the bank check digit.
- The drafts stay as they were. The finished forms go to a new folder of their own, owner-only, and never a synced
  one. `tax_verify_filled_forms` on that folder confirms that every box except the identity boxes still matches the
  drafts.

When the chat app supports it (MCP "URL elicitation"), the app shows you the link itself and the assistant never sees
it. Otherwise the tool opens your browser directly, and only if it can't does it hand the link to the assistant. The
link alone is harmless: it opens an empty form on your computer, and nothing typed there comes back.

### Keep the assistant out of the finished folder

The finished PDFs hold your SSN, so an assistant that can read files should not open them. In Claude Code, add this
to `~/.claude/settings.json` (use your folder's path; `tax_add_identity` prints the exact lines):

```json
{
  "permissions": { "deny": ["Read(~/tax-private/**)", "Edit(~/tax-private/**)"] },
  "sandbox": { "enabled": true, "allowUnsandboxedCommands": false }
}
```

The deny rules stop Claude Code's file tools. With the sandbox on, the same Read rule also stops shell commands such
as `cat`. This is a strong guard rail, not a wall: anything running as your user can still read the folder. For
other assistants (Codex, Cursor), keep the finished folder outside the project folders you open in them.

## What leaves your computer

- Every message you type, and every tool result the assistant reads (amounts, payers, employers), goes to the AI
  company running the chat.
- If the assistant opens a PDF or spreadsheet itself, it reads the whole file into the chat, including any names and
  SSNs printed on it. Use the import tools instead.
- A trade list for the wash sale check (`tax_check_sales`) and rental entries (`rentals`) go to the chat too. Use
  short labels ("Brokerage 1", "Rental A"), never account numbers or property addresses: the tools don't need them.

## Settings to check before you start

| App | Where | What to do |
| --- | --- | --- |
| Claude Free, Pro, Max (and Claude Code on those plans) | Settings > Privacy ([claude.ai/settings/data-privacy-controls](https://claude.ai/settings/data-privacy-controls)) | With "Help improve Claude" on, chats can be used for training and kept up to five years. With it off, deleted chats are kept about 30 days. Turn it off, and delete the chat when you're done. [Source](https://www.anthropic.com/news/updates-to-our-consumer-terms) |
| Claude for Work (Team, Enterprise), API | Your organization's admin | Not used for training by default. Your employer sets retention and who can see chats. Use a personal account for your own taxes. |
| ChatGPT and Codex, personal plans | Settings > Data Controls > "Improve the model for everyone" | Turn it off. A Temporary Chat is deleted within 30 days and not used for training. Turn memory off, or delete what it saved. [Source](https://help.openai.com/en/articles/7730893-data-controls-faq) |
| ChatGPT Business, Enterprise, Edu | Your workspace admin | Your organization controls retention and access. Use a personal account. |
| Any assistant | | Deleting a chat removes it from your view first. Copies can be kept longer for safety review, or when a court orders data preserved. Assume anything you share may be kept. |

Settings and retention periods change. The links say what is current.

## Habits

- Never type or paste SSNs, names, addresses, bank or account numbers, IRS PINs (including an Identity Protection PIN) or passwords into the chat. Use the
  identity page for the forms.
- Don't let the assistant open tax documents directly. Use `tax_import_forms` and `tax_import_prior_return`.
- Keep filled forms in a folder that isn't synced. Delete them, or move them to encrypted storage, after you file.
- On a shared computer, use your own user account. File permissions protect against other accounts, not against
  someone using yours.

## A hosted version

There is none. If one is ever offered (for ChatGPT or claude.ai on the web), the engine would then see your numbers.
That version will keep nothing (no input logging, no storage) and will say so here before it launches.
