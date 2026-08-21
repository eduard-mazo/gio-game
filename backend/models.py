"""
Modelo de datos duradero.

Dos tablas en esta fase: quien eres y como sigues siendo tu tras recargar.

El rol y el dominio NO son atributos de la persona sino de la butaca que
ocupa en una partida: el mismo usuario opera comunicaciones el martes y
campo el jueves. Aqui se guardan solo como *preferencia*, para preseleccionar
en la sala de espera; la asignacion con autoridad vivira en `session_slot`
cuando llegue la Fase 2.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    Enum,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# Los enumerados viven en el contrato: asi la lista de roles y dominios se
# define una sola vez y llega tambien a los tipos del frontend.
from contracts import Domain, Premises, Role, SessionStatus


def _uuid() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(value: datetime) -> datetime:
    """
    Normaliza una marca de tiempo leida de la base de datos.

    Con `timestamptz` de PostgreSQL las fechas ya vuelven con zona horaria,
    asi que esto es una red de seguridad: cubre los objetos que aun no han
    pasado por la base (recien construidos en memoria, antes del commit),
    donde el valor es el que puso Python y puede ser ingenuo. Comparar una
    fecha ingenua con una consciente revienta con TypeError, y lo haria
    justo al validar la caducidad de un token.
    """
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)

    # El correo se normaliza a minusculas antes de guardarlo, para que el
    # indice unico impida registrar 'Ana@x.com' y 'ana@x.com' por separado.
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(40))
    password_hash: Mapped[str] = mapped_column(String(255))

    preferred_role: Mapped[Role | None] = mapped_column(Enum(Role), default=None)
    preferred_domain: Mapped[Domain | None] = mapped_column(Enum(Domain), default=None)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # Baja logica: borrar la fila dejaria huerfanos los registros de partidas.
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    refresh_tokens: Mapped[list[RefreshToken]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )

    @property
    def is_active(self) -> bool:
        return self.disabled_at is None


class RefreshToken(Base):
    """
    Un token de refresco emitido.

    Nunca se guarda el token en claro, solo su SHA-256: si alguien se lleva
    la base de datos, no se lleva sesiones utilizables. SHA-256 basta aqui
    (a diferencia de las contrasenas) porque el token son 32 bytes
    aleatorios: no hay nada que adivinar por fuerza bruta.

    `family_id` encadena las rotaciones sucesivas de una misma sesion. Es lo
    que permite detectar la reutilizacion: si aparece un token ya gastado,
    es que alguien tiene una copia, y se revoca la familia entera.
    """

    __tablename__ = "refresh_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)

    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    family_id: Mapped[str] = mapped_column(String(36), index=True)

    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Sello de rotacion: en cuanto se canjea deja de ser valido para siempre.
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    user: Mapped[User] = relationship(back_populates="refresh_tokens")

    def is_usable(self, now: datetime) -> bool:
        return (
            self.used_at is None
            and self.revoked_at is None
            and as_utc(self.expires_at) > now
        )


class GameSession(Base):
    """
    Una partida.

    `join_code` se libera al terminar (pasa a NULL) para que el espacio de
    codigos cortos no se agote con partidas muertas: solo las vivas ocupan
    uno, y en cualquier momento hay un punado.
    """

    __tablename__ = "game_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    join_code: Mapped[str | None] = mapped_column(String(8), unique=True, index=True, default=None)

    host_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[SessionStatus] = mapped_column(
        Enum(SessionStatus), default=SessionStatus.lobby
    )

    # Semilla de la simulacion. Todavia no la usa nadie: se guarda desde ya
    # porque sin ella no habra forma de reproducir una partida, y anadirla
    # despues dejaria las anteriores irrepetibles.
    seed: Mapped[int] = mapped_column(Integer)
    # Escenario cargado, si lo hay. Se guarda la clave y no el contenido: el
    # fichero es la fuente y puede reescribirse sin migrar nada.
    scenario: Mapped[str | None] = mapped_column(String(60), default=None)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    slots: Mapped[list[SessionSlot]] = relationship(
        back_populates="session", cascade="all, delete-orphan", lazy="selectin"
    )

    @property
    def is_open(self) -> bool:
        """Admite cambios de butaca. Solo en la sala de espera."""
        return self.status == SessionStatus.lobby


class SessionSlot(Base):
    """
    La butaca de un jugador dentro de una partida.

    Es la identidad que persiste: la conexion va y viene, la butaca no. Al
    reconectar se busca la butaca de ese usuario en esa partida y se vuelve
    a ella con el mismo rol, dominio y estado de preparacion.
    """

    __tablename__ = "session_slots"
    __table_args__ = (UniqueConstraint("session_id", "user_id", name="uq_slot_session_user"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("game_sessions.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)

    role: Mapped[Role] = mapped_column(Enum(Role))
    domain: Mapped[Domain | None] = mapped_column(Enum(Domain), default=None)
    # Solo para el puesto de usuario: que hay detras de su acometida. Es lo
    # unico suyo que tiene que sobrevivir a una reconexion — el NIU de su
    # medidor nace y muere con la partida, como el libro de alarmas.
    premises: Mapped[Premises | None] = mapped_column(Enum(Premises), default=None)

    ready: Mapped[bool] = mapped_column(Boolean, default=False)
    connected: Mapped[bool] = mapped_column(Boolean, default=False)

    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    session: Mapped[GameSession] = relationship(back_populates="slots")
    user: Mapped[User] = relationship(lazy="joined")


class SessionEvent(Base):
    """
    Un suceso operativo de una partida.

    Es **la cinta**: append-only y ordenada por `tick`, no por reloj de
    pared. El tick es lo que permite repetir la partida y que los sucesos
    caigan donde cayeron; una marca de tiempo de pared no serviria porque el
    motor puede haberse retrasado.

    Es tambien el artefacto del debriefing, que es como se analiza un
    incidente de verdad: no por lo que uno recuerda, sino por el registro.
    """

    __tablename__ = "session_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("game_sessions.id", ondelete="CASCADE"), index=True
    )
    tick: Mapped[int] = mapped_column(Integer, index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    category: Mapped[str] = mapped_column(String(20))
    severity: Mapped[str] = mapped_column(String(10))
    text: Mapped[str] = mapped_column(String(400))
    domain: Mapped[Domain | None] = mapped_column(Enum(Domain), default=None)
    payload: Mapped[dict | None] = mapped_column(JSON, default=None)


class SessionCommandLog(Base):
    """
    Todo mando que alguien intento, aceptado o no.

    Los **rechazos tambien** se guardan: «¿por que no entro mi orden?» es la
    pregunta mas repetida de cualquier debriefing, y sin el rechazo anotado
    no hay forma de contestarla.

    Con la semilla de la partida y esta cinta se reproduce la ejecucion
    entera.
    """

    __tablename__ = "session_commands"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("game_sessions.id", ondelete="CASCADE"), index=True
    )
    tick: Mapped[int] = mapped_column(Integer, index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    # field | supervisory | fault — quien y por que camino.
    kind: Mapped[str] = mapped_column(String(20))
    slot_id: Mapped[str | None] = mapped_column(String(36), default=None)
    domain: Mapped[Domain | None] = mapped_column(Enum(Domain), default=None)
    actuator: Mapped[str] = mapped_column(String(60))
    value: Mapped[float] = mapped_column(Float)

    accepted: Mapped[bool] = mapped_column(Boolean, default=True)
    reason: Mapped[str | None] = mapped_column(String(300), default=None)


class LoginAttempt(Base):
    """
    Intentos de acceso, para frenar la fuerza bruta.

    En la base y no en memoria del proceso: el freno de la Fase 1 no
    sobrevivia a un reinicio ni se compartia entre replicas, asi que bastaba
    con esperar a un despliegue —o repartir los intentos entre dos worker—
    para saltarselo.

    Se guarda tambien el correo probado, no para castigarlo sino para poder
    contestar en el analisis a «¿alguien intento entrar en esta cuenta?».
    """

    __tablename__ = "login_attempts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    client: Mapped[str] = mapped_column(String(64), index=True)
    email: Mapped[str | None] = mapped_column(String(320), default=None)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    succeeded: Mapped[bool] = mapped_column(Boolean, default=False)


class AuditEntry(Base):
    """
    Registro de auditoria de identidad.

    Separado del registro de partidas a proposito: aquel se borra con la
    partida, este tiene que sobrevivirla. Aqui van las cosas que hay que
    poder mirar meses despues — quien entro, cuando, y sobre todo los
    intentos de reutilizacion de token, que son la senal de que alguien tiene
    una credencial que no deberia.
    """

    __tablename__ = "audit_log"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    action: Mapped[str] = mapped_column(String(40), index=True)
    user_id: Mapped[str | None] = mapped_column(String(36), index=True, default=None)
    client: Mapped[str | None] = mapped_column(String(64), default=None)
    detail: Mapped[str | None] = mapped_column(String(300), default=None)


# ---------------------------------------------------------------------------
# GIO: Gestor de Informacion Operativa
# ---------------------------------------------------------------------------
#
# El historiador. Dos tablas, que es como se monta uno de verdad:
#
#   gio_senales   el catalogo. Quien es cada punto. Cambia poco y se lee mucho.
#   gio_valores   la serie. Crece sin parar y se escribe mucho.
#
# Separarlas no es normalizacion por deporte: sin catalogo, cada fila de la
# serie tendria que repetir la etiqueta, las unidades y la jerarquia, y
# renombrar un instrumento obligaria a reescribir millones de filas. Con
# catalogo, es un UPDATE de una linea.
#
# La estructura sigue la de un historiador industrial al uso —tres niveles
# de jerarquia (B1/B2/B3) mas el elemento medido, valores con doble sello de
# tiempo— para que lo que se aprenda aqui valga delante de uno de verdad.


class GioSenal(Base):
    """
    Catalogo de senales.

    La jerarquia de tres niveles es lo que hace navegable un historiador con
    miles de puntos: se entra por instalacion, se baja a la partida y se
    llega al instrumento. `element` dice que magnitud del instrumento es.

    `activo` es una marca, no un borrado: una senal que se deja de tomar
    tiene que seguir en el catalogo o su historia se queda huerfana y las
    consultas antiguas dejan de poder rotularse.
    """

    __tablename__ = "gio_senales"

    senal_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    b1: Mapped[str] = mapped_column(String(50), index=True)
    b2: Mapped[str] = mapped_column(String(50), index=True)
    b3: Mapped[str] = mapped_column(String(50))
    element: Mapped[str] = mapped_column(String(50))
    unidades: Mapped[str] = mapped_column(String(50), default="")
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    activo: Mapped[str] = mapped_column(String(1), default="S")

    __table_args__ = (
        # La identidad de una senal es su camino completo. Sin esto, un
        # reinicio del historiador duplicaria el catalogo entero y las
        # tendencias saldrian partidas en dos series con el mismo nombre.
        UniqueConstraint("b1", "b2", "b3", "element", name="uq_gio_senal"),
    )


class GioValor(Base):
    """
    La serie temporal.

    **Dos sellos de tiempo, y no son el mismo.** `fecha` es cuando el
    proceso valia eso; `synced_at`, cuando el historiador se entero. La
    diferencia es el retraso de la ingesta, y es lo primero que hay que
    mirar cuando una tendencia tiene un hueco: sin los dos campos no se
    puede distinguir «no paso nada» de «no me llego nada».

    La tabla de origen no lleva clave primaria —es lo normal en un
    historiador, donde lo unico que se hace es insertar y leer por rango—.
    Aqui se declara la pareja natural (senal, fecha) porque el ORM necesita
    identificar la fila, y de paso impide que un reintento duplique una
    muestra. Es ademas el orden en que se consulta, asi que el indice de la
    clave es el que sirve las consultas.
    """

    __tablename__ = "gio_valores"

    senal_id: Mapped[int] = mapped_column(
        ForeignKey("gio_senales.senal_id", ondelete="CASCADE"), primary_key=True
    )
    fecha: Mapped[datetime] = mapped_column(
        # Indexada tambien por su cuenta: el purgado recorre por fecha SIN
        # senal, y el indice de la clave —que empieza por senal— no sirve.
        DateTime(timezone=True), primary_key=True, index=True
    )
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    valor: Mapped[float] = mapped_column(Float)


class GioApiEndpoint(Base):
    """
    Un punto de exposicion publicado desde GIO.

    Es una consulta guardada a la que se le ha puesto direccion y llave. Lo
    que la convierte en una API y no en un marcador es que la ventana es
    **relativa**: se guarda «los ultimos 3600 segundos», no un par de fechas
    fijas, asi que quien la llama manana recibe los datos de manana.

    El token va en claro a proposito, al contrario que una contrasena: hay
    que poder ensenarselo a quien va a consumir la API, y quien lo creo
    tiene que poder volver a leerlo. Es una credencial de lectura de datos
    de una partida de entrenamiento, revocable borrando la fila.
    """

    __tablename__ = "gio_apis"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    slug: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    nombre: Mapped[str] = mapped_column(String(120))
    descripcion: Mapped[str] = mapped_column(String(300), default="")

    senales: Mapped[list] = mapped_column(JSON, default=list)
    ventana: Mapped[int] = mapped_column(Integer, default=3600)
    agregado: Mapped[str] = mapped_column(String(10), default="raw")
    intervalo: Mapped[int] = mapped_column(Integer, default=0)
    limite: Mapped[int] = mapped_column(Integer, default=2000)
    formato: Mapped[str] = mapped_column(String(10), default="json")

    publico: Mapped[bool] = mapped_column(Boolean, default=False)
    token: Mapped[str] = mapped_column(String(64))
    activo: Mapped[bool] = mapped_column(Boolean, default=True)

    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, default=None
    )
    # Cuantas veces se ha llamado y cuando fue la ultima. Una API publicada
    # y nunca llamada es una API que sobra, y no hay forma de saberlo si no
    # se cuenta.
    peticiones: Mapped[int] = mapped_column(Integer, default=0)
    ultima: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )
