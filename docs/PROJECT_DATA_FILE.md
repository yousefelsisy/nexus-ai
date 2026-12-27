# Project data file

NEXUS AI keeps a JSON snapshot of project data in the project files,
so you can return to it later without opening the app.

## Where it is

- `data/nexus-data.json` in the project files (the repo root in a
  source checkout). It holds every project and company, with
  employees, departments, tasks and memberships. Set
  `NEXUS_DATA_FILE` to write it somewhere else. In the packaged app
  this file is written only when `NEXUS_DATA_FILE` is set.
- `<project folder>/data/nexus-data.json` for each project. It holds
  that project and its linked company with the same detail.

The `data/` directory is gitignored. User data in these files never
goes into the public repo.

## When it updates

The instance file refreshes on startup and after a project or
company is created or changed. A project file refreshes when its
project is created or changed. `POST /projects/{id}/data-file`
regenerates one project file on demand and returns the path written.
Task and employee changes land in the files at the next project or
company change, the next startup, or the next on-demand refresh.

Writes are atomic: a temp file in the same directory, then a
replace. Permissions are 0600. A failed snapshot never fails the
request that triggered it.

## What is not in it

No password hashes, no refresh tokens, no API keys, no provider
secret references and no employee system prompts. Provider
connections appear as model names only. The file is still your
project data, so treat it like a backup.

## One limit

For a non-admin user, a project file is written only into a managed
project folder (`~/.nexus-ai/projects/...`). A folder path a
non-admin typed in by hand gets no snapshot file, because writing
into arbitrary host paths for non-admin accounts would be a host
file-write hole. Admin-owned projects write to their folder either
way.
