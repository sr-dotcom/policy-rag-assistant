.PHONY: test e2e lint screenshots

test:
	.venv/bin/python3 -m pytest -q

e2e:
	.venv/bin/python3 -m pytest tests/e2e/ -v -o addopts="" --base-url=https://policy.gnsr.dev

lint:
	.venv/bin/ruff check .

screenshots:
	.venv/bin/python3 -m tests.e2e.capture_screenshots
