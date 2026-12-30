#!/usr/bin/env bash
set -euo pipefail

echo "Syncing environment with uv..."
uv sync

echo "Running ruff check..."
uv run ruff check custom_components/meraki_ha tests/

echo "Running ruff format check..."
uv run ruff format --check custom_components/meraki_ha

echo "Running bandit..."
uv run bandit -r custom_components/meraki_ha/ -c .bandit.yaml

echo "Running pytest..."
uv run pytest

echo "All checks passed!"
