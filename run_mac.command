#!/bin/bash
# A double-click in Finder starts the application (on the first start it installs the missing libraries; needs Python 3.10+ from python.org).
# If macOS blocks the double-click, run it from the Terminal:  ./run.sh
exec "$(cd "$(dirname "$0")" && pwd)/run.sh" "$@"
