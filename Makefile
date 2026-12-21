.PHONY: up down seed check test eval reset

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

eval:
	cd backend && python -I eval/run_eval.py

reset:
	docker compose exec backend python -m app.seed --reset
