#!/usr/bin/env bash
# Extract Sphinx gettext .pot catalogs and update Spanish (es) & Italian (it) .po files.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
SPHINX_PYTHONPATH="$SCRIPT_DIR/.venv/lib/python3.10/site-packages"
POT_DIR="$SCRIPT_DIR/_build/gettext"
NARRATIVE_DOCS=(index credits quickstart architecture oxiapp realtime forms_sessions studio)

PYTHONPATH="$SPHINX_PYTHONPATH" python3 -m sphinx -b gettext "$SCRIPT_DIR" "$POT_DIR"

for lang in es it; do
    OUT_DIR="$SCRIPT_DIR/locale/$lang/LC_MESSAGES"
    mkdir -p "$OUT_DIR"
    for doc in "${NARRATIVE_DOCS[@]}"; do
        pot="$POT_DIR/$doc.pot"
        po="$OUT_DIR/$doc.po"
        if [[ -f "$po" ]]; then
            msgmerge --update --backup=none --quiet "$po" "$pot"
        else
            sed "s/^\"MIME-Version:/\"Language: ${lang}\\\\n\"\n\"MIME-Version:/" "$pot" > "$po"
        fi
    done
done

echo "✅ Updated docs/locale/{es,it}/LC_MESSAGES/*.po from $POT_DIR"
