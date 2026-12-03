#!/usr/bin/env bash
set -euo pipefail
cd /app
mkdir -p /logs/verifier
exec python /tests/grade.py evaluate --logs /logs/verifier
