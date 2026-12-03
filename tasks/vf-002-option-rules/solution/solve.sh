#!/usr/bin/env bash
set -euo pipefail
cd /app
git apply --check /solution/reference.patch
git apply /solution/reference.patch
