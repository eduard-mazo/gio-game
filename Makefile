# =============================================================================
#  Industrial RPG System — automatizacion de build
#
#  Uso rapido:
#      make install     instala dependencias de backend y frontend
#      make dev         levanta backend + frontend en modo desarrollo
#      make embed       compila la SPA y la incrusta en el backend
#      make serve       arranca el sistema completo en un solo puerto
#      make binary      genera un ejecutable autocontenido (PyInstaller)
#
#  `make help` lista todos los objetivos.
# =============================================================================

SHELL       := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help

# --- Rutas -------------------------------------------------------------------
ROOT        := $(patsubst %/,%,$(dir $(abspath $(lastword $(MAKEFILE_LIST)))))
BACKEND     := $(ROOT)/backend
FRONTEND    := $(ROOT)/frontend
VENV        := $(BACKEND)/.venv
DIST        := $(FRONTEND)/dist
STATIC      := $(BACKEND)/static
BUILD       := $(ROOT)/build
BIN         := $(ROOT)/bin

# Tipos de TypeScript generados desde los modelos de Pydantic.
CONTRACTS   := $(FRONTEND)/src/contracts/generated.ts

# --- Herramientas ------------------------------------------------------------
PYTHON      ?= python3
PNPM        ?= pnpm
PY          := $(VENV)/bin/python
PIP         := $(VENV)/bin/pip
UVICORN     := $(VENV)/bin/uvicorn

# --- Configuracion de ejecucion ---------------------------------------------
# 0.0.0.0 escucha en todas las interfaces: sin esto el servidor solo es
# accesible desde la propia maquina. Usa HOST=127.0.0.1 para restringirlo.
HOST        ?= 0.0.0.0
PORT        ?= 8000
WEB_PORT    ?= 5173
APP_NAME    ?= industrial-rpg-system

# IP de red para mostrar una URL alcanzable desde otros dispositivos.
LAN_IP      := $(shell hostname -I 2>/dev/null | awk '{print $$1}')

# --- Presentacion ------------------------------------------------------------
C_RESET := \033[0m
C_BOLD  := \033[1m
C_DIM   := \033[2m
C_OK    := \033[32m
C_WARN  := \033[33m
C_INFO  := \033[36m

define log
	@printf "$(C_INFO)▸$(C_RESET) %s\n" $(1)
endef

define ok
	@printf "$(C_OK)✓$(C_RESET) %s\n" $(1)
endef

# Banner con las dos URLs: la local y la alcanzable desde la red.
define urls
	@printf "\n$(C_BOLD)$(1)$(C_RESET)\n"
	@printf "  %-10s $(C_INFO)http://localhost:$(2)$(C_RESET)\n" "Local"
	@if [ "$(HOST)" = "0.0.0.0" ] && [ -n "$(LAN_IP)" ]; then \
		printf "  %-10s $(C_INFO)http://$(LAN_IP):$(2)$(C_RESET)  $(C_DIM)(otros dispositivos)$(C_RESET)\n" "Red"; \
	else \
		printf "  %-10s $(C_WARN)solo esta maquina$(C_RESET) $(C_DIM)(HOST=$(HOST); usa HOST=0.0.0.0 para la red)$(C_RESET)\n" "Red"; \
	fi
	@printf "\n"
endef

# Comprueba que un puerto esta libre y, si no, dice quien lo tiene.
#
# Sin esto `make dev` levanta las dos mitades y solo funciona una: uvicorn
# muere con «Address already in use» y su mensaje se pierde entre el ruido del
# frontend, asi que te quedas con una interfaz que no habla con nada. Peor
# todavia si el que ocupa el puerto es un `--reload` huerfano: conserva el
# socket sin worker detras, acepta conexiones y no contesta ninguna, que desde
# fuera se parece a un servidor lento y no a un servidor muerto.
#
# A ese huerfano NO le vale un `kill` a secas. El supervisor de `--reload`
# captura SIGTERM, marca «hay que salir» y se queda esperando a que termine su
# worker — que ya esta muerto y sin recoger, asi que espera para siempre. Por
# eso `make free-ports` manda SIGTERM, da tres segundos y sube a SIGKILL, que
# no se puede capturar ni bloquear.
define port_free
	@busy=$$(ss -ltnH "sport = :$(1)" 2>/dev/null | wc -l); \
	if [ "$$busy" != "0" ]; then \
		holder=$$(ss -ltnpH "sport = :$(1)" 2>/dev/null | sed -n 's/.*pid=\([0-9]*\).*/\1/p' | head -1); \
		printf "\n$(C_WARN)!$(C_RESET) El puerto $(1) ya esta ocupado"; \
		if [ -n "$$holder" ]; then \
			printf " por el PID $(C_BOLD)%s$(C_RESET):\n" "$$holder"; \
			printf "    $(C_DIM)%s$(C_RESET)\n" "$$(ps -o cmd= -p $$holder 2>/dev/null | cut -c1-96)"; \
			printf "  Suele ser un $(C_INFO)make dev$(C_RESET) anterior que se quedo huerfano. Para liberarlo:\n"; \
			printf "    $(C_INFO)make free-ports$(C_RESET)\n\n"; \
		else \
			printf " por un proceso de otro usuario.\n"; \
			printf "  Miralo con: $(C_INFO)sudo ss -ltnp 'sport = :$(1)'$(C_RESET)\n"; \
			printf "  O usa otro: $(C_INFO)make $$@ PORT=8001$(C_RESET)\n\n"; \
		fi; \
		exit 1; \
	fi
endef

# Genera los tipos del protocolo en $(1).
#
#   backend/contracts.py -> export_schema.py -> json2ts -> generated.ts
#
# Se usa dos veces: para regenerar el fichero de verdad (`contracts`) y para
# generarlo en un temporal y compararlo (`check-contracts`).
define gen_contracts
	@mkdir -p $(dir $(1))
	@{ printf '%s\n' \
	    '/* eslint-disable */' \
	    '/**' \
	    ' * GENERADO AUTOMATICAMENTE — NO EDITAR A MANO.' \
	    ' *' \
	    ' * Origen:  backend/contracts.py' \
	    ' * Comando: make contracts' \
	    ' *' \
	    ' * `make check` falla si este fichero no coincide con los modelos de' \
	    ' * Pydantic, de modo que el contrato no puede desincronizarse en silencio.' \
	    ' */' \
	    ''; \
	   $(PY) $(BACKEND)/export_schema.py \
	     | ( cd $(FRONTEND) && $(PNPM) exec json2ts \
	           --bannerComment "" --additionalProperties false 2>/dev/null ); \
	 } > $(1)
endef

.PHONY: help install install-backend install-frontend venv dev dev-backend \
        dev-frontend mesa free-ports build embed serve run binary contracts check \
        check-backend check-frontend check-contracts typecheck smoke \
        auth-test sessions-test engine-test bus-test protocols-test scenarios-test \
        gio-test test load-test db-backup db-restore broker-passwd db-up db-down db-reset db-shell migrate \
        migration info tree clean clean-frontend \
        clean-backend distclean reinstall

# =============================================================================
#  Ayuda
# =============================================================================

help: ## Muestra esta ayuda
	@printf "\n$(C_BOLD)Industrial RPG System$(C_RESET) $(C_DIM)— objetivos disponibles$(C_RESET)\n\n"
	@grep -hE '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| sort \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  $(C_INFO)%-18s$(C_RESET) %s\n", $$1, $$2}'
	@printf "\n$(C_DIM)Variables: HOST=$(HOST) PORT=$(PORT) WEB_PORT=$(WEB_PORT)$(C_RESET)\n"
	@printf "$(C_DIM)Ejemplo:   make serve PORT=9000$(C_RESET)\n\n"

# =============================================================================
#  Instalacion
# =============================================================================

install: install-backend install-frontend ## Instala todas las dependencias
	$(call ok,"Entorno listo. Arranca con: make dev")

$(VENV)/pyvenv.cfg:
	$(call log,"Creando entorno virtual de Python…")
	@$(PYTHON) -m venv $(VENV)
	@$(PIP) install --quiet --upgrade pip

venv: $(VENV)/pyvenv.cfg ## Crea el entorno virtual de Python

install-backend: venv ## Instala las dependencias de Python
	$(call log,"Instalando dependencias del backend…")
	@$(PIP) install --quiet -r $(BACKEND)/requirements.txt
	$(call ok,"Backend listo")

$(FRONTEND)/node_modules: $(FRONTEND)/package.json
	$(call log,"Instalando dependencias del frontend…")
	@cd $(FRONTEND) && $(PNPM) install
	@touch $(FRONTEND)/node_modules

install-frontend: $(FRONTEND)/node_modules ## Instala las dependencias de Node
	$(call ok,"Frontend listo")

reinstall: distclean install ## Reinstala todo desde cero

# =============================================================================
#  Desarrollo
# =============================================================================

dev: install ## Levanta backend y frontend a la vez (Ctrl-C detiene ambos)
	$(call port_free,$(PORT))
	$(call port_free,$(WEB_PORT))
	$(call urls,Modo desarrollo — interfaz,$(WEB_PORT))
	@printf "$(C_DIM)  La API escucha aparte en el puerto $(PORT)$(C_RESET)\n\n"
	@trap 'kill 0' EXIT INT TERM; \
	 ( cd $(BACKEND) && $(UVICORN) main:app --reload --host $(HOST) --port $(PORT) 2>&1 \
	     | sed -u "s/^/$$(printf '\033[36m[api]\033[0m') /" ) & \
	 ( cd $(FRONTEND) && $(PNPM) run dev --host $(HOST) --port $(WEB_PORT) 2>&1 \
	     | sed -u "s/^/$$(printf '\033[35m[web]\033[0m') /" ) & \
	 wait

dev-backend: install-backend ## Solo el backend, con recarga automatica
	$(call port_free,$(PORT))
	$(call urls,API,$(PORT))
	@cd $(BACKEND) && $(UVICORN) main:app --reload --host $(HOST) --port $(PORT)

dev-frontend: install-frontend ## Solo el frontend, con HMR
	$(call port_free,$(WEB_PORT))
	$(call urls,Interfaz,$(WEB_PORT))
	@cd $(FRONTEND) && $(PNPM) run dev --host $(HOST) --port $(WEB_PORT)

free-ports: ## Mata lo que haya quedado ocupando los puertos de desarrollo
	$(call log,"Liberando puertos…")
	@for p in $(PORT) $(WEB_PORT); do \
		pid=$$(ss -ltnpH "sport = :$$p" 2>/dev/null | sed -n 's/.*pid=\([0-9]*\).*/\1/p' | head -1); \
		if [ -z "$$pid" ]; then printf "  %-6s $(C_DIM)libre$(C_RESET)\n" "$$p"; continue; fi; \
		printf "  %-6s PID %s" "$$p" "$$pid"; \
		kill $$pid 2>/dev/null || true; \
		for i in 1 2 3 4 5 6; do sleep 0.5; if ! kill -0 $$pid 2>/dev/null; then break; fi; done; \
		if kill -0 $$pid 2>/dev/null; then \
			printf " $(C_DIM)(no sale con SIGTERM)$(C_RESET)"; \
			kill -9 $$pid 2>/dev/null || true; sleep 0.5; \
		fi; \
		if kill -0 $$pid 2>/dev/null; then printf "  $(C_WARN)sigue vivo$(C_RESET)\n"; \
		else printf "  $(C_OK)liberado$(C_RESET)\n"; fi; \
	done

mesa: install-backend ## Llena una partida para probar con un solo navegador
	$(call log,"Sentando a los demas…")
	@cd $(BACKEND) && $(PY) mesa.py \
		--api http://127.0.0.1:$(PORT) --web http://localhost:$(WEB_PORT)

# =============================================================================
#  Compilacion
# =============================================================================

build: install-frontend ## Compila la SPA de produccion en frontend/dist
	$(call log,"Compilando frontend…")
	@cd $(FRONTEND) && $(PNPM) run build
	$(call ok,"Compilado en frontend/dist ($$(du -sh $(DIST) | cut -f1))")

embed: build ## Incrusta la SPA compilada dentro del backend
	$(call log,"Incrustando frontend en el backend…")
	@rm -rf $(STATIC)
	@cp -r $(DIST) $(STATIC)
	$(call ok,"Frontend embebido en backend/static")
	@printf "$(C_DIM)  El backend ya sirve la interfaz. Arranca con: make serve$(C_RESET)\n"

serve: embed install-backend ## Compila, incrusta y sirve todo en un solo puerto
	$(call port_free,$(PORT))
	$(call urls,Sistema completo,$(PORT))
	@cd $(BACKEND) && $(UVICORN) main:app --host $(HOST) --port $(PORT)

run: ## Sirve lo ya compilado, sin recompilar
	@test -f $(STATIC)/index.html \
		|| { printf "$(C_WARN)!$(C_RESET) No hay frontend embebido. Ejecuta: make embed\n"; exit 1; }
	$(call port_free,$(PORT))
	$(call urls,Sistema completo,$(PORT))
	@cd $(BACKEND) && $(UVICORN) main:app --host $(HOST) --port $(PORT)

# =============================================================================
#  Empaquetado autocontenido
# =============================================================================

binary: embed install-backend ## Genera un ejecutable unico sin dependencias
	$(call log,"Instalando PyInstaller…")
	@$(PIP) install --quiet pyinstaller
	$(call log,"Empaquetando ejecutable (esto tarda un poco)…")
	@cd $(BACKEND) && $(VENV)/bin/pyinstaller \
		--noconfirm --clean --onefile \
		--name $(APP_NAME) \
		--distpath $(BIN) \
		--workpath $(BUILD)/pyinstaller \
		--specpath $(BUILD) \
		--add-data "$(STATIC):static" \
		--hidden-import uvicorn.loops.auto \
		--hidden-import uvicorn.protocols.http.auto \
		--hidden-import uvicorn.protocols.websockets.auto \
		--hidden-import uvicorn.lifespan.on \
		--hidden-import aiosqlite \
		--collect-submodules websockets \
		--collect-submodules argon2 \
		--collect-submodules jwt \
		--collect-submodules sqlalchemy.dialects.sqlite \
		main.py
	$(call ok,"Ejecutable: bin/$(APP_NAME) ($$(du -h $(BIN)/$(APP_NAME) | cut -f1))")
	@printf "$(C_DIM)  Arrancalo con: ./bin/$(APP_NAME)   (PORT=9000 para cambiar de puerto)$(C_RESET)\n"

# =============================================================================
#  Verificacion
# =============================================================================

check: check-contracts check-backend check-frontend ## Comprueba tipos, contratos y compilacion

check-backend: install-backend ## Valida que el backend importa y convierte bien
	$(call log,"Verificando backend…")
	@cd $(BACKEND) && $(PY) -c "\
import main; \
from contracts import TelemetryFrame; \
assert main.to_binary(75)  == '01001011', 'conversion binaria incorrecta'; \
assert main.to_binary(0)   == '00000000'; \
assert main.to_binary(255) == '11111111'; \
f = main.plant.frame(); \
assert {'pressure','temperature','valve_open','temperature_binary'} <= f.keys(); \
TelemetryFrame.model_validate(f); \
print('  to_binary(75) =', main.to_binary(75)); \
print('  frame valida contra el contrato: si'); \
print('  frontend embebido:', main.STATIC_DIR is not None)"
	$(call ok,"Backend correcto")

typecheck: install-frontend ## Comprueba los tipos de TypeScript sin compilar
	$(call log,"Comprobando tipos…")
	@cd $(FRONTEND) && $(PNPM) run typecheck
	$(call ok,"Tipos correctos")

check-frontend: install-frontend ## Valida que la SPA compila sin errores
	$(call log,"Verificando frontend…")
	@cd $(FRONTEND) && $(PNPM) run build >/dev/null
	$(call ok,"Frontend correcto")

contracts: install-backend install-frontend ## Regenera los tipos del protocolo desde Pydantic
	$(call log,"Generando tipos del protocolo…")
	$(call gen_contracts,$(CONTRACTS))
	$(call ok,"Tipos en src/contracts/generated.ts")

check-contracts: install-backend install-frontend ## Falla si los tipos generados no estan al dia
	$(call log,"Comprobando sincronia del contrato…")
	$(call gen_contracts,$(BUILD)/contracts-check.ts)
	@diff -u $(CONTRACTS) $(BUILD)/contracts-check.ts >/dev/null || { \
		printf "$(C_WARN)!$(C_RESET) Los tipos del frontend no coinciden con backend/contracts.py\n"; \
		diff -u $(CONTRACTS) $(BUILD)/contracts-check.ts || true; \
		printf "  Ejecuta: $(C_INFO)make contracts$(C_RESET)\n"; \
		exit 1; \
	}
	$(call ok,"Contrato sincronizado")

smoke: install-backend ## Prueba de humo end-to-end del WebSocket
	$(call log,"Prueba de humo sobre /ws/sensors…")
	@cd $(BACKEND) && $(PY) smoke_test.py
	$(call ok,"Prueba de humo superada")

auth-test: install-backend ## Prueba end-to-end de identidad y rotacion de tokens
	$(call log,"Probando identidad…")
	@cd $(BACKEND) && $(PY) auth_test.py
	$(call ok,"Identidad correcta")

engine-test: install-backend ## Prueba el motor y el modelo de agua (sin servidor)
	$(call log,"Probando el motor de simulacion…")
	@cd $(BACKEND) && $(PY) engine_test.py
	$(call ok,"Motor correcto")

bus-test: install-backend ## Prueba la barra de senales y el ciclo de alarmas
	$(call log,"Probando la barra de senales…")
	@cd $(BACKEND) && $(PY) bus_test.py
	$(call ok,"Barra de senales correcta")

protocols-test: install-backend ## Prueba los cuatro protocolos y sus fallos
	$(call log,"Probando los protocolos…")
	@cd $(BACKEND) && $(PY) protocols_test.py
	$(call ok,"Protocolos correctos")

scenarios-test: install-backend ## Prueba escenarios, averias y repeticion
	$(call log,"Probando escenarios y repeticion…")
	@cd $(BACKEND) && $(PY) scenarios_test.py
	$(call ok,"Escenarios y repeticion correctos")

layout-test: install-backend ## Comprueba que la planta dibujada cuadra con el modelo
	$(call log,"Comprobando la disposicion de las plantas…")
	@cd $(BACKEND) && $(PY) layout_test.py
	$(call ok,"Disposicion coherente con los modelos")

ami-test: install-backend ## Prueba el barrio, la medida avanzada y el balance de perdidas
	$(call log,"Probando el barrio y la red de medida…")
	@cd $(BACKEND) && $(PY) ami_test.py
	$(call ok,"Medida avanzada correcta")

gio-test: install-backend ## Prueba el historiador y las APIs publicadas de GIO
	$(call log,"Probando GIO…")
	@cd $(BACKEND) && $(PY) gio_test.py
	$(call ok,"GIO correcto")

sessions-test: install-backend ## Prueba end-to-end de partidas, sala y reconexion
	$(call log,"Probando partidas…")
	@cd $(BACKEND) && $(PY) sessions_test.py
	$(call ok,"Partidas correctas")

test: engine-test ami-test bus-test layout-test protocols-test scenarios-test smoke auth-test sessions-test gio-test ## Ejecuta todas las pruebas end-to-end

# =============================================================================
#  Base de datos
# =============================================================================
#
# Instancia propia en el puerto 5442. No es el 5432 a proposito: en una
# maquina de desarrollo suele haber ya otro PostgreSQL de otro proyecto, y
# compartirlo es la forma mas rapida de migrar la base equivocada.

DB_SERVICE  := db
DB_CONTAINER := industrial-rpg-db
COMPOSE     ?= docker compose

db-up: ## Levanta PostgreSQL y el broker MQTT
	$(call log,"Levantando PostgreSQL y Mosquitto…")
	@$(COMPOSE) up -d
	@printf "  esperando"
	@for i in $$(seq 1 40); do \
		if docker exec $(DB_CONTAINER) pg_isready -U industrial -d industrial_rpg >/dev/null 2>&1; then \
			printf "\n"; break; \
		fi; \
		printf "."; sleep 1; \
	done
	$(call ok,"PostgreSQL en localhost:5442")

db-down: ## Detiene los servicios (conserva los datos)
	@$(COMPOSE) stop
	$(call ok,"Base detenida — los datos siguen en el volumen")

db-reset: ## Borra la base entera y vuelve a crearla desde las migraciones
	$(call log,"Borrando la base y su volumen…")
	@$(COMPOSE) down -v
	@$(MAKE) --no-print-directory db-up
	@$(MAKE) --no-print-directory migrate
	$(call ok,"Base recreada desde cero")

load-test: install-backend ## Prueba de carga del motor (SESSIONS=20 DURATION=30)
	$(call log,"Prueba de carga…")
	@cd $(BACKEND) && $(PY) load_test.py
	$(call ok,"Carga soportada")

db-backup: ## Vuelca la base a backups/ con marca de tiempo
	@mkdir -p $(ROOT)/backups
	$(call log,"Volcando la base…")
	@docker exec $(DB_CONTAINER) pg_dump -U industrial -Fc industrial_rpg \
		> $(ROOT)/backups/industrial_rpg-$$(date +%Y%m%d-%H%M%S).dump
	$(call ok,"Copia en backups/ ($$(ls -1 $(ROOT)/backups | tail -1))")

db-restore: ## Restaura la ultima copia (DUMP=ruta para elegir otra)
	@DUMP="$${DUMP:-$$(ls -1t $(ROOT)/backups/*.dump 2>/dev/null | head -1)}"; \
	 test -n "$$DUMP" || { printf "$(C_WARN)!$(C_RESET) No hay copias en backups/\n"; exit 1; }; \
	 printf "$(C_INFO)▸$(C_RESET) Restaurando %s\n" "$$DUMP"; \
	 docker exec -i $(DB_CONTAINER) pg_restore -U industrial -d industrial_rpg \
		--clean --if-exists --no-owner < "$$DUMP"
	$(call ok,"Base restaurada")

broker-passwd: ## Regenera las credenciales del broker (USER=… PASS=…)
	@U="$${USER_NAME:-industrial}"; P="$${PASS:-industrial-broker-2026}"; \
	 docker run --rm -v "$(ROOT)/infra/mosquitto:/m" --entrypoint sh eclipse-mosquitto:2 -c \
	   "touch /m/passwd && mosquitto_passwd -b /m/passwd $$U $$P && chown 1883:1883 /m/passwd && chmod 0700 /m/passwd"
	$(call ok,"Credenciales del broker regeneradas — reinicia con: make db-up")

db-shell: ## Abre psql contra la base del proyecto
	@docker exec -it $(DB_CONTAINER) psql -U industrial -d industrial_rpg

migrate: install-backend ## Aplica las migraciones pendientes
	$(call log,"Aplicando migraciones…")
	@cd $(BACKEND) && $(VENV)/bin/alembic upgrade head
	$(call ok,"Esquema al dia")

migration: install-backend ## Crea una migracion nueva (M="descripcion")
	@test -n "$(M)" || { printf "$(C_WARN)!$(C_RESET) Falta la descripcion. Uso: make migration M=\"anade tabla X\"\n"; exit 1; }
	@cd $(BACKEND) && $(VENV)/bin/alembic revision --autogenerate -m "$(M)"
	$(call ok,"Revisa la migracion generada antes de aplicarla")

# =============================================================================
#  Utilidades
# =============================================================================

info: ## Muestra el estado del entorno
	@printf "\n$(C_BOLD)Entorno$(C_RESET)\n"
	@printf "  %-22s %s\n" "python"   "$$($(PYTHON) --version 2>&1)"
	@printf "  %-22s %s\n" "pnpm"     "$$($(PNPM) --version 2>/dev/null || echo 'no instalado')"
	@printf "  %-22s %s\n" "node"     "$$(node --version 2>/dev/null || echo 'no instalado')"
	@printf "\n$(C_BOLD)Estado$(C_RESET)\n"
	@printf "  %-22s %s\n" "venv"             "$$(test -d $(VENV) && echo 'presente' || echo 'ausente')"
	@printf "  %-22s %s\n" "node_modules"     "$$(test -d $(FRONTEND)/node_modules && echo 'presente' || echo 'ausente')"
	@printf "  %-22s %s\n" "frontend/dist"    "$$(test -d $(DIST) && du -sh $(DIST) | cut -f1 || echo 'sin compilar')"
	@printf "  %-22s %s\n" "backend/static"   "$$(test -d $(STATIC) && echo 'embebido' || echo 'no embebido')"
	@printf "  %-22s %s\n" "bin/$(APP_NAME)"  "$$(test -f $(BIN)/$(APP_NAME) && du -h $(BIN)/$(APP_NAME) | cut -f1 || echo 'sin generar')"
	@printf "\n"

tree: ## Muestra el arbol de fuentes
	@find $(ROOT) -type f \
		-not -path '*/node_modules/*' -not -path '*/.venv/*' \
		-not -path '*/dist/*' -not -path '*/static/*' \
		-not -path '*/build/*' -not -path '*/bin/*' \
		-not -path '*/__pycache__/*' -not -path '*/.git/*' \
		| sed "s|$(ROOT)/||" | sort

# =============================================================================
#  Limpieza
# =============================================================================

clean: ## Borra artefactos de compilacion (conserva las dependencias)
	$(call log,"Limpiando artefactos…")
	@rm -rf $(DIST) $(STATIC) $(BUILD) $(BIN)
	@find $(BACKEND) -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
	$(call ok,"Artefactos eliminados")

clean-frontend: ## Borra node_modules y dist
	@rm -rf $(FRONTEND)/node_modules $(DIST)
	$(call ok,"Frontend limpio")

clean-backend: ## Borra el entorno virtual y las cachés de Python
	@rm -rf $(VENV)
	@find $(BACKEND) -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
	$(call ok,"Backend limpio")

distclean: clean clean-frontend clean-backend ## Deja el repositorio como recien clonado
	$(call ok,"Limpieza total completada")
