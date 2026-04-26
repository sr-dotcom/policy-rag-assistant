.PHONY: test e2e lint

test:
	.venv/bin/python3 -m pytest -q

e2e:
	.venv/bin/python3 -m pytest tests/e2e/ -v -o addopts="" --base-url=https://policy.gnsr.dev

lint:
	.venv/bin/ruff check .
