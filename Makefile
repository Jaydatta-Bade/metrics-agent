PROJECT_ID ?= $(shell gcloud config get-value project 2>/dev/null)
REGION     ?= asia-south1
IMAGE      := $(REGION)-docker.pkg.dev/$(PROJECT_ID)/agents/metrics-agent
PYTHON     ?= python3
TAG        ?= dev-$(shell git rev-parse --short HEAD 2>/dev/null || echo local)

.PHONY: install test lint run build push deploy-staging evals

install:  ## Create venv and install dev dependencies
	$(PYTHON) -m venv .venv && .venv/bin/pip install -r requirements-dev.txt

test:  ## Unit tests (no cloud calls)
	.venv/bin/pytest -q

lint:
	.venv/bin/ruff check app tests evals

run:  ## Run the API locally on :8080 using your gcloud ADC credentials
	set -a && . ./.env && set +a && .venv/bin/uvicorn app.main:app --reload --port 8080

build:  ## Build for Cloud Run's linux/amd64 (needed on Apple Silicon)
	docker buildx build --platform linux/amd64 -t $(IMAGE):$(TAG) --load .

push: build
	docker push $(IMAGE):$(TAG)

deploy-staging: push  ## Manual deploy; CI does this automatically
	gcloud run deploy metrics-agent-staging --image $(IMAGE):$(TAG) --region $(REGION) \
	  --service-account metrics-agent-runtime@$(PROJECT_ID).iam.gserviceaccount.com \
	  --no-allow-unauthenticated --memory 1Gi --max-instances 3 \
	  --labels app=metrics-agent,env=staging \
	  --set-env-vars GOOGLE_CLOUD_PROJECT=$(PROJECT_ID),GOOGLE_CLOUD_LOCATION=global,GOOGLE_GENAI_USE_ENTERPRISE=TRUE,APP_ENV=staging

evals:  ## Run the eval set against staging
	EVAL_ID_TOKEN=$$(gcloud auth print-identity-token) .venv/bin/python evals/run_evals.py \
	  --url $$(gcloud run services describe metrics-agent-staging --region $(REGION) --format 'value(status.url)')
