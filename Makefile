# ==========================================
# Adaptive Deduplication Study - Makefile
# ==========================================

PYTHON ?= python3
GO ?= go

# Change this value if Java 8 is installed elsewhere.
JAVA8_HOME ?= /usr/lib/jvm/java-8-openjdk-amd64

REDIS_PORT ?= 6380
REDIS_PIDFILE ?= /tmp/redis-tlbf.pid
REDIS_LOGFILE ?= /tmp/redis-tlbf.log

VENV_PYTHON := .venv/bin/python

.PHONY: help check setup submodules python-env build test ablation \
        build-pdd build-pdd-bridge build-boom build-tlbf \
        redis-start redis-stop clean


# ==========================================
# Help
# ==========================================

help:
	@echo ""
	@echo "Adaptive Deduplication Study"
	@echo ""
	@echo "Available commands:"
	@echo "  make check          Check system dependencies"
	@echo "  make setup          Prepare the complete project"
	@echo "  make submodules     Initialize Git submodules"
	@echo "  make python-env     Create Python environment and install requirements"
	@echo "  make build          Compile all algorithm implementations"
	@echo "  make build-pdd      Compile PDD using Java 8"
	@echo "  make build-boom     Download dependencies and compile BoomFilters"
	@echo "  make build-tlbf     Compile modified RedisBloom"
	@echo "  make redis-start    Start Redis with the TLBF module"
	@echo "  make redis-stop     Stop the project's Redis instance"
	@echo "  make test           Run injector unit tests"
	@echo "  make ablation       Run the full S1-S7 ablation (needs Redis + bridges)"
	@echo "  make clean          Remove regenerable build artifacts"
	@echo ""
	@echo "Experiments are executed directly through Python."
	@echo ""


# ==========================================
# Check system dependencies
# ==========================================

check:
	@set -eu; \
	for tool in git python3 go make gcc redis-server redis-cli; do \
		if ! command -v "$$tool" >/dev/null 2>&1; then \
			echo "ERROR: Required tool not found: $$tool"; \
			exit 1; \
		fi; \
	done; \
	echo "Basic system dependencies found."; \
	if [ ! -x "$(JAVA8_HOME)/bin/java" ] || \
	   [ ! -x "$(JAVA8_HOME)/bin/javac" ]; then \
		echo "ERROR: Java JDK 8 not found at $(JAVA8_HOME)"; \
		echo "Specify its location with:"; \
		echo "  make setup JAVA8_HOME=/path/to/java-8"; \
		exit 1; \
	fi; \
	JAVA_VERSION=$$("$(JAVA8_HOME)/bin/java" -version 2>&1 | \
		sed -n '1s/.*version "\([^"]*\)".*/\1/p'); \
	case "$$JAVA_VERSION" in \
		1.8*) echo "Java 8 detected: $$JAVA_VERSION" ;; \
		*) echo "ERROR: Java 8 is required. Found: $$JAVA_VERSION"; exit 1 ;; \
	esac; \
	echo "Python: $$($(PYTHON) --version 2>&1)"; \
	echo "Go: $$($(GO) version)"; \
	echo "Redis: $$(redis-server --version)"


# ==========================================
# Prepare the complete project
# ==========================================

setup: check
	$(MAKE) submodules
	$(MAKE) python-env
	$(MAKE) build
	@echo ""
	@echo "Project setup completed successfully."
	@echo "Activate the Python environment with:"
	@echo "  source .venv/bin/activate"
	@echo ""


# ==========================================
# Git submodules
# ==========================================

submodules:
	@git submodule update --init --recursive
	@echo "Git submodules are ready."


# ==========================================
# Python environment
# ==========================================

python-env:
	@if [ ! -x "$(VENV_PYTHON)" ]; then \
		echo "Creating Python virtual environment..."; \
		$(PYTHON) -m venv .venv; \
	fi
	@$(VENV_PYTHON) -m pip install --upgrade pip
	@$(VENV_PYTHON) -m pip install -r requirements.txt
	@echo "Python environment is ready."


# ==========================================
# Build all implementations
# ==========================================

build: check build-pdd-bridge build-boom build-tlbf
	@echo ""
	@echo "All algorithm implementations compiled successfully."


# ==========================================
# PDD - Java 8
# ==========================================

build-pdd:
	@echo "Compiling PDD with Java 8..."
	@cd external/PDD && \
		JAVA_HOME="$(JAVA8_HOME)" \
		PATH="$(JAVA8_HOME)/bin:$$PATH" \
		./gradlew build

build-pdd-bridge: build-pdd
	@echo "Compiling PDD Java Bridge..."
	@mkdir -p java_bridge/build
	@"$(JAVA8_HOME)/bin/javac" \
		-cp external/PDD/build/libs/PDD.jar \
		-d java_bridge/build \
		java_bridge/PddBridge.java


# ==========================================
# BoomFilters - Go
# ==========================================

build-boom:
	@echo "Downloading BoomFilters dependencies..."
	@cd go_bridge && $(GO) mod download
	@echo "Compiling BoomFilters Go Bridge..."
	@mkdir -p go_bridge/build
	@cd go_bridge && $(GO) build -o build/boom_bridge .


# ==========================================
# TLBF - RedisBloom
# ==========================================

build-tlbf:
	@echo "Compiling modified RedisBloom..."
	@$(MAKE) -C external/TLBF clean
	@$(MAKE) -C external/TLBF CFLAGS="-fcommon"
	@test -f external/TLBF/redisbloom.so || \
		(echo "ERROR: redisbloom.so was not generated."; exit 1)
	@echo "RedisBloom module compiled successfully."


# ==========================================
# Redis service for TLBF
# ==========================================

redis-start:
	@test -f external/TLBF/redisbloom.so || \
		(echo "ERROR: Compile RedisBloom first using make build-tlbf."; exit 1)
	@if redis-cli -p $(REDIS_PORT) ping >/dev/null 2>&1; then \
		echo "A Redis instance is already responding on port $(REDIS_PORT)."; \
		echo "Check that it has the RedisBloom module loaded."; \
	else \
		echo "Starting Redis with the TLBF module..."; \
		redis-server \
			--port $(REDIS_PORT) \
			--bind 127.0.0.1 \
			--protected-mode yes \
			--save "" \
			--appendonly no \
			--daemonize yes \
			--pidfile $(REDIS_PIDFILE) \
			--logfile $(REDIS_LOGFILE) \
			--loadmodule "$(CURDIR)/external/TLBF/redisbloom.so"; \
		sleep 1; \
		redis-cli -p $(REDIS_PORT) ping; \
	fi


redis-stop:
	@if [ -f "$(REDIS_PIDFILE)" ] && \
	   redis-cli -p $(REDIS_PORT) ping >/dev/null 2>&1; then \
		echo "Stopping the project's Redis instance..."; \
		redis-cli -p $(REDIS_PORT) shutdown nosave; \
	else \
		echo "No project Redis instance detected."; \
	fi


# ==========================================
# Clean regenerable build artifacts
# ==========================================

clean:
	@echo "Removing regenerable build artifacts..."
	@rm -rf java_bridge/build
	@rm -rf go_bridge/build
	@rm -rf external/PDD/build
	@if [ -f external/TLBF/Makefile ]; then \
		$(MAKE) -C external/TLBF clean; \
	fi
	@echo "Build artifacts removed."
	@echo "Python environment and experimental results were preserved."


# ==========================================
# Tests and ablation
# ==========================================

test:
	@$(VENV_PYTHON) -m unittest discover tests

ablation:
	@bash scripts/run_ablation.sh $(or $(REPS),10)
