# Updates, backup, export & import

## How updating works
1. Every time you open the app (after login) it checks the latest GitHub
   release of `yousefelsisy/nexus-ai` once. If there is no newer version — 
   or you are offline — it stays silent. If there is one, a notification
   banner appears with **View update steps**.
2. In **Updates & Backup**, press **1. Create backup now** first. A full
   local backup (database, projects, files, settings and the encrypted
   secret store) is saved under `<data dir>/backups/` on this device.
   Download buttons stay locked until this backup succeeds.
3. Download your system version: Windows `.exe`, Linux `.deb` (install)
   or `.AppImage` (run directly).
4. Close the app and install the new version over the old one. Your data
   stays where it was.
5. Reopen the app and check your companies/projects. If anything is
   wrong, restore the backup from step 2 in the local backups list in
   **Updates & Backup** (each entry has an **Import** button) and
   restart. A local backup cannot be restored through the file-upload
   Import button, because it contains secrets (see below).

Disable the check with `NEXUS_DISABLE_UPDATE_CHECK=1`. Point it at a fork
with `NEXUS_UPDATE_REPO=owner/repo`.

## What a backup contains
- A consistent snapshot of the database: accounts, companies, employees,
  projects, tasks, provider connections, budgets, office layout and
  every other database-backed setting.
- Data files (for example visual memories) and the managed project
  folders under the projects root.
- Project folders you pointed at **outside** the managed root are not
  copied — they are your own folders. They are listed in the backup's
  `manifest.json` as `external_project_folders`; copy them yourself
  when moving to a new device.
- Browser-local UI preferences (theme, language, sidebar) stay on the
  device and are not part of any backup.

Restoring replaces the current data/projects with the backup's (a
snapshot of the current data is saved first), clears all login
sessions, and applies on the next app start — log in again with your
existing password after restarting.

## Export / Import (moving to another device)
- **Export** downloads one `nexus-ai-backup.zip`. It **never** contains
  API keys, `jwt.secret` or the secret store — after importing on a new
  device you log in with your existing password and re-enter provider
  keys. On a fresh install, first create the owner account, then use
  Import; the imported accounts replace that temporary one.
- **Import** validates the file (manifest, path safety, no secret
  entries, database present and intact), automatically backs up your
  current data first, then applies the imported data on the next app
  start. Restart the app after importing.

## Local backups and secrets
Provider keys live only in the encrypted secret store (`secrets.json`,
Fernet-encrypted, with its `secret.key`), never in the database.
A **local backup** includes that encrypted store plus `jwt.secret`
under `secrets/` so a same-machine restore keeps your provider keys.
It stays on this device (file permissions 0600), is never offered as a
download, and the upload Import refuses it precisely because it
contains secrets. Restore it from the local backups list instead. If
you copy a local backup to a new device yourself, place it in that
device's `<data dir>/backups/` folder and restore it from the list —
or simply use Export/Import and re-enter provider keys.

- Only the instance admin can check updates, back up, export, import
  or restore a local backup.
