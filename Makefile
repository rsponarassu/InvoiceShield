.PHONY: setup dev test seed demo fraudlab lint

PYTHON ?= python

setup:
	$(PYTHON) -m pip install -r requirements.txt

dev:
	$(PYTHON) -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

test:
	$(PYTHON) -m pytest -v

seed:
	$(PYTHON) -m scripts.seed

demo:
	$(PYTHON) -m scripts.demo

fraudlab:
	$(PYTHON) -m scripts.fraudlab

lint:
	$(PYTHON) -m ruff check app tests scripts samples
