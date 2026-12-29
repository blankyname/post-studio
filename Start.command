#!/bin/sh
cd "$(dirname "$0")" || exit 1
if command -v python3 >/dev/null 2>&1 && python3 -I -B -c "import sys; sys.exit(sys.version_info < (3, 9))"; then
  exec python3 -I -B -X utf8 publisher.py "$@"
fi
printf '%s\n' "Нужен Python 3.9 или новее. Откройте https://www.python.org/downloads/"
exit 1
