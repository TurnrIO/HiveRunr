.PHONY: dev build install test lock lock-upgrade

# Runs uv in the same Python image as the app, so only Docker is needed.
UV_LOCK = docker run --rm -u $$(id -u):$$(id -g) -e HOME=/tmp -v "$(CURDIR)":/w -w /w python:3.11-slim sh -c \
	'pip install -q --user --no-warn-script-location uv==0.14.0 && /tmp/.local/bin/uv pip compile requirements.txt \
	-o requirements.lock --universal --python-version 3.11 --generate-hashes --no-header -q $(1)'

# Continuously rebuild the frontend into app/static/dist/ as files change.
# FastAPI's --reload picks up the updated HTML/JS immediately.
dev:
	cd frontend && npm run dev

# One-off production build into app/static/dist/
build:
	cd frontend && npm run build

# Install / update npm dependencies (run after pulling changes to package.json)
install:
	cd frontend && npm install

# Run the Python test suite
test:
	python -m pytest tests/ --ignore=tests/integration -q

# Update requirements.lock after editing requirements.txt (keeps other versions)
lock:
	$(call UV_LOCK,)

# Move every Python package to the newest version requirements.txt allows
lock-upgrade:
	$(call UV_LOCK,--upgrade)
