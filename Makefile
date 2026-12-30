.PHONY: infra-up infra-down api-dev api-migrate api-seed api-test openapi export-contracts package-sdk web-dev web-build

infra-up:
	docker compose up -d

infra-down:
	docker compose down

api-migrate:
	cd apps/api && .venv/bin/alembic upgrade head

api-seed:
	cd apps/api && .venv/bin/python -m app.seed

api-dev:
	cd apps/api && .venv/bin/uvicorn app.main:app --reload --port 8000

api-test:
	cd apps/api && .venv/bin/pytest -v

openapi:
	cd apps/api && .venv/bin/python -c "import json; from app.main import app; print(json.dumps(app.openapi(), indent=2))" > ../../docs/architecture/openapi.json

export-contracts: openapi
	cd apps/api && .venv/bin/python scripts/export_agent_schemas.py

package-sdk:
	cd apps/api && .venv/bin/python scripts/package_agent_sdk.py

web-dev:
	npm --prefix apps/web run dev

web-build:
	npm --prefix apps/web run build
