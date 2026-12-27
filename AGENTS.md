# Oxi Project Agent Guidelines

## Release Workflow

Whenever you finish a meaningful code or documentation modification in this repository:

1. **Offer to run the release workflow** (do not push to GitHub or upload to PyPI without confirmation unless the user explicitly asked to release/publish in their request).
2. When the user confirms—or explicitly asks to **release**, **publish**, or **bump & release**—follow the `release-oxi` skill (`.agents/skills/release-oxi/SKILL.md`):
   - Increment the patch version by `+1` in `oxi/_version.py` (preserving two-digit zero-padding, e.g. `1.6.07` -> `1.6.08`) and sync `Current version` in `README.md`.
   - Prepend a dated Keep a Changelog entry to `CHANGELOG.md` describing the changes made.
   - When narrative docs in `docs/` changed, run `./docs/update_i18n.sh`, translate any new/fuzzy deltas in `docs/locale/{es,it}/LC_MESSAGES/*.po`, and verify strict `sphinx -W` builds for `en`, `es`, and `it`.
   - Sync with GitHub via `./update_git.sh`.
   - Build and upload to PyPI via `./setup.sh`.

## Project Conventions

- **Version single source of truth**: `oxi/_version.py` (re-exported by `oxi/__init__.py` and `oxi/__about__.py`).
- **Configuration single source of truth**: `oxi/config.py` (`DEFAULT_CONFIG` merged with `CWD/config.json`).
- **Secrets hygiene**: Never commit, print, or echo the contents of `setup.sh`.
