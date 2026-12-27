---
name: release-oxi
description: >-
  Execute the Oxi release workflow after code or documentation modifications:
  bump the patch version in oxi/_version.py (+1, zero-padded), prepend a dated
  Keep a Changelog entry to CHANGELOG.md, push to GitHub via ./update_git.sh,
  and publish to PyPI via ./setup.sh. Use when the user asks to release,
  publish, or bump and upload a new Oxi version, or confirms releasing after a
  change.
---

# Release Oxi Workflow

Follow these steps in order whenever releasing a new version of `oxi`.

## Safety Pre-Checks

- Never commit, print, or log secrets from `setup.sh` (it is gitignored and contains the PyPI upload token).
- Ensure `oxi/server` is the lightweight `oxi/server.stub` placeholder (`<= 4096` bytes) during `python3 -m build` so a platform-specific compiled ELF binary is never bundled into the `py3-none-any` wheel (`setup.sh` handles this automatically by stashing and restoring any locally compiled binary via an `EXIT` trap).
- Confirm with the user before running `./update_git.sh` and `./setup.sh` unless the user explicitly requested a release in the current turn (PyPI versions are immutable once uploaded).

## Steps

1. **Review pending changes**
   - Run `git status` and `git diff --stat` (and `git diff` as needed) to understand all modifications since the last release and verify no temporary or ignored files will be committed unintentionally.

2. **Bump the version in `oxi/_version.py` and `README.md`**
   - Read `oxi/_version.py` and increment the patch component by `+1`, preserving two-digit zero-padding (e.g., `1.6.07` -> `1.6.08`, `1.6.09` -> `1.6.10`), unless the user explicitly requested a minor or major bump.
   - Update the `Current version: <strong>X.Y.ZZ</strong>` line near the top of `README.md` to match the new version.
   - Verify the resolved version with:
     ```bash
     ./showversion.sh
     ```

3. **Update `CHANGELOG.md`**
   - Prepend a new section directly below the header `---` divider in `CHANGELOG.md`, using Keep a Changelog format:
     ```markdown
     ## [<new_version>] - YYYY-MM-DD — <Short Descriptive Title>

     ### Added
     - ...

     ### Changed
     - ...

     ### Fixed
     - ...
     ```
   - Include only the subsections (`Added`, `Changed`, `Fixed`, `Removed`) that apply to the actual changes in the diff.

4. **Verify documentation & sync i18n translations (when docs or docstrings changed)**
   - If any narrative doc in `docs/` (`index.md`, `credits.md`, `quickstart.md`, `architecture.md`, `oxiapp.md`, `realtime.md`, `forms_sessions.md`, `studio.md`) changed:
     - Run `./docs/update_i18n.sh` to refresh `docs/locale/{es,it}/LC_MESSAGES/*.po`.
     - Translate any new or `#, fuzzy` entries in `docs/locale/es/LC_MESSAGES/*.po` and `docs/locale/it/LC_MESSAGES/*.po`, removing `#, fuzzy` once updated, and validate with `msgfmt --check -o /dev/null`.
   - Run strict Sphinx builds to ensure zero warnings across all languages:
     ```bash
     PYTHONPATH=docs/.venv/lib/python3.10/site-packages python3 -m sphinx -W -b html -D language=en docs docs/_build/html
     PYTHONPATH=docs/.venv/lib/python3.10/site-packages python3 -m sphinx -W -b html -D language=es docs docs/_build/html_es
     PYTHONPATH=docs/.venv/lib/python3.10/site-packages python3 -m sphinx -W -b html -D language=it docs docs/_build/html_it
     ```

5. **Sync with GitHub**
   - Run `./update_git.sh` (stages all changes, commits as `v. <version>` using `./showversion.sh`, and pushes to GitHub).
   - Note: `git push` requires network access.

6. **Build and publish to PyPI**
   - Run `./setup.sh` (cleans `dist/`/`build/`/`*.egg-info`, runs `python3 -m build`, `twine check dist/*`, and uploads to PyPI).
   - Note: `twine upload` requires network access; run `./setup.sh` directly without printing its contents.

7. **Report completion**
   - Summarize the released version, changelog highlights, GitHub push status, and PyPI upload status.
