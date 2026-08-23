"""
Partidas: creacion, sala de espera, ciclo de vida y reconexion.

Dos reglas gobiernan este modulo.

**El servidor manda.** El cliente pide («quiero el puesto de agua»), el
servidor decide y difunde el estado resultante a todos. Ningun cliente
calcula estado ni se fia del que le llega de otro.

**La butaca es la identidad, no la conexion.** Al caerse el navegador la
butaca sigue ocupada con su rol, su dominio y su estado de preparacion; al
volver, el jugador se reengancha a la misma. Por eso desconectarse no
libera el puesto.
"""

from __future__ import annotations

import asyncio
import json
import random
import secrets
import sys
from datetime import datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ami import AmiRegistry, STATE_WORD
from auth import CurrentUser, DbSession
from bus import AlarmBook, DirectLink, control_frame, event, sample_process
from geo import map_view
from protocols import DEFAULT_PROTOCOL, PROTOCOLS, BaseLink, catalogue, create
from contracts import (
    AckAlarmCommand,
    AddBotCommand,
    AmiFrame,
    AuthorizeMeterCommand,
    EnrolmentFrame,
    HomeFaultCommand,
    HomeFaultInfo,
    HomeFrame,
    MeterState,
    Premises,
    PremisesInfo,
    RouteMeterCommand,
    ValleyMap,
    SetApplianceCommand,
    RetuneAlarmCommand,
    ActuateCommand,
    ActiveFault,
    ClearFaultCommand,
    CommandLogEntry,
    CommandOutcome,
    FaultInfo,
    ScenarioInfo,
    CommandResult,
    DebriefView,
    EventRecord,
    CommandResultMessage,
    CommsFrame,
    ConfigureLinkCommand,
    ControlFrame,
    LinkActionCommand,
    PointBinding,
    SelectProtocolCommand,
    SupervisoryCommand,
    InjectFaultCommand,
    Domain,
    LinkHealth,
    LinkState,
    JoinSessionRequest,
    ProcessFrame,
    Role,
    SeatRequest,
    SessionChatCommand,
    SessionChatMessage,
    SessionClientCommand,
    SessionClosedMessage,
    SessionErrorMessage,
    SessionEventMessage,
    SessionNoticeMessage,
    SessionServerMessage,
    SessionStateMessage,
    SessionStatus,
    SessionView,
    SetReadyCommand,
    SetSeatCommand,
    SlotView,
    WsTicketResponse,
)
from db import SessionFactory
import scenarios
from engine import engines
from gio import historian
from engine.faults import FAULT_CATALOGUE, Fault
from engine.homes import HOME_FAULTS, PREMISES
from engine.runtime import MODELS, TICK_SECONDS, Emit
from models import GameSession, SessionCommandLog, SessionEvent, SessionSlot, User, as_utc, utcnow
from security import decode_access_token
from settings import settings
from tickets import tickets

router = APIRouter(prefix="/api/sessions", tags=["sessions"])

COMMAND_ADAPTER: TypeAdapter[SessionClientCommand] = TypeAdapter(SessionClientCommand)

# Magnitud por defecto de cada averia de acometida cuando el instructor no
# da una. Estan elegidas para que se noten sin ser groseras: una fuga que se
# ve en el minimo sostenido pero no en la punta, y un medidor frenado que
# abre el balance sin dejarlo en evidencia al primer vistazo.
_HOME_FAULT_DEFAULT: dict[str, float] = {
    "fuga": 0.10,
    "sobreconsumo": 1.0,
    "frenado": 0.35,
    "directa": 0.7,
    "mudo": 1.0,
}

# --------------------------------------------------------------------------
# Codigos de union
# --------------------------------------------------------------------------

# Sin I, L, O, 0 ni 1: son los pares que la gente confunde al dictar un
# codigo por telefono o al leerlo de una pantalla al fondo de la sala.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 6
_CODE_ATTEMPTS = 12


def generate_join_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def normalize_join_code(raw: str) -> str:
    """Acepta 'abc-234' y 'ABC234' como el mismo codigo."""
    return raw.strip().upper().replace("-", "").replace(" ", "")


# --------------------------------------------------------------------------
# Reglas de ocupacion
# --------------------------------------------------------------------------

# Comunicaciones es el puente entre los tres dominios, asi que no pertenece
# a ninguno. Los otros dos puestos son uno por dominio.
ROLES_WITH_DOMAIN = (Role.process_operator, Role.control_center)
MAX_PLAYERS = 7  # 3 de campo + 1 de comunicaciones + 3 de control

# Los usuarios del servicio no ocupan uno de esos siete. No son un puesto de
# la cadena industrial: son la razon por la que existe, y entran por su
# propia puerta — pueden ser muchos y pueden llegar tarde.
MAX_CONSUMERS = 12


def validate_seat(role: Role, domain: Domain | None) -> None:
    if role in ROLES_WITH_DOMAIN and domain is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Ese puesto necesita un dominio (agua, gas o energia)",
        )
    if role in (Role.comms_operator, Role.consumer) and domain is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "El puesto de comunicaciones no pertenece a ningun dominio"
                if role == Role.comms_operator
                else "Un usuario del servicio consume los tres: no elige dominio"
            ),
        )


def consumers_in(session: GameSession) -> int:
    return sum(1 for slot in session.slots if slot.role == Role.consumer)


def industrial_seats(session: GameSession) -> int:
    return sum(1 for slot in session.slots if slot.role != Role.consumer)


def seat_taken(
    session: GameSession, role: Role, domain: Domain | None, *, exclude_slot_id: str | None = None
) -> bool:
    # Un usuario del servicio no ocupa una butaca unica: en un barrio caben
    # muchos, y esa es justo la gracia. Los tres puestos industriales siguen
    # siendo uno por dominio.
    if role == Role.consumer:
        return False
    return any(
        slot.role == role and slot.domain == domain and slot.id != exclude_slot_id
        for slot in session.slots
    )


# --------------------------------------------------------------------------
# Proyeccion
# --------------------------------------------------------------------------


def to_view(session: GameSession) -> SessionView:
    # El NIU no esta en la base: vive en la red de medida de la partida en
    # marcha. Se cose aqui para que la lista de la sala pueda nombrar a cada
    # usuario con el mismo numero que ve el centro de control — sin eso, la
    # radio no tiene con que referirse a nadie.
    ami = hub.room(session.id).ami
    nius = {m.slot_id: m.niu for m in ami.meters.values() if m.slot_id} if ami else {}

    return SessionView(
        id=session.id,
        join_code=session.join_code or "",
        status=session.status,
        host_user_id=session.host_user_id,
        created_at=as_utc(session.created_at).isoformat(),
        started_at=as_utc(session.started_at).isoformat() if session.started_at else None,
        scenario=session.scenario,
        slots=[
            SlotView(
                id=slot.id,
                user_id=slot.user_id,
                display_name=slot.user.display_name,
                role=slot.role,
                domain=slot.domain,
                ready=slot.ready,
                connected=slot.connected,
                is_host=slot.user_id == session.host_user_id,
                premises=slot.premises,
                niu=nius.get(slot.id),
            )
            # Orden estable: sin esto la lista de jugadores baila en pantalla
            # cada vez que llega un estado nuevo.
            for slot in sorted(session.slots, key=lambda s: s.joined_at)
        ],
    )


async def load_session(db: AsyncSession, session_id: str) -> GameSession | None:
    return await db.get(GameSession, session_id)


async def load_by_code(db: AsyncSession, code: str) -> GameSession | None:
    return await db.scalar(select(GameSession).where(GameSession.join_code == code))


# --------------------------------------------------------------------------
# Registro de conexiones vivas
# --------------------------------------------------------------------------


class SessionRoom:
    """Las conexiones abiertas de una partida."""

    def __init__(self) -> None:
        self.connections: dict[WebSocket, str] = {}  # socket -> id de butaca
        # Serializa los cambios de esta partida. Es lo que permite validar
        # la ocupacion en codigo en vez de con restricciones de la base:
        # dos jugadores no pueden pedir la misma butaca a la vez.
        self.lock = asyncio.Lock()
        # Quien opera cada dominio, en memoria. El motor emite cinco veces
        # por segundo y no puede consultar la base en cada tick: este mapa
        # se refresca cada vez que cambia el estado de la sala.
        self.field_slots: dict[Domain, str] = {}
        # Quien supervisa cada dominio desde el centro de control. Puede
        # haber uno por dominio, y puede no haber campo detras.
        self.control_slots: dict[Domain, str] = {}
        # Butaca -> dominio, para resolver a que dominio pertenece un puesto.
        self.slot_domains: dict[str, Domain] = {}

        # Butaca del operario de comunicaciones, si hay alguien.
        self.comms_slot: str | None = None
        # Guion cargado y hasta donde se ha consumido, en tiempo del modelo.
        self.scenario: Any = None
        self.script_elapsed: float = 0.0
        # Hasta cuando el enlace deja de refrescar. No se borran datos: se
        # dejan de publicar, y el centro los recibe con su sello original y
        # marcados como obsoletos, que es como se ve un enlace lento.
        self.link_latency_until: float = 0.0
        # Codigo de la partida: forma parte del tema MQTT, que asi queda
        # acotado por partida sin necesidad de credenciales distintas.
        self.session_code: str = ""

        # La barra de senales. Arranca como enlace directo y se sustituye
        # por MQTT al empezar la partida SI hay quien lo opere: sin operario
        # de comunicaciones no tiene sentido un enlace que nadie configura.
        self.link: DirectLink | BaseLink = DirectLink(expected_period=TICK_SECONDS)
        self.alarms = AlarmBook()

        # La red de medida avanzada: el barrio, sus medidores y el expediente
        # de alta de cada uno. Nace al empezar la partida, igual que el
        # enlace, y muere con ella.
        self.ami: AmiRegistry | None = None
        # Butacas de usuario. Se refresca con el resto del reparto.
        self.consumer_slots: set[str] = set()

    def field_domain_of(self, slot_id: str) -> Domain | None:
        """
        Dominio que esta butaca opera *en campo*, o None.

        No vale mirar `slot_domains`: ahi tambien estan los puestos del
        centro de control, y esos supervisan pero no accionan.
        """
        for domain, owner in self.field_slots.items():
            if owner == slot_id:
                return domain
        return None


class SessionHub:
    def __init__(self) -> None:
        self._rooms: dict[str, SessionRoom] = {}

    def room(self, session_id: str) -> SessionRoom:
        return self._rooms.setdefault(session_id, SessionRoom())

    def attach(self, session_id: str, websocket: WebSocket, slot_id: str) -> None:
        self.room(session_id).connections[websocket] = slot_id

    def detach(self, session_id: str, websocket: WebSocket) -> None:
        room = self._rooms.get(session_id)
        if room is None:
            return
        room.connections.pop(websocket, None)
        # La sala NO se borra al quedarse sin conexiones: guarda el enlace,
        # el libro de alarmas y el reparto de butacas. Se retira al terminar
        # la partida, en `_end`.

    def connected_slots(self, session_id: str) -> set[str]:
        room = self._rooms.get(session_id)
        return set(room.connections.values()) if room else set()

    async def broadcast(self, session_id: str, message: SessionServerMessage) -> None:
        room = self._rooms.get(session_id)
        if room is None:
            return

        payload = message.model_dump_json()
        for websocket in list(room.connections):
            try:
                await websocket.send_text(payload)
            except Exception:
                room.connections.pop(websocket, None)

    async def send(self, websocket: WebSocket, message: SessionServerMessage) -> None:
        """Respuesta a un solo cliente, normalmente para rechazar un mando."""
        try:
            await websocket.send_text(message.model_dump_json())
        except Exception:
            pass

    async def send_to_slot(
        self, session_id: str, slot_id: str, message: SessionServerMessage
    ) -> None:
        """
        Envia solo a las conexiones de una butaca.

        Es la herramienta con la que el servidor *se calla*: la foto del
        proceso llega a quien lo opera y a nadie mas.
        """
        room = self._rooms.get(session_id)
        if room is None:
            return

        payload = message.model_dump_json()
        for websocket, owner in list(room.connections.items()):
            if owner != slot_id:
                continue
            try:
                await websocket.send_text(payload)
            except Exception:
                room.connections.pop(websocket, None)

    async def disconnect_all(self, session_id: str) -> None:
        """Cierra todo y retira la sala: la partida ha terminado."""
        room = self._rooms.pop(session_id, None)
        if room is None:
            return
        for websocket in list(room.connections):
            try:
                await websocket.close()
            except Exception:
                pass


hub = SessionHub()


async def broadcast_state(db: AsyncSession, session: GameSession) -> None:
    await db.refresh(session, ["slots"])
    _index_field_slots(session)
    await hub.broadcast(session.id, SessionStateMessage(session=to_view(session)))


def _index_field_slots(session: GameSession) -> None:
    """Refresca el mapa dominio ⇄ butaca que usa el motor para enrutar."""
    room = hub.room(session.id)
    room.field_slots = {
        slot.domain: slot.id
        for slot in session.slots
        if slot.role == Role.process_operator and slot.domain is not None
    }
    room.control_slots = {
        slot.domain: slot.id
        for slot in session.slots
        if slot.role == Role.control_center and slot.domain is not None
    }
    room.comms_slot = next(
        (slot.id for slot in session.slots if slot.role == Role.comms_operator), None
    )
    room.slot_domains = {
        slot.id: slot.domain for slot in session.slots if slot.domain is not None
    }
    room.consumer_slots = {
        slot.id for slot in session.slots if slot.role == Role.consumer
    }


# --------------------------------------------------------------------------
# Puente con el motor de simulacion
# --------------------------------------------------------------------------


def _make_emitter(session_id: str) -> Emit:
    """
    Devuelve la funcion con la que el motor entrega cada foto.

    Aqui vive la regla de proyeccion, y son **dos caminos distintos**:

      - el operario de campo recibe la foto del motor, tal cual;
      - el centro de control NO. Lo suyo se publica en la barra de senales
        y se lee de vuelta desde la salida del enlace.

    Hoy el enlace es directo y entrega lo mismo, asi que el resultado
    coincide. Lo que importa es que el camino ya es el definitivo: en la
    Fase 5 se mete un protocolo en medio y el centro de control vera lo que
    ese protocolo consiga entregar, ni mas ni menos.
    """

    async def emit(domain: Domain, frame: ProcessFrame) -> None:
        room = hub.room(session_id)
        now = datetime.now(timezone.utc)

        # El guion se mide en TIEMPO DEL MODELO, no de pared: si la partida
        # se pausa, el guion se pausa con ella. Y al repetirla, los fallos
        # caen exactamente donde cayeron.
        if room.scenario is not None:
            before = room.script_elapsed
            room.script_elapsed = frame.elapsed
            for scripted in scenarios.due(room.scenario, before, frame.elapsed):
                await _fire_scripted(session_id, scripted)

        if slot_id := room.field_slots.get(domain):
            await hub.send_to_slot(session_id, slot_id, frame)

        # El campo publica a la barra de senales, con sello de origen —
        # salvo que el enlace este retardado, en cuyo caso simplemente no se
        # refresca y lo ultimo entregado envejece a la vista de todos.
        if now.timestamp() >= room.link_latency_until:
            await room.link.publish(domain, sample_process(domain, frame, now))

        if room.control_slots.get(domain):
            await _push_control(session_id, domain, now)

        # La consola de comunicaciones va a 1 Hz, no a 5: sus contadores no
        # necesitan mas y el monitor de tramas seria ilegible.
        if room.comms_slot and frame.tick % 5 == 0:
            await _push_comms(session_id, domain)

        # El historiador archiva decimado, y desde AQUI —desde la foto del
        # motor— no desde lo que entrega el enlace. Son dos registros con
        # proposito distinto: el centro de control ve lo que le llega, y para
        # eso ya esta el enlace; el historiador guarda lo que de verdad paso,
        # que es contra lo que se compara despues. Si archivara la salida del
        # enlace, una caida se guardaria como si el proceso se hubiera
        # detenido, y el analisis posterior no podria distinguirlo.
        if frame.tick % settings.gio_decimation == 0:
            try:
                await historian.record(room.session_code, domain, frame, now)
            except Exception as exc:  # noqa: BLE001
                # Archivar no puede tumbar el motor. Una partida sin
                # historiador se puede jugar; una partida detenida, no.
                _historian_failure(session_id, exc)

    return emit


_historian_warned: set[str] = set()


def _historian_failure(session_id: str, exc: Exception) -> None:
    """
    Avisa UNA vez de que el historiador no traga.

    A 1 Hz por dominio, un fallo persistente escribiria cinco trazas por
    segundo y taparia todo lo demas en el registro. Se dice una vez por
    partida, que es cuando sirve para algo.
    """
    if session_id in _historian_warned:
        return
    _historian_warned.add(session_id)
    print(
        f"[gio] el historiador no acepta muestras de la partida {session_id}: {exc}",
        file=sys.stderr,
    )


async def _push_control(session_id: str, domain: Domain, now: datetime | None = None) -> None:
    """Arma y entrega la vista del centro de control de un dominio."""
    room = hub.room(session_id)
    slot_id = room.control_slots.get(domain)
    if slot_id is None:
        return

    model_factory = MODELS.get(domain)
    if model_factory is None:
        # Dominio sin modelo. Ya no ocurre con los tres de la cadena, pero
        # se conserva por si se anade uno antes de escribir su fisica: mas
        # vale una vista vacia que lo diga que una pantalla en blanco.
        await hub.send_to_slot(
            session_id,
            slot_id,
            ControlFrame(
                domain=domain,
                name=f"{domain.value} — sin simular todavia",
                link=LinkHealth(
                    protocol="direct",
                    state=LinkState.down,
                    expected_period=TICK_SECONDS,
                ),
                tags=[],
                alarms=[],
                commands=[],
            ),
        )
        return
    model = model_factory()

    engine = engines.get(session_id)
    process = engine.processes.get(domain) if engine else None
    active = set(process.alarms.active_keys()) if process else set()

    transitions: list[tuple[Any, str]] = []
    frame = control_frame(
        domain=domain,
        model=model,
        link=room.link,
        book=room.alarms,
        # Los puntos VIGENTES del motor, no los del catalogo: si la sala ha
        # reajustado un limite, la propia sala tiene que verlo puesto.
        alarm_specs=(process.alarms.specs if process else model.alarms),
        active_alarms=active,
        now=now or datetime.now(timezone.utc),
        transitions=transitions,
        defaults=model.alarms,
    )
    await hub.send_to_slot(session_id, slot_id, frame)

    # Las transiciones de alarma se anotan para todos, no solo para quien
    # las mira: una alarma que salta es un suceso de la partida.
    for spec, kind in transitions:
        await hub.broadcast(
            session_id,
            SessionEventMessage(
                event=event(
                    category="alarm",
                    severity="alert" if kind == "raised" else "info",
                    text=(
                        f"{spec.tag} · {spec.label} "
                        + ("ha saltado" if kind == "raised" else "ha vuelto a normal")
                    ),
                    domain=domain,
                )
            ),
        )


async def _push_home(session_id: str, slot_id: str) -> None:
    """
    La pantalla de un usuario del servicio.

    Se le manda **su** acometida y nada mas. No ve el barrio, no ve el
    balance y no sabe si su medidor cuenta bien: ve lo mismo que se ve
    abriendo la caja del contador de su casa, que es exactamente el nivel de
    informacion que tiene una persona de verdad.
    """
    room = hub.room(session_id)
    ami = room.ami
    if ami is None:
        return
    meter = ami.by_slot(slot_id)
    if meter is None:
        return

    await hub.send_to_slot(
        session_id,
        slot_id,
        HomeFrame(
            niu=meter.niu,
            display_name=meter.home.name,
            premises=Premises(meter.home.premises),
            premises_label=PREMISES[meter.home.premises].label,
            state=meter.state,
            topic=meter.topic(ami.base_topic),
            hour=round(ami.day_hour(meter), 2),
            appliances=ami.appliance_views(meter),
            readings=ami.home_readings(meter),
        ),
    )


async def _push_ami(session_id: str) -> None:
    """
    La consola de medida avanzada, a los puestos del centro de control.

    Va a los tres a la vez y sin filtrar por dominio: el balance de perdidas
    es de la empresa, no de una planta. Quien supervisa el agua tiene que
    poder ver que el mismo usuario tiene abierto el balance de gas — es como
    se distingue una fuga de una conexion directa.
    """
    room = hub.room(session_id)
    ami = room.ami
    if ami is None or not room.control_slots:
        return

    frame = AmiFrame(
        base_topic=ami.base_topic,
        # Los anunciados no salen: para la cabecera todavia no existen. Es lo
        # que hace que el puesto de comunicaciones importe.
        meters=[
            ami.meter_view(m)
            for m in ami.meters.values()
            if m.state != MeterState.announced
        ],
        balance=ami.balance(),
        barrios=ami.barrio_balance(),
    )
    for slot_id in set(room.control_slots.values()):
        await hub.send_to_slot(session_id, slot_id, frame)


async def _push_enrolment(session_id: str) -> None:
    """La cola de altas y el monitor de la red de medida, a comunicaciones."""
    room = hub.room(session_id)
    ami = room.ami
    if ami is None or room.comms_slot is None:
        return

    await hub.send_to_slot(
        session_id,
        room.comms_slot,
        EnrolmentFrame(
            base_topic=ami.base_topic,
            discovery_topic=ami.discovery_topic,
            announced=[
                ami.meter_view(m)
                for m in ami.meters.values()
                if m.state == MeterState.announced
            ],
            routed=[
                ami.meter_view(m)
                for m in ami.meters.values()
                if m.state != MeterState.announced
            ],
            frames=list(ami.journal),
        ),
    )


async def _push_barrio(session_id: str) -> None:
    """Las tres vistas del barrio de golpe, tras algo que las cambia todas."""
    room = hub.room(session_id)
    for slot_id in set(room.consumer_slots):
        await _push_home(session_id, slot_id)
    await _push_ami(session_id)
    await _push_enrolment(session_id)


def _make_ticker(session_id: str):
    """
    El latido del barrio, colgado del mismo bucle que la fisica.

    Tres ritmos distintos y a proposito:

      5 Hz   la fisica. Es lo que hay que integrar bien.
      1 Hz   las pantallas del barrio. Un medidor no cambia en 200 ms y
             refrescarlo a esa velocidad solo produce parpadeo.
      0,5 Hz la publicacion por la red de medida. Un AMI de verdad manda
             cada quince minutos; aqui cada dos segundos, que es lo lento
             que se puede ir sin que el monitor parezca muerto.
    """

    async def tick(cycles: int) -> None:
        room = hub.room(session_id)
        ami = room.ami
        if ami is None:
            return

        engine = engines.get(session_id)
        if engine is not None and engine.pending_home_faults:
            pendientes = list(engine.pending_home_faults)
            engine.pending_home_faults.clear()
            for niu, kind in pendientes:
                meter = ami.meters.get(niu)
                if meter is None:
                    continue
                # A la cinta SI, con nombre y sin decir cual es. Que se anote
                # es lo que permite comprobar despues si alguien la encontro;
                # que no diga cual, lo que hace que haya algo que encontrar.
                await _record_and_broadcast(
                    session_id,
                    category="fault",
                    severity="info",
                    text=f"Algo cambia en la acometida de {meter.home.name} (NIU {niu})",
                )

        # El barrio crece solo. Se mira una vez por segundo y casi siempre
        # no toca: `grow` decide contra el tiempo del modelo, asi que en
        # pausa no llega nadie y al repetir la partida llegan los mismos a
        # la misma hora.
        if cycles % 5 == 0 and (nuevo := ami.grow(ami.barrio.elapsed)) is not None:
            # Se anuncia en el registro de la sala. No es un adorno: el
            # medidor esta publicando a nadie hasta que comunicaciones lo
            # enrute, y sin este aviso el unico sitio donde consta es una
            # cola que puede no tener a nadie delante.
            await _record_and_broadcast(
                session_id,
                category="session",
                severity="info",
                text=(
                    f"{nuevo.home.name} pide servicio en {nuevo.barrio_label} "
                    f"(NIU {nuevo.niu}). Se anuncia sin enrutar."
                ),
            )

        if cycles % 10 == 0:
            ami.publish_readings()
        if cycles % 5 == 0:
            await _push_barrio(session_id)

    return tick


async def _push_comms(session_id: str, domain: Domain) -> None:
    """
    Manda la consola de un enlace a quien opera comunicaciones.

    La consola no sabe de protocolos: pinta los campos que el enlace
    declara. Por eso anadir uno no toca ni esta funcion ni el frontend.
    """
    room = hub.room(session_id)
    slot_id = room.comms_slot
    link = room.link
    if slot_id is None or not isinstance(link, BaseLink):
        return

    model_factory = MODELS.get(domain)
    if model_factory is None:
        return
    variables = [(v.tag, v.label) for v in model_factory().variables]
    entry = link.domain(domain)

    await hub.send_to_slot(
        session_id,
        slot_id,
        CommsFrame(
            domain=domain,
            protocol=link.key,
            available=catalogue(),
            health=link.health(domain),
            counters=link.counters(domain),
            settings=link.settings_schema(domain),
            bindings=[
                PointBinding(
                    tag_id=f"{domain.value}.{tag.lower()}",
                    tag=tag,
                    label=label,
                    fields=link.binding_schema(domain, tag, index),
                    sent=entry.sent_counts.get(tag, 0),
                    last_sent_at=(
                        entry.last_sent[tag].isoformat() if tag in entry.last_sent else None
                    ),
                )
                for index, (tag, label) in enumerate(variables)
            ],
            # Documentacion de la otra parte, no validacion: dice como espera
            # recibir el centro de control, no si lo tuyo coincide.
            expected=link.expected_points(domain, variables),
            frames=list(link.frames),
        ),
    )


async def _swap_protocol(session_id: str, domain: Domain, key: str) -> None:
    """
    Cambia el protocolo de la partida.

    El enlace se reconstruye entero: cada protocolo tiene su propio
    direccionamiento y arrastrar la configuracion anterior solo produciria
    un mapa a medias.
    """
    room = hub.room(session_id)
    if isinstance(room.link, BaseLink):
        await room.link.stop()

    link = create(key, room.session_code, TICK_SECONDS)
    for model_domain, factory in MODELS.items():
        variables = [(v.tag, v.label) for v in factory().variables]
        link.expected_points(model_domain, variables)
        link.defaults(model_domain, variables)
    await link.start()
    room.link = link


async def _fire_scripted(session_id: str, scripted: Any) -> None:
    """
    Dispara un fallo del guion.

    Usa exactamente el mismo camino que el del instructor: para quien lo
    sufre son indistinguibles, que es la gracia del asunto.
    """
    engine = engines.get(session_id)
    if engine is None:
        return

    # Averias de acometida: el guion no puede nombrar un NIU porque los NIU
    # nacen con la partida. Nombra un TIPO DE PREDIO en `target` y se elige
    # el que toque de forma determinista, para que repetir el escenario
    # averie a la misma casa.
    if scripted.kind in HOME_FAULTS:
        ami = hub.room(session_id).ami
        if ami is not None:
            candidatos = sorted(
                (m for m in ami.meters.values()
                 if not scripted.target or m.home.premises == scripted.target),
                key=lambda m: m.niu,
            )
            if candidatos:
                elegido = candidatos[int(scripted.at) % len(candidatos)]
                elegido.home.faults[scripted.kind] = (
                    scripted.magnitude or _HOME_FAULT_DEFAULT[scripted.kind]
                )
        await _record_and_broadcast(
            session_id,
            category="fault",
            severity="alert",
            text=scripted.note or "Algo cambia en una acometida del barrio",
        )
        return

    domains = [scripted.domain] if scripted.domain else list(engine.processes)
    for domain in domains:
        if scripted.kind.startswith("link_"):
            _apply_link_fault(session_id, scripted.kind, scripted.magnitude)
        else:
            engine.inject(
                domain,
                Fault(
                    kind=scripted.kind,  # type: ignore[arg-type]
                    target=scripted.target,
                    magnitude=scripted.magnitude,
                    note=scripted.note,
                ),
            )

    catalogue_entry = FAULT_CATALOGUE.get(scripted.kind, {})
    await _record_and_broadcast(
        session_id,
        category="fault",
        severity="alert",
        # Se anuncia como suceso pero SIN decir que venia en el guion: si se
        # avisara, el equipo dejaria de investigar y esperaria la solucion.
        text=scripted.note or f"{catalogue_entry.get('name', scripted.kind)} en {scripted.target}",
        domain=scripted.domain,
    )


def _apply_link_fault(session_id: str, kind: str, magnitude: float) -> None:
    room = hub.room(session_id)
    link = room.link
    if kind == "link_down":
        link.suspended = True
        for domain in list(getattr(link, "domains", {}) or {}):
            link.cut(domain)
    elif kind == "link_latency":
        # El retardo no se finge borrando datos: se dejan de refrescar, y el
        # centro los recibe con su sello original y marcados como obsoletos.
        room.link_latency_until = datetime.now(timezone.utc).timestamp() + magnitude


async def _log_command(
    session_id: str,
    kind: str,
    slot_id: str | None,
    domain: Domain | None,
    actuator: str,
    value: float,
    accepted: bool,
    reason: str | None = None,
) -> None:
    """
    Anota un mando en la cinta. **Los rechazos tambien.**

    «¿Por que no entro mi orden?» es la pregunta mas repetida de cualquier
    debriefing, y sin el rechazo anotado no hay forma de contestarla.
    """
    engine = engines.get(session_id)
    tick = max((p.tick for p in engine.processes.values()), default=0) if engine else 0
    async with SessionFactory() as db:
        db.add(
            SessionCommandLog(
                session_id=session_id,
                tick=tick,
                kind=kind,
                slot_id=slot_id,
                domain=domain,
                actuator=actuator[:60],
                value=value,
                accepted=accepted,
                reason=reason[:300] if reason else None,
            )
        )
        await db.commit()


async def _record_and_broadcast(
    session_id: str,
    category: str,
    severity: str,
    text: str,
    domain: Domain | None = None,
) -> None:
    """Anota el suceso en la cinta y lo difunde."""
    engine = engines.get(session_id)
    tick = max((p.tick for p in engine.processes.values()), default=0) if engine else 0

    async with SessionFactory() as db:
        db.add(
            SessionEvent(
                session_id=session_id,
                tick=tick,
                category=category,
                severity=severity,
                text=text[:400],
                domain=domain,
            )
        )
        await db.commit()

    await hub.broadcast(
        session_id,
        SessionEventMessage(
            event=event(category=category, severity=severity, text=text, domain=domain)
        ),
    )


async def _start_engine(session: GameSession) -> None:
    """Arranca los procesos y monta el enlace de la partida."""
    _index_field_slots(session)
    room = hub.room(session.id)
    room.session_code = session.join_code or session.id[:6]
    room.scenario = scenarios.get(session.scenario) if session.scenario else None
    room.script_elapsed = 0.0

    # Con operario de comunicaciones, el enlace pasa a ser MQTT de verdad y
    # empieza SIN configurar: no llega nada hasta que alguien lo monta. Sin
    # operario, el enlace directo se queda — un enlace que nadie opera no
    # tiene por que fallar.
    if room.comms_slot is not None:
        await _swap_protocol(session.id, next(iter(MODELS)), DEFAULT_PROTOCOL)

    domains = tuple(room.field_slots)
    # El motor arranca SIEMPRE, aunque no haya nadie en campo. Ya no lleva
    # solo la fisica: lleva tambien el reloj del barrio, y una partida puede
    # tener usuarios y ningun operario — la gente consume igual.
    engine = engines.start(
        session.id, session.seed, domains, _make_emitter(session.id), _make_ticker(session.id)
    )

    # La red de medida se monta sobre el barrio del motor, para que compartan
    # reloj. Si el enlace es MQTT de verdad, publica por el mismo broker: la
    # cabecera de medida es otro cliente del mismo bus, como en la realidad.
    ami = AmiRegistry(
        session_code=room.session_code, seed=session.seed, barrio=engine.barrio
    )
    ami.publisher = room.link if isinstance(room.link, BaseLink) else None
    room.ami = ami

    # Los usuarios que ya estaban sentados al empezar. Se anuncian igual que
    # los que lleguen despues: nadie entra ya autorizado.
    for slot in session.slots:
        if slot.role != Role.consumer:
            continue
        ami.enrol(
            name=slot.user.display_name,
            premises=(slot.premises or Premises.vivienda).value,
            slot_id=slot.id,
        )

    # Y el resto del barrio. Sin automatas, un usuario solo no tiene con quien
    # compararse y el balance no dice nada: la primera leccion de perdidas es
    # que un numero suelto no es un indicio.
    ami.seed_bots()

    if domains:
        # Condiciones iniciales del guion: se aplican al estado ya construido,
        # no al modelo, para que un escenario no pueda dejar la fisica en un
        # sitio imposible.
        if room.scenario is not None:
            for domain_key, overrides in room.scenario.initial.items():
                process = engine.processes.get(Domain(domain_key))
                if process is None:
                    continue
                for variable, value in overrides.items():
                    if variable in process.state:
                        process.state[variable] = float(value)

        for domain in domains:
            await _push_comms(session.id, domain)

    # Los dominios que se supervisan sin nadie en campo tambien reciben su
    # vista: con todos los puntos presentes y marcados sin conexion. Una
    # pantalla vacia no distingue «no llega nada» de «no hay pantalla».
    for domain in room.control_slots:
        if domain not in room.field_slots:
            await _push_control(session.id, domain)

    await _push_barrio(session.id)


# --------------------------------------------------------------------------
# Rutas REST
# --------------------------------------------------------------------------


@router.get("/catalogue/scenarios", response_model=list[ScenarioInfo])
async def scenario_catalogue() -> list[ScenarioInfo]:
    """Escenarios disponibles. Se leen del disco: editarlos no exige desplegar."""
    return scenarios.catalogue()


@router.get("/catalogue/faults", response_model=list[FaultInfo])
async def fault_catalogue() -> list[FaultInfo]:
    """Averias que el instructor puede inyectar, con su sintoma."""
    return [
        FaultInfo(kind=kind, name=info["name"], target=info["target"], symptom=info["symptom"])
        for kind, info in FAULT_CATALOGUE.items()
    ]


@router.get("/catalogue/premises", response_model=list[PremisesInfo])
async def premises_catalogue() -> list[PremisesInfo]:
    """
    Tipos de acometida, con lo que cuelga de cada una.

    Los factores viajan a la pantalla en vez de quedarse en el modelo porque
    son la unica explicacion de por que una vivienda no mueve el alimentador
    y un conjunto si. Quien elige predio tiene derecho a saber que esta
    eligiendo.
    """
    return [
        PremisesInfo(
            key=Premises(spec.key),
            label=spec.label,
            summary=spec.summary,
            energy_factor=spec.factors[Domain.energy],
            gas_factor=spec.factors[Domain.gas],
            water_factor=spec.factors[Domain.water],
        )
        for spec in PREMISES.values()
    ]


@router.get("/catalogue/valle", response_model=ValleyMap)
async def valley_map() -> ValleyMap:
    """
    El plano sobre el que el centro de control dibuja la medida avanzada.

    Va por REST y no por el socket porque no cambia nunca: mandarlo en cada
    trama seria repetir el contorno del valle cinco veces por segundo para
    decir lo mismo.
    """
    return map_view()


@router.get("/catalogue/home-faults", response_model=list[HomeFaultInfo])
async def home_fault_catalogue() -> list[HomeFaultInfo]:
    """Averias de acometida, con la huella que deja cada una en el balance."""
    return [
        HomeFaultInfo(kind=kind, name=info["name"], service=info["service"],
                      symptom=info["symptom"])
        for kind, info in HOME_FAULTS.items()
    ]


@router.post("", response_model=SessionView, status_code=status.HTTP_201_CREATED)
async def create_session(seat: SeatRequest, user: CurrentUser, db: DbSession) -> SessionView:
    """Crea una partida y sienta al anfitrion en el puesto que pide."""
    validate_seat(seat.role, seat.domain)

    # El codigo lo arbitra el indice unico de la base, no una comprobacion
    # previa: entre el SELECT y el INSERT cabe otra partida.
    for _ in range(_CODE_ATTEMPTS):
        session = GameSession(
            join_code=generate_join_code(),
            host_user_id=user.id,
            status=SessionStatus.lobby,
            seed=random.getrandbits(31),
            scenario=seat.scenario if scenarios.get(seat.scenario or "") else None,
        )
        session.slots.append(
            SessionSlot(
                user_id=user.id,
                role=seat.role,
                domain=seat.domain,
                premises=seat.premises if seat.role == Role.consumer else None,
                ready=False,
            )
        )
        db.add(session)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            continue
        await db.refresh(session, ["slots"])
        return to_view(session)

    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="No se pudo generar un codigo libre. Intentalo de nuevo.",
    )


@router.post("/join", response_model=SessionView)
async def join_session(
    payload: JoinSessionRequest, user: CurrentUser, db: DbSession
) -> SessionView:
    validate_seat(payload.role, payload.domain)

    session = await load_by_code(db, normalize_join_code(payload.join_code))
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No hay ninguna partida con ese codigo"
        )

    async with hub.room(session.id).lock:
        await db.refresh(session, ["slots"])

        # Reincorporacion: si ya tenia butaca, vuelve a la suya. No se
        # comprueba capacidad ni estado, porque no esta ocupando nada nuevo.
        existing = next((s for s in session.slots if s.user_id == user.id), None)
        if existing is not None:
            return to_view(session)

        # Un puesto de la cadena industrial solo entra antes de empezar: no
        # se sienta uno en la silla del operario de gas a mitad de turno.
        #
        # Un usuario del servicio, si. Una acometida nueva se conecta cuando
        # se conecta, y toda la maquinaria de descubrimiento —el anuncio, el
        # enrutado, el alta— existe precisamente porque llega sin avisar. Que
        # solo se pudiera entrar en la sala de espera dejaria ese trabajo sin
        # ocasion de hacerse.
        late = payload.role == Role.consumer
        if session.status != SessionStatus.lobby and not late:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="La partida ya ha empezado y no admite jugadores nuevos",
            )
        if session.status in (SessionStatus.ended,):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="La partida ya termino"
            )
        if late:
            if consumers_in(session) >= MAX_CONSUMERS:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"El barrio esta lleno: {MAX_CONSUMERS} acometidas",
                )
        elif industrial_seats(session) >= MAX_PLAYERS:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="La partida esta completa"
            )
        if seat_taken(session, payload.role, payload.domain):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="Ese puesto ya esta ocupado"
            )

        slot = SessionSlot(
            user_id=user.id,
            role=payload.role,
            domain=payload.domain,
            premises=payload.premises if late else None,
            # Quien llega con la partida en marcha no tiene a quien hacer
            # esperar: se da por listo. Pedirle que confirme seria pedirselo
            # a nadie.
            ready=session.status != SessionStatus.lobby,
        )
        session.slots.append(slot)
        await db.commit()
        await db.refresh(session, ["slots"])

        # Alta en caliente: la partida ya corre y hay que dar de entrada su
        # medidor ahora, no en el proximo arranque. Se anuncia como todos los
        # demas —sin enrutar y sin autorizar— y a partir de aqui el trabajo
        # es de otros dos puestos.
        room = hub.room(session.id)
        if late and room.ami is not None:
            meter = room.ami.enrol(
                name=user.display_name,
                premises=(slot.premises or Premises.vivienda).value,
                slot_id=slot.id,
            )
            _index_field_slots(session)
            await _record_and_broadcast(
                session.id,
                category="session",
                severity="info",
                text=(
                    f"Acometida nueva: {user.display_name} · NIU {meter.niu} · "
                    f"{PREMISES[meter.home.premises].label}. Se anuncia en "
                    f"{room.ami.discovery_topic} y espera enrutado."
                ),
            )
            await _push_barrio(session.id)

    await hub.broadcast(
        session.id,
        SessionNoticeMessage(text=f"{user.display_name} se une a la partida", level="ok"),
    )
    await broadcast_state(db, session)
    return to_view(session)


@router.get("/{code}", response_model=SessionView)
async def get_session(code: str, user: CurrentUser, db: DbSession) -> SessionView:
    session = await _require_membership(db, code, user)
    return to_view(session)


@router.get("/{code}/debrief", response_model=DebriefView)
async def debrief(code: str, user: CurrentUser, db: DbSession) -> DebriefView:
    """
    El registro de la partida: sucesos y mandos, ordenados por tick.

    Incluye los mandos **rechazados** a proposito: la pregunta mas frecuente
    de un debriefing es por que no entro una orden.
    """
    session = await _require_membership(db, code, user, allow_ended=True)

    events = (
        await db.scalars(
            select(SessionEvent)
            .where(SessionEvent.session_id == session.id)
            .order_by(SessionEvent.tick, SessionEvent.at)
        )
    ).all()
    commands = (
        await db.scalars(
            select(SessionCommandLog)
            .where(SessionCommandLog.session_id == session.id)
            .order_by(SessionCommandLog.tick, SessionCommandLog.at)
        )
    ).all()

    return DebriefView(
        session_id=session.id,
        join_code=session.join_code or "",
        scenario=session.scenario,
        seed=session.seed,
        status=session.status,
        started_at=as_utc(session.started_at).isoformat() if session.started_at else None,
        ended_at=as_utc(session.ended_at).isoformat() if session.ended_at else None,
        events=[
            EventRecord(
                id=e.id,
                at=as_utc(e.at).isoformat(),
                category=e.category,
                severity=e.severity,
                text=e.text,
                domain=e.domain,
            )
            for e in events
        ],
        commands=[
            CommandLogEntry(
                id=c.id, tick=c.tick, at=as_utc(c.at).isoformat(), kind=c.kind,
                domain=c.domain, actuator=c.actuator, value=c.value,
                accepted=c.accepted, reason=c.reason,
            )
            for c in commands
        ],
    )


@router.post("/{code}/ticket", response_model=WsTicketResponse)
async def session_ticket(code: str, user: CurrentUser, db: DbSession) -> WsTicketResponse:
    """Emite el vale de admision al canal de esta partida."""
    session = await _require_membership(db, code, user)
    raw, ttl = tickets.issue(user.id, session_id=session.id)
    return WsTicketResponse(ticket=raw, expires_in=ttl)


async def _require_membership(
    db: AsyncSession, code: str, user: User, allow_ended: bool = False
) -> GameSession:
    session = await load_by_code(db, normalize_join_code(code))
    if session is None and allow_ended:
        # Al terminar se libera el codigo, pero el debriefing tiene que
        # seguir siendo accesible: se busca la partida por las butacas del
        # propio usuario en vez de por un codigo que ya no existe.
        session = await db.scalar(
            select(GameSession)
            .join(SessionSlot, SessionSlot.session_id == GameSession.id)
            .where(SessionSlot.user_id == user.id, GameSession.status == SessionStatus.ended)
            .order_by(GameSession.ended_at.desc())
            .limit(1)
        )
        if session is not None:
            return session
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No hay ninguna partida con ese codigo"
        )
    if not any(slot.user_id == user.id for slot in session.slots):
        # 404 y no 403: quien no juega esta partida no tiene por que
        # enterarse de que existe.
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No hay ninguna partida con ese codigo"
        )
    return session


# --------------------------------------------------------------------------
# Canal de la partida
# --------------------------------------------------------------------------


async def authenticate_socket(
    websocket: WebSocket, ticket: str | None, session_id: str | None = None
) -> str | None:
    """
    Resuelve el usuario de un WebSocket a partir del vale.

    Devuelve el id de usuario, o None tras cerrar la conexion. Un vale de
    otra partida no sirve para esta: eso es lo que impide que un jugador
    escuche una sala en la que no esta sentado.
    """
    redeemed = tickets.redeem(ticket)
    if redeemed is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Vale invalido")
        return None
    if session_id is not None and redeemed.session_id != session_id:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Vale de otra partida")
        return None
    return redeemed.user_id


@router.websocket("/{code}/ws")
async def session_socket(
    websocket: WebSocket, code: str, ticket: Annotated[str | None, Query()] = None
) -> None:
    normalized = normalize_join_code(code)

    async with SessionFactory() as db:
        session = await load_by_code(db, normalized)
        if session is None:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Partida inexistente")
            return

        user_id = await authenticate_socket(websocket, ticket, session_id=session.id)
        if user_id is None:
            return

        slot = next((s for s in session.slots if s.user_id == user_id), None)
        if slot is None:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Sin butaca")
            return

        await websocket.accept()
        session_id, slot_id = session.id, slot.id
        hub.attach(session_id, websocket, slot_id)

        slot.connected = True
        slot.last_seen_at = utcnow()
        await db.commit()

        await hub.broadcast(
            session_id,
            SessionNoticeMessage(text=f"{slot.user.display_name} esta en linea", level="ok"),
        )
        await broadcast_state(db, session)

        # Un puesto del centro de control que acaba de entrar no puede
        # esperar al siguiente tick: si su dominio no tiene campo detras,
        # ese tick no llega nunca. Se le manda su vista de inmediato.
        if slot.role == Role.control_center and slot.domain is not None:
            await _push_control(session_id, slot.domain)

        # Y lo mismo con el barrio: quien entra tiene que ver su acometida —o
        # la cola de altas, o el balance— sin esperar al latido.
        if slot.role == Role.consumer:
            await _push_home(session_id, slot.id)
        elif slot.role == Role.comms_operator:
            await _push_enrolment(session_id)
        elif slot.role == Role.control_center:
            await _push_ami(session_id)

    try:
        while True:
            raw = await websocket.receive_text()
            async with SessionFactory() as db:
                await _handle(db, websocket, session_id, slot_id, raw)
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        hub.detach(session_id, websocket)
        async with SessionFactory() as db:
            slot = await db.get(SessionSlot, slot_id)
            if slot is not None:
                # La butaca NO se libera: sigue siendo suya para cuando vuelva.
                slot.connected = False
                slot.last_seen_at = utcnow()
                await db.commit()

                session = await load_session(db, session_id)
                if session is not None:
                    await hub.broadcast(
                        session_id,
                        SessionNoticeMessage(
                            text=f"{slot.user.display_name} ha perdido la conexion", level="warn"
                        ),
                    )
                    await broadcast_state(db, session)


def _parse(raw: str) -> SessionClientCommand | SessionErrorMessage:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return SessionErrorMessage(message="JSON invalido")
    if not isinstance(payload, dict):
        return SessionErrorMessage(message="Se esperaba un objeto JSON")

    try:
        return COMMAND_ADAPTER.validate_python(payload)
    except ValidationError as exc:
        action = payload.get("action")
        tag_errors = {"union_tag_invalid", "union_tag_not_found"}
        if any(err["type"] in tag_errors for err in exc.errors()):
            return SessionErrorMessage(message=f"Accion desconocida: {action}")
        detail = "; ".join(
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors()
        )
        return SessionErrorMessage(message=f"Mando invalido ({action}) — {detail}")


async def _handle(
    db: AsyncSession, websocket: WebSocket, session_id: str, slot_id: str, raw: str
) -> None:
    command = _parse(raw)
    if isinstance(command, SessionErrorMessage):
        await hub.send(websocket, command)
        return

    session = await load_session(db, session_id)
    slot = await db.get(SessionSlot, slot_id)
    if session is None or slot is None:
        return

    is_host = slot.user_id == session.host_user_id

    async def deny(message: str) -> None:
        await hub.send(websocket, SessionErrorMessage(message=message))

    async with hub.room(session_id).lock:
        await db.refresh(session, ["slots"])

        # --- Mandos de cualquier jugador ---------------------------------
        if isinstance(command, SessionChatCommand):
            await hub.broadcast(
                session_id,
                SessionChatMessage(
                    slot_id=slot.id,
                    display_name=slot.user.display_name,
                    text=command.text,
                    at=datetime.now(timezone.utc).isoformat(),
                ),
            )
            return

        if isinstance(command, SetReadyCommand):
            slot.ready = command.ready
            await db.commit()
            await broadcast_state(db, session)
            return

        if isinstance(command, ActuateCommand):
            if session.status != SessionStatus.running:
                await deny("La planta solo responde con la partida en marcha")
                return

            domain = hub.room(session_id).field_domain_of(slot.id)
            if domain is None:
                await deny("Tu puesto no opera ningun proceso")
                return

            engine = engines.get(session_id)
            if engine is None:
                await deny("La simulacion no esta activa")
                return

            # El dominio sale de la butaca, no del mensaje: aunque alguien
            # trucase el cliente, solo puede accionar su propia planta.
            error = engine.actuate(domain, command.actuator, command.value)
            await _log_command(
                session_id, "field", slot.id, domain, command.actuator,
                command.value, accepted=error is None, reason=error,
            )
            if error:
                await deny(error)
                return

            # Confirmacion inmediata: el siguiente frame llega en 200 ms,
            # pero el mando se acusa ya para que el panel no parezca muerto.
            if frame := engine.frame(domain):
                await hub.send_to_slot(session_id, slot.id, frame)
            return

        if isinstance(command, (SelectProtocolCommand, ConfigureLinkCommand, LinkActionCommand)):
            room = hub.room(session_id)
            if room.comms_slot != slot.id:
                await deny("Solo el puesto de comunicaciones opera los enlaces")
                return
            if not isinstance(room.link, BaseLink):
                await deny("Esta partida no tiene enlace configurable")
                return

            if isinstance(command, SelectProtocolCommand):
                if command.protocol not in PROTOCOLS:
                    await deny(f"Protocolo desconocido: {command.protocol}")
                    return
                await _swap_protocol(session_id, command.domain, command.protocol)
                await hub.broadcast(
                    session_id,
                    SessionEventMessage(
                        event=event(
                            category="link", severity="info",
                            text=(
                                f"{slot.user.display_name} cambia el enlace a "
                                f"{PROTOCOLS[command.protocol].name}"
                            ),
                            domain=command.domain,
                        )
                    ),
                )

            elif isinstance(command, ConfigureLinkCommand):
                # Se acepta tal cual. Una direccion equivocada NO da error:
                # los datos van a donde diga, que puede ser ningun sitio o el
                # punto de al lado. Ese es el trabajo del puesto.
                room.link.apply(command.domain, command.settings, command.bindings)
                changed = ", ".join(f"{k}={v}" for k, v in sorted(command.settings.items()) if v)
                await hub.broadcast(
                    session_id,
                    SessionEventMessage(
                        event=event(
                            category="link", severity="info",
                            text=(
                                f"{slot.user.display_name} reconfigura {room.link.name} "
                                f"en {command.domain.value}"
                                + (f": {changed}" if changed else "")
                            ),
                            domain=command.domain,
                        )
                    ),
                )

            else:
                room.link.suspended = command.operation == "disconnect"
                if room.link.suspended:
                    for domain in list(room.link.domains):
                        room.link.cut(domain)
                await hub.broadcast(
                    session_id,
                    SessionEventMessage(
                        event=event(
                            category="link",
                            severity="warn" if room.link.suspended else "info",
                            text=(
                                f"{slot.user.display_name} "
                                + ("corta" if room.link.suspended else "restablece")
                                + f" el enlace de {command.domain.value}"
                            ),
                            domain=command.domain,
                        )
                    ),
                )

            await _push_comms(session_id, command.domain)
            return

        if isinstance(command, SupervisoryCommand):
            room = hub.room(session_id)
            # Manda quien supervisa ese dominio. El campo acciona lo suyo
            # desde su panel; esto es la via de vuelta del centro.
            if room.control_slots.get(command.domain) != slot.id:
                await deny("Solo el centro de control de ese dominio emite mandos")
                return

            engine = engines.get(session_id)
            factory = MODELS.get(command.domain)
            if engine is None or factory is None:
                await deny("Ese proceso no esta en marcha")
                return

            spec = next(
                (a for a in factory().actuators if a.key == command.actuator), None
            )
            if spec is None:
                await deny(f"Ese proceso no tiene el mando «{command.actuator}»")
                return

            # El mando recorre el MISMO enlace que los datos, en sentido
            # contrario y con el direccionamiento de mando del protocolo.
            outcome, detail = await room.link.command(command.domain, spec.tag, command.value)

            if outcome == "delivered":
                if error := engine.actuate(command.domain, command.actuator, command.value):
                    outcome, detail = "rejected", error

            await _log_command(
                session_id, "supervisory", slot.id, command.domain, command.actuator,
                command.value, accepted=outcome == "delivered",
                reason=None if outcome == "delivered" else detail,
            )

            result = CommandResult(
                outcome=CommandOutcome(outcome),
                domain=command.domain,
                actuator=command.actuator,
                tag=spec.tag,
                value=command.value,
                protocol=getattr(room.link, "key", "direct"),
                detail=detail,
                at=datetime.now(timezone.utc).isoformat(),
            )
            # Al centro SIEMPRE se le responde, salga bien o mal. Un mando
            # que se pierde en silencio deja a alguien creyendo que el equipo
            # esta en un estado en el que no esta.
            await hub.send_to_slot(session_id, slot.id, CommandResultMessage(result=result))

            if outcome == "delivered":
                # El campo se entera de que le han movido algo desde fuera.
                if field_slot := room.field_slots.get(command.domain):
                    if frame := engine.frame(command.domain):
                        await hub.send_to_slot(session_id, field_slot, frame)

            await hub.broadcast(
                session_id,
                SessionEventMessage(
                    event=event(
                        category="command",
                        severity="info" if outcome == "delivered" else "alert",
                        text=(
                            f"{slot.user.display_name} manda {spec.tag} = {command.value:g} "
                            f"— {detail}"
                        ),
                        domain=command.domain,
                    )
                ),
            )
            await _push_comms(session_id, command.domain)
            return

        if isinstance(command, (InjectFaultCommand, ClearFaultCommand)):
            # Capacidad de instructor: la tiene el anfitrion, no es un cuarto
            # puesto. Quien monta el ejercicio es quien lo altera.
            if not is_host:
                await deny("Solo el anfitrion inyecta averias")
                return

            engine = engines.get(session_id)
            if engine is None:
                await deny("La simulacion no esta activa")
                return

            if isinstance(command, InjectFaultCommand):
                if command.kind not in FAULT_CATALOGUE:
                    await deny(f"Averia desconocida: {command.kind}")
                    return

                if command.kind.startswith("link_"):
                    _apply_link_fault(session_id, command.kind, command.magnitude)
                elif error := engine.inject(
                    command.domain,
                    Fault(
                        kind=command.kind,  # type: ignore[arg-type]
                        target=command.target,
                        magnitude=command.magnitude,
                    ),
                ):
                    await deny(error)
                    return

                entry = FAULT_CATALOGUE[command.kind]
                await _record_and_broadcast(
                    session_id,
                    category="fault",
                    severity="alert",
                    # Igual que las del guion: se anuncia el sintoma, no el
                    # origen. Nadie debe poder distinguirlas.
                    text=f"{entry['name']}"
                    + (f" en {command.target}" if command.target else "")
                    + f" · {command.domain.value}",
                    domain=command.domain,
                )
            else:
                if command.kind.startswith("link_"):
                    room = hub.room(session_id)
                    room.link.suspended = False
                    room.link_latency_until = 0.0
                else:
                    engine.clear_fault(command.domain, command.kind, command.target)
                await _record_and_broadcast(
                    session_id,
                    category="fault",
                    severity="info",
                    text=f"Averia retirada: {command.kind}"
                    + (f" en {command.target}" if command.target else ""),
                    domain=command.domain,
                )

            await _push_comms(session_id, command.domain)
            return

        if isinstance(command, AckAlarmCommand):
            # Solo reconoce quien supervisa ese dominio: reconocer es
            # hacerse responsable, y eso tiene dueno.
            if hub.room(session_id).control_slots.get(command.domain) != slot.id:
                await deny("Solo el centro de control de ese dominio reconoce sus alarmas")
                return

            who = slot.user.display_name
            if not hub.room(session_id).alarms.acknowledge(
                command.domain, command.alarm, who, datetime.now(timezone.utc)
            ):
                await deny("Esa alarma no esta pendiente de reconocer")
                return

            await hub.broadcast(
                session_id,
                SessionEventMessage(
                    event=event(
                        category="alarm",
                        severity="info",
                        text=f"{who} reconoce «{command.alarm}»",
                        domain=command.domain,
                    )
                ),
            )
            await _push_control(session_id, command.domain)
            return

        if isinstance(command, RetuneAlarmCommand):
            # Reajustar un limite es maniobra de sala, no de campo: lo hace
            # quien supervisa ese dominio y queda anotado con nombre, que es
            # como se hace en una sala de verdad. Nadie afloja una alarma en
            # secreto.
            if hub.room(session_id).control_slots.get(command.domain) != slot.id:
                await deny("Solo el centro de control de ese dominio ajusta sus alarmas")
                return

            engine = engines.get(session_id)
            if engine is None:
                await deny("La simulacion no esta activa")
                return

            before = engine.alarm_specs(command.domain) or ()
            previous = next((a for a in before if a.key == command.alarm), None)

            if error := engine.retune(command.domain, command.alarm, command.setpoint):
                await _log_command(
                    session_id, "supervisory", slot.id, command.domain,
                    f"alarm:{command.alarm}", command.setpoint or 0.0,
                    accepted=False, reason=error,
                )
                await deny(error)
                return

            after = engine.alarm_specs(command.domain) or ()
            tuned = next((a for a in after if a.key == command.alarm), None)
            await _log_command(
                session_id, "supervisory", slot.id, command.domain,
                f"alarm:{command.alarm}", tuned.setpoint if tuned else 0.0,
                accepted=True, reason=None,
            )

            who = slot.user.display_name
            movement = (
                f"{previous.setpoint:g} → {tuned.setpoint:g}"
                if previous is not None and tuned is not None
                else ""
            )
            await _record_and_broadcast(
                session_id,
                category="alarm",
                # Aviso, no informacion: mover un limite cambia cuando avisa
                # la planta, y el resto del turno tiene que enterarse.
                severity="warn",
                text=(
                    f"{who} "
                    + ("repone el limite de fabrica de " if command.setpoint is None
                       else "reajusta el limite de ")
                    + f"{tuned.tag if tuned else command.alarm}"
                    + (f" · {tuned.label}" if tuned else "")
                    + (f" ({movement})" if movement else "")
                ),
                domain=command.domain,
            )

            # Las dos pantallas: la sala ve su lista y el campo, la suya.
            await _push_control(session_id, command.domain)
            if field_slot := hub.room(session_id).field_slots.get(command.domain):
                if frame := engine.frame(command.domain):
                    await hub.send_to_slot(session_id, field_slot, frame)
            return

        # --- El barrio ----------------------------------------------------

        if isinstance(command, SetApplianceCommand):
            room = hub.room(session_id)
            ami = room.ami
            if ami is None:
                await deny("El barrio todavia no esta en marcha")
                return
            meter = ami.by_slot(slot.id)
            if meter is None:
                await deny("Tu puesto no tiene acometida")
                return
            if session.status != SessionStatus.running:
                await deny("Con la partida parada no se enciende nada")
                return

            if error := meter.home.switch(command.appliance, command.on):
                await deny(error)
                return

            # A la cinta, no a la pantalla de todos: que una casa encienda la
            # ducha no es un suceso de la partida. Lo que si lo es —la punta
            # de las seis— sale solo, sumando. Y en la cinta importa: al
            # repasar, la punta que disparo la 51 tiene nombres.
            await _log_command(
                session_id, "home", slot.id, None,
                f"{meter.niu}:{command.appliance}", 1.0 if command.on else 0.0,
                accepted=True, reason=None,
            )
            await _push_home(session_id, slot.id)
            await _push_ami(session_id)
            return

        if isinstance(command, RouteMeterCommand):
            room = hub.room(session_id)
            if room.comms_slot != slot.id:
                await deny("Solo el puesto de comunicaciones enruta medidores")
                return
            ami = room.ami
            if ami is None:
                await deny("El barrio todavia no esta en marcha")
                return

            meter = ami.meters.get(command.niu)
            if error := ami.route(command.niu):
                await _log_command(
                    session_id, "comms", slot.id, None, f"route:{command.niu}", 0.0,
                    accepted=False, reason=error,
                )
                await deny(error)
                return

            await _log_command(
                session_id, "comms", slot.id, None, f"route:{command.niu}", 1.0,
                accepted=True, reason=None,
            )
            await _record_and_broadcast(
                session_id,
                category="link",
                severity="info",
                text=(
                    f"{slot.user.display_name} enruta el NIU {command.niu}"
                    + (f" · {meter.home.name}" if meter else "")
                    + " hacia la cabecera de medida"
                ),
            )
            await _push_barrio(session_id)
            return

        if isinstance(command, AuthorizeMeterCommand):
            room = hub.room(session_id)
            if slot.id not in set(room.control_slots.values()):
                await deny("El alta de un medidor la resuelve el centro de control")
                return
            ami = room.ami
            if ami is None:
                await deny("El barrio todavia no esta en marcha")
                return

            meter = ami.meters.get(command.niu)
            if error := ami.decide(command.niu, command.allow, slot.user.display_name):
                await _log_command(
                    session_id, "supervisory", slot.id, None,
                    f"alta:{command.niu}", 1.0 if command.allow else 0.0,
                    accepted=False, reason=error,
                )
                await deny(error)
                return

            await _log_command(
                session_id, "supervisory", slot.id, None,
                f"alta:{command.niu}", 1.0 if command.allow else 0.0,
                accepted=True, reason=None,
            )
            await _record_and_broadcast(
                session_id,
                category="session",
                # Rechazar es un aviso, no una informacion: deja consumo sin
                # medir, y el resto del turno tiene que enterarse de que ese
                # hueco lo abrio alguien a proposito.
                severity="info" if command.allow else "warn",
                text=(
                    f"{slot.user.display_name} "
                    + ("autoriza" if command.allow else "rechaza")
                    + f" el alta del NIU {command.niu}"
                    + (f" · {meter.home.name}" if meter else "")
                    + ("" if command.allow else ". Sigue consumiendo sin medida.")
                ),
            )
            await _push_barrio(session_id)
            return

        if isinstance(command, AddBotCommand):
            if not is_host:
                await deny("Solo el anfitrion mete usuarios en el barrio")
                return
            ami = hub.room(session_id).ami
            if ami is None:
                await deny("El barrio todavia no esta en marcha")
                return
            if len(ami.meters) + command.count > MAX_CONSUMERS + 12:
                await deny("El barrio esta lleno")
                return

            nuevos = [ami.add_bot(command.premises.value) for _ in range(command.count)]
            await _record_and_broadcast(
                session_id,
                category="session",
                severity="info",
                text=(
                    "Acometidas nuevas en el barrio: "
                    + ", ".join(f"{m.home.name} (NIU {m.niu})" for m in nuevos)
                    + ". Se anuncian sin enrutar."
                ),
            )
            await _push_barrio(session_id)
            return

        if isinstance(command, HomeFaultCommand):
            if not is_host:
                await deny("Solo el instructor averia una acometida")
                return
            ami = hub.room(session_id).ami
            if ami is None:
                await deny("El barrio todavia no esta en marcha")
                return
            meter = ami.meters.get(command.niu)
            if meter is None:
                await deny(f"No hay ningun medidor con NIU {command.niu}")
                return
            if command.kind not in HOME_FAULTS:
                await deny(f"Averia de acometida desconocida: {command.kind}")
                return

            if command.on:
                meter.home.faults[command.kind] = command.magnitude or _HOME_FAULT_DEFAULT[
                    command.kind
                ]
            else:
                meter.home.faults.pop(command.kind, None)

            await _log_command(
                session_id, "fault", slot.id, None,
                f"{command.niu}:{command.kind}", command.magnitude,
                accepted=True, reason=None,
            )
            # El texto no dice de que acometida se trata cuando la averia se
            # pone: si lo dijera, no habria nada que investigar. Al quitarla
            # si, que es cuando el ejercicio ya se cerro.
            await _record_and_broadcast(
                session_id,
                category="fault",
                severity="warn" if command.on else "info",
                text=(
                    "Algo cambia en una acometida del barrio"
                    if command.on
                    else f"Se normaliza la acometida de {meter.home.name} (NIU {meter.niu})"
                ),
            )
            await _push_barrio(session_id)
            return

        if isinstance(command, SetSeatCommand):
            if not session.is_open:
                await deny("Los puestos solo se cambian en la sala de espera")
                return
            try:
                validate_seat(command.role, command.domain)
            except HTTPException as exc:
                await deny(str(exc.detail))
                return
            if seat_taken(session, command.role, command.domain, exclude_slot_id=slot.id):
                await deny("Ese puesto ya esta ocupado")
                return

            slot.role = command.role
            slot.domain = command.domain
            slot.premises = (
                (command.premises or Premises.vivienda)
                if command.role == Role.consumer
                else None
            )
            # Cambiar de puesto invalida la preparacion: hay que volver a
            # confirmar desde el sitio nuevo.
            slot.ready = False
            await db.commit()
            await broadcast_state(db, session)
            return

        if command.action == "leave":
            await _leave(db, session, slot)
            await websocket.close()
            return

        # --- Mandos reservados al anfitrion -------------------------------
        if not is_host:
            await deny("Solo el anfitrion controla el estado de la partida")
            return

        if command.action == "start":
            if session.status != SessionStatus.lobby:
                await deny("La partida ya ha empezado")
                return
            if not session.slots:
                await deny("No hay nadie en la partida")
                return
            pending = [s.user.display_name for s in session.slots if not s.ready]
            if pending:
                await deny(f"Faltan por confirmar: {', '.join(pending)}")
                return

            session.status = SessionStatus.running
            session.started_at = utcnow()
            await db.commit()
            await broadcast_state(db, session)
            await _start_engine(session)

            running = ", ".join(sorted(d.value for d in hub.room(session_id).field_slots))
            await hub.broadcast(
                session_id,
                SessionNoticeMessage(
                    text=f"La partida ha comenzado — procesos en marcha: {running or 'ninguno'}",
                    level="ok",
                ),
            )
            return

        if command.action == "pause":
            if session.status != SessionStatus.running:
                await deny("Solo se puede pausar una partida en marcha")
                return
            session.status = SessionStatus.paused
            await db.commit()
            # El tiempo del modelo se detiene: al reanudar no hay que
            # recuperar la pausa entera de golpe.
            engines.pause(session_id)
            await hub.broadcast(
                session_id, SessionNoticeMessage(text="Partida en pausa", level="warn")
            )
            await broadcast_state(db, session)
            return

        if command.action == "resume":
            if session.status != SessionStatus.paused:
                await deny("La partida no esta en pausa")
                return
            session.status = SessionStatus.running
            await db.commit()
            engines.resume(session_id)
            await hub.broadcast(
                session_id, SessionNoticeMessage(text="Partida reanudada", level="ok")
            )
            await broadcast_state(db, session)
            return

        if command.action == "end":
            await _end(db, session, reason="El anfitrion ha terminado la partida")
            return


async def _leave(db: AsyncSession, session: GameSession, slot: SessionSlot) -> None:
    """
    Salida voluntaria.

    En la sala de espera libera la butaca de verdad. Con la partida en
    marcha solo desconecta: la butaca se guarda, porque quien se va a mitad
    de un turno casi siempre vuelve.
    """
    name = slot.user.display_name
    was_host = slot.user_id == session.host_user_id

    # Quien se va deja la casa donde estaba. El medidor no se retira: pasa a
    # rutina de automata y sigue consumiendo y publicando, porque una
    # acometida no desaparece porque su dueno cierre el navegador. Retirarla
    # cuadraria el balance de golpe y por el motivo equivocado.
    ami = hub.room(session.id).ami
    if ami is not None and (meter := ami.by_slot(slot.id)) is not None:
        meter.slot_id = None
        meter.home.is_bot = True

    if not session.is_open:
        slot.connected = False
        slot.last_seen_at = utcnow()
        await db.commit()
        await broadcast_state(db, session)
        return

    await db.delete(slot)
    await db.commit()
    await db.refresh(session, ["slots"])

    if not session.slots:
        await _end(db, session, reason="No queda nadie en la partida")
        return

    if was_host:
        # El mando pasa a quien lleva mas tiempo dentro. Sin esto, una
        # partida sin anfitrion no se podria ni empezar ni cerrar.
        heir = min(session.slots, key=lambda s: s.joined_at)
        session.host_user_id = heir.user_id
        await db.commit()
        await hub.broadcast(
            session.id,
            SessionNoticeMessage(
                text=f"{name} deja la partida; {heir.user.display_name} pasa a ser anfitrion",
                level="warn",
            ),
        )
    else:
        await hub.broadcast(
            session.id, SessionNoticeMessage(text=f"{name} deja la partida", level="warn")
        )

    await broadcast_state(db, session)


async def _end(db: AsyncSession, session: GameSession, reason: str) -> None:
    # Primero se para el motor: si no, seguiria emitiendo hacia sockets que
    # estan a punto de cerrarse. Y con el, el enlace: sus conexiones al
    # broker son reales y hay que cerrarlas.
    await engines.stop(session.id)
    room = hub.room(session.id)
    if isinstance(room.link, BaseLink):
        await room.link.stop()

    session.status = SessionStatus.ended
    session.ended_at = utcnow()
    # Se libera el codigo: solo las partidas vivas ocupan uno.
    session.join_code = None
    await db.commit()

    await hub.broadcast(session.id, SessionClosedMessage(reason=reason))
    await hub.disconnect_all(session.id)


# --------------------------------------------------------------------------
# Vale para el canal de telemetria
# --------------------------------------------------------------------------

ws_router = APIRouter(prefix="/api", tags=["sessions"])


@ws_router.post("/ws-ticket", response_model=WsTicketResponse)
async def general_ticket(user: CurrentUser) -> WsTicketResponse:
    """
    Vale para /ws/sensors.

    Va ligado al usuario pero todavia no a una partida, porque la
    simulacion sigue siendo unica y global. En la Fase 3, cuando cada
    partida tenga la suya, este vale pasara a estar acotado como el de la
    sala.
    """
    raw, ttl = tickets.issue(user.id)
    return WsTicketResponse(ticket=raw, expires_in=ttl)


def resolve_ws_user(token: str | None, ticket: str | None) -> str | None:
    """
    Admision a /ws/sensors: por vale, o por token de acceso.

    El token se admite para que las herramientas de linea de comandos y las
    pruebas no tengan que encadenar dos peticiones. El navegador usa el
    vale, que es el camino que no deja credenciales en los registros.
    """
    redeemed = tickets.redeem(ticket)
    if redeemed is not None:
        return redeemed.user_id

    if token:
        claims = decode_access_token(token)
        if claims is not None:
            user_id: Any = claims.get("sub")
            return str(user_id) if user_id else None
    return None
