UV ?= uv
UVX ?= uvx
RUFF ?= $(UV) run ruff
TYPOS ?= typos

test-filter := $(if $(strip $(filter)),-k '$(filter)')

.DEFAULT_GOAL := help

.PHONY: help
help: ## Print help for targets with comments.
	@echo "Usage: make [target...] [VAR=foo VAR2=bar...]"
	@echo ""
	@grep -Eh '^[a-zA-Z0-9._-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

.PHONY: deps
deps: ## Install dependencies.
	$(UV) sync --extra ps

.PHONY: outdated
outdated: ## List outdated dependencies.
	$(UVX) uv-outdated

.PHONY: upgrade
upgrade: ## Upgrade dependencies.
	$(UV) sync --extra ps --upgrade

.PHONY: format
format: ## Apply lint and code style fixes.
	$(RUFF) check --fix .
	$(RUFF) format .

.PHONY: check
check: ## Check all code.
	$(UV) lock --check
	$(RUFF) check .
	$(RUFF) format --check --diff .
	$(TYPOS)

.PHONY: test
test: ## Run tests. [filter=<pattern>] [REDIS_VERSION=<image tag>] [REDIS_HOST=<host>] [REDIS_PORT=<port>] [REDIS_DB=<number>]
	$(UV) run --extra ps coverage run --branch --source=qless -m unittest discover -s test -t test -v $(test-filter)

.PHONY: clean
clean: ## Remove build, bytecode and coverage files.
	# Remove the build
	rm -rf build dist
	# And all of our pyc files
	find . -path ./.venv -prune -o -name '*.pyc' -print | xargs -n 100 -r rm
	# And lastly, .coverage files
	find . -path ./.venv -prune -o -name .coverage -print | xargs -r rm
