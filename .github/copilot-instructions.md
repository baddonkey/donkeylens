# Copilot Instructions — donkeylens

## Project Overview

Cross-platform desktop application for indexing, searching, browsing, and
tagging image and video libraries. Scans folders, extracts metadata with
ExifTool, stores it in an encrypted SQLite index, and provides full-text search
and optional local AI image search.
See [README.md](../README.md) for the full overview.

Consult the relevant specification when changing project behavior:

- [Project Specification](../docs/specs/project-spec.md)
- [Image Sets Specification](../docs/specs/sets-spec.md)
- [Custom Tagging Specification](../docs/specs/tagging-spec.md)

## Tech Stack

- Python 3.11+
- PySide6 + QML (Qt Quick / Material style)
- Type hints everywhere, mypy-strict compatible
- Dependency management: uv with `pyproject.toml` and `uv.lock`
- Testing: pytest
- Distribution: PyInstaller bundles in native installers (MSI, DMG, DEB, RPM)

## Project Structure

```
src/donkeylens/
├── data/                          # Repository layer — SQLCipher, Vec1, search queries
├── indexing/                      # Folder scan, metadata, AI indexing, duplicates, recycle bin
├── mcp/                           # Optional local MCP server
├── models/                        # Domain types
├── tagging/                       # Sidecars, custom tags, derivative export
├── ui/                            # PySide6 + QML adapter
│   ├── app_main.py
│   ├── qml/                       # QML views
│   ├── models/                    # Qt list models exposed to QML
│   ├── providers/                 # QQuickImageProviders
│   ├── view_models/               # AppController & friends
│   └── workers/                   # Background workers
├── utils/                         # Caches, encryption, AI device, rendering helpers
├── i18n/                          # gettext translator + .po/.mo catalogs
├── config.py                      # App configuration
└── app.py                         # GUI entry point
tests/                             # Mirrors src/ structure
```

## Build & Run

```bash
uv sync --locked --no-default-groups --extra dev --python 3.13   # Install in dev mode
uv run --no-sync donkeylens                                      # Launch GUI
uv run --no-sync donkeylens --db animals                         # Launch with named database
```

Never install with `pip install -e .`: it ignores `uv.lock`, so local versions
drift from CI and release builds. Change dependencies through `uv lock`.

## Testing

Activate the venv and run pytest from the project root:

```bash
pytest              # Run all tests
pytest -x           # Stop on first failure
pytest --tb=short   # Shorter tracebacks
```

### Running the full suite reliably (agent notes)

**Agents: use the `/run-tests` skill** ([SKILL.md](skills/run-tests/SKILL.md)).
It starts `scripts/run_tests_logged.py --detach` and then repeats the 8-second
`--wait` until the last line is `RUN-STATUS: PASSED|FAILED|RUNNER_DEAD`. The agent
terminal returns early from commands running longer than ~10 s, so never run the
full suite as one blocking terminal command. Each run is written to
`logs/test-runs/<stamp>/` (`summary.txt` lists failed tests and crashed or
timed-out groups).

The full suite loads QtWebEngine, torch, and Vec1 native libraries. Two hard-won
rules keep runs from hanging or crashing:

1. **Never capture the suite's stdout through a pipe.** QtWebEngine leaves a
   native GPU/vsync thread (`QDxgiVSyncService`) alive at process exit. If a
   parent reads the child's stdout via an OS pipe (`subprocess.run(...,
   capture_output=True)` or a shell `|`), that leaked thread keeps the pipe's
   write end open and the parent blocks **forever** on EOF — even though pytest
   already finished. Redirect to a **file** instead (`stdout=<file>`), which has
   no EOF-deadlock. Set `PYTHONUNBUFFERED=1` so output isn't lost when
   `tests/conftest.py` calls `os._exit()` at session finish.
2. **Always run with `pytest-timeout` armed** so a wedged test self-aborts with
   a stack dump instead of hanging. The default `timeout = 120` /
   `timeout_method = "thread"` lives in `[tool.pytest.ini_options]`.


**AI tests must never download the CLIP model.** `AiIndexerService` tests mock
the model by patching the module globals
`donkeylens.indexing.ai_indexer_service._cached_model` /
`_cached_preprocess`, or by setting `service._model` (honored by
`_ensure_model_loaded`). A test that triggers the real ~605 MB download will
fill the disk (each run writes to a fresh temp dir) and cause the very
crashes/hangs above. If tests start hanging, **check free disk space first**.

## Conventions

- Follow the standards defined in the `senior-python-engineer` agent for
  design, testing, and code style.
- Use `src/` layout with a top-level package.
- Separate domain logic from infrastructure (ports & adapters / hexagonal style).
- Keep modules small and focused — one concept per module.
- Name tests descriptively: `test_<unit>_<scenario>_<expected>`.

## Agent Reference

| Agent | Purpose |
|-------|---------|
| [senior-python-engineer](agents/senior-python-engineer.md) | Default coding agent — senior IC style, opinionated on design, testing, and Python standards |
| [code-reviewer](agents/code-reviewer.agent.md) | Read-only code review — SOLID, tests, types, coupling |
| [documentation](agents/documentation.agent.md) | User manual, README, release notes, and documentation artifacts including the PDF |

## Customizations

| Type | Name | Purpose |
|------|------|---------|
| Instruction | `testing-conventions` | Auto-applied to `tests/**` — naming, AAA structure, fixture patterns |
| Instruction | `documentation-workflow` | Auto-applied to `docs/user-manual.*` — consult the documentation agent and regenerate the PDF |

## Agent Behaviour Rules

- **Only commit or push when the user explicitly asks for it in the prompt.**
  Do not commit, stage, or push as a side-effect of any other task.
