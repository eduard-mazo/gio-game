"""
Contratos del protocolo — fuente unica de verdad
=================================================

Todo mensaje que cruza el WebSocket se define aqui una sola vez, en Pydantic.
De estos modelos salen tres cosas:

  1. La validacion en tiempo de ejecucion del backend.
  2. El esquema JSON (`export_schema.py`).
  3. Los tipos de TypeScript del frontend (`make contracts`).

Por eso el contrato no puede desincronizarse: si cambia aqui, los tipos del
frontend cambian con el, y CI falla si alguien olvida regenerarlos.

Las uniones llevan discriminador (`type` en servidor -> cliente, `action` en
cliente -> servidor). Es lo que permite que el `switch` de TypeScript reduzca
el tipo del payload de forma exhaustiva: al anadir un mensaje nuevo, el
frontend deja de compilar hasta que alguien lo contempla.
"""

from __future__ import annotations

import enum
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, EmailStr, Field

# 8 bits, MSB primero. El patron documenta el formato y ademas lo verifica.
BinaryByte = Annotated[str, Field(pattern=r"^[01]{8}$", description="Byte en binario, MSB primero")]


class Strict(BaseModel):
    """
    Base de los mensajes que **entran**: peticiones y mandos.

    Rechaza campos desconocidos para que el contrato sea cerrado. Un campo
    con valor por defecto es opcional de verdad: el cliente puede omitirlo.
    """

    model_config = ConfigDict(extra="forbid")


class Emitted(Strict):
    """
    Base de los mensajes que **salen**: todo lo que el servidor serializa.

    La diferencia con `Strict` no esta en la validacion sino en los tipos
    que se generan. Pydantic marca como opcional cualquier campo con valor
    por defecto, pero al serializar los emite todos. Si esa opcionalidad
    llegara a TypeScript, el frontend tendria que comprobar `undefined` en
    campos que nunca faltan, y —peor— un `switch` sobre un discriminador
    opcional no estrecha la union.

    La marca la lee `export_schema.py`, que declara obligatorias todas las
    propiedades de estos modelos.
    """

    model_config = ConfigDict(extra="forbid", json_schema_extra={"x-emitted": True})


# ---------------------------------------------------------------------------
# Servidor -> cliente
# ---------------------------------------------------------------------------


class Alarms(Emitted):
    """Banderas de alarma. El dashboard las usa para el estado condicional."""

    pressure: bool
    temperature: bool


class Limits(Emitted):
    """Rangos y umbrales de la planta, para que el frontend no los codifique."""

    pressure_min: float
    pressure_max: float
    pressure_alarm: float
    temperature_min: float
    temperature_max: float
    temperature_alarm: float


class TelemetryFrame(Emitted):
    """Frame periodico de telemetria. Se emite cada TICK_SECONDS."""

    type: Literal["telemetry"] = "telemetry"
    cycle: int = Field(ge=0, description="Numero de ciclo de simulacion")
    timestamp: str = Field(description="ISO 8601 con zona horaria")
    pressure: float = Field(description="PSI")
    temperature: float = Field(description="Grados Celsius")
    valve_open: bool
    temperature_binary: BinaryByte
    pressure_binary: BinaryByte
    valve_binary: Literal["0", "1"]
    alarms: Alarms
    limits: Limits


class AckMessage(Emitted):
    """Acuse de recibo de un mando, dirigido solo al emisor."""

    type: Literal["ack"] = "ack"
    action: str
    valve_open: bool
    message: str


class ErrorMessage(Emitted):
    """Mando rechazado. `message` va en claro: lo pinta el terminal retro."""

    type: Literal["error"] = "error"
    message: str


class PongMessage(Emitted):
    """Respuesta a `ping`. Sirve para medir el enlace sin tocar la planta."""

    type: Literal["pong"] = "pong"


ServerMessage = Annotated[
    Union[TelemetryFrame, AckMessage, ErrorMessage, PongMessage],
    Field(discriminator="type"),
]


# ---------------------------------------------------------------------------
# Cliente -> servidor
# ---------------------------------------------------------------------------


class ToggleValveCommand(Strict):
    """Invierte el estado de la valvula."""

    action: Literal["toggle_valve"]


class SetValveCommand(Strict):
    """Fija el estado de la valvula de forma idempotente."""

    action: Literal["set_valve"]
    value: bool = False


class PingCommand(Strict):
    """Sondeo del enlace."""

    action: Literal["ping"]


ClientCommand = Annotated[
    Union[ToggleValveCommand, SetValveCommand, PingCommand],
    Field(discriminator="action"),
]


# ---------------------------------------------------------------------------
# Identidad
# ---------------------------------------------------------------------------


class Role(str, enum.Enum):
    """
    Los puestos de la cadena de valor.

    Los tres primeros son la cadena industrial: quien opera, quien
    transporta el dato y quien supervisa. El cuarto esta al otro lado del
    contador y es el motivo por el que existen los otros tres — sin
    usuarios, una planta no tiene a quien servir ni de quien perder.
    """

    process_operator = "process_operator"
    comms_operator = "comms_operator"
    control_center = "control_center"
    consumer = "consumer"


class Domain(str, enum.Enum):
    """Los tres procesos simulados."""

    water = "water"
    gas = "gas"
    energy = "energy"


class Premises(str, enum.Enum):
    """
    Tipo de acometida de un usuario.

    No es decorado: de el sale el factor de coincidencia con el que el
    consumo de una unidad se convierte en el de la acometida entera, y es
    distinto para cada servicio.
    """

    vivienda = "vivienda"
    conjunto = "conjunto"
    comercio = "comercio"
    industria = "industria"


class MeterState(str, enum.Enum):
    """
    Expediente de alta de un medidor.

    Los cuatro estados son cuatro personas. `announced` es el equipo
    hablando solo; `pending` es comunicaciones habiendolo enrutado a la
    cabecera; los dos ultimos son la decision del centro de control.

    `rejected` **no** corta el servicio. El predio consume igual y su
    consumo pasa entero a perdida no tecnica: la valvula esta en la calle,
    no en esta pantalla.
    """

    announced = "announced"
    pending = "pending"
    authorized = "authorized"
    rejected = "rejected"


class RegisterRequest(Strict):
    """Alta de una cuenta."""

    email: EmailStr
    display_name: str = Field(min_length=2, max_length=40)
    # Solo longitud minima: obligar a mayusculas y simbolos empeora las
    # contrasenas reales sin encarecer el ataque tanto como la longitud.
    password: str = Field(min_length=10, max_length=128)


class LoginRequest(Strict):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserProfile(Emitted):
    """
    Perfil publico, el que ve el propio usuario.

    `preferred_role` y `preferred_domain` son solo eso: una preferencia que
    preselecciona el puesto en la sala de espera. La asignacion con
    autoridad de una partida vive en la butaca, no en la persona.
    """

    id: str
    email: str
    display_name: str
    created_at: str
    preferred_role: Role | None = None
    preferred_domain: Domain | None = None


class AuthSession(Emitted):
    """Lo que devuelven registro, acceso y refresco."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    # Segundos de vida del token de acceso, para que el cliente programe el
    # refresco silencioso en vez de esperar a comerse un 401.
    expires_in: int
    user: UserProfile


class ApiError(Emitted):
    """Cuerpo de error de la API REST."""

    detail: str


class AuthSurface(Strict):
    """
    Agrupa los modelos REST de identidad para el generador de tipos.

    Los nombres llevan sufijo porque `register` choca con un atributo que
    `ABCMeta` inyecta en toda clase de Pydantic.
    """

    register_request: RegisterRequest
    login_request: LoginRequest
    auth_session: AuthSession
    profile: UserProfile
    error: ApiError


# ---------------------------------------------------------------------------
# Partidas y sala de espera
# ---------------------------------------------------------------------------


class SessionStatus(str, enum.Enum):
    """Ciclo de vida de una partida."""

    lobby = "lobby"
    running = "running"
    paused = "paused"
    ended = "ended"


class SlotView(Emitted):
    """
    Una butaca de la partida.

    La butaca, y no la conexion, es la identidad del jugador: al caerse el
    navegador la butaca sigue ahi con su rol y su dominio, y al volver se
    reengancha a la misma en lugar de entrar como alguien nuevo.
    """

    id: str
    user_id: str
    display_name: str
    role: Role
    # Nulo solo para comunicaciones y para los usuarios: el primero es el
    # puente entre los tres dominios y el segundo consume los tres.
    domain: Domain | None = None
    ready: bool
    connected: bool
    is_host: bool
    # Solo para el puesto de usuario: que hay detras de su acometida.
    premises: Premises | None = None
    # Su NIU, para que el resto de la sala pueda nombrarlo por radio con el
    # mismo numero que ve el centro de control.
    niu: str | None = None


class SessionView(Emitted):
    """Estado completo de una partida. Es lo que el servidor difunde."""

    id: str
    join_code: str
    status: SessionStatus
    host_user_id: str
    slots: list[SlotView]
    created_at: str
    started_at: str | None = None
    scenario: str | None = None


class SeatRequest(Strict):
    """Puesto que se pide ocupar."""

    role: Role
    domain: Domain | None = None
    # Solo lo usa quien crea la partida. Vacio = sin guion.
    scenario: str | None = None
    # Solo para el puesto de usuario. Sin declarar, una vivienda.
    premises: Premises | None = None


class JoinSessionRequest(SeatRequest):
    join_code: str = Field(min_length=6, max_length=7)


class WsTicketResponse(Emitted):
    """
    Vale de admision al WebSocket.

    De un solo uso y con vida muy corta. Existe porque la API de WebSocket
    del navegador no deja poner cabeceras: sin esto habria que mandar el
    token en la URL, donde acaba en los registros del proxy y en el
    historial del navegador.
    """

    ticket: str
    expires_in: int


# --- Servidor -> cliente, canal de partida ---------------------------------


class SessionStateMessage(Emitted):
    """
    Estado completo tras cualquier cambio.

    Se manda entero en vez de por diferencias: una sala son siete butacas
    como mucho, y el estado completo elimina toda una clase de fallos por
    desincronizacion a cambio de unos pocos cientos de bytes.
    """

    type: Literal["session.state"] = "session.state"
    session: SessionView


class SessionNoticeMessage(Emitted):
    """Aviso legible para el registro de la sala."""

    type: Literal["session.notice"] = "session.notice"
    text: str
    level: Literal["info", "ok", "warn", "alert"] = "info"


class SessionChatMessage(Emitted):
    type: Literal["session.chat"] = "session.chat"
    slot_id: str
    display_name: str
    text: str
    at: str


class SessionErrorMessage(Emitted):
    type: Literal["session.error"] = "session.error"
    message: str


# --- Proceso simulado ------------------------------------------------------


class VariableView(Emitted):
    """Una lectura del proceso, con su etiqueta ISA y su escala."""

    key: str
    tag: str
    label: str
    unit: str
    kind: Literal["analog", "digital"]
    value: float
    minimum: float
    maximum: float
    precision: int
    # Falso cuando el transmisor esta averiado. El operario de campo lo ve en
    # su propio panel: quien esta delante del equipo es el primero que debe
    # enterarse de que un instrumento no es de fiar.
    good: bool = True


class ActuatorView(Emitted):
    """Un mando del operario, con la posicion que tiene ahora."""

    key: str
    tag: str
    label: str
    kind: Literal["binary", "analog"]
    unit: str
    value: float
    minimum: float
    maximum: float
    step: float
    on_label: str
    off_label: str
    # Mando de palanca: vale 1 mientras se sujeta y vuelve a 0 al soltar.
    # La pantalla lo pinta como pulsador y no como interruptor, porque un
    # rearme que se queda puesto no rearma: anula el enclavamiento.
    momentary: bool = False


class AlarmView(Emitted):
    """
    Estado de una alarma.

    Lleva el punto de consigna y el retardo porque el operario necesita
    saber por que salta y cuanto tarda: una alarma sin contexto es ruido.
    """

    key: str
    tag: str
    label: str
    active: bool
    priority: Literal["low", "medium", "high"]
    setpoint: float
    comparison: Literal["high", "low"]
    on_delay: float


# --- Barra de senales: el valor nunca viaja solo ---------------------------


class Quality(str, enum.Enum):
    """
    Calidad de una lectura.

    Es la mitad del dato. Un numero sin calidad obliga a quien lo mira a
    suponer que es bueno, y esa suposicion es exactamente la que falla
    cuando el enlace se degrada.
    """

    good = "good"
    stale = "stale"
    bad = "bad"
    not_connected = "not_connected"
    substituted = "substituted"


class TagSample(Emitted):
    """
    Una senal entregada al centro de control.

    `source_ts` se sella **en el campo**, no al llegar. Es el detalle que
    hace legible toda la capa de comunicaciones: cuando el enlace se
    atasca, el valor conserva su marca original y la antiguedad se puede
    calcular, en vez de adivinar.

    `value` es nulo con calidad `bad`: mas vale un hueco que un numero
    verosimil y falso.
    """

    tag_id: str
    tag: str
    label: str
    unit: str
    kind: Literal["analog", "digital"]
    value: float | None
    quality: Quality
    source_ts: str | None
    minimum: float
    maximum: float
    precision: int


class AlarmLifecycle(str, enum.Enum):
    """
    Ciclo de vida ISA-18.2.

    `rtn_unack` es el estado que la gente olvida y el que mas importa: la
    alarma ya volvio a normal, pero nadie llego a verla. Si desapareciera
    sola de la lista, nadie se enteraria de que llego a saltar.
    """

    norm = "norm"
    unack = "unack"
    acked = "acked"
    rtn_unack = "rtn_unack"


class AlarmRecord(Emitted):
    """Una alarma tal y como la ve el centro de control."""

    key: str
    tag: str
    label: str
    domain: Domain
    state: AlarmLifecycle
    active: bool
    priority: Literal["low", "medium", "high"]
    setpoint: float
    comparison: Literal["high", "low"]
    raised_at: str | None = None
    acked_by: str | None = None
    acked_at: str | None = None
    # El punto de fabrica y la escala del instrumento: sin ellos, la sala no
    # puede ni ver cual ha tocado ni saber que margen tiene para moverlo.
    default_setpoint: float | None = None
    on_delay: float = 0.0
    deadband: float = 0.0
    unit: str = ""
    minimum: float | None = None
    maximum: float | None = None


class LinkState(str, enum.Enum):
    established = "established"
    degraded = "degraded"
    down = "down"


class LinkHealth(Emitted):
    """
    Estado del enlace que trae los datos.

    En esta fase el enlace es directo y perfecto a proposito. Existe con su
    forma definitiva para que el centro de control se escriba contra el
    desde la primera linea: cuando en la Fase 5 lo sustituya un protocolo
    de verdad, sera un cambio de pieza y no una reescritura.
    """

    protocol: str
    state: LinkState
    expected_period: float
    last_rx: str | None = None
    latency_ms: float = 0.0


class ControlFrame(Emitted):
    """
    Lo que ve un puesto del centro de control.

    Se construye desde la **salida del enlace**, nunca desde el estado del
    motor. Hoy el enlace no pierde nada, pero el camino ya es el definitivo.
    """

    type: Literal["session.control"] = "session.control"
    domain: Domain
    name: str
    link: LinkHealth
    tags: list[TagSample]
    alarms: list[AlarmRecord]
    # Puntos que el centro puede mandar. Vienen de la lista de puntos —
    # documentacion que el centro legitimamente tiene— y su valor sale de la
    # senalizacion de retorno, NO del estado interno del campo.
    commands: list[ActuatorView]


# --- Capa de comunicaciones ------------------------------------------------


class ConfigField(Emitted):
    """
    Un ajuste configurable, descrito por el protocolo que lo usa.

    Cada protocolo declara sus propios campos —tema, registro, IOA, clase—
    y la consola los pinta sin saber de cual se trata. Es lo que permite
    anadir un protocolo sin tocar el frontend: la pantalla no conoce MQTT ni
    Modbus, solo campos.
    """

    key: str
    label: str
    value: str
    kind: Literal["text", "number", "select", "toggle"]
    options: list[str] = Field(default_factory=list)
    hint: str = ""


class PointBinding(Emitted):
    """
    Como se dirige una senal en el protocolo elegido.

    `sent` y `last_sent_at` son la unica pista honesta: dicen que se ha
    enviado algo, no que alguien lo haya recibido.
    """

    tag_id: str
    tag: str
    label: str
    fields: list[ConfigField]
    sent: int
    last_sent_at: str | None = None


class ProtocolInfo(Emitted):
    """Un protocolo disponible para un enlace."""

    key: str
    name: str
    # `real` cruza una pila de verdad; `emulated` reproduce la semantica en
    # proceso. La diferencia se dice en pantalla para que nadie se confunda.
    transport: Literal["real", "emulated"]
    summary: str


class ExpectedPoint(Emitted):
    """
    Un punto de la lista del centro de control.

    Es documentacion de la otra parte, no validacion: dice como espera el
    centro recibir cada senal, no si lo que envias coincide.
    """

    tag: str
    label: str
    address: str


class FrameLogEntry(Emitted):
    """Una trama que ha cruzado el enlace, ya decodificada."""

    id: str
    at: str
    direction: Literal["publish", "receive"]
    # Cabecera legible: el tema MQTT, «HR 40001-40002», «ASDU 13 IOA 1001»…
    summary: str
    detail: str
    ok: bool = True


class LinkCounters(Emitted):
    published: int
    received: int
    errors: int
    last_error: str | None = None
    connected_since: str | None = None


class CommsFrame(Emitted):
    """La consola del operario de comunicaciones, para un enlace."""

    type: Literal["session.comms"] = "session.comms"
    domain: Domain
    protocol: str
    available: list[ProtocolInfo]
    health: LinkHealth
    counters: LinkCounters
    settings: list[ConfigField]
    bindings: list[PointBinding]
    expected: list[ExpectedPoint]
    frames: list[FrameLogEntry]


# --- Medida avanzada: los usuarios al otro lado del contador ---------------
#
# Tres vistas del mismo barrio, una por puesto, y ninguna es un recorte de
# otra:
#
#   HomeFrame       lo que ve el usuario: sus aparatos y su propio registro.
#                   No ve el balance ni sabe si su medidor cuenta bien.
#   EnrolmentFrame  lo que ve comunicaciones: la cola de altas y el monitor
#                   de la red de medida. No ve consumos.
#   AmiFrame        lo que ve el centro de control: los medidores enrutados,
#                   sus lecturas y el balance. No ve los aparatos de nadie.
#
# Que las tres esten separadas es lo que hace que haga falta hablar.


class ApplianceView(Emitted):
    """Un uso de la acometida, tal y como lo maneja quien vive alli."""

    key: str
    label: str
    hint: str
    # Un mismo aparato puede llevarse dos servicios: la ducha electrica
    # gasta agua y 4 kW a la vez, y esa coincidencia es la que hace la punta.
    services: list[Domain]
    draw: str
    on: bool
    # Los consumos de base no se apagan. Son la linea de fondo contra la que
    # se lee un minimo sostenido.
    locked: bool


class HomeReading(Emitted):
    """Lo que el medidor del usuario dice de un servicio."""

    domain: Domain
    unit: str
    total_unit: str
    instant: float
    total: float


class HomeFrame(Emitted):
    """
    La pantalla del usuario del servicio.

    Deliberadamente incompleta: aqui esta lo MEDIDO, nunca lo real. Si el
    medidor esta frenado o hay una conexion directa, esta pantalla no lo
    dice — igual que no lo dice el medidor de la pared. La diferencia solo
    existe en el balance del centro de control, y encontrarla es su trabajo.
    """

    type: Literal["session.home"] = "session.home"
    niu: str
    display_name: str
    premises: Premises
    premises_label: str
    state: MeterState
    topic: str
    # Hora del dia comprimido en la que vive el barrio. Es lo que explica
    # por que a las seis de la tarde todo el mundo enciende a la vez.
    hour: float
    appliances: list[ApplianceView]
    readings: list[HomeReading]


class GeoPoint(Emitted):
    """
    Un punto del valle, en grados.

    Latitud y longitud de verdad, no pixeles: quien reciba esto decide con
    que proyeccion lo dibuja. Es lo que deja que el mapa del centro de
    control se pueda cambiar entero sin tocar el servidor.
    """

    lat: float
    lon: float


class MeterDemand(Emitted):
    """Lo que un medidor entrega de un servicio: ahora, acumulado y de base."""

    domain: Domain
    unit: str
    total_unit: str
    instant: float
    total: float
    # Minimo sostenido de la ventana anterior. El unico numero de esta lista
    # que delata una fuga: un consumo de verdad baja a cero alguna vez.
    baseline: float


class MeterView(Emitted):
    """Un medidor visto desde la cabecera."""

    niu: str
    display_name: str
    premises: Premises
    premises_label: str
    is_bot: bool
    state: MeterState
    topic: str
    announced_at: str
    routed_at: str | None = None
    decided_at: str | None = None
    decided_by: str | None = None
    last_publish: str | None = None
    # El equipo esta y la lectura no llega. No es perdida: es un hueco.
    silent: bool = False
    # Donde esta la acometida. Un indice de perdidas es un numero; una fuga
    # tiene direccion, y esto es lo unico de esta vista que la da. Es una
    # colocacion verosimil dentro de un barrio real, no un levantamiento.
    barrio: str
    barrio_label: str
    location: GeoPoint
    demand: list[MeterDemand] = Field(default_factory=list)


class ServiceBalance(Emitted):
    """
    El balance de un servicio: lo entregado contra lo medido.

    `unmetered` y `silent` desglosan la perdida en sus dos causas, que se
    arreglan de forma distinta: la primera con una visita, la segunda con
    una antena. Un balance que no las separa manda a la gente al sitio
    equivocado.
    """

    domain: Domain
    unit: str
    delivered: float
    measured: float
    losses: float
    index: float
    unmetered: float
    silent: float
    meters: int
    authorized: int


class BarrioBalance(Emitted):
    """
    El mismo balance, pero de un barrio y un servicio.

    Los tres tramos suman exactamente lo entregado, igual que en la barra
    del panel, y llevan aqui los nombres de esa barra para que no haya dos
    vocabularios para lo mismo:

        measured   lo que conto un medidor autorizado y vivo
        missing    todo lo demas que se entrego y nadie conto
        unread     lo de un medidor autorizado que dejo de publicar

    Ojo con `missing`: NO es `ServiceBalance.unmetered`, que solo cuenta
    las acometidas sin alta. Aqui es el tramo entero, altas incluidas, que
    es lo que hay que seguir para llegar a una direccion.
    """

    barrio: str
    label: str
    location: GeoPoint
    domain: Domain
    unit: str
    delivered: float
    measured: float
    missing: float
    unread: float
    index: float
    meters: int
    authorized: int


class AmiFrame(Emitted):
    """La consola de medida avanzada del centro de control."""

    type: Literal["session.ami"] = "session.ami"
    base_topic: str
    meters: list[MeterView]
    balance: list[ServiceBalance]
    # El mismo balance repartido por el valle. Va en esta trama y no en una
    # propia porque son las mismas cifras a la misma cadencia: partirlo
    # duplicaria el trafico para decir dos veces lo mismo.
    barrios: list[BarrioBalance] = Field(default_factory=list)


class EnrolmentFrame(Emitted):
    """
    La cola de altas del puesto de comunicaciones.

    `announced` son medidores que estan publicando a nadie: hasta que
    alguien los enrute, la cabecera no puede descubrirlos. Es el unico sitio
    de la partida donde se ve un equipo hablando solo.
    """

    type: Literal["session.enrolment"] = "session.enrolment"
    base_topic: str
    discovery_topic: str
    announced: list[MeterView]
    routed: list[MeterView]
    frames: list[FrameLogEntry]


class SetApplianceCommand(Strict):
    """El usuario enciende o apaga un uso de su acometida."""

    action: Literal["appliance"]
    appliance: str = Field(min_length=1, max_length=30)
    on: bool


class RouteMeterCommand(Strict):
    """
    Comunicaciones enruta un medidor anunciado hasta la cabecera.

    Es suscribir la cabecera a su tema. No decide nada sobre el usuario:
    solo hace que se le oiga.
    """

    action: Literal["route_meter"]
    niu: str = Field(min_length=4, max_length=20)


class AuthorizeMeterCommand(Strict):
    """
    El centro de control resuelve un alta.

    Rechazar no corta el servicio. Deja al predio consumiendo sin medida, y
    su consumo aparece entero en la perdida del balance.
    """

    action: Literal["authorize_meter"]
    niu: str = Field(min_length=4, max_length=20)
    allow: bool


class AddBotCommand(Strict):
    """El anfitrion mete un usuario automatico en el barrio."""

    action: Literal["add_bot"]
    premises: Premises
    count: int = Field(default=1, ge=1, le=6)


class HomeFaultCommand(Strict):
    """
    El instructor averia una acometida.

    Entra por el mismo sitio que las averias que aparecen solas: para quien
    las investiga son indistinguibles, que es justo lo que hace que valga la
    pena investigarlas.
    """

    action: Literal["home_fault"]
    niu: str = Field(min_length=4, max_length=20)
    kind: str = Field(min_length=1, max_length=20)
    on: bool
    magnitude: float = 0.0


class HomeFaultInfo(Emitted):
    """Una averia de acometida del catalogo, con su huella en el balance."""

    kind: str
    name: str
    service: str
    symptom: str


class PremisesInfo(Emitted):
    """Un tipo de acometida, con lo que cuelga de el en cada servicio."""

    key: Premises
    label: str
    summary: str
    energy_factor: float
    gas_factor: float
    water_factor: float


class MapSite(Emitted):
    """Una planta sobre el plano, con el motivo de estar donde esta."""

    key: str
    domain: Domain
    label: str
    # El mismo sitio, en una palabra. En un movil el nombre entero ocupa dos
    # tercios del ancho del valle y se sale del plano; el rotulo corto cabe y
    # sigue diciendo cual es. No se calcula partiendo la cadena: quien pone
    # una planta decide como se abrevia.
    short: str
    note: str
    location: GeoPoint


class MapBarrio(Emitted):
    """Un barrio del valle y su centro."""

    key: str
    label: str
    location: GeoPoint


class ValleyMap(Emitted):
    """
    El plano del valle: encuadre, contorno, rio, barrios y plantas.

    Se sirve una vez por REST y no viaja en cada trama porque no cambia
    nunca. Lo que cambia —quien consume y cuanto de eso se mide— llega por
    el socket y se dibuja encima.

    Son coordenadas, no un dibujo: ni rutas SVG ni pixeles. La pantalla
    elige la proyeccion, y por eso el mismo plano vale para el mapa que hay
    y para cualquier otro que venga despues.
    """

    label: str
    # Que son estas coordenadas y que no. Viaja con el plano para que la
    # advertencia no se quede en el codigo del servidor.
    note: str
    south: float
    north: float
    west: float
    east: float
    ridge: list[GeoPoint]
    floor: list[GeoPoint]
    river: list[GeoPoint]
    river_label: str
    barrios: list[MapBarrio]
    sites: list[MapSite]


class SelectProtocolCommand(Strict):
    """Cambia el protocolo de un enlace. Rehace la configuracion desde cero."""

    action: Literal["select_protocol"]
    domain: Domain
    protocol: str = Field(min_length=1, max_length=20)


class ConfigureLinkCommand(Strict):
    """
    Aplica ajustes de enlace y direcciones de punto.

    Se acepta cualquier valor con forma valida. Uno equivocado **no da
    error**: entrega los datos a un sitio donde no escucha nadie, o los
    entrega mal. Ese es el trabajo del puesto.
    """

    action: Literal["configure_link"]
    domain: Domain
    settings: dict[str, str] = Field(default_factory=dict)
    bindings: dict[str, dict[str, str]] = Field(default_factory=dict)


class LinkActionCommand(Strict):
    """Abre o cierra el enlace a mano, para practicar la reparacion."""

    action: Literal["link_action"]
    domain: Domain
    operation: Literal["connect", "disconnect"]


class CommandOutcome(str, enum.Enum):
    """
    Como acabo un mando supervisor.

    A diferencia de los datos, un mando **nunca falla en silencio**. Una
    lectura que no llega se nota mirando la antiguedad; un mando que no se
    ejecuta y nadie te lo dice es peligroso de otra manera — te quedas
    creyendo que el interruptor esta abierto.
    """

    delivered = "delivered"
    rejected = "rejected"
    unconfirmed = "unconfirmed"


class CommandResult(Emitted):
    """Acuse de un mando supervisor, con el detalle del protocolo."""

    outcome: CommandOutcome
    domain: Domain
    actuator: str
    tag: str
    value: float
    protocol: str
    # Lo que dice el protocolo, en su propio vocabulario: «ACTCON recibido»,
    # «SELECT sin confirmar», «excepcion 02»…
    detail: str
    at: str


class CommandResultMessage(Emitted):
    type: Literal["session.command_result"] = "session.command_result"
    result: CommandResult


class SupervisoryCommand(Strict):
    """
    Orden del centro de control hacia el campo.

    Recorre el mismo enlace que los datos pero en sentido contrario, y con
    el direccionamiento de mando de cada protocolo.
    """

    action: Literal["supervisory"]
    domain: Domain
    actuator: str = Field(min_length=1, max_length=40)
    value: float


class ScenarioFault(Strict):
    """Un fallo del guion, con el momento en que entra."""

    at: float = Field(ge=0, description="Segundos desde el arranque de la partida")
    kind: str = Field(min_length=1, max_length=30)
    domain: Domain | None = None
    target: str = ""
    magnitude: float = 0.0
    note: str = ""


class ScenarioInfo(Strict):
    """Un escenario cargado de disco."""

    key: str = Field(min_length=1, max_length=60)
    name: str
    summary: str = ""
    domains: list[Domain] = Field(default_factory=list)
    initial: dict[str, dict[str, float]] = Field(default_factory=dict)
    faults: list[ScenarioFault] = Field(default_factory=list)


class FaultInfo(Emitted):
    """Un tipo de fallo del catalogo, con su sintoma."""

    kind: str
    name: str
    target: str
    symptom: str


class ActiveFault(Emitted):
    """Un fallo vivo en un proceso."""

    kind: str
    name: str
    domain: Domain
    target: str
    note: str


class InjectFaultCommand(Strict):
    """
    El instructor averia algo a mano.

    Entra por el mismo sitio que los fallos del guion: para quien lo sufre
    son indistinguibles.
    """

    action: Literal["inject_fault"]
    domain: Domain
    kind: str = Field(min_length=1, max_length=30)
    target: str = ""
    magnitude: float = 0.0


class ClearFaultCommand(Strict):
    action: Literal["clear_fault"]
    domain: Domain
    kind: str = Field(min_length=1, max_length=30)
    target: str = ""


class EventRecord(Emitted):
    """Un suceso operativo, para el registro del centro de control."""

    id: str
    at: str
    category: Literal["alarm", "command", "link", "session", "fault"]
    severity: Literal["info", "warn", "alert"]
    text: str
    domain: Domain | None = None


class CommandLogEntry(Emitted):
    """Un mando de la cinta. Los rechazados tambien estan."""

    id: str
    tick: int
    at: str
    kind: str
    domain: Domain | None = None
    actuator: str
    value: float
    accepted: bool
    reason: str | None = None


class DebriefView(Emitted):
    """
    El registro de una partida.

    Lleva la semilla porque con ella y la cinta de mandos se reproduce la
    ejecucion entera: el analisis no depende de lo que nadie recuerde.
    """

    session_id: str
    join_code: str
    scenario: str | None = None
    seed: int
    status: SessionStatus
    started_at: str | None = None
    ended_at: str | None = None
    events: list[EventRecord]
    commands: list[CommandLogEntry]


class SessionEventMessage(Emitted):
    type: Literal["session.event"] = "session.event"
    event: EventRecord


class ProcessFrame(Emitted):
    """
    Foto del proceso que opera una butaca de campo.

    Solo la recibe quien ocupa esa butaca. El centro de control **no**: sus
    datos tendran que atravesar la capa de comunicaciones, y esa capa no
    existe hasta la Fase 5. Que el servidor se lo calle desde ya es lo que
    hara que el puesto de comunicaciones importe.
    """

    type: Literal["session.process"] = "session.process"
    domain: Domain
    name: str
    tick: int
    elapsed: float
    variables: list[VariableView]
    actuators: list[ActuatorView]
    alarms: list[AlarmView]


class SessionClosedMessage(Emitted):
    """La partida termino: el cliente debe volver al vestibulo."""

    type: Literal["session.closed"] = "session.closed"
    reason: str


SessionServerMessage = Annotated[
    Union[
        SessionStateMessage,
        SessionNoticeMessage,
        SessionChatMessage,
        SessionErrorMessage,
        SessionClosedMessage,
        ProcessFrame,
        ControlFrame,
        CommsFrame,
        CommandResultMessage,
        SessionEventMessage,
        HomeFrame,
        AmiFrame,
        EnrolmentFrame,
    ],
    Field(discriminator="type"),
]


# --- Cliente -> servidor, canal de partida ---------------------------------


class SetReadyCommand(Strict):
    action: Literal["set_ready"]
    ready: bool


class SetSeatCommand(Strict):
    """Cambia de puesto. Solo se admite en la sala de espera."""

    action: Literal["set_seat"]
    role: Role
    domain: Domain | None = None
    # Solo para el puesto de usuario. Sin declarar, una vivienda.
    premises: Premises | None = None


class StartSessionCommand(Strict):
    action: Literal["start"]


class PauseSessionCommand(Strict):
    action: Literal["pause"]


class ResumeSessionCommand(Strict):
    action: Literal["resume"]


class EndSessionCommand(Strict):
    action: Literal["end"]


class LeaveSessionCommand(Strict):
    action: Literal["leave"]


class SessionChatCommand(Strict):
    action: Literal["chat"]
    text: str = Field(min_length=1, max_length=280)


class ActuateCommand(Strict):
    """
    Mueve un actuador del proceso propio.

    El servidor comprueba que la butaca que lo pide es la duena de ese
    proceso: nadie acciona la planta de otro.
    """

    action: Literal["actuate"]
    actuator: str = Field(min_length=1, max_length=40)
    value: float


class RetuneAlarmCommand(Strict):
    """
    Reajusta el punto de consigna de una alarma desde el centro de control.

    Es trabajo de sala de verdad: una maniobra programada, un cambio de
    estacion o una carga distinta piden mover un limite sin parar la planta.
    Se mueve **solo el punto**; la banda muerta y los retardos no se tocan,
    porque son lo que impide que una senal que oscila en el limite convierta
    la alarma en ruido.

    `setpoint` nulo devuelve el limite de fabrica, que es la unica forma
    honesta de deshacer: quien afloja una alarma tiene que poder dejarla
    como estaba sin recordar el numero.
    """

    action: Literal["retune_alarm"]
    domain: Domain
    alarm: str = Field(min_length=1, max_length=40)
    setpoint: float | None = None


class AckAlarmCommand(Strict):
    """
    Reconoce una alarma concreta.

    Una por una, sin boton de «reconocer todo»: ese boton convierte el
    reconocimiento en un gesto reflejo y vacia la lista sin que nadie haya
    leido nada.
    """

    action: Literal["ack_alarm"]
    domain: Domain
    alarm: str = Field(min_length=1, max_length=40)


SessionClientCommand = Annotated[
    Union[
        SetReadyCommand,
        SetSeatCommand,
        StartSessionCommand,
        PauseSessionCommand,
        ResumeSessionCommand,
        EndSessionCommand,
        LeaveSessionCommand,
        SessionChatCommand,
        ActuateCommand,
        AckAlarmCommand,
        RetuneAlarmCommand,
        SelectProtocolCommand,
        ConfigureLinkCommand,
        LinkActionCommand,
        SupervisoryCommand,
        InjectFaultCommand,
        ClearFaultCommand,
        SetApplianceCommand,
        RouteMeterCommand,
        AuthorizeMeterCommand,
        AddBotCommand,
        HomeFaultCommand,
    ],
    Field(discriminator="action"),
]



# ---------------------------------------------------------------------------
# GIO: Gestor de Informacion Operativa
# ---------------------------------------------------------------------------
#
# El historiador de la partida y lo que se publica de el. El modelo de datos
# es el de un historiador industrial de verdad, con dos tablas:
#
#   senal   catalogo: quien es cada punto, en una jerarquia de tres niveles
#           (b1/b2/b3) mas el elemento medido. Cambia poco.
#   valor   serie: (senal, fecha, valor) y ademas `synced_at`. Crece sin
#           parar.
#
# Que la fecha del dato y la de su llegada al historiador sean **dos campos
# distintos** no es un detalle de implementacion: es la unica forma de medir
# el retraso de la ingesta, y es lo primero que se mira cuando una tendencia
# tiene un hueco. Un historiador con un solo sello de tiempo no sabe
# distinguir «no paso nada» de «no me llego nada».


class GioSignal(Emitted):
    """Una senal del catalogo, con lo ultimo que se sabe de ella."""

    senal_id: int
    # Jerarquia de tres niveles: instalacion / partida / instrumento.
    b1: str
    b2: str
    b3: str
    # Que mide ese instrumento. La pareja (b3, element) es la etiqueta ISA
    # y la magnitud: PT-201 / outlet_pressure.
    element: str
    unidades: str
    created: str
    activo: bool

    # Resumen calculado, no esta en la tabla: es lo que hace util un catalogo
    # de mil senales. Sin esto hay que consultar cada una para saber si tiene
    # datos.
    muestras: int = 0
    ultimo_valor: float | None = None
    ultima_fecha: str | None = None


class GioPoint(Emitted):
    """Un punto de una serie."""

    fecha: str
    valor: float


class GioSeries(Emitted):
    """La serie de una senal, ya resuelta y rotulada."""

    senal_id: int
    etiqueta: str
    unidades: str
    puntos: list[GioPoint]


class GioQuery(Strict):
    """
    Una consulta historica.

    `intervalo` agrupa en cubos de N segundos. Sin agrupar, una hora de
    datos a 1 Hz son 3600 puntos por senal y el navegador los dibuja todos;
    agrupando a 60 s son 60. Elegirlo es parte de la consulta, no una
    decision del servidor a espaldas de quien pregunta.
    """

    senales: list[int] = Field(default_factory=list, max_length=40)
    desde: str | None = None
    hasta: str | None = None
    agregado: Literal["raw", "avg", "min", "max"] = "raw"
    intervalo: int = Field(default=0, ge=0, le=86_400)
    limite: int = Field(default=2000, ge=1, le=20_000)


class GioQueryResult(Emitted):
    """Resultado de una consulta, con lo que costo obtenerlo."""

    series: list[GioSeries]
    filas: int
    truncado: bool
    desde: str | None
    hasta: str | None
    ms: float


class GioApiSpec(Strict):
    """
    Definicion de un punto de exposicion.

    Es una consulta guardada con un nombre y una direccion. Lo que la
    convierte en una API y no en un marcador es que la ventana es
    **relativa**: «la ultima hora», no «de las 10:00 a las 11:00». Quien la
    llama manana recibe los datos de manana.
    """

    nombre: str = Field(min_length=1, max_length=120)
    slug: str = Field(min_length=2, max_length=60, pattern=r"^[a-z0-9][a-z0-9-]*$")
    descripcion: str = Field(default="", max_length=300)
    senales: list[int] = Field(default_factory=list, max_length=40)
    ventana: int = Field(default=3600, ge=60, le=2_592_000)
    agregado: Literal["raw", "avg", "min", "max"] = "raw"
    intervalo: int = Field(default=0, ge=0, le=86_400)
    limite: int = Field(default=2000, ge=1, le=20_000)
    formato: Literal["json", "csv"] = "json"
    # Sin token. Solo para lo que de verdad puede leer cualquiera.
    publico: bool = False


class GioApi(Emitted):
    """Un punto de exposicion publicado, tal y como se le presenta al que lo creo."""

    id: str
    slug: str
    nombre: str
    descripcion: str
    senales: list[int]
    ventana: int
    agregado: str
    intervalo: int
    limite: int
    formato: str
    publico: bool
    # Se devuelve entero: es de quien lo creo y lo necesita para llamarlo.
    token: str
    url: str
    activo: bool
    creado: str
    peticiones: int
    ultima: str | None


class GioStats(Emitted):
    """Estado del historiador. Lo primero que hay que poder mirar."""

    senales: int
    filas: int
    desde: str | None
    hasta: str | None
    # Retraso de ingesta en segundos: mediana de synced_at - fecha. Si sube,
    # las tendencias van con retraso aunque los numeros parezcan bien.
    retraso: float
    apis: int


class GioSurface(Strict):
    """Agrupa los modelos de GIO para el generador de tipos."""

    signal: GioSignal
    point: GioPoint
    series: GioSeries
    query: GioQuery
    result: GioQueryResult
    api: GioApi
    api_spec: GioApiSpec
    stats: GioStats


class SessionSurface(Strict):
    """Agrupa los modelos REST de partidas para el generador de tipos."""

    view: SessionView
    seat: SeatRequest
    join: JoinSessionRequest
    ticket: WsTicketResponse
    # Escenarios, averias y debriefing. Van aqui para que el generador los
    # vea: lo que no cuelga de la raiz no llega a TypeScript.
    scenario: ScenarioInfo
    fault: FaultInfo
    active_fault: ActiveFault
    debrief: DebriefView
    command_entry: CommandLogEntry
    # El barrio: los tipos de acometida que se pueden ocupar y las averias
    # que puede sufrir una. Los dos son catalogos de solo lectura.
    premises: PremisesInfo
    home_fault: HomeFaultInfo
    # El plano del valle sobre el que se dibuja la medida avanzada.
    valle: ValleyMap


# ---------------------------------------------------------------------------
# Raiz para la generacion de tipos
# ---------------------------------------------------------------------------


class ApiSurface(Strict):
    """
    Raiz artificial del esquema.

    No viaja por el cable: existe para que el generador de TypeScript vea
    todo lo que cruza la frontera desde un unico punto de entrada, tanto el
    protocolo del WebSocket como los modelos REST.
    """

    server: ServerMessage
    client: ClientCommand
    auth: AuthSurface
    session_server: SessionServerMessage
    session_client: SessionClientCommand
    sessions: SessionSurface
    gio: GioSurface
