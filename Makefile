IMAGE_NAME   ?= opsclub/cloudflare-cdn-assets-manager
IMAGE_TAG    ?= main
CONTAINER    ?= cloudflare-cdn-assets-manager-dev
PORT         ?= 8000
VENV         ?= .venv
PYTHON       ?= python3

.DEFAULT_GOAL := help

.PHONY: help install dev build push buildx run stop logs clean

help:
	@echo ""
	@echo "  CDN Image Uploader — available targets"
	@echo ""
	@echo "  install   Create .venv and install Python dependencies"
	@echo "  dev       Start the app locally (hot-reload, uses .venv)"
	@echo "  build     Build the Docker image"
	@echo "  push      Push the Docker image to Docker Hub"
	@echo "  buildx    Build multi-platform image (amd64 + arm64) and push"
	@echo "  run       Run the Docker container"
	@echo "  stop      Stop and remove the Docker container"
	@echo "  logs      Tail container logs"
	@echo "  clean     Remove image and container"
	@echo ""

# ── Local dev ─────────────────────────────────────────────────

$(VENV)/.done: requirements.txt
	$(PYTHON) -m venv $(VENV)
	$(VENV)/bin/pip install --upgrade pip
	$(VENV)/bin/pip install -r requirements.txt
	@touch $(VENV)/.done

install: $(VENV)/.done

dev: $(VENV)/.done
	$(VENV)/bin/uvicorn app.main:app --host 0.0.0.0 --port $(PORT) --reload

# ── Docker ────────────────────────────────────────────────────

build:
	docker build -t $(IMAGE_NAME):$(IMAGE_TAG) .

push: build
	docker push $(IMAGE_NAME):$(IMAGE_TAG)
	@echo "Pushed $(IMAGE_NAME):$(IMAGE_TAG)"

buildx:
	docker buildx build \
		--platform linux/amd64,linux/arm64 \
		-t $(IMAGE_NAME):$(IMAGE_TAG) \
		--push \
		.
	@echo "Built and pushed multi-platform $(IMAGE_NAME):$(IMAGE_TAG)"

run: build
	docker run --rm -d \
		--name $(CONTAINER) \
		--env-file .env \
		-p $(PORT):8000 \
		$(IMAGE_NAME):$(IMAGE_TAG)
	@echo "Running at http://localhost:$(PORT)"

stop:
	docker stop $(CONTAINER) 2>/dev/null || true
	docker rm  $(CONTAINER) 2>/dev/null || true

logs:
	docker logs -f $(CONTAINER)

clean: stop
	docker rmi $(IMAGE_NAME):$(IMAGE_TAG) 2>/dev/null || true
	rm -rf $(VENV)
