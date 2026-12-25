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
   wrong, use **Import** with the backup from step 2 (or your exported
   file) and restart.

Disable the check with `NEXUS_DISABLE_UPDATE_CHECK=1`. Point it at a fork
with `NEXUS_UPDATE_REPO=owner/repo`.

## Export / Import
- **Export** downloads one `nexus-ai-backup.zip` with the database,
  managed projects and data files. It **never** contains API keys,
  passwords or `jwt.secret` — after importing on a new device you
  re-enter provider keys.
- **Import** validates the file (manifest, path safety, no secret
  entries, SQLite integrity), automatically backs up your current data
  first, then applies the imported data on the next app start. Restart
  the app after importing.
- Only the instance admin can check updates, back up, export or import.
