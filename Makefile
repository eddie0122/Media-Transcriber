# Entry points for the Media Transcriber backend.

PYTHON ?= $(shell if [ -x /opt/miniconda3/bin/python3 ]; then echo /opt/miniconda3/bin/python3; else echo python3; fi)

.PHONY: inference start stop status up down logs venv test test-env test-boot test-plugin-repo e2e

# Native MLX inference service on the Apple Silicon GPU (foreground).
inference:
	./inference/run.sh

# Start the whole stack: Docker, inference, plugin repo and API.
start:
	./boot.sh start

# Stop the Docker API and the inference service.
stop:
	./boot.sh stop

# Show what is running.
status:
	./boot.sh status

# Dockerised API gateway.
up:
	docker compose up -d --build api

down:
	docker compose down

logs:
	docker compose logs -f api

# Create the virtualenvs and install the test dependencies when missing.
venv:
	@if [ ! -x inference/.venv/bin/python ]; then \
		$(PYTHON) -m venv inference/.venv; \
	fi
	@inference/.venv/bin/python -c 'import pytest, fastapi' >/dev/null 2>&1 || \
		inference/.venv/bin/pip install -r inference/requirements-dev.txt
	@if [ ! -x api/.venv/bin/python ]; then \
		$(PYTHON) -m venv api/.venv; \
	fi
	@api/.venv/bin/python -c 'import pytest, fastapi, respx' >/dev/null 2>&1 || \
		api/.venv/bin/pip install -r api/requirements-dev.txt

# Run both test suites.
test: venv test-env test-boot test-plugin-repo
	cd inference && .venv/bin/python -m pytest -q
	cd api && .venv/bin/python -m pytest -q

# Test the .env loader and API URL resolution.
test-env:
	scripts/test_load_env.sh

# Test boot.sh (syntax, usage, plist) without starting services.
test-boot:
	scripts/test_boot.sh

# Test the Jellyfin plugin repository manifest generator.
test-plugin-repo: venv
	api/.venv/bin/python -m pytest -q jellyfin-plugin/test_make_manifest.py

# Transcribe the Korean sample end to end through Docker -> host MLX.
e2e:
	scripts/e2e.sh media/meeting_korean.mp4 ko
