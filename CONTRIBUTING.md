# Contributing to NEXUS AI

Thanks for your interest! NEXUS AI is a local-first platform for virtual
companies staffed by AI employees. Contributions of all sizes are welcome:
bug reports, fixes, features, docs, and translations.

## Ground rules

- Be kind — see our [Code of Conduct](CODE_OF_CONDUCT.md).
- Security issues: do **not** open a public issue; follow
  [SECURITY.md](SECURITY.md).
- Never commit secrets, API keys, real `.env` files, databases, or personal
  data. Test fixtures must use obviously fake values (e.g. `example.com`).

## Development setup

Prerequisites: Python 3.12+, Node.js 22.12+ (or 20.19+), npm, GNU make.

```bash
git clone https://github.com/yousefelsisy/nexus-ai.git
cd nexus-ai
make install   # creates backend/.venv
make dev        # backend 127.0.0.1:8000 + frontend 127.0.0.1:5173
```

## Before you open a pull request

```bash
make test       # backend pytest + frontend vitest + desktop node tests — must pass
make lint       # backend ruff + frontend eslint
python3 frontend/scripts/i18n-audit.py   # 57 locales, key parity
cd frontend && npm run typecheck
```

- Keep changes small and focused; one topic per PR.
- Add or update tests for behavior changes.
- Backend authorization is the security boundary: never rely on hiding UI.
- Keep the app local-first: default bind stays `127.0.0.1`; LAN exposure
  stays explicit opt-in with warnings.
- Update the relevant doc in `docs/` when behavior or architecture changes.
- UI text: the interface is multi-language (57 languages, 905 keys, full parity (machine-assisted; native review welcome)). Add new
  strings through the i18n layer rather than hardcoding them, and keep RTL
  layouts working.

## Pull requests

1. Fork, branch from `main`, and make your change.
2. Fill in the PR template: what changed, why, and how you tested it.
3. CI (backend tests, frontend tests + typecheck, desktop tests, i18n
   audit, frontend build, lint) must be green.

## Reporting bugs / requesting features

Use the issue templates. For bugs include: OS, how you run NEXUS AI (dev
mode or desktop build + version), steps to reproduce, expected vs. actual
behavior, and relevant logs with secrets/personal data removed.

## License

By contributing, you agree your contributions are licensed under the
[MIT License](LICENSE).
