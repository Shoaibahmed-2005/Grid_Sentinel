.PHONY: up down seed test lint

up:
	docker compose up -d --build

down:
	docker compose down

seed:
	python -m alembic -c db/alembic.ini upgrade head
	python -m sim.run_sim --seed-db

test:
	pytest

lint:
	ruff check .
