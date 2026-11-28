#!/usr/bin/env bash
# qml-lint.sh — fail on QML that the installed Qt cannot load.
#
# Runs qmllint over the overlay and settings-window QML and fails only on the
# errors that break loading at runtime: properties or types the Qt version does
# not have (e.g. Shape.preferredRendererType is Qt >= 6.6, so it made the whole
# ring fail to load on Qt 6.4) and missing QML modules. Style warnings and the
# "unqualified access" notes for C++ context properties are ignored.
#
#   tools/qml-lint.sh            # uses /usr/lib/qt6/bin/qmllint
#   QMLLINT=/path/to/qmllint tools/qml-lint.sh
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
QMLLINT="${QMLLINT:-/usr/lib/qt6/bin/qmllint}"
FATAL='no property .* exists|is not a type|not installed|Cannot assign to non-existent|could not be found'

if [[ ! -x "${QMLLINT}" ]]; then
    echo "qml-lint: ${QMLLINT} not found (Debian/Ubuntu: qt6-declarative-dev-tools)" >&2
    exit 2
fi

status=0
for dir in "${HERE}/overlay/qml" "${HERE}/config-ui/qml"; do
    for file in "${dir}"/*.qml; do
        out="$("${QMLLINT}" -I "${dir}" "${file}" 2>&1)"
        if grep -E -q "${FATAL}" <<<"${out}"; then
            echo "::error file=${file#"${HERE}"/}::QML that this Qt cannot load"
            grep -E "${FATAL}" <<<"${out}"
            status=1
        fi
    done
done
[[ ${status} -eq 0 ]] && echo "qml-lint: all QML loads on $("${QMLLINT}" --version 2>&1 | head -1)"
exit "${status}"
