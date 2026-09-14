.PHONY: up down logs test test-py test-telephony test-web bench seed

up:
	docker compose up --build

down:
	docker compose down

logs:
	docker compose logs -f

test: test-py test-telephony test-web

test-py:
	cd services/ai-orchestrator && pytest -v

test-telephony:
	cd apps/telephony-gateway && npm test

test-web:
	cd apps/web && npm run typecheck && npm run build

seed:
	curl -X POST http://localhost:8000/api/v1/kb/seed

bench:
	python benchmarks/run_latency_benchmark.py
	python benchmarks/run_rag_evaluation.py
