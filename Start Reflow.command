#!/bin/bash
cd -- "$(dirname -- "$0")" || exit 1
for reflow_python in .venv/bin/python python3.13 python3.12 python3.11 python3 python; do
    if "$reflow_python" -c 'import sys; sys.exit(not ((3,11) <= sys.version_info[:2] < (3,14)))' 2>/dev/null; then
        exec "$reflow_python" scripts/bootstrap.py "$@"
    fi
done
printf '%s\n' 'Reflow needs Python 3.11–3.13. Install Python 3.13 from https://www.python.org/downloads/ then open this launcher again.'
read -r -p 'Press Enter to close…' reflow_reply
exit 1
