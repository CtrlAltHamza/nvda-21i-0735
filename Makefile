.PHONY: test train

test:
	docker compose run --rm --no-deps api python -m pytest -q

train:
	docker compose run --rm --no-deps api python train.py --data /app/data/nvda.csv --version nvda-local
