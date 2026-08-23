# Guía del repositorio

Cómo se trabaja aquí dentro. El [README](README.md) explica **qué es** el sistema y
cómo se juega; este documento explica **cómo se toca** sin romperlo.

Si solo vienes a levantarlo: `make install && make db-up && make dev`.

---

## 1. Qué hay en el repositorio

Un único proyecto con dos mitades y un contrato entre ellas:

| | |
|---|---|
| `backend/` | FastAPI, el motor de simulación a 5 Hz, identidad, partidas, protocolos industriales y el historiador. Python 3.11+. |
| `frontend/` | SPA de Vue 3 + TypeScript `strict` + Tailwind, con Phaser 3 para el recorrido de la planta. Node 20+ y pnpm. |
| `infra/`, `docker-compose.yml` | PostgreSQL y Mosquitto, los dos en puertos propios. |
| `Makefile` | Todo el ciclo de vida. `make help` lo lista. No hay ningún paso que dependa de recordar un comando suelto. |

El árbol fichero a fichero, con qué hace cada uno, está en el
[README §14](README.md#14-estructura). No se duplica aquí: duplicarlo garantiza que
una de las dos copias envejezca.

## 2. Antes de la primera línea

```bash
make install     # crea backend/.venv e instala node_modules
make db-up       # PostgreSQL en 5442 y Mosquitto en 1885
make migrate     # aplica las migraciones pendientes
make dev         # backend y frontend a la vez; Ctrl-C detiene los dos
make info        # si algo no arranca, esto dice qué falta
```

**La base de datos vive en el puerto 5442, no en el 5432.** Es deliberado: en una
máquina de desarrollo suele haber ya otro PostgreSQL de otro proyecto, y compartir
una instancia es la vía rápida a migrar la base equivocada. Las pruebas crean y
destruyen su propia base *dentro* de esa instancia. No apuntes nada de este proyecto
a otro servidor de la máquina.

## 3. Las cinco invariantes

Son las reglas que hacen que el sistema siga siendo el sistema. `make check` y
`make test` comprueban las cinco; si una falla, la respuesta nunca es relajar la
comprobación.

### 3.1 El contrato tiene una sola fuente

`backend/contracts.py` (Pydantic) → esquema JSON → `frontend/src/contracts/generated.ts`.

`generated.ts` **no se edita a mano**. Después de tocar un modelo:

```bash
make contracts        # regenera
make check-contracts  # falla si el generado no coincide con Pydantic
```

Un mensaje nuevo del WebSocket se añade en tres sitios o no existe: el modelo, la
unión `SessionServerMessage` / `SessionClientCommand`, y `SESSION_MESSAGE_TYPES` en
`frontend/src/contracts/index.ts`. Lo que llega por el socket es `unknown` hasta que
pasa el guarda `isServerMessage`, aunque venga de nuestro propio backend.

### 3.2 La simulación es determinista

Paso fijo de 200 ms; el ruido de medida se siembra con `(semilla, ciclo, variable)`;
las rutinas de los automatas del barrio con `(semilla, NIU, franja)`, sus averías
espontáneas con `(semilla, NIU, día)`, el sitio del valle en que cae cada acometida
con `(semilla, NIU)` y el predio de la que llega sola con `(semilla, orden de alta)`. Repetir una partida desde la semilla y la cinta tiene que dar
el mismo resultado, porque de eso vive el debriefing.

En consecuencia: nada de `random` sin sembrar, nada de `secrets`, nada de
`datetime.now()` dentro de `step`, y nada de `dt` variable según la carga de la
máquina.

Las coordenadas del mapa no se guardan en ninguna tabla, y no hace falta: salen de
la semilla y del NIU. Si algún día se persisten, hay que persistir las dos cosas o el
mapa dejará de cuadrar con la partida que reproduce.

### 3.3 La física se toca en el modelo, no en el bucle

Cada proceso (`engine/water.py`, `gas.py`, `energy.py`) declara sus variables y sus
alarmas y expone un `step` puro. Las averías se inyectan desde `engine/faults.py`,
**fuera** de `step`; el barrio entra por `inputs["homes"]` y no es un `ProcessModel`.

Al añadir una variable hay que añadirla también al plano: `layout_test.py` falla si
lo dibujado en `plantLayouts.ts` / `plantDiagrams.ts` no cuadra con el modelo. Es a
propósito — un sinóptico que miente es peor que no tener sinóptico.

### 3.4 Lo real y lo medido son dos números distintos

En la red de medida (`ami.py`, `engine/homes.py`) la planta consume **lo real** y la
sala ve **lo medido**. Una fuga sube los dos; un medidor frenado o una conexión
directa solo suben el real; un medidor mudo no es pérdida, es lectura que falta.
Cualquier cambio que colapse los dos números en uno destruye el tema entero del
puesto de usuario. El balance los reparte en medido / sin medida / sin leer y los
tres tienen que sumar exactamente lo entregado.

### 3.5 El estado nunca se codifica solo con color

Cada indicador lleva palabra además de color (`ABIERTA` / `CERRADA`, `NOMINAL` /
`ALARMA`). Las paletas de datos se validan antes de usarse, no se eligen a ojo.

## 4. El ciclo de un cambio

```bash
make check    # contrato sincronizado + tipos + ambos lados compilan
make test     # las diez suites end-to-end
```

Las dos tienen que estar en verde antes de commitear. `make test` levanta bases
efímeras y servidores de verdad: tarda, y esa es la idea.

Suites por si necesitas una sola: `engine-test`, `ami-test`, `bus-test`,
`layout-test`, `protocols-test`, `scenarios-test`, `smoke`, `auth-test`,
`sessions-test`, `gio-test`.

Para mirarlo a ojo hace falta una mesa con gente, y montarla a mano son cuatro
navegadores: `make mesa` la llena por ti y te deja de anfitrión, que es quien
tiene el panel del instructor. No es una prueba y no está en `make test` —no
comprueba nada—, pero es la diferencia entre verificar un cambio y suponerlo.

Por tipo de cambio:

| Cambias… | Además de `make check test` |
|---|---|
| un modelo del protocolo | `make contracts` y revisa el diff del generado |
| una tabla | `make migration M="descripción"`, revísala a mano, `make migrate` |
| la física de un proceso | comprueba que el equilibrio anterior se reproduce cuando la entrada nueva vale cero |
| un escenario | son YAML en `backend/scenarios/`, editables sin desplegar |
| la interfaz | `make typecheck`, y míralo en el navegador antes de darlo por hecho |

Las migraciones que tocan un `enum` nativo de PostgreSQL necesitan
`autocommit_block()`: `ALTER TYPE … ADD VALUE` no corre dentro de una transacción.

## 5. Convenciones

- **El repositorio está en español** — código, comentarios, mensajes de la interfaz
  y de los commits. Los identificadores del protocolo son en inglés porque son
  vocabulario de la industria (`setpoint`, `slot`, `frame`).
- **Los comentarios dicen por qué, no qué.** Si un comentario repite lo que hace la
  línea siguiente, sobra; si explica por qué esa línea es así y no de la forma
  evidente, vale su peso en oro. Lo mismo en la interfaz: los emergentes de
  `HintTip` dicen para qué existe un mando, no cómo se pulsa.
- **Las tres consolas industriales son ISA-101**: gris de fondo, color solo para lo
  anormal, sin adornos. El puesto de usuario del servicio (`HomePanel.vue`) es
  deliberadamente lo contrario —un recibo impreso— porque la asimetría de
  información entre el barrio y la sala es el tema de ese puesto.
- **Sin assets en disco.** Las texturas de Phaser se generan por código.
- **TypeScript en `strict` con `noUncheckedIndexedAccess`.** Un acceso por índice es
  posiblemente `undefined` y hay que tratarlo como tal.

## 6. Lo que no entra al repositorio

`.gitignore` ya excluye dependencias y artefactos (`node_modules/`, `.venv/`,
`dist/`, `build/`, `bin/`, `backend/static/`). Además, y esto no es negociable:

- `backend/.secret_key`, `infra/mosquitto/passwd`, `.env` — secretos locales.
- `backups/` — vuelcos de la base, que llevan datos de partidas.

Las credenciales del `docker-compose.yml` son de desarrollo y valen solo para la
máquina local. En producción se cambian; el [README §12](README.md#12-puesta-en-producción)
explica cómo.

## 7. Commits

Mensaje en español, imperativo, primera línea corta y concreta:

```
añade el puesto de usuario del servicio y la red de medida
corrige el balance cuando el medidor está frenado
```

Un commit por cambio con sentido propio. Si el commit toca `contracts.py`, el
`generated.ts` regenerado va **en el mismo commit**: separarlos deja el repositorio
en un estado en el que `make check` falla.
