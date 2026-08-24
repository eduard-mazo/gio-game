# Industrial RPG System

Gemelo digital de una planta industrial: un motor de juego 2D estilo Pokémon FireRed
(Phaser 3) junto a un dashboard SCADA (Vue 3 + Tailwind), alimentados por telemetría
simulada que llega por WebSocket desde un backend FastAPI.

La válvula se puede accionar desde **los dos lados**: con el botón del dashboard o
caminando hasta ella dentro del juego y pulsando `ESPACIO`. El estado del actuador
afecta de verdad a la simulación (abierta purga presión y enfría; cerrada acumula
presión y calienta hasta disparar las alarmas).

Para trabajar dentro del repositorio —invariantes, ciclo de un cambio y
convenciones— la guía es [CONTRIBUTING.md](CONTRIBUTING.md).

---

## 0. Vía rápida (Makefile)

Todo el ciclo de vida está automatizado. `make help` lista los objetivos.

```bash
make install     # instala dependencias de backend y frontend
make dev         # levanta ambos en modo desarrollo (Ctrl-C detiene los dos)
make mesa        # llena una partida para probarla con un solo navegador
make serve       # compila, incrusta la SPA y sirve todo en un solo puerto
make binary      # genera un ejecutable autocontenido en bin/
make contracts   # regenera los tipos de TypeScript desde los modelos de Pydantic
make typecheck   # comprueba los tipos sin compilar
make check       # contrato sincronizado + tipos + ambos lados compilan
make test        # pruebas: motor, barrio, senales, disposicion, protocolos,
                 # escenarios, humo, identidad, partidas y GIO
make db-up       # levanta PostgreSQL y el broker MQTT
make load-test   # prueba de carga del motor
make db-backup   # copia de seguridad de la base
make migrate     # aplica las migraciones pendientes
make info        # estado del entorno
make clean       # borra artefactos (conserva dependencias)
```

Las variables se sobrescriben en la llamada:

```bash
make serve PORT=9000
make dev WEB_PORT=3000
```

### Probar con un solo navegador

Los cuatro puestos se necesitan entre sí: sin operario de campo no hay proceso
que supervisar, sin comunicaciones el centro de control mira una pantalla en
blanco y sin usuarios no hay a quien perderle el agua. Probar cualquier cosa
exigía cuatro navegadores, cuatro cuentas y cuatro sesiones abiertas.

`make mesa` sienta a los demás. Da de alta unas cuentas de desarrollo, ocupa
las butacas libres, las marca listas y **se queda conectado** hasta que pulses
Ctrl-C:

```bash
make dev                        # terminal 1
make mesa                       # terminal 2 — crea la partida y llena la mesa
```

Imprime el código, la URL y la cuenta con la que entrar:

```
  Partida     6J8 DZX
  Entra en    http://localhost:5173/sessions/6J8DZX
  Cuenta      tu.mismo@mesa.dev  ·  mesa-de-pruebas-42
  Tu butaca   control_center · water
              eres el anfitrion: tuyo es el panel del instructor

  Sentados
    Bruno Campo     process_operator · water
    Beatriz Campo   process_operator · gas
    Benito Campo    process_operator · energy
    Dora Enlace     comms_operator
    Rosa Rincon     consumer
    Taller Elias    consumer
```

Entras, le das a **Empezar** y tienes los tres procesos en marcha, el enlace
entregando y siete acometidas sin dar de alta esperando en la cola.

**Comunicaciones es la única butaca cuyo figurante trabaja**, y no es un
capricho: esa butaca cambia la partida por los dos lados.

- En cuanto hay alguien sentado —conectado o no— el enlace deja de ser directo
  y pasa a MQTT de verdad, que empieza *sin configurar*: no llega un dato al
  centro de control hasta que alguien pone el tema base.
- Y **solo desde ahí se enrutan los medidores**. Sin nadie en la butaca, el
  centro de control no ve una sola acometida en toda la partida, por muchos
  usuarios que haya en la mesa.

Las dos mitades se sostienen: dejarla vacía mata la medida avanzada, sentar a
un pasmarote mata el enlace. Así que Dora monta el enlace y enruta las altas,
leyendo la pantalla igual que un jugador — el tema base sale de la lista de
puntos que el centro de control espera recibir. Lo va contando por la terminal:

```
    comunicaciones  enlace water sobre irs/5wcdpw/water
    comunicaciones  enrutado NIU 4279014334 · Rosa Rincon
```

Lo que **no** hace es dar de alta a nadie: esa decisión es del centro de
control, o sea tuya, y es la que el ejercicio viene a plantear.

Con `make mesa COMMS=off` la butaca se queda libre, para hacer tú ese trabajo
desde otro sitio o para ver qué pasa cuando nadie lo hace.

**Tú eres el anfitrión** a propósito: el panel del instructor —inyectar
averías, romper una acometida, meter más automatas— es suyo, y es justo lo que
hace falta para probar algo. Si el guion creara la partida y te dejara de
invitado, tendrías una mesa llena y ningún mando.

Las dos butacas del centro de control que no ocupas se dejan libres para poder
cambiarse a ellas desde la sala de espera y ver el mismo proceso desde otro
dominio. Las variables ajustan el resto:

```bash
make mesa CODE=ABC234              # llena una partida que ya tengas abierta
make mesa SEAT=comms_operator      # elige tu butaca
make mesa SEAT=process_operator DOMAIN=gas
make mesa COMMS=off                # deja comunicaciones libre (nadie enruta)
make mesa SCENARIO=deriva-nocturna # arranca con guion
```

No es una prueba: no comprueba nada ni falla si algo va mal. Es un atajo de
escritorio, y por eso vive fuera de `make test`.

Si el puerto está ocupado por un `make dev` anterior que se quedó huérfano, los
objetivos que abren puertos se niegan a arrancar y mandan a `make free-ports`.
Ese caso engaña dos veces:

- un `uvicorn --reload` huérfano conserva el socket sin worker detrás, así que
  **acepta la conexión y no contesta ninguna** — desde fuera se parece a un
  servidor lento y no a uno muerto;
- y **`kill` a secas no lo mata.** El supervisor captura SIGTERM, marca que hay
  que salir y se queda esperando a que termine su worker, que ya está muerto y
  sin recoger. Espera para siempre. Hace falta SIGKILL, que no se puede
  capturar ni bloquear.

`make free-ports` manda SIGTERM, da tres segundos y sube a SIGKILL:

```
▸ Liberando puertos…
  8000   PID 1254030 (no sale con SIGTERM)  liberado
  5173   libre
```

### Acceso desde otros dispositivos

Por defecto `HOST=0.0.0.0`, es decir, el servidor escucha en **todas** las
interfaces y es accesible desde el resto de la red. Al arrancar, el Makefile
imprime las dos URLs:

```
Sistema completo
  Local      http://localhost:9091
  Red        http://192.168.1.11:9091  (otros dispositivos)
```

Usa la URL de «Red» desde el móvil, otro portátil, etc. La interfaz detecta el
origen desde el que se sirve y abre el WebSocket contra esa misma dirección, así
que no hay nada que reconfigurar.

Si no llegas desde fuera, comprueba en este orden:

1. **Que no esté escuchando solo en loopback.** `ss -ltn | grep <puerto>` debe
   mostrar `0.0.0.0:<puerto>` y no `127.0.0.1:<puerto>`. Si ves lo segundo, el
   servidor arrancó con `HOST=127.0.0.1`.
2. **Que el cortafuegos permita el puerto.** `sudo ufw status`; si está activo,
   `sudo ufw allow <puerto>/tcp`.
3. **Que ambos dispositivos estén en la misma red** (el móvil en datos móviles
   en vez de en la WiFi es el fallo más habitual).

Para restringirlo de nuevo a la propia máquina: `make serve HOST=127.0.0.1`.

#### Entrar por nombre en modo desarrollo

Si llegas por **nombre** en vez de por IP —`http://devops:5173`, o el MagicDNS
de Tailscale— el servidor de desarrollo puede contestar esto:

```
Blocked request. This host ("devops") is not allowed.
```

No es un fallo: Vite comprueba la cabecera `Host` para que una página
cualquiera no pueda resolver su propio dominio contra tu máquina y leerte el
servidor de desarrollo desde el navegador. Aquí eso incluiría el proxy `/api`,
así que no se quedaría en mirar el código fuente. Las direcciones IP no pasan
por el filtro, y por eso la URL de «Red» funciona y el nombre no.

`vite.config.ts` ya admite **el nombre de esta máquina** y todo lo que cuelgue
de **`.ts.net`**, así que Tailscale con MagicDNS y el nombre corto de la red
local funcionan sin tocar nada. Para cualquier otro nombre —un alias del
`/etc/hosts`, un dominio interno—:

```bash
DEV_HOSTS=taller.interno,otra-maquina make dev
```

Lo que **no** hace la configuración es abrirlo a cualquier nombre: eso es justo
lo que la comprobación existe para impedir, y la variable ya cubre el caso raro
sin dejar la puerta abierta para siempre.

Esto solo afecta a `make dev`. Con `make serve` o el binario, la SPA la sirve el
propio backend y no hay filtro de nombre por medio.

#### Si la interfaz carga pero dice que no encuentra el backend

> No se pudo contactar con el servidor. Comprueba que el backend está arrancado.

Con `make dev` la interfaz vive en `:5173` y la API en `:8000`, así que son dos
orígenes distintos y las peticiones pasan por CORS. El backend declara qué
orígenes admite, y en desarrollo el patrón cubre localhost, los tres rangos
privados de IPv4, **el rango de Tailscale** (`100.64.0.0/10`, que es CGNAT y no
entra por lo anterior aunque lo parezca), un nombre a secas como `devops`, y
`.local` y `.ts.net`.

Si tu origen no está en esa lista, el navegador bloquea la respuesta y la SPA lo
ve como un fallo de red — de ahí el mensaje, que suena a backend caído cuando
el backend está perfectamente. Los catálogos —escenarios, averías,
predios, el plano del valle— se piden una vez y se guardan, así que un fallo
pasajero no se nota hasta mucho después: la pantalla que los necesitaba se
queda vacía el resto de la sesión. En desarrollo pasa con facilidad, porque
`uvicorn --reload` reinicia el servidor cada vez que se guarda un fichero del
backend. Se reintentan con espera creciente, y la vista del valle escribe el
motivo en pantalla si aun así no llega. Compruébalo sin navegador:

```bash
curl -si -H "Origin: http://devops:5173" \
  http://localhost:8000/api/sessions/catalogue/premises | grep -i access-control-allow-origin
```

Si no sale la cabecera, ese origen no está admitido. Se nombra a mano con
`CORS_ORIGINS`, que además desactiva el patrón de desarrollo entero:

```bash
CORS_ORIGINS=http://mi-alias:5173 make dev
```

### Caché del navegador

`index.html` se sirve con `no-cache` y todo lo de `assets/` con
`immutable` a un año. No es afinado prematuro: Vite pone una huella del
contenido en el nombre de cada asset, así que esos no cambian nunca sin
cambiar de nombre, pero `index.html` **no lleva huella** y es justo el
fichero que dice qué huellas hay que pedir.

Sin esa cabecera el navegador aplica su heurística y puede quedarse con un
`index.html` viejo. El síntoma no parece de caché: la aplicación carga y
funciona, simplemente es la de antes. Si alguna vez ves una versión anterior
después de desplegar, una recarga forzada (`Ctrl`+`Shift`+`R`) descarta la
copia que el navegador ya tuviera guardada de antes de este arreglo.

### Los tres modos de despliegue

| Modo | Comando | Puertos | Cuándo |
|---|---|---|---|
| Desarrollo | `make dev` | 5173 + 8000 | Programando: HMR y recarga automática |
| Embebido | `make serve` | solo 8000 | Despliegue: un proceso, un puerto |
| Binario | `make binary` → `./bin/industrial-rpg-system` | solo 8000 | Distribución: sin Python ni Node en destino |

En modo embebido, `make embed` compila la SPA y la copia a `backend/static/`;
FastAPI la monta en `/` **después** de `/api` y `/ws`, de modo que la API siempre
tiene prioridad sobre el catch-all del SPA. El frontend detecta que se sirve desde
el propio backend y abre el WebSocket contra el mismo origen, así que funciona en
cualquier puerto sin reconfigurar nada.

El binario de PyInstaller lleva dentro el intérprete, las dependencias y la SPA
compilada: unos 22 MB que se ejecutan en una máquina sin Python ni Node.

```bash
./bin/industrial-rpg-system            # http://0.0.0.0:8000
PORT=9000 ./bin/industrial-rpg-system  # otro puerto
```

---

## 1. Puesta en marcha manual

### Backend

```bash
cd industrial-rpg-system/backend
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### Frontend

Si partes de cero, el proyecto se andamia así:

```bash
pnpm create vite frontend --template vue
cd frontend
pnpm install
pnpm add phaser
pnpm add -D tailwindcss@3 postcss autoprefixer
pnpm dlx tailwindcss init -p
```

Con este repositorio basta con instalar:

```bash
cd industrial-rpg-system/frontend
pnpm install
```

---

## 2. Ejecución

Dos terminales.

**Terminal 1 — API + simulación:**

```bash
cd industrial-rpg-system/backend
source .venv/bin/activate
uvicorn main:app --reload --port 8000
```

**Terminal 2 — interfaz:**

```bash
cd industrial-rpg-system/frontend
pnpm run dev
```

Abre **http://localhost:5173**. La primera vez lleva a `/login`: crea una
cuenta en «Darse de alta» y llegas al vestíbulo, donde se crea o se entra a
una partida. Para trastear con la planta sin montar partida, «Modo individual».

| Servicio | URL |
|---|---|
| Interfaz (Vite) | http://localhost:5173 |
| Interfaz embebida | http://localhost:8000 (tras `make embed`) |
| Info del servicio | http://localhost:8000/api/info |
| Snapshot de depuración | http://localhost:8000/api/state |
| WebSocket de telemetría | ws://localhost:8000/ws/sensors (requiere vale) |

Si el backend corre en otra máquina o puerto, define la variable antes de `pnpm run dev`:

```bash
VITE_WS_URL=ws://192.168.1.50:8000/ws/sensors pnpm run dev
```

---

## 3. Controles

| Tecla | Acción |
|---|---|
| `↑` `↓` `←` `→` (o `WASD`) | Recorrer la sala |
| `ESPACIO` / `E` | Accionar o abrir lo que se tenga delante |
| `ESC` | Cerrar la consola local |

En pantallas táctiles aparece un joystick analógico abajo a la izquierda y un
botón de acción a la derecha. Solo con puntero grueso (`pointer: coarse`): en
un equipo con teclado el botón robaría la barra espaciadora al tener el foco y
cada mando se ejecutaría dos veces.

### El teclado es de quien escribe

La escena de Phaser escucha el teclado en **toda la ventana** y, si se le
deja, se queda con las teclas antes de que lleguen a ningún sitio. Durante un
tiempo así fue: escribir `asdwe` en el chat de la sala, en el buscador de GIO
o en el nombre de una API no producía nada, porque `addKey` activa la captura
por omisión y el juego llamaba a `preventDefault()` sobre cada una.

La regla ahora es que el teclado tiene un dueño a la vez:

| Situación | De quién es |
|---|---|
| El foco está en un campo de texto | De la página. El personaje se para |
| Hay una consola abierta | De la página. Dentro se escribe con normalidad |
| Ninguna de las dos | Del juego |

Se conmuta apagando el gestor de teclado del juego, que es quien descarta la
pulsación. **No se toca la lista de teclas capturadas**: vaciarla y rehacerla
parecía más limpio y no lo era — tras el primer ciclo el espacio dejaba de
abrir consolas mientras la `E` seguía funcionando, porque la `E` no está
capturada y el espacio sí.

Y `ESC` cierra la consola desde el DOM, no desde Phaser: con la consola
abierta el juego no ve nada, y cerrar un modal es cosa del modal — tiene que
funcionar con el cursor dentro de un campo.

### Consignas: barra y casilla

Un mando analógico lleva las dos cosas. La barra sirve para buscar; la
casilla, para acertar. Con una escala de 0 a 5 bar y paso 0,1 la barra tiene
cincuenta posiciones en cien píxeles: pedir 4,3 con el ratón es una puntería
que nadie debería tener que tener, y en un móvil no se puede. Un puesto de
consigna real lleva teclado numérico por esta razón exacta.

Lo que se teclea **no lo pisa la telemetría**. El valor llega cinco veces por
segundo; si la casilla estuviera atada a él, se teclearía «4», llegaría la
foto y volvería a poner «4.0» con el cursor al final. Mientras el campo tiene
el foco manda lo escrito, y el borde cambia de color para decir que lo que se
ve todavía no es lo que hace el proceso. Al validar —`Enter` o salir del
campo— se acota al rango, se cuadra con el paso y se manda; `ESC` lo descarta.

### El personaje, en los tres puestos

Cada butaca tiene dos vistas, conmutables, y la elección se recuerda:

- **Sala** (o **Planta**, en campo) — se recorre con el personaje. Hay que
  llegar hasta el equipo, el armario o la consola para tocarlos.
- **Panel** — la lista completa de un vistazo. Sigue siendo la vista de
  trabajo cuando algo se tuerce.

Ninguna sustituye a la otra, y **las dos emiten los mismos mandos por el mismo
camino**: el personaje no es una vía alternativa, es otra forma de pulsar el
mismo botón. Lo que añade es la distancia.

| Puesto | Sala | Qué se abre andando |
|---|---|---|
| Campo | La nave de su dominio | Los equipos. Un mando binario se acciona en el sitio; uno continuo abre el **control local** del lazo, que es lo que hay junto al equipo en una planta de verdad. |
| Comunicaciones | Sala de equipos | GW-01 (protocolo), CFG-01 (configuración), XT-01 (regletero de señales), DOC (documentación del centro), SW-01 (enlace y contadores), MON-01 (monitor de tramas). |
| Centro de control | Sala de control | MIM-01 (sinóptico), ANN-01 (anunciador de alarmas), TRD-01 (tendencias), SUP-01 (puesto de mando), LOG-01 (registro), GIO-01 (histórico e información operativa). |

El centro de control tiene una tercera vista, **GIO**, que las otras dos
butacas no tienen: el historiador mira hacia atrás y las demás miran a lo que
está pasando. Se llega también andando, al armario `GIO-01` — apartado de la
tarima y contra la pared, como el armario que es.

En campo, arrancar la bomba y rearmar el bloqueo están a dos centímetros en el
panel y a dos extremos en la nave, y hay que decidir a cuál se va primero. En
comunicaciones, cambiar de protocolo y rehacer el direccionamiento son dos
viajes —que es exactamente lo que son—, y por eso en el panel es tan fácil
cambiar de protocolo y olvidar que las direcciones volvieron a su valor de
fábrica. En control, el anunciador está en la pared y no encima del puesto de
mando: reconocer una alarma obliga a levantarse.

Las consolas de comunicaciones y control **no son componentes nuevos**: son el
mismo `CommsPanel` y `ControlPanel` de siempre, filtrados por una prop
`section`. Sin ella muestran todo, que es la vista de panel. Partirlos en once
componentes habría duplicado la lógica de estado por el gusto de partirlos.

Cada butaca de campo ocupa un dominio distinto y `seat_taken` impide dos
ocupantes en la misma, así que el operario está solo en su planta: no hay
avatares que sincronizar.

#### El reparto

Tres puestos, tres oficios, y se distinguen desde lejos. No es adorno: al
cambiar de butaca lo primero que hay que saber es en cuál se está, y un
personaje distinto lo dice antes que el rótulo de la puerta.

| Puesto | Quién | Detalle |
|---|---|---|
| Campo | Operario | Mono de alta visibilidad y **casco con EPM rotulado**, que es donde va en una planta de verdad |
| Comunicaciones | Técnica de laboratorio | Bata blanca con **EPM al pecho** y gafas. Quien atiende el enlace no pisa el patio de válvulas |
| Centro de control | Supervisión | Americana y corbata. **Sin casco**, porque no baja a la planta — y esa es exactamente la distancia que separa su puesto del de campo |

Las letras están dibujadas a mano, punto a punto: `Graphics` no escribe texto
y meter un `Text` dentro de cada fotograma obligaría a componer una textura
por render en vez de generarlas una vez en `preload`. Tres píxeles de ancho
es lo justo para una M, y por eso se dibuja con las dos filas centrales
llenas — como la resuelve cualquier tipografía de mapa de bits pequeña.

---

## 4. Identidad

Para entrar hace falta una cuenta. El alta es abierta: no hay invitaciones
ni verificación de correo.

| Endpoint | Qué hace |
|---|---|
| `POST /api/auth/register` | Alta. Devuelve token de acceso y deja la cookie de refresco |
| `POST /api/auth/login` | Acceso |
| `POST /api/auth/refresh` | Canjea la cookie por un token de acceso nuevo |
| `POST /api/auth/logout` | Revoca la sesión y borra la cookie |
| `GET /api/auth/me` | Perfil del usuario identificado |

### Cómo se guardan los tokens

| | Dónde vive | Duración | Por qué ahí |
|---|---|---|---|
| Acceso | Memoria de la pestaña (JWT) | 10 min | En `localStorage` cualquier XSS podría leerlo, y persistido es robable en frío |
| Refresco | Cookie `httpOnly`, `SameSite=Strict`, ruta `/api/auth` | 14 días | JavaScript no puede leerla y el navegador solo la envía a las dos rutas que la usan |

El token de refresco **rota en cada uso**: canjearlo lo invalida y emite otro
de la misma familia. Si aparece uno ya gastado significa que existe una copia
en circulación, y no hay forma de saber cuál de las dos partes es la legítima,
así que **se revoca la familia entera** y ambas vuelven a identificarse. Eso lo
comprueba `make test`.

Las contraseñas se guardan con **Argon2id** (64 MiB, 3 pasadas), unos 150 ms
por intento en un equipo de escritorio. El coste en memoria es lo que hace que
no se pueda paralelizar barato en GPU.

### Variables de entorno

| Variable | Por defecto | Nota |
|---|---|---|
| `ENVIRONMENT` | `development` | En `production` la cookie pasa a `Secure` y `SECRET_KEY` es obligatoria |
| `SECRET_KEY` | se genera en `.secret_key` | En producción **debe** venir del entorno: si se generase sola, cada reinicio echaría a todo el mundo y cada réplica firmaría distinto |
| `DATABASE_URL` | PostgreSQL en `127.0.0.1:5442` | Instancia propia del proyecto. No es el 5432 a propósito: compartirlo es la forma más rápida de migrar la base equivocada |
| `CORS_ORIGINS` | vacío | Solo si el frontend se aloja aparte. Embebido no hace falta: mismo origen |
| `MQTT_HOST` / `MQTT_PORT` | `127.0.0.1:1885` | Broker MQTT. No es el 1883 habitual, para no chocar con otro broker de la máquina |
| `MQTT_USER` / `MQTT_PASSWORD` | `industrial` | El broker no admite anónimos |
| `GIO_DECIMATION` | `5` | Uno de cada N ticks se archiva. Con 5 y un motor a 5 Hz, el historiador va a 1 Hz |
| `GIO_RETENTION_DAYS` | `30` | Ventana de conservación del historiador |

En desarrollo el CORS acepta `localhost` y los rangos privados de IPv4 en
cualquier puerto, para que `make dev` siga funcionando desde el móvil.

### Mandos pulsados antes de haber enlace

La sala se pinta con lo que trajo la petición REST, que llega antes que el
WebSocket. Durante esas décimas los botones ya están en pantalla y responden,
así que un «estoy listo» pulsado deprisa se perdía sin dejar rastro y la
partida no arrancaba sin que nadie supiera por qué.

Ahora esos mandos **esperan** a que abra el socket. Pero solo esos: la cola
admite `set_ready`, `set_seat` y `chat`, que declaran intención sobre la sala
y son idempotentes. Nada que mueva la planta o el enlace entra en ella —un
`actuate` reproducido cinco segundos tarde llega a un proceso que ya no es el
que el operario tenía delante, y ese es exactamente el accidente que este
simulador existe para enseñar—. Lo que no puede salir se descarta y **se dice
en el registro de sala**, donde el jugador ya está mirando.

Lo encolado caduca a los 10 s: si el enlace tarda más, quien pulsó puede haber
cambiado de idea, y confirmar su butaca a su espalda es peor que no
confirmarla. Un segundo «estoy listo» sustituye al primero en vez de
acumularse, o al reproducir la pareja la butaca quedaría como estaba.

### Admisión a los WebSockets

Ningún canal es anónimo. La API de WebSocket del navegador no deja poner
cabeceras, así que se usa un **vale de admisión**: se pide por REST con el
token de acceso, dura 30 segundos y se consume al primer uso.

```
POST /api/ws-ticket              → vale para /ws/sensors
POST /api/sessions/{code}/ticket → vale para el canal de esa partida
```

Un vale de una partida no abre el canal de otra. Y si acaba en el registro
de un proxy, para cuando alguien lo lea ya no vale nada.

Para herramientas de línea de comandos, `/ws/sensors` acepta también
`?token=` con el token de acceso, que ahorra una petición.

### Lo que todavía no está protegido

El freno de fuerza bruta del acceso (10 intentos por IP cada 5 minutos) vive
en memoria del proceso: no sobrevive a un reinicio ni se comparte entre
réplicas. Está ahí porque Argon2id reserva 64 MiB por intento y sin freno un
bucle de accesos fallidos agota la memoria del servidor. El limitador de
verdad llega con el endurecimiento de la Fase 10.

`/ws/sensors` ya no transporta datos de ninguna partida: desde la Fase 3 cada
partida tiene su propia simulación y viaja por el canal de la sala, acotado por
vale. Ese endpoint queda como el canal del **modo individual**, y su vale va
ligado al usuario, que es lo correcto para lo que ahora lleva.

---

## 5. Partidas

Un anfitrión crea la partida y reparte el código; el resto entra con él.

```
POST /api/sessions        crear (y sentarse)   → SessionView con el código
POST /api/sessions/join   entrar con código    → SessionView
GET  /api/sessions/{code} estado               → SessionView
WS   /api/sessions/{code}/ws?ticket=…          canal de la partida
```

**El código** son 6 caracteres de un alfabeto sin `I`, `L`, `O`, `0` ni `1`:
son los pares que la gente confunde al dictarlo. Se acepta en minúsculas y
con guiones (`abc-234` = `ABC234`), y se muestra agrupado (`ABC 234`) porque
así se lee mejor en voz alta. Al terminar la partida el código **se libera**,
para que el espacio corto no se agote con partidas muertas.

**Los puestos industriales** son siete como máximo:

| Puesto | Dominio | Cuántos |
|---|---|---|
| Campo | agua, gas o energía | uno por dominio |
| Comunicaciones | ninguno | uno en total |
| Centro de control | agua, gas o energía | uno por dominio |

Comunicaciones es el puente entre los tres dominios, así que no pertenece a
ninguno; pedirlo con dominio (o pedir campo sin él) devuelve 422.

**Y un cuarto puesto que no es de la cadena industrial:** el **usuario del
servicio**. No opera nada, no supervisa nada y no elige dominio, porque
consume los tres. Caben doce, y son los únicos que pueden **entrar con la
partida ya en marcha** — una acometida se conecta cuando se conecta, y toda la
maquinaria de descubrimiento de la red de medida existe precisamente porque
llega sin avisar. Lo suyo está en [§ 6 bis](#6-bis-el-barrio-y-la-medida-avanzada).

**Ciclo de vida:** `lobby → running ⇄ paused → ended`. Solo el anfitrión lo
maneja, y no puede empezar hasta que todos han confirmado. Si el anfitrión
abandona la sala de espera, el mando pasa a quien lleva más tiempo dentro:
sin eso la partida se quedaría sin quien la arranque ni la cierre.

**La butaca es la identidad, no la conexión.** Al caerse el navegador la
butaca sigue ocupada con su rol, su dominio y su estado de preparación, y al
volver el jugador se reengancha a la misma. Por eso desconectarse no libera
el puesto: solo lo marca como sin conexión. Abandonar a propósito sí lo
libera, pero únicamente en la sala de espera — con la partida en marcha, quien
se va casi siempre vuelve.

El servidor difunde el **estado completo** en cada cambio, no diferencias:
una sala son siete butacas como mucho, y mandarla entera elimina toda una
clase de fallos de sincronización a cambio de unos cientos de bytes.

---

## 6. La planta simulada

Tres dominios simulados —agua, gas y energía—, cada uno con su propia física.
Al empezar la partida, cada dominio con operario de campo arranca su proceso.
El servidor lo avanza a **5 Hz** y envía una foto completa al operario que lo
maneja — y **solo** a él. El centro de control no la recibe: sus datos tendrán
que atravesar la capa de comunicaciones, y esa capa no existe hasta la Fase 5.
Que el servidor se lo calle desde ahora es lo que hará que ese puesto importe.

### Paso fijo, no `dt` variable

El modelo avanza siempre en pasos de 0,2 s. Si un tick llega tarde se dan
varios pasos seguidos para ponerse al día, en vez de un paso grande. Cuesta lo
mismo y conserva las dos cosas que importan: el tiempo del modelo sigue al
reloj, y la partida es **repetible**. Con un `dt` que dependa de la carga de la
máquina, repetir una partida daría otro resultado.

Si el retraso pasa de cuatro pasos (una pausa larga, la máquina suspendida) se
descarta: correr diez minutos de física de golpe no le sirve a nadie.

### Agua — planta potabilizadora

Las variables **no** son paseos aleatorios independientes. Se influyen por
relaciones físicas explícitas:

```
carrera valvula   τ_x · dx/dt = x_orden − x                τ_x = 1,5 s
altura de bomba   H   = u_p · (H₀ − k_p · Q²)
resistencia       R_v = R_min / max(x, 0,02)²              estrangular ⇒ R ↑
caudal objetivo   Q*  = √( max(0, P − P_bajo) / R_v )
caudal            τ_Q · dQ/dt = Q* − Q                     τ_Q = 1,5 s
presion objetivo  P*  = H − k_linea · Q²
presion           τ_P · dP/dt = P* − P                     τ_P = 2,0 s
nivel             dL/dt = (Q_ent − Q − b·Q_lav) · 100/(3600·V)
temperatura       T*  = T_amb + K_cal / max(Q, Q_min)      poco caudal ⇒ T ↑
                  τ_T · dT/dt = T* − T                     τ_T = 30 s
turbidez          dN/dt = a·(Q/Q_nom)² + c·(Q/Q_nom) − b·k_lav·N
```

Matriz de acoplamiento:

| Causa | P | Q | L | T | N |
|---|---|---|---|---|---|
| Válvula cierra | ↑ `τ2s` | ↓ `τ1,5s` | ↑ | ↑ `τ30s` | ↓ |
| Bomba para | ↓↓ | ↓↓ | ↑ | ↑ | ↓ |
| Demanda sube | ↓ | ↑ | ↓ | ↓ | ↑ |
| Lavado a contracorriente | ↓ | ↓ salida | ↓ | — | ↓↓ |

El término de temperatura divide el calor aportado entre el caudal, así que la
subida al estrangular es una **consecuencia de la física**, no un efecto
guionizado. `make engine-test` lo mide:

```
regimen       P=3.70 bar  Q=95.0 m³/h  T=16.7 °C  N=1.78 NTU
acoplamiento  valvula 100%→30%:  P 3.70→6.03 bar  Q 95.0→38.9 m³/h
              T +1.41 °C a los 10 s, +6.57 °C a los 100 s
paro de bomba P 3.70→0.33 bar · alarma a los 4.4 s (retardo configurado 3.0 s)
```

### Alarmas: banda muerta y retardo

| Alarma | Consigna | Banda | Retardo |
|---|---|---|---|
| PT-102 presión baja | < 1,5 bar | 0,1 bar | 3 s |
| LT-104 nivel bajo / alto | < 15 % / > 90 % | 3 % | 5 s |
| AT-105 turbidez alta | > 5 NTU | 0,5 NTU | 10 s |
| TT-103 temperatura alta | > 45 °C | 2 °C | 15 s |

Los dos existen por la misma razón y son la mitad del oficio: sin banda muerta
una señal que oscila en torno a la consigna dispara y repone sin parar; sin
retardo, cualquier transitorio normal levanta una alarma que no significa nada.

**Enclavamiento de la bomba:** por debajo del 8 % de nivel se para sola para
evitar la marcha en seco, y **no repone al subir el nivel**. Hay que llevar la
orden a parada y volver a arrancar, como un relé de bloqueo real.

### Gas — estación de regulación y medida

Una ERM baja el gas de la red de transporte (decenas de bar) a la de
distribución, lo calienta, lo odoriza y lo mide. Las tres cosas están
acopladas.

```
carrera regulador  x_orden = x₀ + K_r · (P₂_cons − P₂)     banda proporcional
                   τ_r · dx/dt = x_orden − x               τ_r = 1,2 s
caudal (flujo estrangulado, relación crítica r_c = 0,544)
                   y  = min(1, (P₁ − P₂) / (P₁·(1 − r_c)))
                   Q  = C_Q · x · P₁ · √y · (1 − SSV)
presión de salida  dP₂/dt = (Q − Q_dem) / C_sal
Joule-Thomson      T* = T_ent − μ_JT · (P₁ − P₂)          μ_JT = 0,5 °C/bar
                   carga = min(1, Q/Q_term)
                   τ_T · dT/dt = (T_amb + carga·(T* − T_amb)) − T   τ_T = 20 s
precalentamiento   T_ent = T_amb + precalent · ΔT_max
odorización        C* = k_od · tasa / Q                    mg/m³
                   τ_od · dC/dt = C* − C                   τ_od = 25 s
seccionamiento     si P₂ > P_disp:  SSV ← 1  (ENCLAVADO, P_disp = 4,8 bar)
                   rearme POR FLANCO: hay que soltar la palanca
```

| Causa | P₂ | Q | T | C_od | SSV |
|---|---|---|---|---|---|
| Regulador abre | ↑ `τ1,2s` | ↑ | ↑ | ↓ | dispara si P₂ > P_disp |
| Demanda baja | ↑ `droop` | ↓ | ↑ | ↑ `τ25s` | — |
| Demanda sube | ↓ `droop` | ↑ | ↓ | ↓ `τ25s` | — |
| Entrada P₁ sube | ↑ | ↑ | ↓ `JT` | ↓ | — |
| Seccionamiento | ↓ a 0 | 0 | → ambiente | se queda | enclavado |

**La caída propia del regulador.** El piloto es proporcional, no integral:
mueve la carrera **en proporción al error**, así que para pasar más caudal
necesita más error. La salida cae unas décimas cuando sube la demanda y sube
cuando baja — 0,25 bar de banda con el ciclo completo. Eso no es una avería:
es la *droop*, y es la razón por la que la presión de una ERM nunca está
clavada en la consigna.

Un regulador sin droop sería un integrador, y un integrador contra un
colector —que ya integra— es un doble integrador sin amortiguar. Eso es lo que
había: en reposo oscilaba, y con un escalón de consigna se pasaba, disparaba
el corte y la salida se quedaba a cero para siempre.

**El flujo está estrangulado.** Con 40 bar arriba y 4 abajo la relación está
muy por debajo de la crítica: el caudal **no depende de la presión de salida**,
solo de la entrada y de la carrera. Por eso el regulador tiene autoridad plena
y por eso una perturbación aguas abajo no se ve en el caudal.

**El enfriamiento Joule-Thomson.** Cortar presión enfría el gas: medio grado
por bar. Con 40 bar a la entrada y 4 a la salida son 18 °C de caída, y por eso
una ERM real lleva precalentador. No se puede estrangular para salir de una
sobrepresión sin llevar el gas a la zona de hidratos. Sin caudal no hay
expansión, así que con la válvula cerrada la línea se va al ambiente: el JT es
una consecuencia de estrangular, no un estado del gas.

**La odorización se divide por el caudal.** Si la demanda sube y la tasa no la
sigue, la concentración cae. Fallo lento —tarda su constante de mezcla en
verse—, silencioso y con significado de seguridad: el gas deja de olerse. Con
la válvula cerrada no se inyecta nada y el analizador sigue viendo lo que quedó
en la conducción.

**El mando llega más arriba que la seguridad.** La escala del piloto va de 0 a
5 bar, el aviso está en 4,4 y el corte en 4,8. Que se pueda pedir una consigna
que dispare la SSV no es un descuido: es la causa más común de un cierre por
sobrepresión en una ERM real, y con el tope por debajo del tarado la válvula de
seguridad sería decorado.

```
gas regimen   P2=3.88 bar  Q=3700 m³/h  T=9.2 °C  odor=10.0 mg/m³
gas droop     la salida acusa la demanda en 0.25 bar y sigue la consigna sin
              pasarse (pico 4.53 < corte 4.8)
gas critico   caudal especifico 74 m³/h·bar estable hasta la relacion critica
              y 63 por encima de ella
gas JT        con precalentador 9.2 °C · sin el -10.0 °C → alarma de hidratos
gas odorante  tasa al 15 %: 10.0 → 3.8 mg/m³ → alarma
gas palanca   sujeta reengancha 1 vez y se acabo; el enclavamiento aguanta
gas cerrada   sin caudal: odorante se queda en 9.4 mg/m³ y la linea baja al
              ambiente (8.0 °C)
```

### Energía — subestación 110/44/13,2 kV

Una línea de 110 kV entra por su celda —seccionador, interruptor y
protección—, alimenta la barra de 110, y de ella cuelga un transformador de
tres devanados de 40 MVA que reparte a dos barras: **44 kV** y **13,2 kV**,
cada una con su salida y su interruptor.

Es el dominio con las constantes de tiempo más dispares: la tensión responde
en décimas de segundo y el aceite del transformador tarda **tres minutos**.

```
demanda        S_i = base_i + oscilación_i(t)          potencia constante
potencia total S   = S_44 + S_13
intensidad     I   = S / (√3 · V_110)
tensión de 110 V*  = V_red − √3·I·(R·cosφ + X·senφ)
               τ_V · dV/dt = V* − V                        τ_V = 0,1 s
salidas        V_i* = V_110 · r_i · (1 + n·Δ_tap) − caída_i
aceite (IEC 60076-7)
               K  = S / S_nom
               θ* = θ_amb + Δθ_nom · ((1 + R·K²)/(1 + R))^x
               τ_θ · dθ/dt = θ* − θ                        τ_θ = 180 s
51 tiempo inverso (curva normal inversa IEC), en la salida de 13,2
               t_disp = 0,14 · TMS / ((I_13/I_s)^0,02 − 1)
               integra dt/t_disp; al llegar a 1 dispara CB-131 y enclava (86)
taps           n ← n ± 1 cada 5 s, n ∈ [−8, +8], ±1,25 %
```

| Causa | V_110 | V_44 / V_13 | I_110 | I_13 | θ_aceite | Protección |
|---|---|---|---|---|---|---|
| Carga sube | ↓ | ↓ | ↑ | ↑ | ↑ `τ180s` | 51 integra |
| Subir tap | — | ↑ las dos | — | ↓ | — | alivia la 51 |
| Bajar tap | — | ↓ las dos | — | ↑ | — | aprieta la 51 |
| Abrir CB-401 | ↑ poco | 13,2 sube | ↓ mucho | — | ↓ lento | alivia el 49 |
| Abrir CB-301 | → red | 0 las dos | 0 | 0 | ↓ lento | todo muerto |

**La curva, no el umbral.** La 51 no es un límite con temporizador fijo:
integra `dt/t_disparo`, así que una sobrecarga fuerte dispara en menos de un
segundo y una marginal tarda un minuto.

**La consecuencia llega tarde.** Al abrir el interruptor la intensidad cae a
cero al instante, pero el aceite baja 5,4 °C a los 30 s y 28,7 °C a los 330 s.
Es lo más difícil de operar de todo el sistema, y aquí lo hace la aritmética.

**Cada sobrecarga tiene su palanca, y no son la misma.** Es la lección que
trajo el transformador de tres devanados, y la que más se equivoca:

- Contra la **51 de la salida**, el tap. Con carga de potencia constante,
  subir el tap sube V_13 y **baja** I_13: la curva deja de acumular. Medido,
  +5 taps bajan la salida de 660 a 620 A.
- Contra el **49 y el aceite**, soltar carga. Los MVA que cruzan el núcleo
  son los mismos con el tap arriba que abajo, así que el tap ahí no hace
  nada — y en la misma prueba la línea se queda clavada en 239 A. Lo que
  descarga el transformador es abrir CB-401: la línea cae de 239 a 79 A y el
  aceite baja 26 °C en cinco minutos.

**Un cambiador para dos salidas.** El tap no distingue barras: sube las dos
o baja las dos. Cuando los 13,2 kV se hunden y los 44 están altos no hay
maniobra fina que valga, y esa conversación es la de todas las tardes de
verano en una subestación de verdad. Con dos transformadores independientes
no existiría, y por eso el modelo tiene uno de tres devanados.

**La punta aprieta pero no mata sola.** Sin tocar nada, la punta de carga
conjunta lleva la línea a 250 A y hace sonar el 49 (235 A), que son 40 MVA
cruzando un transformador de 40. Es incómodo a propósito: cualquier carga
extra o un tap mal puesto empieza a acumular curva.

**El rearme del 86 es una palanca, no un interruptor.** Actúa por *flanco*:
rearma una vez por pulsación y no vuelve a hacerlo hasta que se suelta. Antes
actuaba por nivel, así que bastaba con dejar el mando puesto para anular el
enclavamiento: la 51 disparaba, el 86 se caía en el mismo tick y el interruptor
volvía a cerrar solo. Contamos 24 reenganches en 900 s. Un enclavamiento que se
puede sujetar no es un enclavamiento. Lo mismo vale para el corte de la ERM.

**El disparo de una salida no apaga la subestación.** La 51 abre CB-131 y
enclava su 86; la línea de 110 y la salida de 44 siguen en servicio.
Distinguir «se ha caído una salida» de «se ha caído la subestación» es media
guardia, y un sinóptico que las pintara igual no serviría para eso.

```
energia reg.  110 kV: 107.74 kV / 246 A · 44 kV: 43.90 kV / 414 A ·
              13,2 kV: 13.22 kV / 635 A · aceite 69.9 °C
energia punta la linea llega a 250 A y avisa el 49 (235 A); aprieta sin matar
              al que no toca nada
energia 51    dispara la salida por curva y enclava el 86; no cierra sin
              rearmar
energia 86    con la palanca sujeta reengancha 1 vez y se acabo: rearma quien
              la suelta
energia tap   +5 taps: la salida baja de 660 a 620 A y la linea se queda en
              239 A
energia carga soltar los 44 kV: linea 239→79 A, 13,2 kV 13.22→13.41 kV y el
              aceite 71.0→44.9 °C a los 5 min
energia aceit interruptor abierto: I=0 al instante, pero el aceite baja
              5.4 °C a los 30 s y 28.7 °C a los 330 s (τ = 180 s)
energia secc. enclavado con carga; abre solo tras abrir el interruptor
```

#### La relación en vacío, y por qué no es 110/44/13,2

El transformador está pedido con relación **110 / 45,6 / 13,7**, un 3,5 % por
encima de la nominal. No es un descuido: es lo que se pide en una compra de
verdad, para que a plena carga —descontada la caída— la barra quede en su
tensión y no un 3 % por debajo. Con la relación nominal justa, la barra de
13,2 se quedaba en 12,73 kV en régimen normal, a tres décimas de su alarma de
mínima tensión. Una alarma que suena cuando todo va bien es una alarma que el
operario aprende a ignorar, y ese es el peor fallo que puede tener un panel.

Por lo mismo, los voltímetros no empiezan en cero: VT-131 tiene escala
10,5–15 kV. Además de que la regleta se mueve donde hay algo que ver, el aviso
de «cerca del límite» se calcula sobre el fondo de escala — con una escala
0–16 kV, el 10 % eran 1,6 kV y la pantalla vivía en ámbar.

### El sinóptico: un P&ID vivo

Los dos puestos que miran el proceso —campo y centro de control— abren con el
esquema del proceso, con las lecturas puestas donde están los instrumentos.
Es la vista que un panel de tarjetas no puede dar: un número dice cuánto vale
una señal, pero solo el plano dice **por dónde pasa el producto y de qué lado
del símbolo está midiendo el transmisor**. Estrangular la válvula sube la
presión *aguas arriba*, y eso no se entiende leyendo dos tarjetas.

La energía no lleva P&ID sino **esquema unifilar**: no hay fluido que seguir,
hay una línea que representa las tres fases, y los símbolos son otros
—cuchilla, cuadro, tres círculos—. Dibujar una subestación como si fuera una
tubería sería enseñar mal el oficio, así que son dos componentes distintos
con un marco común: `PidCanvas.vue` y `SingleLineCanvas.vue` dentro del mismo
cajetín.

#### El unifilar de la subestación

Se lee **de arriba abajo**, no de izquierda a derecha, porque de arriba abajo
es como baja la tensión: la línea de 110 entra por la celda de arriba, la
barra de 110 la reparte, el transformador la parte en dos y cada mitad cae a
su barra y sale por su celda. Un P&ID se lee siguiendo el fluido; un
unifilar, siguiendo el escalón de tensión.

Tres cosas que este dibujo hace y el P&ID no:

**El color dice tensión.** 110 gris, 44 morado, 13,2 azul, como en cualquier
sala de despacho. Hace un trabajo que ningún otro elemento hace: decir qué
está unido a qué sin seguir la línea con el dedo. Son tintes de bajo croma a
propósito — el color saturado sigue siendo de las alarmas, y en la misma
pantalla conviven un morado de barra y un ámbar de aviso sin discutirse.

**Las lecturas van en columna, no en globos.** Una celda es una columna de
números a su derecha, siempre en el mismo orden, con el filete de su tensión
al costado. Comparar dos salidas es leer dos columnas; con globos repartidos
sería buscarlos primero. Y hay una regla para todo el dibujo: **rótulos a la
izquierda del eje de la celda, lecturas a la derecha**. Una regla es algo que
no hay que aprender dos veces.

**La maniobra se ve en el símbolo.** Cuchilla levantada es seccionador
abierto; cuadro relleno, interruptor cerrado. Y si la señal no llega, el
símbolo se dibuja **a trazos**: un cuadro hueco dice «abierto», y decir
«abierto» de un interruptor del que no se sabe nada es inventarse la mitad de
la maniobra.

#### Qué es cada cosa y cómo se maniobra

| Símbolo | Qué es | Para qué está | Cómo se opera |
|---|---|---|---|
| Círculo con ~ | Llegada de la red | De aquí viene la energía; no es equipo de la subestación | No se toca |
| Cuchilla sobre dos contactos | **DS-301**, seccionador de 110 kV | Corta a la vista para trabajar en la celda. **No corta corriente** | Solo con el interruptor abierto. Con carga el enclavamiento lo impide: `DS-301-I ENCLAVADO` |
| Cuadro | **CB-301**, interruptor de línea | El único aparato que corta con carga | Se abre y se cierra a voluntad. Abrirlo deja la subestación entera sin tensión |
| Círculo pequeño en la línea | **CT-302/402/132**, transformador de intensidad | De aquí sale el número de amperios y de aquí mira la protección | No se toca |
| Barra gruesa de color | Barra de 110, de 44 o de 13,2 kV | Donde se juntan todas las celdas de esa tensión; su tensión va rotulada al extremo | No se toca |
| Tres círculos enlazados | **TR-01**, transformador 110/44/13,2 kV, 40 MVA | Parte la línea en las dos salidas | Solo por su regulador |
| Flecha sobre el primario | **TC-306**, cambiador de tap (OLTC) | ±8 taps de 1,25 %. Sube o baja **las dos** salidas a la vez, un tap cada 5 s | Es la palanca contra la 51 de la salida; no sirve contra el 49 ni contra el aceite |
| Cuadro morado | **CB-401**, interruptor de la salida de 44 kV | Suelta la mitad larga de la carga | Es la única palanca que descarga de verdad el transformador |
| Cuadro azul | **CB-131**, interruptor de la salida de 13,2 kV | Lleva la 51: es el que dispara | Si el 86 está puesto, no cierra por mucho que se le mande |
| `CB-131-86 LIBRE` / `BLOQUEO` | **CB-131-86**, relé de bloqueo | Dice si el interruptor **obedecerá**: `LIBRE` cierra si se le manda, `BLOQUEO` no cierra ni con la orden puesta | Se rearma con **CB-131-R**, apretando y soltando |
| Triángulo del final | Salida a la red de distribución | A dónde se va la energía | No se toca |

#### Los dos pilotos que dicen «obedecerá» o «no obedecerá»

Debajo de DS-301 y de CB-131 hay una segunda línea con la etiqueta de una
señal y una palabra: `DS-301-I LIBRE`, `CB-131-86 BLOQUEO`. No es el estado
del aparato —ese lo dice la línea de arriba— sino el de su **enclavamiento**,
y contesta la única pregunta que importa antes de mandar nada: *si doy la
orden, ¿la va a obedecer?*

| Señal | `LIBRE` | La otra |
|---|---|---|
| `DS-301-I` | El seccionador se puede maniobrar: no hay corriente que cortar | `ENCLAVADO`: pasa corriente con el interruptor cerrado, y la orden de abrir no se obedece |
| `CB-131-86` | El interruptor de 13,2 kV cerrará si se le manda | `BLOQUEO`: la 51 ha disparado y el 86 está puesto; no cierra hasta rearmar |

Van escritas y no deducidas a propósito. Son la respuesta a «lo he mandado y
no hace nada», que sin ellas es una llamada por radio y treinta segundos
perdidos. El verde de `LIBRE` es el mismo verde de «en servicio»: en esta
pantalla el verde siempre quiere decir *esto no te va a estorbar*.

#### Cómo se rearma el 86 (CB-131-R)

El rearme **no es un interruptor, es una palanca con muelle**, y en la
pantalla también: el botón manda `1` al apretarlo y `0` al soltarlo —con el
ratón, con el dedo o con la barra espaciadora—, y lo declara el propio modelo
(`momentary=True` en su `ActuatorSpec`) para que la pantalla no lo adivine
por el nombre. Está en los Mandos del puesto de campo como **CB-131-R ·
Rearme del bloqueo (86)**, y en los Mandos supervisores del centro de
control, donde los dos pulsos recorren el enlace como cualquier otra orden.

La secuencia completa, que es la de una guardia de verdad:

1. Quitar la causa primero. Si la 51 disparó por tap bajo, subir taps: con el
   86 puesto la salida está abierta, así que no hay intensidad que mirar —
   hay que fiarse de lo que se hizo mal.
2. Apretar **CB-131-R** y soltarlo. El 86 cae en el flanco de bajada.
   `CB-131-86` pasa a `LIBRE`.
3. Cerrar **CB-131**. Hasta que el 86 no esté libre, la orden de cierre se
   acepta y no pasa nada, que es exactamente lo que hace el equipo real.

Sujetar la palanca no sirve: rearma una vez y ninguna más hasta soltarla. Es
lo que impide el reenganche automático contra una falta que sigue ahí — con
la palanca sujeta llegamos a contar 24 reenganches en 900 s.

#### Cómo funciona la carga

La carga no es un número fijo ni un ruido: son **dos demandas de potencia
constante**, una por salida, cada una oscilando con su propio periodo.

```
S_44 = 26,5 + 5,2 · sen(2π t / 300)   MVA     → 21,3 … 31,7
S_13 = 12,2 + 3,0 · sen(2π t / 420)   MVA     →  9,2 … 15,2
S    = S_44 + S_13                             → hasta ~46 MVA de punta
```

Tres cosas se siguen de ahí, y las tres son deliberadas:

**Los periodos son distintos (300 y 420 s)** para que la punta conjunta no
caiga siempre en el mismo sitio. Con el mismo periodo, la punta sería un
metrónomo y se aprendería a esperarla en vez de a mirarla.

**Es potencia constante, no impedancia constante.** La carga pide sus MVA
pase lo que pase con la tensión, así que al bajar la tensión **sube** la
intensidad. Es lo que hace que el tap sea una palanca contra la 51 de la
salida — y lo que hace que no sirva de nada contra el transformador, porque
los MVA que cruzan el núcleo no cambian con el tap. Con carga de impedancia
constante todo esto sería al revés, y el operario tiene que saber cuál tiene
delante.

**Cada salida se cae con su interruptor.** Abrir CB-401 pone `S_44 = 0`, y
abrir CB-301 pone las dos a cero. Ahí está la única palanca real contra una
sobrecarga del transformador: soltar carga.

Lo que la carga **no** hace es reaccionar al operario. No hay clientes que
enciendan aires acondicionados porque la tensión baje: la demanda es un
guion, y el margen del ejercicio está en cómo se reparte y se protege, no en
negociar con ella.

Y las cuatro maniobras que hay que saber hacer, en orden de guardia:

1. **La salida de 13,2 kV se acerca a su 51** (CT-132 en ámbar, `680 A`):
   subir taps. Sube V_13, baja I_13 y la curva deja de acumular.
2. **El transformador se acerca al 49** (CT-302 en ámbar, `235 A`) **o el
   aceite sube**: abrir CB-401. El tap ahí no hace nada, y perder el tiempo
   con ella es exactamente el error que este dominio existe para enseñar.
3. **Ha disparado la 51**: CB-131 aparece abierto y con `BLOQUEO 86`. Antes de
   rearmar, quitar la causa —subir taps— y luego pulsar y **soltar** el
   rearme. Si se sujeta, rearma una vez y ninguna más.
4. **Hay que trabajar en la celda de línea**: primero CB-301, después DS-301.
   Al revés no se puede, y el sinóptico lo dice antes de que se intente.

#### Por qué está casi todo en gris

Es deliberado y es lo contrario de lo que se dibujaría por instinto. Un
sinóptico decorado —bomba verde, tubería azul, válvula roja— no tiene dónde
poner una alarma: si todo lleva color, el color no significa nada. La
doctrina de HMI de alto rendimiento (ISA-101) invierte la regla: el proceso
en grises de bajo contraste y **el color reservado para lo anormal**. Una
pantalla que parece sosa cuando todo va bien es una pantalla en la que un
ámbar se ve desde la puerta.

¿Y cómo se ve entonces si la bomba gira? Con el **relleno**, no con el color:
lleno es en marcha o cerrado, hueco es parado o abierto. Es la convención de
toda la vida en un plano y tiene la ventaja de sobrevivir a una fotocopia en
blanco y negro, que es la prueba de fuego de un P&ID. Hubo una versión con la
maquinaria pintada de verde y se quitó — un verde bonito en la esquina de la
pantalla es la mitad del problema que esta pantalla existe para no tener.

#### El piloto de estado

Sobre esa convención, y solo sobre ella, va el **piloto**: un punto de 3 px
verde si el equipo está en servicio y rojo si está parado, abierto o
bloqueado, con la palabra del oficio al lado —`CERRADO`, `EN MARCHA`,
`ENCLAVADO`—. El relleno sigue diciendo lo mismo sin color; el piloto lo dice
a tres metros.

Va en el **rótulo, no en el símbolo**. Ahí está la línea que separa esto de la
versión que se quitó: el cuerpo del equipo se queda gris, así que un disparo
—que sí tiñe el símbolo entero— sigue siendo lo único rojo y grande de la
pantalla. Un punto no compite con una caja enmarcada en rojo.

Y en un 86 o un enclavamiento el piloto se lee al revés, porque el 1 es la
mala noticia: bloqueo puesto en rojo, vía libre en verde. Pintar de verde un
enclavamiento por leer el bit al derecho es el error más caro que puede
cometer un sinóptico. Por eso el instrumento declara su sentido (`sense:
'trip'`) en vez de dejarlo al ojo del que dibuja.

Cuando la señal no llega, no hay piloto: ni verde ni rojo. Un enlace caído no
es una bomba parada, y un sinóptico que se inventa un color lo primero que
tapa es su propia avería.

El rojo grande, en cambio, se reserva para dos cosas, y son dos:

| | |
|---|---|
| Señal en alarma | Globo, caja y valor en rojo |
| Equipo de seguridad **que ha actuado** | El símbolo entero en rojo |

Una bomba parada no es rojo; una válvula de corte cerrada sí. Una es
operación normal y la otra es un incidente, y el plano tiene que distinguirlo.
En la ERM eso se lee de un vistazo: la SSV en rojo, el caudal a cero, la
presión cayendo y PT-201 en alarma — la cadena entera del incidente en una
imagen.

#### La regleta bajo cada valor

Es la única tinta que se mueve. Muestra dónde cae la lectura dentro de su
escala, con muescas en los puntos de alarma. Contesta «¿cuánto me queda hasta
el disparo?», que el número solo no contesta: saber que el aceite está a
78 °C no dice nada si no se recuerda que la alarma está en 85 y el disparo en
105.

#### Un dibujo, dos orígenes

El mismo componente lo usan los dos puestos, pero no comen de lo mismo:

- el **campo** lo alimenta con la foto del motor, así que nunca hay huecos;
- el **centro de control**, con lo que el enlace ha conseguido entregar.

Cuando el enlace cae, al centro le llegan valores nulos y el plano los pinta
huecos —`——`, no `0`, porque un cero es un dato y lo que hay es ausencia de
dato— y apaga los globos. Un dato viejo tampoco es un dato bueno: pasado el
doble del periodo esperado se marca igual, aunque el número siga ahí. Si el
sinóptico del centro se alimentara del estado del motor, un enlace roto sería
invisible desde la única pantalla que debería notarlo.

#### Es una tabla, no SVG a mano

`frontend/src/lib/plantDiagrams.ts` declara nodos, líneas e instrumentos —y,
para el unifilar, barras y columnas de celda—; el componente los dibuja.
Añadir un dominio es añadir una entrada, igual que en la nave.

Y `layout_test.py` lo comprueba contra el motor, porque el fallo aquí es peor
que en la nave: un instrumento dibujado con una etiqueta que el modelo no
tiene aparece en el plano, con su globo y su caja, y la caja sale vacía para
siempre. En una sala de control eso es un instrumento sin lectura, y es de lo
que más tarda en notarse — el ojo lo lee como «todavía no ha llegado». La
prueba exige además que **no falte ninguna**: el sinóptico es la vista
completa del proceso, no un resumen. La primera vez que se ejecutó cazó tres
huecos reales, entre ellos la posición de la válvula de agua.

```
make layout-test
  water   7 instrumentos · 2 equipos animados · sin huecos
  gas     10 instrumentos · 1 equipos animados · sin huecos
  energy  8 instrumentos · 2 equipos animados · sin huecos
```

### Añadir un dominio

Un modelo es una declaración (variables, actuadores, alarmas) más una función
`step` **pura**: mismo estado y mismas entradas, mismo resultado. Sin reloj,
sin aleatoriedad, sin efectos. Por eso `make engine-test` tarda milisegundos y
no levanta ni servidor ni base de datos.

Los tres dominios de la cadena ya están. Un cuarto sería escribir la clase y
registrarla en `engine/runtime.py`: el motor no cambia, ni el enlace, ni el
centro de control, ni el panel.

Lo único que sí hay que añadir es su **disposición en planta**, en
`frontend/src/lib/plantLayouts.ts` —la misma tabla de la que salen la sala de
comunicaciones y la de control—: dónde está cada equipo, qué mando se
acciona en él y qué lecturas lleva rotuladas. También es una tabla. Las
posiciones no son decorativas —el precalentador va *antes* del regulador
porque el gas se enfría al expandirse, el seccionador detrás del interruptor
porque solo se maniobra sin carga—: andar de uno a otro enseña el orden del
proceso sin un solo cartel.

`make layout-test` cruza esa tabla con los modelos y falla si un rótulo nombra
una etiqueta que no existe, si un mando no tiene equipo donde accionarse, o si
una variable no se ve en ninguna parte de la nave. Es un fallo que no se
manifiesta solo: el equipo aparece, se puede andar hasta él, el mando responde,
y simplemente no se pinta el valor.

Cada actuador binario **nombra sus propios estados** — un interruptor está
cerrado o abierto, no «en marcha» o «parado». El vocabulario de la interfaz es
la señalización de quien la opera.

---

## 6 bis. El barrio y la medida avanzada

Los tres procesos existen para servir a alguien. Hasta aquí ese alguien era
una curva: `LOAD_13`, `DEMAND_BASE`, un seno lento. Ahora es gente —jugadores
o automatas— que enciende y apaga cosas, y cuyo consumo entra en la física de
los tres dominios por la misma puerta por la que entraba la curva:
`inputs["homes"]`.

### Lo real y lo medido son dos números

Es la única idea del módulo, y la que hace que la medida avanzada tenga
sentido:

| | qué es | quién lo ve |
|---|---|---|
| **real** | lo que la acometida se lleva de verdad | la planta: el caudal que sale, los MVA que cruzan el trafo |
| **medido** | lo que el medidor dice que se llevó | el centro de control, por la red de medida |

En una instalación sana coinciden. Dejan de coincidir por tres motivos, y cada
uno deja **su propia huella**:

| Avería | Real | Medido | Dónde se ve |
|---|---|---|---|
| **Fuga** | sube | sube igual | no en el balance — en el **mínimo sostenido**, que deja de bajar de noche |
| **Medidor frenado** | igual | baja | en el balance |
| **Conexión directa** | igual | baja | en el balance; el medidor marca su vida normal |
| **Sobreconsumo** | sube | sube igual | en la punta, no en el balance |
| **Medidor mudo** | igual | no llega | **no es pérdida**: es una lectura que falta |

Confundir las tres primeras manda al inspector al sitio equivocado. Confundir
la última con las tres primeras hace que se busque un ladrón donde solo hay
una antena rota, y por eso el balance las cuenta **por separado**.

### El expediente de alta: tres pasos, tres personas

```
     el usuario            comunicaciones          el centro de control
  ┌──────────────┐        ┌──────────────┐        ┌────────────────────┐
  │ se conecta   │        │ ve el anuncio│        │ lo descubre        │
  │ el medidor   │──────▶ │ y lo ENRUTA  │──────▶ │ ya enrutado y      │
  │ se ANUNCIA   │        │ a la cabecera│        │ AUTORIZA o RECHAZA │
  └──────────────┘        └──────────────┘        └────────────────────┘
    announced                 pending               authorized / rejected
```

- **`announced`** — el medidor publica en su tema desde el primer segundo, lo
  escuche alguien o no. Es el único sitio de la partida donde se ve un equipo
  hablando solo: no está caído, no da error, no salta ninguna alarma. Está
  fuera. Hasta que comunicaciones lo enrute, la cabecera **no puede
  descubrirlo**, y por eso los anunciados ni siquiera aparecen en la consola
  del centro de control.
- **`pending`** — enrutado es haber suscrito la cabecera a su tema. No decide
  nada sobre el usuario: solo hace que se le oiga.
- **`authorized` / `rejected`** — la decisión de la sala, con nombre y anotada
  en la cinta.

**Rechazar no corta el servicio.** El predio sigue consumiendo exactamente
igual, porque la válvula está en la calle y no en esa pantalla. Lo único que
cambia es que su consumo deja de estar medido y aparece, entero, en la pérdida
no técnica. Un medidor sin autorizar no es un usuario que no consume: es un
consumo que no se ve.

### El barrio crece solo

Cada **cinco minutos de partida** se conecta una acometida nueva: alguien se
muda, pide servicio y su medidor se anuncia. Llega *anunciado y sin enrutar*,
como todos — el que llega nuevo tampoco entra dado de alta.

No es relleno. Sin esto, el alta es un trámite del arranque: se resuelven las
cinco de la salida y el puesto de comunicaciones se queda mirando una lista
quieta el resto del turno, mientras el centro de control cree que ya cuadró el
balance para siempre. Con el goteo, no atenderlo **se paga**: cada uno que se
queda sin autorizar entra entero en la pérdida, y el siguiente se le suma.

La mezcla es la de un barrio de verdad —casi todo vivienda, algo de comercio,
algún conjunto y alguna industria de vez en cuando—, va sembrada con
`(semilla, orden de alta)` y se mide en **tiempo del modelo**: en pausa el
barrio no crece, y al repetir la partida llegan los mismos a la misma hora. El
techo son 24 acometidas, que es lo que cabe de un vistazo en el balance y en
el mapa.

### El balance

Por servicio y a cada momento, repartido en las tres únicas cosas que puede
ser —y las tres suman lo entregado:

```
entregado  = lo que las acometidas se llevaron de verdad
medido     = lo que contó un medidor autorizado y vivo
sin medida = todo lo demás que se entregó y nadie contó
             (acometidas sin alta + medidores que cuentan de menos)
sin leer   = lo de un medidor autorizado que dejó de publicar

índice = (entregado − medido) / entregado
```

El desglose de «sin medida» está debajo de la barra a propósito: cuando el
número de acometidas sin alta **no cubre** el tramo, la diferencia está en
medidores que sí tienen alta. Ese hallazgo es la razón de ser del panel.

Los cortes del veredicto son los de un circuito de distribución real: por
debajo del 8 % casi todo es pérdida técnica y no hay a quién llamar; por
encima del 20 % hay alguien detrás.

### El valle: el mismo balance, con dirección

El índice contesta **cuánto**. La vista «Valle» del centro de control contesta
la otra mitad, que es la que mueve a alguien de la silla: **a dónde mando la
cuadrilla**. Un 18 % repartido por diecisiete barrios es pérdida técnica y no
tiene dueño; el mismo 18 % apretado en cuatro manzanas de Castilla es una
visita.

De la planta a cada barrio sale una banda cuyo **ancho es lo entregado** y
cuyo **núcleo macizo es lo medido**. La vaina hueca que queda entre los dos es
la pérdida, y su tinta dice de qué es: roja, consumo que nadie contó —visita—;
ocre, un medidor que dejó de publicar —antena—. Se sigue la vaina más gorda.

Un medidor **anunciado no sale en el mapa**, por la misma razón por la que no
sale en la trama: para la cabecera todavía no existe. Aparece en el instante en
que comunicaciones lo enruta, como un cuadro hueco de trazo discontinuo, y se
autoriza ahí mismo. El descubrimiento pasa en el mapa.

Sobre las coordenadas, tres cosas que conviene tener claras:

- **Los barrios son reales** y están donde están —Castilla al noroccidente,
  Guayabal en el corredor industrial, El Poblado al sur—, y el tipo de predio
  decide en cuáles puede caer: una industria no aterriza en El Poblado.
- **El punto exacto está inventado**, y las tres plantas están puestas donde
  iría una planta así, no donde están las de la empresa de servicios de
  Medellín. La pantalla lo dice, no solo el código: un mapa que aparenta ser
  catastral se acabaría leyendo como dato de campo.
- **Va sembrado con `(semilla, NIU)`**, igual que el propio NIU. Repetir una
  partida devuelve el mismo mapa; si no, la única pantalla que dice *dónde*
  sería la única que el debriefing no podría revisar.

El plano —contorno, río, barrios y plantas— se sirve una vez por REST
(`/api/sessions/catalogue/valle`) y son **coordenadas, no un dibujo**: ni rutas
SVG ni píxeles. La proyección vive entera en `frontend/src/lib/valle.ts`, que
es la costura por la que se cambia el mapa sin tocar el servidor. No hay
teselas ni mapa de terceros: la SPA sigue arrancando sin internet y el CSP de
`hardening.py` sigue siendo `default-src 'self'`.

### MQTT: la cabecera es otro cliente del mismo bus

```
irs/<código>/ami/altas        anuncios de medidores nuevos
irs/<código>/ami/<NIU>        la lectura de cada medidor
```

Cuando la partida tiene enlace MQTT de verdad, la red de medida publica por
**ese mismo broker** (`MqttLink.publish_raw`), igual que en una empresa real
la cabecera de AMI es otro cliente del bus y no monta su propia conexión. Sin
broker se comporta igual pero no sale del proceso, y el monitor lo dice en vez
de fingir que sí.

Tres ritmos, y son distintos a propósito: **5 Hz** la física, **1 Hz** las
pantallas del barrio (un medidor no cambia en 200 ms y refrescarlo a esa
velocidad solo produce parpadeo) y **0,5 Hz** la publicación por la red de
medida. Un AMI de verdad manda cada quince minutos.

### El factor de coincidencia

Una acometida no es una bombilla. Detrás de un conjunto residencial hay ciento
ochenta viviendas que no se duchan todas a la vez; detrás de una industria hay
motores que arrancan juntos. Cada predio declara **cuántas unidades
equivalentes** cuelgan de él, y no es el mismo número para los tres servicios:

| Predio | Energía | Gas | Agua |
|---|---|---|---|
| Vivienda | ×1 | ×1 | ×1 |
| Conjunto residencial | ×180 | ×150 | ×18 |
| Local comercial | ×26 | ×18 | ×6 |
| Industria | ×240 | ×200 | ×12 |

La punta eléctrica de un conjunto coincide mucho más que su punta de agua, y
por eso los factores no son uno solo.

La consecuencia se ve al jugar: **una vivienda sola no mueve el alimentador de
13,2 kV**, y está bien que así sea. Un usuario suelto no se nota; el barrio
entero, sí. Eso es exactamente lo que obliga a mirar el balance en vez de
fiarse del ojo. Un conjunto con todo encendido **arranca** la 51 del
alimentador pero no llega a dispararla —la sobrecarga es marginal y la curva
inversa tarda más de lo que dura la punta—; dos, sí. Arrancar no es disparar,
y esa es la mitad de lo que hay que entender de una 51.

### Qué se enciende en una casa

| Uso | Se lleva (por unidad) | Dónde existe |
|---|---|---|
| Nevera | 0,15 kW | todos · **no se apaga** |
| Consumo sanitario | 0,02 m³/h | todos · **no se apaga** |
| Iluminación | 0,20 kW | todos |
| Ducha eléctrica | 4,0 kW **+** 0,42 m³/h | vivienda, conjunto |
| Lavadora | 0,50 kW + 0,14 m³/h | vivienda, conjunto |
| Estufa de gas | 0,55 m³/h | vivienda, conjunto |
| Calentador de paso | 1,30 m³/h gas + 0,30 m³/h agua | todos |
| Aire acondicionado | 1,60 kW | todos |
| Manguera y riego | 0,75 m³/h | vivienda, conjunto, comercio |
| Motores de planta | 3,2 kW | comercio, industria |
| Horno de proceso | 2,4 m³/h | industria |

Los dos primeros no se apagan porque son la **línea de fondo** contra la que se
lee un mínimo sostenido; poder apagarlos convertiría la detección de fugas en
un juego de escondite.

La ducha eléctrica se lleva agua y cuatro kilovatios a la vez. Cuando el centro
de control ve subir el alimentador y el caudal de agua en el mismo minuto, no
son dos casualidades.

### El día comprimido

Los automatas viven un día de 24 h en **600 s** de reloj, con rutina
determinista —madrugada plana, punta de la mañana, valle, punta de la tarde—
y un desfase propio de cada casa sembrado en su NIU, para que no enciendan
todas en el mismo tick. Un barrio de verdad tiene forma, y esa forma es lo que
el centro de control aprende a reconocer para que una anomalía le llame la
atención; con ruido no se aprende nada.

Cada día, cada acometida tiene una probabilidad de estropearse sola, sembrada
en `(semilla, NIU, día)`. Repetir la partida devuelve **el mismo barrio con las
mismas averías en los mismos días** — un barrio aleatorio de verdad sería
injusto de analizar. Por eso el NIU sale de la semilla de la partida y no de
`secrets`: el NIU siembra la rutina y las averías de esa acometida.

### La presión de red (PT-106)

La potabilizadora estrena una variable que **no habla de la planta**: habla de
lo que el barrio recibe. La red es el pueblo (`Q_TOWN`) más las acometidas
medidas, y su presión va con el **cuadrado** de la razón entre lo que se
entrega y lo que se pide — que es como se comporta la pérdida de carga de una
red de verdad. Aguanta bien un exceso pequeño de demanda y se hunde de golpe
con uno grande: la queja no llega poco a poco, llega toda junta y del tercer
piso para arriba.

Es una realimentación suave y deliberada: al bajar la presión de red crece el
salto en la válvula y la planta entrega más sola. Por eso una punta de barrio
se ve **primero en el caudal** y solo después en el nivel del depósito. Sin
barrio conectado el término es exactamente el de antes, así que la física que
ya estaba probada no cambia.

### La cartilla del puesto

Cada puesto tiene su **cartilla** (`frontend/src/lib/guide.ts`), que se abre
sola la primera vez que alguien se sienta ahí y luego vive en un botón de la
barra. Cinco secciones, que son las cinco preguntas que hace todo el mundo en
su primer turno: qué se espera de ti, las primeras maniobras **numeradas**
porque sí son una secuencia, qué tener a la vista, lo que falla siempre y —la
que más se agradece— **cómo se dice por radio**. Aprender el vocabulario es
media partida: por radio no hay pantalla que valga.

Si la partida lleva guion, la cartilla abre con **el sobre de hoy**: lo que se
sabe al empezar y el ángulo de tu puesto en ese ejercicio concreto. Nunca dice
qué avería va a caer ni cuándo — un guion que se anuncia deja de ser un
ejercicio, porque el equipo se sienta a esperar en vez de investigar.

Los mandos que no se explican solos llevan un emergente (`HintTip`) que dice
**por qué existen**, no lo que hacen: lo que hacen ya lo dice su rótulo. Es un
botón de verdad y no un `title`, así que se abre al pasar el ratón, al recibir
el foco y al tocarlo, y se cierra con Escape.

### Por qué el recibo no se parece a nada más

El puesto de usuario es la única pantalla del simulador que **no es una
consola**. Las otras tres son ISA-101: gris de proceso, color reservado para lo
anormal, densidad alta. Esta es un papel impreso a dos tintas sobre el
escritorio —cian de registro y carmín para lo que hay que mirar—, con su trama
de seguridad, su rejilla de campos, su detalle de consumo y un talón separado
por línea de picado con el sello del alta.

No es decoración: **la asimetría de información es el tema del puesto**. El
operario ve el mundo como un P&ID y el usuario lo ve como un recibo, y esa
diferencia se nota antes de leer un solo número. El registro son ruedas de
ciclómetro con la última en rojo, como el contador de la pared, y giran
siempre hacia arriba —también al pasar de 9 a 0, gracias a un cero duplicado al
final de cada tira— porque eso es lo que hace un contador.

Lo que el recibo **no** enseña es el consumo real. Si el medidor está frenado o
hay una conexión directa, ahí no se nota: dice lo que dice el medidor, igual
que el de verdad.

---

## 7. La barra de señales y el centro de control

**Un valor nunca viaja solo.** Cada lectura que llega al centro de control es
una terna:

```
TagSample = { value, quality, source_ts }
```

El sello se pone **en el campo**, no al llegar. Ese detalle es lo que permite
calcular la antigüedad de un dato en vez de suponer que es fresco — y es lo
que hará legible la capa de comunicaciones cuando exista.

### Calidad, en orden de precedencia

| Calidad | Cuándo | Cómo se ve |
|---|---|---|
| `not_connected` | El enlace no está establecido | Último valor **tachado**, o un guion |
| `bad` | El campo la marcó mala, o la trama no decodifica | `— — —`, **nunca un número** |
| `stale` | Antigüedad > 2 × periodo esperado | Valor en *cursiva* con la antigüedad al lado |
| `good` | Fresca, decodificada y buena en origen | Normal |

Que una lectura mala llegue **sin valor** es deliberado: un número verosímil y
falso es peor que un hueco, porque alguien confiará en él.

La obsolescencia se calcula en **los dos lados**. El servidor la deriva al
entregar; el cliente la reaplica de forma continua contra su propio reloj. Si
solo la calculara el servidor, dejar de recibir frames —enlace muerto, servidor
caído, partida en pausa— dejaría la última foto diciendo «buena» para siempre,
que es justo la situación en la que no hay que fiarse de lo que se ve.

### El enlace de esta fase es perfecto a propósito

`DirectLink` no pierde tramas, no las retrasa y no las corrompe. Existe ya con
su forma definitiva —`publish`, `deliver`, `health`— para que el centro de
control se escriba contra calidad y antigüedad **desde la primera línea**.
Cuando la Fase 5 lo sustituya por MQTT o IEC-104, será cambiar la pieza y no
reescribir la pantalla.

Y el camino ya es el real: la vista del centro de control se arma desde
`link.deliver()`, **nunca** desde el estado del motor. El operario de campo
recibe la foto directa; el de control, solo lo que el enlace consiguió traer.
Son dos rutas distintas en el código, aunque hoy den el mismo resultado.

### Alarmas: el ciclo ISA-18.2

```
norm ──salta──▶ unack ──reconocer──▶ acked ──repone──▶ norm
                  │
                  └──repone sin que nadie la vea──▶ rtn_unack ──reconocer──▶ norm
```

`rtn_unack` es el estado que la gente olvida y el que más importa: la alarma ya
volvió a normal, pero nadie llegó a verla. Si desapareciera sola de la lista,
nadie se enteraría de que llegó a saltar.

Se reconoce **una por una**. No hay botón de «reconocer todo»: ese botón
convierte el reconocimiento en un gesto reflejo y vacía la lista sin que nadie
lea nada. Y solo reconoce quien supervisa ese dominio — el campo no puede
hacerlo por él.

### Reajustar un límite, desde la sala

Los puntos de consigna no son constantes de compilación: el centro de control
los mueve en marcha, desde el diálogo **Límites** que abre el encabezado de
Alarmas. Es trabajo de sala de verdad —una maniobra programada, una estación
distinta, una carga que ya no es la de la puesta en servicio— y una simulación
donde el único límite posible es el de fábrica enseña a operar una planta que
no existe.

Seis reglas, y ninguna es de maquetación:

| | |
|---|---|
| Solo el punto | La banda muerta y el retardo no se tocan: son lo que impide que una señal oscilando en el límite convierta la alarma en ruido |
| Uno por uno | Cada límite se manda con su botón. Cambiar cinco de una tacada es el gesto que nadie repasa después |
| Contra la escala | Un límite fuera del rango del instrumento se rechaza con el motivo: `PT-102 mide de 0 a 8 bar: 99 queda fuera de escala` |
| Reversible | El punto de fábrica está siempre a la vista, con el botón de volver a él. Quien afloja una alarma tiene que poder dejarla como estaba sin recordar el número |
| Con dueño | Ajusta quien supervisa ese dominio. El campo ve el cambio, no lo hace |
| Anotado | Queda en la cinta de mandos y en la de sucesos, con nombre y con el movimiento (`1.5 → 2.0`). Nadie afloja una alarma en secreto |

Y lo que se cambia se ve **en las dos pantallas**: el frame del campo publica
los puntos vigentes, no los del catálogo. Dos pantallas con dos límites
distintos para la misma alarma es la discusión que nadie quiere tener por
radio.

Un límite reajustado no baja la alarma que ya esté activa. Repone por su banda
muerta y su retardo como cualquier otra vez: bajarla a mano al mover el punto
sería borrar una alarma sin que nadie la haya leído.

---

## 8. La capa de comunicaciones

Con un operario de comunicaciones sentado, el enlace entre campo y centro de
control deja de ser directo y pasa a hablar un protocolo industrial. Sin ese
puesto el enlace directo se queda — un enlace que nadie opera no tiene por qué
fallar.

### Cuatro protocolos

| Protocolo | Transporte | Qué se aprende |
|---|---|---|
| **MQTT** | pila real (Mosquitto) | Temas jerárquicos, QoS, retención |
| **Modbus TCP** | pila real (pymodbus) | Mapa de registros, sin tipos ni calidad |
| **DNP3** | emulado | Clases 0/1/2/3, interrogación, buffer de eventos |
| **IEC 60870-5-104** | emulado | ASDU, IOA, causa de transmisión, ventana k |

La distinción **pila real / emulado** se dice en pantalla. Los dos emulados no
interoperan con equipo de verdad y no pretenden hacerlo: no hay pila mantenida
en Python puro, y una envoltura sobre la de C escondería justo lo que aquí
interesa enseñar — el buffer de eventos de DNP3 y la construcción de ASDU de
104. Cada módulo dice también qué **no** modela.

### La consola no sabe de protocolos

Cada protocolo declara sus propios campos —tema, registro, IOA, clase— y la
consola los pinta sin saber de cuál se trata. Añadir un protocolo es escribir
una clase en `protocols/` y registrarla; el frontend no se toca.

### Cada uno con su modo de fallo

Ninguno avisa. `make protocols-test` los mide todos:

```
mqtt tema     45 publicadas, 0 recibidas, 0 errores — silencio
modbus orden  42.0 con el orden cambiado se lee 0.0 — creible y falso
modbus 40001  «Excepcion 02 (Illegal Data Address): registro 40005 fuera del
              mapa 0-255. La documentacion numera desde 40001; el protocolo,
              desde 0.»
dnp3 clase 0  nada llega hasta la interrogacion de integridad (30 s)
dnp3 buffer   «Buffer de eventos desbordado (5): 1 eventos perdidos, bit IIN
              2.3 encendido»
104 CA        con la direccion comun equivocada no se acepta nada, sin aviso
104 tipo      medida como M_SP_NA_1 → 1.0 (0/1), sin error de por medio
104 ventana   k=1: solo 1 de 3 objetos cruzan
```

**MQTT.** Un tema mal escrito se acepta y publica hacia donde no escucha
nadie. El suscriptor se suscribe a los temas **uno a uno**, no con `base/+`:
con comodín, publicar en `.../pt_102` en vez de `.../pt-102` seguiría llegando
y la errata no tendría consecuencia.

**Modbus.** Dos trampas, ambas reales. El **desplazamiento 40001**: la
documentación numera los registros de retención desde 40001 y el protocolo
desde 0; el valor por defecto de la consola es el de la documentación, o sea
el equivocado. Y el **orden de palabras**: con el orden cambiado, en estos
rangos, 42,0 bar se lee **0,0**. No es un número absurdo que cante — es la
lectura de una planta parada, y alguien se la creerá.

**DNP3.** El fallo de manual es poner todo en clase 0 y quejarse de que «no
llega nada». Llega, pero solo cuando el maestro interroga, y por defecto
interroga cada 30 segundos. La otra cara: todo en clase 1 con un buffer
pequeño, que desborda y enciende el bit IIN de desbordamiento.

**IEC-104.** Una dirección común que no coincide descarta todo en silencio.
Mandar una medida como `M_SP_NA_1` la aplasta a 0/1 — el tipo es
sintácticamente válido, así que no salta nada. Y con la ventana `k` pequeña
solo cruzan `k` objetos por ciclo.

### El servidor no corrige

Ningún enlace comprueba su configuración contra la del centro de control. La
consola muestra la **lista de puntos del centro** —documentación de la otra
parte— pero nunca dice si lo tuyo coincide. Si avisara, no habría nada que
aprender. El único síntoma es el que tendría una planta de verdad: la pantalla
del compañero se queda en blanco, y hay que hablar entre los dos.

### Reparar

«Cortar enlace» y «Restablecer» permiten practicar sin tocar la
infraestructura. Al cortar se **vacían los buzones**: el centro se queda sin
datos, no con los de antes. El broker también se puede tirar de verdad
(`docker stop industrial-rpg-broker`) y MQTT reconecta con espera creciente.

### Aislamiento entre partidas

Los temas MQTT llevan el código de la partida: `irs/<código>/<dominio>/<tag>`.
El broker **no admite anónimos**: exige credenciales de servicio. El
aislamiento entre partidas es por prefijo de tema, lo cual basta porque los
jugadores nunca tocan MQTT — el único cliente del broker es el backend. Ver
«Puesta en producción».

---

## 9. Mandos supervisores

El centro de control no solo mira: manda. Y la orden recorre **el mismo
enlace que los datos, en sentido contrario** y con el direccionamiento de
mando de cada protocolo.

### La asimetría de la fase

Los datos fallan en silencio; **los mandos no**. Una lectura que no llega se
nota mirando su antigüedad. Un mando que no se ejecuta y nadie lo dice deja al
operario creyendo que el interruptor está abierto cuando no lo está, y eso es
peligroso de otra manera. Por eso a un mando **siempre** se le responde:

```
mando ok      PMP-01=0 → «Publicado en irs/…/water/cmd/pmp-01 con QoS 2»
sin enlace    RECHAZADO y con motivo: «El enlace esta cortado»
```

Sin camino de datos no hay camino de vuelta: si el enlace no está entregando,
el mando se rechaza antes de salir.

### Cada protocolo, su mecánica

```
mando mqtt    Publicado en irs/…/water/cmd/pt-102 con QoS 2 (entrega al broker,
              no ejecucion)
mando modbus  Registro 128 escrito (la respuesta confirma la escritura, no la
              accion)
mando dnp3    CROB g12 indice 0: SELECT confirmado y OPERATE ejecutado
mando iec104  C_SC_NA_1 (orden simple) IOA 5001: ACTCON y ACTTERM recibidos
```

| Protocolo | Mecánica | Qué confirma de verdad |
|---|---|---|
| MQTT | `<base>/cmd/<tag>` con QoS 2 | La entrega al broker, **no** la ejecución |
| Modbus | Escritura en área de mando | La escritura del registro, **no** la acción |
| DNP3 | CROB con SELECT → OPERATE | La selección se confirma antes de mover nada |
| IEC-104 | C_SC/C_SE con ACT → ACTCON → ACTTERM | ACTCON acepta, ACTTERM da por terminado |

QoS 2 en MQTT es deliberado: «exactamente una vez». Un mando duplicado abre y
cierra un interruptor, y eso no se arregla reintentando.

**Selección previa a la ejecución.** DNP3 e IEC-104 la llevan por seguridad: se
selecciona el punto, la estación devuelve el mismo objeto como acuse, y solo
entonces se opera. Existe para que una orden mal dirigida se detecte **antes**
de mover nada. El monitor de tramas muestra los dos pasos.

### Direcciones separadas

Los mandos no comparten dirección con las lecturas:

```
104 rangos    medida IOA 1001 · mando IOA 5001
modbus areas  lectura HR 0 · mando HR 128
```

Separarlas evita que una orden aterrice sobre una medida, que es de los errores
más caros que existen. Pero la dirección de mando **se deriva** de la de
lectura: si el mapa de monitorización está mal, el de mando lo está igual. Son
el mismo enlace y deben romperse juntos.

### Quién manda

Solo el centro de control **de ese dominio**. El campo acciona lo suyo desde su
panel; esto es la vía de vuelta, no un segundo mando para lo mismo. Y la lista
de puntos mandables le llega al centro **por el enlace**, no desde el estado
interno del campo: el centro solo sabe lo que le han contado.

### La señalización de retorno de los mandos

Que el centro lea la posición de un mando **por el enlace** tiene una
consecuencia que hay que respetar: si el mando no tiene un punto telemedido con
su misma etiqueta, el centro no puede saber en qué posición está.

La ERM no lo tenía. `PIC-201`, `TIC-203` y `FIC-204` existían como mandos pero
no como señal, así que la consola no encontraba retorno y pintaba un cero. El
síntoma que se veía era exacto y desconcertante: la barra se movía, el acuse
decía «Entregado», el proceso obedecía… y la barra volvía a cero al frame
siguiente. Agua y energía no lo sufrían porque sus mandos reutilizan la
etiqueta de su propio instrumento (`PMP-01`, `FCV-101`, `CB-301`, `TC-306`).

La solución no es que la consola se invente el valor —eso rompería el
principio de que el centro solo sabe lo que le han contado—, sino que el campo
publique lo que un SCADA real publica: la consigna como punto.

```
PIC-201  Consigna del regulador      bar   0 a 5
TIC-203  Demanda del precalentador   %     0 a 100
FIC-204  Tasa de odorante            %     0 a 100
```

`layout_test.py` obliga a que toda variable se rotule en algún equipo de la
nave, así que estos tres aparecen también sobre el regulador, el precalentador
y el odorizador cuando se recorre la planta a pie.

---

## 10. Escenarios, averías y repetición

### Escenarios

Un escenario es un fichero YAML en `backend/scenarios/`. Se lee al arrancar y
**se edita sin desplegar** — quien escribe ejercicios no suele ser quien
programa.

```yaml
key: deriva-nocturna
name: Deriva nocturna
summary: El transmisor de presión se separa poco a poco del valor real…
domains: [water]
initial:
  water: { level: 45.0 }
faults:
  - at: 45
    kind: sensor_drift
    domain: water
    target: PT-102
    magnitude: -0.5
    note: PT-102 empieza a derivar medio bar por minuto
```

El guion se mide en **tiempo del modelo**, no de pared: si la partida se pausa,
el guion se pausa con ella. Un fichero ilegible se ignora con un aviso y los
demás siguen cargando — un ejercicio roto no debe impedir dar la clase.

### Averías

| Avería | Síntoma |
|---|---|
| Deriva de transmisor | La lectura se separa poco a poco. **La calidad sigue siendo buena** |
| Transmisor congelado | El valor se clava; parece un proceso muy estable |
| Transmisor averiado | El campo marca calidad mala: llega un hueco, no un número |
| Actuador agarrotado | Acepta la orden y no se mueve; la señalización no la sigue |
| Caída del enlace | Deja de llegar todo; los datos envejecen a la vista |
| Retardo del enlace | Llegan tarde y con su sello original: marcados obsoletos |

**Los fallos no van dentro de `step`.** El modelo sigue siendo puro: actúan en
el muestreo, que es donde actúa una avería de instrumentación de verdad — el
proceso hace lo que hace; lo que cambia es lo que se lee de él. Esa separación
es la que permite repetir la partida.

La deriva es la lección del apartado: no rompe nada, entrega un número creíble
marcado como bueno, cada vez más lejos del real. `make scenarios-test` lo mide:

```
deriva     a los 30 s desvia 0.25 bar, a los 180 s 1.49 bar — y la calidad sigue buena
agarrotado acepta la orden sin error y la señalizacion no la sigue
```

El instructor —que es el anfitrión, no un cuarto puesto— puede inyectar averías
a mano. Entran **por el mismo sitio** que las del guion, así que para quien las
sufre son indistinguibles. Y se anuncian por el síntoma, nunca por el origen:
si se avisara, el equipo dejaría de investigar.

### Repetición y debriefing

Con la **semilla** de la partida y la **cinta de mandos** se vuelve a correr la
ejecución entera y salen exactamente las mismas lecturas.

```
repeticion    600 ticks reproducidos exactos, 3 mandos en la cinta
cinta         quitar los mandos cambia la traza: se aplican de verdad
rechazados    quedan en la cinta para el analisis, pero no se reproducen
```

Funciona por tres decisiones tomadas fases atrás, y las tres eran necesarias:

- la semilla se guarda desde que existe la tabla de partidas (Fase 2);
- el paso del motor es **fijo**, no un `dt` que dependa de la carga (Fase 3);
- el ruido de medida va sembrado con `(semilla, ciclo, variable)` (Fase 3).

El registro incluye los mandos **rechazados**: «¿por qué no entró mi orden?» es
la pregunta más repetida de cualquier repaso, y sin el rechazo anotado no hay
forma de contestarla. Al terminar la partida se va directo al debriefing — el
repaso es parte del ejercicio, no un extra que haya que ir a buscar.

Lo que **no** se reproduce solo es el tráfico real del broker MQTT: para eso
haría falta grabar la entrada y la salida en la frontera. Queda pendiente y no
afecta a la física, que es lo que se repite.

---

## 11. GIO — Gestor de Información Operativa

El puesto del centro de control que mira **hacia atrás**. Todo lo demás de la
sala responde a «qué está pasando»; GIO responde a «qué pasó», que es una
pregunta con otras herramientas.

Tres cosas, en este orden: **archivar**, **consultar** y **exponer**.

Se llega por el conmutador `SALA · PANEL · GIO` del centro de control, o
andando hasta el armario `GIO-01` de la sala. Los otros dos puestos no lo
tienen: el historiador es del centro.

### Por qué no es la cinta de sucesos

Ya hay una cinta (`session_events`, `session_commands`): lo que **hizo** la
gente y lo que **saltó**. Está ordenada por tick, es el material del
debriefing, y muere con la partida.

Esto es otra cosa. Un historiador guarda lo que **valía** cada señal en cada
instante de reloj y se consulta por rango de fechas. Son preguntas distintas:
la cinta contesta «¿por qué abrió el interruptor?»; el historiador, «¿cómo iba
la temperatura del aceite las dos horas de antes?». Meterlas en la misma tabla
obligaría a que una de las dos se conteste mal.

### El modelo de datos

Dos tablas, que es como se monta un historiador industrial de verdad:

```sql
gio_senales                          -- el catálogo. Cambia poco, se lee mucho
  senal_id   BIGSERIAL PRIMARY KEY
  b1         VARCHAR(50)   -- instalación:  AGUA · GAS · ENERGIA
  b2         VARCHAR(50)   -- partida:      el código de la sesión
  b3         VARCHAR(50)   -- instrumento:  PT-201
  element    VARCHAR(50)   -- magnitud:     outlet_pressure
  unidades   VARCHAR(50)
  created    TIMESTAMPTZ DEFAULT now()
  activo     CHAR(1)
  UNIQUE (b1, b2, b3, element)

gio_valores                          -- la serie. Se escribe mucho, crece siempre
  senal_id   BIGINT REFERENCES gio_senales ON DELETE CASCADE
  fecha      TIMESTAMPTZ   -- cuándo el proceso valía eso
  synced_at  TIMESTAMPTZ   -- cuándo se enteró el historiador
  valor      DOUBLE PRECISION
  PRIMARY KEY (senal_id, fecha)
```

**Separar catálogo y serie no es normalización por deporte.** Sin catálogo,
cada fila repetiría la etiqueta, las unidades y la jerarquía, y renombrar un
instrumento obligaría a reescribir millones de filas. Con catálogo es un
`UPDATE` de una línea.

**La jerarquía de tres niveles** es lo que hace navegable un historiador con
miles de puntos: se entra por instalación, se baja a la partida y se llega al
instrumento. Que la partida sea el segundo nivel no es capricho: sin él, dos
ejecuciones de la misma planta se mezclarían en la misma serie y la tendencia
saldría con dientes de sierra sin que nada estuviera mal.

**Los dos sellos de tiempo son dos.** `fecha` es cuándo el proceso valía eso;
`synced_at`, cuándo llegó. La diferencia es el retraso de ingesta, y es lo
primero que se mira cuando una tendencia tiene un hueco: sin los dos campos no
se puede distinguir «no pasó nada» de «no me llegó nada». Aquí, además, el
hueco es alcanzable — basta con retardar el enlace desde el puesto de
instructor.

**La clave es la pareja (señal, fecha).** La tabla de origen no lleva clave
—es lo normal en un historiador, donde solo se inserta y se lee por rango—,
pero aquí hace falta para que el ORM identifique la fila e impide de paso que
un reintento duplique una muestra. Es además el orden en que se consulta, así
que el índice de la clave sirve las consultas. Hay un índice suelto por `fecha`
aparte: el purgado recorre por fecha **sin** señal, y un índice que empieza por
señal no vale para eso.

### Archivado

El historiador escribe desde el bucle del motor, decimado. El motor va a 5 Hz;
se archiva uno de cada cinco ticks, es decir a **1 Hz**, que es la resolución
de un historiador de proceso al uso. Guardar los cinco no añadiría información
—la constante de tiempo más rápida del modelo es de décimas— y multiplicaría
por cinco la tabla que más crece.

Se archiva **la foto del motor**, no lo que entrega el enlace. Son dos
registros con propósito distinto: el centro de control ve lo que le llega, y
para eso ya está el enlace; el historiador guarda lo que de verdad pasó, que es
contra lo que se compara después. Si archivara la salida del enlace, una caída
se guardaría como si el proceso se hubiera detenido.

Archivar no puede tumbar el motor: un fallo del historiador se avisa **una vez
por partida** y la simulación sigue. Una partida sin historiador se puede
jugar; una partida detenida, no.

| Variable | Por defecto | Qué hace |
|---|---|---|
| `GIO_DECIMATION` | `5` | Uno de cada N ticks. 5 = 1 Hz |
| `GIO_RETENTION_DAYS` | `30` | Ventana de conservación del purgado |

### Consulta

```
POST /api/gio/consulta
{ "senales": [12, 15], "desde": "…", "hasta": "…",
  "agregado": "avg", "intervalo": 60, "limite": 2000 }
```

`intervalo` agrupa en cubos de N segundos. Sin agrupar, una hora a 1 Hz son
3600 puntos por señal; agrupando a 60 s son 60. **Elegirlo es parte de la
consulta**, no una decisión del servidor a espaldas de quien pregunta.

La agrupación se hace **en la base**, no trayendo las filas y reduciéndolas en
Python: una hora a 1 Hz por diez señales son 36 000 filas, y cruzarlas por el
socket para tirar el 99 % es el error clásico del que escribe su primer
historiador.

Se pide siempre una fila de más que el límite para poder **decir** que se
cortó. Devolver el tope y callar es como se construye una gráfica que miente
por el final; el resultado lleva un `truncado` y la consola lo dice en rojo.

El eje de tiempo de la tendencia es el **rango consultado**, no la extensión
del dato: si se piden seis horas y solo hay tres minutos archivados, hay que
verlo. Pero eso aplasta la serie contra el borde, así que cuando el dato ocupa
menos de la décima parte de la ventana el eje se encoge solo —diciéndolo, con
una casilla para deshacerlo—.

### Exposición: publicar una consulta como API

Lo que convierte a GIO en un *gestor* y no en un visor.

```
POST /api/gio/apis
{ "nombre": "Presión de la ERM", "slug": "erm-presion",
  "senales": [12], "ventana": 3600, "agregado": "avg",
  "intervalo": 60, "formato": "json" }
```

y se consume **sin sesión**, desde cualquier sitio:

```bash
curl -H 'Authorization: Bearer <token>' \
     'http://localhost:8000/api/gio/v1/erm-presion'
```

**Se publica una consulta, no una tabla.** Exponer la tabla obligaría a quien
consume a saber el modelo de datos, a unir catálogo y valores por su cuenta y a
acertar con el rango. Exponer una consulta guardada expone una *pregunta ya
resuelta*: «la presión de la ERM de la última hora, promediada por minuto».
Quien la consume no necesita saber nada del historiador, y quien la publica
puede cambiar por dentro cómo se resuelve sin romper a nadie.

**La ventana es relativa** —«los últimos N segundos», no dos fechas fijas—.
Quien la llame mañana recibe los datos de mañana. Una API con fechas fijas es
un fichero.

| | |
|---|---|
| Formato | `json` o `csv`. El CSV va en formato **largo** (una fila por muestra) porque el ancho exigiría que todas las señales tuvieran muestra en el mismo instante, y en un historiador no la tienen |
| Llave | Token aleatorio de 32 caracteres, por parámetro o por cabecera `Bearer`. Se compara en tiempo constante |
| `publico` | Sin token. Solo para lo que de verdad puede leer cualquiera |
| Revocar | Se borra la fila y la llave deja de valer en el acto |
| Contador | Cada llamada suma. Una API publicada y nunca llamada es una API que sobra, y no hay forma de saberlo si no se cuenta |

Las APIs son de quien las publica: nadie ve ni borra las de otro. El catálogo,
en cambio, es común — el historiador es de la instalación.

```
make gio-test
  catalogo      11 senales dadas de alta solas · jerarquia GAS/VCKN49/PT-201
  ingesta       451 filas · retraso medio 243 ms entre la fecha del dato y su llegada
  consulta      82 puntos en crudo, ordenados, en 9.4 ms
  agregacion    cubos de 2 s: 82 → 12 puntos · max ≥ avg en los 6 cubos
  limite        al cortar lo dice: `truncado` distingue el tope del final del dato
  consumo       sin sesion: 6 puntos por parametro y por cabecera; sin llave, 401
  ventana       relativa al reloj (+1.1 s) · 3 llamadas contadas
  csv           94 filas en formato largo, sin huecos
  propiedad     las APIs son de quien las publica; el catalogo, de la instalacion
  revocacion    borrar la fila apaga la llave en el acto
```

---

## 12. Puesta en producción

### Lo que hay que definir sí o sí

| Variable | Por qué |
|---|---|
| `ENVIRONMENT=production` | Activa `Secure` en la cookie y HSTS en las cabeceras |
| `SECRET_KEY` | Si se generase sola, cada reinicio echaría a todo el mundo y cada réplica firmaría distinto |
| `DATABASE_URL` | Con credenciales propias, no las de desarrollo |
| `MQTT_PASSWORD` | El broker ya **no admite anónimos** |
| `CORS_ORIGINS` | Solo si el frontend se aloja aparte |

Sin `SECRET_KEY` el arranque falla a propósito en producción.

### Cabeceras de seguridad

Van en toda respuesta: `Content-Security-Policy`, `X-Content-Type-Options`,
`X-Frame-Options`, `Referrer-Policy` y `Permissions-Policy`. HSTS **solo con
TLS** — por http el navegador la ignora y sería una promesa falsa.

La CSP no admite scripts en línea. La única concesión es `style-src
'unsafe-inline'`, que Vue necesita para las transiciones y los anchos
calculados de las barras; está anotada en `hardening.py` para que nadie la
copie sin saber por qué. Verificado en navegador: Phaser renderiza y el
WebSocket conecta **sin una sola violación**.

### Freno de fuerza bruta

Diez intentos por dirección cada cinco minutos, contados **en la base de
datos**. La versión de la Fase 1 vivía en memoria del proceso: no sobrevivía a
un reinicio ni se compartía entre réplicas, así que bastaba con esperar a un
despliegue para saltárselo.

Sigue existiendo por dos razones, y la segunda pesa más: proteger la cuenta, y
proteger la máquina — Argon2id reserva 64 MiB por intento, así que un bucle de
accesos fallidos es un ataque de agotamiento de memoria antes que uno de
contraseñas.

### Registro de auditoría

Tabla `audit_log`, separada del registro de partidas a propósito: aquel se
borra con la partida, este tiene que sobrevivirla. Recoge altas, accesos,
fallos, frenos y —lo que más importa— **reutilizaciones de token**, que son la
señal de que alguien tiene una credencial que no debería.

### El broker

`allow_anonymous false` y fichero de contraseñas. Antes cualquiera en la red
podía conectarse y suscribirse a `irs/#` para ver el tráfico de todas las
partidas.

**Corrijo lo que dije en la Fase 5**: allí anoté «credenciales por partida con
ACL» como la deuda pendiente, y exageré su valor. Los jugadores nunca tocan
MQTT — hablan con el backend por WebSocket, y el único cliente del broker es el
propio backend. Una credencial de servicio cierra el hueco real; las ACL por
partida solo aportarían algo si los jugadores recibieran credenciales, y no las
reciben.

```bash
make broker-passwd USER_NAME=industrial PASS=…   # regenera y reinicia
```

El fichero `infra/mosquitto/passwd` está en `.gitignore` y pertenece al UID
1883, que es con el que corre Mosquitto dentro del contenedor.

### Capacidad

```
make load-test              # 20 partidas, 30 s
SESSIONS=200 DURATION=15 python load_test.py
```

Medido en esta máquina:

| Partidas | Paso mediano | Percentil 95 | Peor caso | Descartes |
|---|---|---|---|---|
| 20 | 201 ms | 202 ms | 207 ms | 0 |
| 60 | 201 ms | 204 ms | 214 ms | 0 |
| 120 | 201 ms | 203 ms | 228 ms | 0 |
| 200 | 201 ms | 204 ms | 233 ms | 0 |

Doscientas partidas sin degradar sobre un paso nominal de 200 ms. **Pero esto
mide solo el bucle del motor**: sin sockets, sin broker y sin base de datos. El
número no es la capacidad del sistema — el límite real lo pondrán el reparto
por WebSocket y el caudal del broker, y eso hay que medirlo aparte con clientes
de verdad. Lo dicho en la Fase 4 se confirma: la física es barata, el coste
está en la serialización.

### Copias de seguridad

```bash
make db-backup              # vuelca a backups/ con marca de tiempo
make db-restore             # restaura la última
make db-restore DUMP=backups/industrial_rpg-20260815-214934.dump
```

Formato comprimido de `pg_dump` (`-Fc`), restauración con `--clean
--if-exists`. Ambos verificados de ida y vuelta. `backups/` está ignorado.

### Lo que sigue pendiente

- **TLS.** El diseño lo contempla (proxy inverso delante, HSTS lista para
  activarse con `ENVIRONMENT=production`) pero no hay certificados aquí. Con
  Caddy o Traefik delante es configuración, no código.
- **Prueba de carga de extremo a extremo**, con clientes WebSocket reales y
  tráfico de broker. La de ahora aísla el motor a propósito.
- **Grabación del tráfico MQTT en la frontera**, para que la repetición de la
  Fase 9 cubra también el enlace y no solo la física.
- **Rotación de la clave de firma.** Hoy cambiarla invalida todas las sesiones
  de golpe; aceptar dos claves durante una ventana lo haría indoloro.

---

## 13. Protocolo WebSocket

**Servidor → cliente**, cada segundo:

```json
{
  "type": "telemetry",
  "cycle": 42,
  "timestamp": "2026-08-15T00:17:31.748084+00:00",
  "pressure": 48.48,
  "temperature": 75.0,
  "valve_open": false,
  "temperature_binary": "01001011",
  "pressure_binary": "00110000",
  "valve_binary": "0",
  "alarms": { "pressure": false, "temperature": false },
  "limits": { "pressure_alarm": 85.0, "temperature_alarm": 80.0, "...": "..." }
}
```

La conversión a binario se hace en el backend (`to_binary`), con 8 bits y MSB
primero: `75 → 01001011`.

**Cliente → servidor:**

```json
{ "action": "toggle_valve" }
{ "action": "set_valve", "value": true }
{ "action": "ping" }
```

El servidor responde con `{"type":"ack", ...}` al emisor y difunde telemetría fresca
a todos los clientes, para que el cambio se vea sin esperar al siguiente ciclo.

### El contrato es una sola fuente

Los mensajes se definen **una vez**, en `backend/contracts.py`, con modelos de
Pydantic. De ahí salen tres cosas, en cadena:

```
backend/contracts.py           modelos de Pydantic (la fuente)
        ↓  export_schema.py
   esquema JSON
        ↓  json-schema-to-typescript
frontend/src/contracts/generated.ts     ← generado, no se edita a mano
```

```bash
make contracts        # regenera los tipos tras tocar contracts.py
make check-contracts  # falla si el fichero generado no está al día
```

`make check` incluye esa comprobación, así que el contrato no puede
desincronizarse en silencio: si alguien cambia el modelo de Python y olvida
regenerar, la verificación falla y dice exactamente qué ejecutar.

Las dos uniones llevan discriminador (`type` de servidor a cliente, `action`
en sentido contrario). Eso hace que el `switch` de `useSensorSocket.ts` sea
exhaustivo: al añadir un mensaje nuevo en Python, `assertNever` deja de
compilar hasta que alguien lo contempla en el frontend.

---

## 14. Estructura

```
industrial-rpg-system/
├── Makefile                  # build, embed, binario, contratos, pruebas, migraciones
├── CONTRIBUTING.md           # cómo se toca el repositorio sin romperlo
├── docker-compose.yml        # PostgreSQL (5442) y Mosquitto (1885)
├── infra/mosquitto/          # Configuración del broker
├── backend/
│   ├── main.py               # FastAPI + WebSocket + simulación + SPA embebida
│   ├── contracts.py          # Modelos del protocolo y de la API — fuente única
│   ├── export_schema.py      # Modelos → esquema JSON (paso previo a los tipos)
│   ├── settings.py           # Configuración y decisiones de seguridad
│   ├── security.py           # Argon2id, JWT y tokens de refresco
│   ├── models.py             # Tablas: identidad, partidas, cinta e historiador
│   ├── db.py                 # Motor y sesiones de SQLAlchemy
│   ├── auth.py               # Alta, acceso, rotación, cierre de sesión
│   ├── sessions.py           # Partidas, sala de espera, ciclo de vida
│   ├── tickets.py            # Vales de admisión a los WebSockets
│   ├── bus.py                # Barra de señales, calidad y enlace directo
│   ├── ami.py                # Red de medida: medidores, altas y balance de pérdidas
│   ├── geo.py                # El valle de Aburrá: barrios, plantas y dónde cae cada acometida
│   ├── mesa.py               # Llena una partida para probarla con un solo navegador
│   ├── gio.py                # Historiador, consulta y APIs publicadas
│   ├── protocols/
│   │   ├── base.py           # Interfaz común y configuración declarada
│   │   ├── mqtt_link.py      # MQTT sobre Mosquitto (pila real)
│   │   ├── modbus_link.py    # Modbus TCP sobre pymodbus (pila real)
│   │   ├── dnp3_link.py      # DNP3 emulado
│   │   └── iec104_link.py    # IEC 60870-5-104 emulado
│   ├── scenarios.py          # Carga de escenarios desde YAML
│   ├── scenarios/            # Los ejercicios, editables sin desplegar
│   ├── replay.py             # Repetición desde la semilla y la cinta
│   ├── hardening.py          # Cabeceras de seguridad y CSP
│   ├── load_test.py          # Prueba de carga del motor
│   ├── testdb.py             # Base efímera para las pruebas
│   ├── engine/
│   │   ├── spec.py           # Cómo se declara un proceso + lógica de alarmas
│   │   ├── water.py          # Modelo de la potabilizadora
│   │   ├── gas.py            # Modelo de la estación de regulación
│   │   ├── energy.py         # Modelo de la subestación
│   │   ├── homes.py          # El barrio: usos, coincidencia y lo real contra lo medido
│   │   ├── faults.py         # Inyección de averías, fuera de `step`
│   │   └── runtime.py        # Bucle de 5 Hz, registro de motores
│   ├── migrations/           # Alembic
│   ├── smoke_test.py         # prueba end-to-end del protocolo
│   ├── auth_test.py          # prueba end-to-end de identidad
│   ├── sessions_test.py      # prueba end-to-end de partidas y reconexión
│   ├── engine_test.py        # prueba del motor y la física (sin servidor)
│   ├── bus_test.py           # prueba de calidad y ciclo de alarmas
│   ├── protocols_test.py     # prueba de los cuatro protocolos
│   ├── scenarios_test.py     # prueba de guiones, averías y repetición
│   ├── ami_test.py           # prueba del barrio, la medida avanzada y el balance
│   ├── layout_test.py        # la planta dibujada cuadra con el modelo
│   ├── gio_test.py           # prueba del historiador y de las APIs publicadas
│   └── requirements.txt
└── frontend/
    ├── index.html
    ├── package.json
    ├── vite.config.ts
    ├── tsconfig.json         # solución: app + herramientas
    ├── tsconfig.app.json     # strict + noUncheckedIndexedAccess
    ├── tsconfig.node.json
    ├── tailwind.config.js
    ├── postcss.config.js
    └── src/
        ├── App.vue                        # Carcasa: solo el RouterView
        ├── main.ts
        ├── env.d.ts                       # Tipos de import.meta.env
        ├── style.css                      # Directivas de Tailwind + tema industrial
        ├── router/index.ts                # Rutas y guardas
        ├── api/
        │   ├── client.ts                  # Fetch con token y renovación silenciosa
        │   └── gio.ts                     # Catálogo, consulta y APIs de GIO
        ├── lib/
        │   ├── labels.ts                  # Nombres visibles de roles, dominios y predios
        │   ├── guide.ts                   # La cartilla de cada puesto y los emergentes
        │   ├── plantLayouts.ts            # Disposición de cada nave y cada sala
        │   ├── plantDiagrams.ts           # P&ID y unifilar de cada proceso, como tabla
        │   ├── diagramReadings.ts         # La tinta y la lectura, comunes a los dos planos
        │   ├── plantSprites.ts            # Texturas procedurales (sin imágenes)
        │   └── valle.ts                   # De grados a pantalla: la proyección del mapa
        ├── stores/
        │   ├── auth.ts                    # Sesión (token solo en memoria)
        │   └── session.ts                 # Estado de la partida + su WebSocket
        ├── contracts/
        │   ├── generated.ts               # GENERADO desde contracts.py
        │   └── index.ts                   # Uniones con nombre y guardas de tipo
        ├── composables/
        │   ├── useSensorSocket.ts         # WebSocket con reconexión automática
        │   └── useTouchPad.ts             # Palanca analógica y botones táctiles
        ├── views/
        │   ├── LobbyView.vue              # Crear o unirse a una partida
        │   ├── SessionRoomView.vue        # Sala de espera y partida en marcha
        │   ├── DebriefView.vue            # El registro de la partida
        │   ├── PlantView.vue              # Modo individual
        │   ├── LoginView.vue
        │   └── RegisterView.vue
        └── components/
            ├── GameCanvas.vue             # Motor Phaser 3 (modo individual)
            ├── RoomCanvas.vue             # La sala recorrible genérica
            ├── FieldCanvas.vue            # …con los datos de la nave
            ├── CommsCanvas.vue            # …con los de la sala de equipos
            ├── ControlCanvas.vue          # …con los de la sala de control
            ├── TouchPad.vue               # Palanca y botones para pantalla táctil
            ├── IndustrialDashboard.vue    # Métricas, binario, mando de válvula
            ├── SensorChart.vue            # Serie temporal viva de un sensor
            ├── ProcessDiagram.vue         # El marco del sinóptico: cajetín y leyenda
            ├── PidCanvas.vue              # El P&ID de agua y gas, gris salvo lo anormal
            ├── SingleLineCanvas.vue       # El unifilar de la subestación, por niveles
            ├── SetpointInput.vue          # Consigna: barra para buscar, casilla para acertar
            ├── AlarmLimits.vue            # Diálogo de límites: solo el punto, uno a uno
            ├── LeverButton.vue            # Palanca de rearme: pulsador con muelle, no interruptor
            ├── GioChart.vue               # Tendencia histórica, con eje de tiempo real
            ├── GioPanel.vue               # Historiador: catálogo, consulta y APIs
            ├── AuthShell.vue              # Marco de acceso y alta
            ├── SeatPicker.vue             # Selector de rol, y de dominio o predio
            ├── HomePanel.vue               # El recibo del usuario: la única pantalla que no es consola
            ├── MeterRegister.vue           # Ruedas de ciclómetro, la última en rojo
            ├── AmiPanel.vue                # Medida avanzada: altas, balance y acometidas
            ├── ValleyPanel.vue             # El valle: dónde está lo que no se mide
            ├── EnrolmentQueue.vue          # Cola de altas y monitor de la red de medida
            ├── RoleGuide.vue               # La cartilla del puesto, con el sobre del guion
            ├── HintTip.vue                 # Emergente accesible: dice por qué, no qué
            ├── ProcessPanel.vue           # HMI del operario de campo
            ├── ControlPanel.vue           # HMI del centro de control
            ├── CommsPanel.vue             # Consola de comunicaciones
            ├── InstructorPanel.vue        # Inyección de averías y del barrio (anfitrión)
            ├── QualityValue.vue           # Una lectura con su calidad
            └── FormField.vue              # Campo con etiqueta, ayuda y error
```

## Notas de implementación

- **PostgreSQL propio, en el puerto 5442.** No es el 5432 a propósito: en una
  máquina de desarrollo suele haber ya otro PostgreSQL de otro proyecto, y
  compartirlo es la vía rápida a migrar la base equivocada. Se levanta con
  `make db-up` y las pruebas crean y destruyen su propia base dentro de esa
  instancia.
- **La simulación es determinista.** Paso fijo de 200 ms y ruido de medida
  sembrado con `(semilla, ciclo, variable)`. Un `dt` variable según la carga
  de la máquina haría que repetir una partida diera otro resultado, y sin eso
  no hay repetición posible en el debriefing.
- **Tipado de extremo a extremo.** El frontend es TypeScript en modo `strict`,
  con `noUncheckedIndexedAccess`: los accesos por índice a las series de datos
  se tratan como posiblemente vacíos, que es justo el fallo que aparece cuando
  el histórico todavía no tiene puntos. Lo que llega por el WebSocket es
  `unknown` hasta que pasa el guarda `isServerMessage`, aunque venga de nuestro
  propio backend.
- **Sin assets en disco.** Todas las texturas de Phaser (suelo, muros, maquinaria,
  tuberías y los 8 fotogramas del personaje) se generan por código con
  `Graphics.generateTexture()`, así que el proyecto arranca sin descargar tilesets.
- **Una escala por gráfica.** Presión y temperatura tienen tarjetas separadas: dos
  magnitudes distintas compartiendo un mismo eje serían ilegibles.
- **El estado nunca se codifica solo con color.** Cada indicador lleva icono y texto
  (`ABIERTA` / `CERRADA`, `NOMINAL` / `ALARMA`) además del color.
- **Una sola conexión WebSocket** vive en `App.vue` y se reparte a los dos paneles,
  con reconexión por backoff exponencial acotado a 15 s.
