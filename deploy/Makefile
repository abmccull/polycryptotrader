.PHONY: build push deploy logs stop restart status

IMAGE := polybot
TAG := latest
REGISTRY ?= ghcr.io/$(shell whoami)
VPS ?= polybot-vps

build:
	docker build -t $(IMAGE):$(TAG) ..

push: build
	docker tag $(IMAGE):$(TAG) $(REGISTRY)/$(IMAGE):$(TAG)
	docker push $(REGISTRY)/$(IMAGE):$(TAG)

deploy:
	ssh $(VPS) 'cd /opt/polybot && docker compose pull && docker compose up -d'

logs:
	ssh $(VPS) 'cd /opt/polybot && docker compose logs -f --tail=100'

stop:
	ssh $(VPS) 'cd /opt/polybot && docker compose down'

restart:
	ssh $(VPS) 'cd /opt/polybot && docker compose restart'

status:
	ssh $(VPS) 'cd /opt/polybot && docker compose ps'

# Local development
dev:
	cd .. && uv run python -m polybot --config config/settings.yaml --log-level DEBUG

test:
	cd .. && uv run pytest tests/ -v

lint:
	cd .. && uv run ruff check src/ tests/

paper:
	cd .. && POLYBOT_MODE=paper uv run python -m polybot
