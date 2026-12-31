#!/usr/bin/env bash
# Keep the entire program in a function so a truncated pipe cannot install anything.
pan_eu_install() (
    set -eu
    case "$(uname -s)" in
        Linux) ;;
        Darwin) echo "The macOS installer is planned but not available yet. See the macOS layout files in the repository." >&2; exit 1 ;;
        *) echo "This installer currently supports Linux only." >&2; exit 1 ;;
    esac
    command -v python3 >/dev/null || { echo "Python 3.9 or later is required." >&2; exit 1; }
    python3 -Ic 'import sys; sys.exit(sys.version_info < (3, 9))' ||
        { echo "Python 3.9 or later is required." >&2; exit 1; }

    if [[ -n ${BASH_SOURCE[0]:-} && ${BASH_SOURCE[0]} != "$BASH" && ${BASH_SOURCE[0]} != bash ]]; then
        root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
        if [[ -f "$root/tools/install_linux.py" ]]; then
            exec python3 -I "$root/tools/install_linux.py" "$@"
        fi
    fi

    # Fetch a single repository snapshot so code and layout files stay in sync.
    command -v curl >/dev/null || { echo "Install curl or use the offline package." >&2; exit 1; }
    work=$(mktemp -d)
    trap 'rm -rf -- "$work"' EXIT
    curl -fsSL --proto '=https' --proto-redir '=https' \
        https://codeload.github.com/pmdci/pan-eu-kbd/zip/refs/heads/main -o "$work/source.zip"
    python3 -I -m zipfile -e "$work/source.zip" "$work"
    python3 -I "$work/pan-eu-kbd-main/tools/install_linux.py" "$@"
)
pan_eu_install "$@"
