.PHONY: up down seed check test

up:
	docker compose up --build -d

down:
	docker compose down

seed:
	docker compose exec backend python -m app.seed

check:
	docker compose exec backend python -m app.checker

test:
	cd backend && python -m pytest tests/ -v
