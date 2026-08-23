/* eslint-disable */
/**
 * GENERADO AUTOMATICAMENTE — NO EDITAR A MANO.
 *
 * Origen:  backend/contracts.py
 * Comando: make contracts
 *
 * `make check` falla si este fichero no coincide con los modelos de
 * Pydantic, de modo que el contrato no puede desincronizarse en silencio.
 */

/**
 * Los puestos de la cadena de valor.
 *
 * Los tres primeros son la cadena industrial: quien opera, quien
 * transporta el dato y quien supervisa. El cuarto esta al otro lado del
 * contador y es el motivo por el que existen los otros tres — sin
 * usuarios, una planta no tiene a quien servir ni de quien perder.
 */
export type Role = "process_operator" | "comms_operator" | "control_center" | "consumer";
/**
 * Los tres procesos simulados.
 */
export type Domain = "water" | "gas" | "energy";
/**
 * Ciclo de vida de una partida.
 */
export type SessionStatus = "lobby" | "running" | "paused" | "ended";
/**
 * Tipo de acometida de un usuario.
 *
 * No es decorado: de el sale el factor de coincidencia con el que el
 * consumo de una unidad se convierte en el de la acometida entera, y es
 * distinto para cada servicio.
 */
export type Premises = "vivienda" | "conjunto" | "comercio" | "industria";
export type LinkState = "established" | "degraded" | "down";
/**
 * Calidad de una lectura.
 *
 * Es la mitad del dato. Un numero sin calidad obliga a quien lo mira a
 * suponer que es bueno, y esa suposicion es exactamente la que falla
 * cuando el enlace se degrada.
 */
export type Quality = "good" | "stale" | "bad" | "not_connected" | "substituted";
/**
 * Ciclo de vida ISA-18.2.
 *
 * `rtn_unack` es el estado que la gente olvida y el que mas importa: la
 * alarma ya volvio a normal, pero nadie llego a verla. Si desapareciera
 * sola de la lista, nadie se enteraria de que llego a saltar.
 */
export type AlarmLifecycle = "norm" | "unack" | "acked" | "rtn_unack";
/**
 * Como acabo un mando supervisor.
 *
 * A diferencia de los datos, un mando **nunca falla en silencio**. Una
 * lectura que no llega se nota mirando la antiguedad; un mando que no se
 * ejecuta y nadie te lo dice es peligroso de otra manera — te quedas
 * creyendo que el interruptor esta abierto.
 */
export type CommandOutcome = "delivered" | "rejected" | "unconfirmed";
/**
 * Expediente de alta de un medidor.
 *
 * Los cuatro estados son cuatro personas. `announced` es el equipo
 * hablando solo; `pending` es comunicaciones habiendolo enrutado a la
 * cabecera; los dos ultimos son la decision del centro de control.
 *
 * `rejected` **no** corta el servicio. El predio consume igual y su
 * consumo pasa entero a perdida no tecnica: la valvula esta en la calle,
 * no en esta pantalla.
 */
export type MeterState = "announced" | "pending" | "authorized" | "rejected";

/**
 * Raiz artificial del esquema.
 *
 * No viaja por el cable: existe para que el generador de TypeScript vea
 * todo lo que cruza la frontera desde un unico punto de entrada, tanto el
 * protocolo del WebSocket como los modelos REST.
 */
export interface ApiSurface {
  server: TelemetryFrame | AckMessage | ErrorMessage | PongMessage;
  client: ToggleValveCommand | SetValveCommand | PingCommand;
  auth: AuthSurface;
  session_server:
    | SessionStateMessage
    | SessionNoticeMessage
    | SessionChatMessage
    | SessionErrorMessage
    | SessionClosedMessage
    | ProcessFrame
    | ControlFrame
    | CommsFrame
    | CommandResultMessage
    | SessionEventMessage
    | HomeFrame
    | AmiFrame
    | EnrolmentFrame;
  session_client:
    | SetReadyCommand
    | SetSeatCommand
    | StartSessionCommand
    | PauseSessionCommand
    | ResumeSessionCommand
    | EndSessionCommand
    | LeaveSessionCommand
    | SessionChatCommand
    | ActuateCommand
    | AckAlarmCommand
    | RetuneAlarmCommand
    | SelectProtocolCommand
    | ConfigureLinkCommand
    | LinkActionCommand
    | SupervisoryCommand
    | InjectFaultCommand
    | ClearFaultCommand
    | SetApplianceCommand
    | RouteMeterCommand
    | AuthorizeMeterCommand
    | AddBotCommand
    | HomeFaultCommand;
  sessions: SessionSurface;
  gio: GioSurface;
}
/**
 * Frame periodico de telemetria. Se emite cada TICK_SECONDS.
 */
export interface TelemetryFrame {
  type: "telemetry";
  /**
   * Numero de ciclo de simulacion
   */
  cycle: number;
  /**
   * ISO 8601 con zona horaria
   */
  timestamp: string;
  /**
   * PSI
   */
  pressure: number;
  /**
   * Grados Celsius
   */
  temperature: number;
  valve_open: boolean;
  /**
   * Byte en binario, MSB primero
   */
  temperature_binary: string;
  /**
   * Byte en binario, MSB primero
   */
  pressure_binary: string;
  valve_binary: "0" | "1";
  alarms: Alarms;
  limits: Limits;
}
/**
 * Banderas de alarma. El dashboard las usa para el estado condicional.
 */
export interface Alarms {
  pressure: boolean;
  temperature: boolean;
}
/**
 * Rangos y umbrales de la planta, para que el frontend no los codifique.
 */
export interface Limits {
  pressure_min: number;
  pressure_max: number;
  pressure_alarm: number;
  temperature_min: number;
  temperature_max: number;
  temperature_alarm: number;
}
/**
 * Acuse de recibo de un mando, dirigido solo al emisor.
 */
export interface AckMessage {
  type: "ack";
  action: string;
  valve_open: boolean;
  message: string;
}
/**
 * Mando rechazado. `message` va en claro: lo pinta el terminal retro.
 */
export interface ErrorMessage {
  type: "error";
  message: string;
}
/**
 * Respuesta a `ping`. Sirve para medir el enlace sin tocar la planta.
 */
export interface PongMessage {
  type: "pong";
}
/**
 * Invierte el estado de la valvula.
 */
export interface ToggleValveCommand {
  action: "toggle_valve";
}
/**
 * Fija el estado de la valvula de forma idempotente.
 */
export interface SetValveCommand {
  action: "set_valve";
  value?: boolean;
}
/**
 * Sondeo del enlace.
 */
export interface PingCommand {
  action: "ping";
}
/**
 * Agrupa los modelos REST de identidad para el generador de tipos.
 *
 * Los nombres llevan sufijo porque `register` choca con un atributo que
 * `ABCMeta` inyecta en toda clase de Pydantic.
 */
export interface AuthSurface {
  register_request: RegisterRequest;
  login_request: LoginRequest;
  auth_session: AuthSession;
  profile: UserProfile;
  error: ApiError;
}
/**
 * Alta de una cuenta.
 */
export interface RegisterRequest {
  email: string;
  display_name: string;
  password: string;
}
export interface LoginRequest {
  email: string;
  password: string;
}
/**
 * Lo que devuelven registro, acceso y refresco.
 */
export interface AuthSession {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: UserProfile;
}
/**
 * Perfil publico, el que ve el propio usuario.
 *
 * `preferred_role` y `preferred_domain` son solo eso: una preferencia que
 * preselecciona el puesto en la sala de espera. La asignacion con
 * autoridad de una partida vive en la butaca, no en la persona.
 */
export interface UserProfile {
  id: string;
  email: string;
  display_name: string;
  created_at: string;
  preferred_role: Role | null;
  preferred_domain: Domain | null;
}
/**
 * Cuerpo de error de la API REST.
 */
export interface ApiError {
  detail: string;
}
/**
 * Estado completo tras cualquier cambio.
 *
 * Se manda entero en vez de por diferencias: una sala son siete butacas
 * como mucho, y el estado completo elimina toda una clase de fallos por
 * desincronizacion a cambio de unos pocos cientos de bytes.
 */
export interface SessionStateMessage {
  type: "session.state";
  session: SessionView;
}
/**
 * Estado completo de una partida. Es lo que el servidor difunde.
 */
export interface SessionView {
  id: string;
  join_code: string;
  status: SessionStatus;
  host_user_id: string;
  slots: SlotView[];
  created_at: string;
  started_at: string | null;
  scenario: string | null;
}
/**
 * Una butaca de la partida.
 *
 * La butaca, y no la conexion, es la identidad del jugador: al caerse el
 * navegador la butaca sigue ahi con su rol y su dominio, y al volver se
 * reengancha a la misma en lugar de entrar como alguien nuevo.
 */
export interface SlotView {
  id: string;
  user_id: string;
  display_name: string;
  role: Role;
  domain: Domain | null;
  ready: boolean;
  connected: boolean;
  is_host: boolean;
  premises: Premises | null;
  niu: string | null;
}
/**
 * Aviso legible para el registro de la sala.
 */
export interface SessionNoticeMessage {
  type: "session.notice";
  text: string;
  level: "info" | "ok" | "warn" | "alert";
}
export interface SessionChatMessage {
  type: "session.chat";
  slot_id: string;
  display_name: string;
  text: string;
  at: string;
}
export interface SessionErrorMessage {
  type: "session.error";
  message: string;
}
/**
 * La partida termino: el cliente debe volver al vestibulo.
 */
export interface SessionClosedMessage {
  type: "session.closed";
  reason: string;
}
/**
 * Foto del proceso que opera una butaca de campo.
 *
 * Solo la recibe quien ocupa esa butaca. El centro de control **no**: sus
 * datos tendran que atravesar la capa de comunicaciones, y esa capa no
 * existe hasta la Fase 5. Que el servidor se lo calle desde ya es lo que
 * hara que el puesto de comunicaciones importe.
 */
export interface ProcessFrame {
  type: "session.process";
  domain: Domain;
  name: string;
  tick: number;
  elapsed: number;
  variables: VariableView[];
  actuators: ActuatorView[];
  alarms: AlarmView[];
}
/**
 * Una lectura del proceso, con su etiqueta ISA y su escala.
 */
export interface VariableView {
  key: string;
  tag: string;
  label: string;
  unit: string;
  kind: "analog" | "digital";
  value: number;
  minimum: number;
  maximum: number;
  precision: number;
  good: boolean;
}
/**
 * Un mando del operario, con la posicion que tiene ahora.
 */
export interface ActuatorView {
  key: string;
  tag: string;
  label: string;
  kind: "binary" | "analog";
  unit: string;
  value: number;
  minimum: number;
  maximum: number;
  step: number;
  on_label: string;
  off_label: string;
  momentary: boolean;
}
/**
 * Estado de una alarma.
 *
 * Lleva el punto de consigna y el retardo porque el operario necesita
 * saber por que salta y cuanto tarda: una alarma sin contexto es ruido.
 */
export interface AlarmView {
  key: string;
  tag: string;
  label: string;
  active: boolean;
  priority: "low" | "medium" | "high";
  setpoint: number;
  comparison: "high" | "low";
  on_delay: number;
}
/**
 * Lo que ve un puesto del centro de control.
 *
 * Se construye desde la **salida del enlace**, nunca desde el estado del
 * motor. Hoy el enlace no pierde nada, pero el camino ya es el definitivo.
 */
export interface ControlFrame {
  type: "session.control";
  domain: Domain;
  name: string;
  link: LinkHealth;
  tags: TagSample[];
  alarms: AlarmRecord[];
  commands: ActuatorView[];
}
/**
 * Estado del enlace que trae los datos.
 *
 * En esta fase el enlace es directo y perfecto a proposito. Existe con su
 * forma definitiva para que el centro de control se escriba contra el
 * desde la primera linea: cuando en la Fase 5 lo sustituya un protocolo
 * de verdad, sera un cambio de pieza y no una reescritura.
 */
export interface LinkHealth {
  protocol: string;
  state: LinkState;
  expected_period: number;
  last_rx: string | null;
  latency_ms: number;
}
/**
 * Una senal entregada al centro de control.
 *
 * `source_ts` se sella **en el campo**, no al llegar. Es el detalle que
 * hace legible toda la capa de comunicaciones: cuando el enlace se
 * atasca, el valor conserva su marca original y la antiguedad se puede
 * calcular, en vez de adivinar.
 *
 * `value` es nulo con calidad `bad`: mas vale un hueco que un numero
 * verosimil y falso.
 */
export interface TagSample {
  tag_id: string;
  tag: string;
  label: string;
  unit: string;
  kind: "analog" | "digital";
  value: number | null;
  quality: Quality;
  source_ts: string | null;
  minimum: number;
  maximum: number;
  precision: number;
}
/**
 * Una alarma tal y como la ve el centro de control.
 */
export interface AlarmRecord {
  key: string;
  tag: string;
  label: string;
  domain: Domain;
  state: AlarmLifecycle;
  active: boolean;
  priority: "low" | "medium" | "high";
  setpoint: number;
  comparison: "high" | "low";
  raised_at: string | null;
  acked_by: string | null;
  acked_at: string | null;
  default_setpoint: number | null;
  on_delay: number;
  deadband: number;
  unit: string;
  minimum: number | null;
  maximum: number | null;
}
/**
 * La consola del operario de comunicaciones, para un enlace.
 */
export interface CommsFrame {
  type: "session.comms";
  domain: Domain;
  protocol: string;
  available: ProtocolInfo[];
  health: LinkHealth;
  counters: LinkCounters;
  settings: ConfigField[];
  bindings: PointBinding[];
  expected: ExpectedPoint[];
  frames: FrameLogEntry[];
}
/**
 * Un protocolo disponible para un enlace.
 */
export interface ProtocolInfo {
  key: string;
  name: string;
  transport: "real" | "emulated";
  summary: string;
}
export interface LinkCounters {
  published: number;
  received: number;
  errors: number;
  last_error: string | null;
  connected_since: string | null;
}
/**
 * Un ajuste configurable, descrito por el protocolo que lo usa.
 *
 * Cada protocolo declara sus propios campos —tema, registro, IOA, clase—
 * y la consola los pinta sin saber de cual se trata. Es lo que permite
 * anadir un protocolo sin tocar el frontend: la pantalla no conoce MQTT ni
 * Modbus, solo campos.
 */
export interface ConfigField {
  key: string;
  label: string;
  value: string;
  kind: "text" | "number" | "select" | "toggle";
  options: string[];
  hint: string;
}
/**
 * Como se dirige una senal en el protocolo elegido.
 *
 * `sent` y `last_sent_at` son la unica pista honesta: dicen que se ha
 * enviado algo, no que alguien lo haya recibido.
 */
export interface PointBinding {
  tag_id: string;
  tag: string;
  label: string;
  fields: ConfigField[];
  sent: number;
  last_sent_at: string | null;
}
/**
 * Un punto de la lista del centro de control.
 *
 * Es documentacion de la otra parte, no validacion: dice como espera el
 * centro recibir cada senal, no si lo que envias coincide.
 */
export interface ExpectedPoint {
  tag: string;
  label: string;
  address: string;
}
/**
 * Una trama que ha cruzado el enlace, ya decodificada.
 */
export interface FrameLogEntry {
  id: string;
  at: string;
  direction: "publish" | "receive";
  summary: string;
  detail: string;
  ok: boolean;
}
export interface CommandResultMessage {
  type: "session.command_result";
  result: CommandResult;
}
/**
 * Acuse de un mando supervisor, con el detalle del protocolo.
 */
export interface CommandResult {
  outcome: CommandOutcome;
  domain: Domain;
  actuator: string;
  tag: string;
  value: number;
  protocol: string;
  detail: string;
  at: string;
}
export interface SessionEventMessage {
  type: "session.event";
  event: EventRecord;
}
/**
 * Un suceso operativo, para el registro del centro de control.
 */
export interface EventRecord {
  id: string;
  at: string;
  category: "alarm" | "command" | "link" | "session" | "fault";
  severity: "info" | "warn" | "alert";
  text: string;
  domain: Domain | null;
}
/**
 * La pantalla del usuario del servicio.
 *
 * Deliberadamente incompleta: aqui esta lo MEDIDO, nunca lo real. Si el
 * medidor esta frenado o hay una conexion directa, esta pantalla no lo
 * dice — igual que no lo dice el medidor de la pared. La diferencia solo
 * existe en el balance del centro de control, y encontrarla es su trabajo.
 */
export interface HomeFrame {
  type: "session.home";
  niu: string;
  display_name: string;
  premises: Premises;
  premises_label: string;
  state: MeterState;
  topic: string;
  hour: number;
  appliances: ApplianceView[];
  readings: HomeReading[];
}
/**
 * Un uso de la acometida, tal y como lo maneja quien vive alli.
 */
export interface ApplianceView {
  key: string;
  label: string;
  hint: string;
  services: Domain[];
  draw: string;
  on: boolean;
  locked: boolean;
}
/**
 * Lo que el medidor del usuario dice de un servicio.
 */
export interface HomeReading {
  domain: Domain;
  unit: string;
  total_unit: string;
  instant: number;
  total: number;
}
/**
 * La consola de medida avanzada del centro de control.
 */
export interface AmiFrame {
  type: "session.ami";
  base_topic: string;
  meters: MeterView[];
  balance: ServiceBalance[];
  barrios: BarrioBalance[];
}
/**
 * Un medidor visto desde la cabecera.
 */
export interface MeterView {
  niu: string;
  display_name: string;
  premises: Premises;
  premises_label: string;
  is_bot: boolean;
  state: MeterState;
  topic: string;
  announced_at: string;
  routed_at: string | null;
  decided_at: string | null;
  decided_by: string | null;
  last_publish: string | null;
  silent: boolean;
  barrio: string;
  barrio_label: string;
  location: GeoPoint;
  demand: MeterDemand[];
}
/**
 * Un punto del valle, en grados.
 *
 * Latitud y longitud de verdad, no pixeles: quien reciba esto decide con
 * que proyeccion lo dibuja. Es lo que deja que el mapa del centro de
 * control se pueda cambiar entero sin tocar el servidor.
 */
export interface GeoPoint {
  lat: number;
  lon: number;
}
/**
 * Lo que un medidor entrega de un servicio: ahora, acumulado y de base.
 */
export interface MeterDemand {
  domain: Domain;
  unit: string;
  total_unit: string;
  instant: number;
  total: number;
  baseline: number;
}
/**
 * El balance de un servicio: lo entregado contra lo medido.
 *
 * `unmetered` y `silent` desglosan la perdida en sus dos causas, que se
 * arreglan de forma distinta: la primera con una visita, la segunda con
 * una antena. Un balance que no las separa manda a la gente al sitio
 * equivocado.
 */
export interface ServiceBalance {
  domain: Domain;
  unit: string;
  delivered: number;
  measured: number;
  losses: number;
  index: number;
  unmetered: number;
  silent: number;
  meters: number;
  authorized: number;
}
/**
 * El mismo balance, pero de un barrio y un servicio.
 *
 * Los tres tramos suman exactamente lo entregado, igual que en la barra
 * del panel, y llevan aqui los nombres de esa barra para que no haya dos
 * vocabularios para lo mismo:
 *
 *     measured   lo que conto un medidor autorizado y vivo
 *     missing    todo lo demas que se entrego y nadie conto
 *     unread     lo de un medidor autorizado que dejo de publicar
 *
 * Ojo con `missing`: NO es `ServiceBalance.unmetered`, que solo cuenta
 * las acometidas sin alta. Aqui es el tramo entero, altas incluidas, que
 * es lo que hay que seguir para llegar a una direccion.
 */
export interface BarrioBalance {
  barrio: string;
  label: string;
  location: GeoPoint;
  domain: Domain;
  unit: string;
  delivered: number;
  measured: number;
  missing: number;
  unread: number;
  index: number;
  meters: number;
  authorized: number;
}
/**
 * La cola de altas del puesto de comunicaciones.
 *
 * `announced` son medidores que estan publicando a nadie: hasta que
 * alguien los enrute, la cabecera no puede descubrirlos. Es el unico sitio
 * de la partida donde se ve un equipo hablando solo.
 */
export interface EnrolmentFrame {
  type: "session.enrolment";
  base_topic: string;
  discovery_topic: string;
  announced: MeterView[];
  routed: MeterView[];
  frames: FrameLogEntry[];
}
export interface SetReadyCommand {
  action: "set_ready";
  ready: boolean;
}
/**
 * Cambia de puesto. Solo se admite en la sala de espera.
 */
export interface SetSeatCommand {
  action: "set_seat";
  role: Role;
  domain?: Domain | null;
  premises?: Premises | null;
}
export interface StartSessionCommand {
  action: "start";
}
export interface PauseSessionCommand {
  action: "pause";
}
export interface ResumeSessionCommand {
  action: "resume";
}
export interface EndSessionCommand {
  action: "end";
}
export interface LeaveSessionCommand {
  action: "leave";
}
export interface SessionChatCommand {
  action: "chat";
  text: string;
}
/**
 * Mueve un actuador del proceso propio.
 *
 * El servidor comprueba que la butaca que lo pide es la duena de ese
 * proceso: nadie acciona la planta de otro.
 */
export interface ActuateCommand {
  action: "actuate";
  actuator: string;
  value: number;
}
/**
 * Reconoce una alarma concreta.
 *
 * Una por una, sin boton de «reconocer todo»: ese boton convierte el
 * reconocimiento en un gesto reflejo y vacia la lista sin que nadie haya
 * leido nada.
 */
export interface AckAlarmCommand {
  action: "ack_alarm";
  domain: Domain;
  alarm: string;
}
/**
 * Reajusta el punto de consigna de una alarma desde el centro de control.
 *
 * Es trabajo de sala de verdad: una maniobra programada, un cambio de
 * estacion o una carga distinta piden mover un limite sin parar la planta.
 * Se mueve **solo el punto**; la banda muerta y los retardos no se tocan,
 * porque son lo que impide que una senal que oscila en el limite convierta
 * la alarma en ruido.
 *
 * `setpoint` nulo devuelve el limite de fabrica, que es la unica forma
 * honesta de deshacer: quien afloja una alarma tiene que poder dejarla
 * como estaba sin recordar el numero.
 */
export interface RetuneAlarmCommand {
  action: "retune_alarm";
  domain: Domain;
  alarm: string;
  setpoint?: number | null;
}
/**
 * Cambia el protocolo de un enlace. Rehace la configuracion desde cero.
 */
export interface SelectProtocolCommand {
  action: "select_protocol";
  domain: Domain;
  protocol: string;
}
/**
 * Aplica ajustes de enlace y direcciones de punto.
 *
 * Se acepta cualquier valor con forma valida. Uno equivocado **no da
 * error**: entrega los datos a un sitio donde no escucha nadie, o los
 * entrega mal. Ese es el trabajo del puesto.
 */
export interface ConfigureLinkCommand {
  action: "configure_link";
  domain: Domain;
  settings?: {
    [k: string]: string;
  };
  bindings?: {
    [k: string]: {
      [k: string]: string;
    };
  };
}
/**
 * Abre o cierra el enlace a mano, para practicar la reparacion.
 */
export interface LinkActionCommand {
  action: "link_action";
  domain: Domain;
  operation: "connect" | "disconnect";
}
/**
 * Orden del centro de control hacia el campo.
 *
 * Recorre el mismo enlace que los datos pero en sentido contrario, y con
 * el direccionamiento de mando de cada protocolo.
 */
export interface SupervisoryCommand {
  action: "supervisory";
  domain: Domain;
  actuator: string;
  value: number;
}
/**
 * El instructor averia algo a mano.
 *
 * Entra por el mismo sitio que los fallos del guion: para quien lo sufre
 * son indistinguibles.
 */
export interface InjectFaultCommand {
  action: "inject_fault";
  domain: Domain;
  kind: string;
  target?: string;
  magnitude?: number;
}
export interface ClearFaultCommand {
  action: "clear_fault";
  domain: Domain;
  kind: string;
  target?: string;
}
/**
 * El usuario enciende o apaga un uso de su acometida.
 */
export interface SetApplianceCommand {
  action: "appliance";
  appliance: string;
  on: boolean;
}
/**
 * Comunicaciones enruta un medidor anunciado hasta la cabecera.
 *
 * Es suscribir la cabecera a su tema. No decide nada sobre el usuario:
 * solo hace que se le oiga.
 */
export interface RouteMeterCommand {
  action: "route_meter";
  niu: string;
}
/**
 * El centro de control resuelve un alta.
 *
 * Rechazar no corta el servicio. Deja al predio consumiendo sin medida, y
 * su consumo aparece entero en la perdida del balance.
 */
export interface AuthorizeMeterCommand {
  action: "authorize_meter";
  niu: string;
  allow: boolean;
}
/**
 * El anfitrion mete un usuario automatico en el barrio.
 */
export interface AddBotCommand {
  action: "add_bot";
  premises: Premises;
  count?: number;
}
/**
 * El instructor averia una acometida.
 *
 * Entra por el mismo sitio que las averias que aparecen solas: para quien
 * las investiga son indistinguibles, que es justo lo que hace que valga la
 * pena investigarlas.
 */
export interface HomeFaultCommand {
  action: "home_fault";
  niu: string;
  kind: string;
  on: boolean;
  magnitude?: number;
}
/**
 * Agrupa los modelos REST de partidas para el generador de tipos.
 */
export interface SessionSurface {
  view: SessionView;
  seat: SeatRequest;
  join: JoinSessionRequest;
  ticket: WsTicketResponse;
  scenario: ScenarioInfo;
  fault: FaultInfo;
  active_fault: ActiveFault;
  debrief: DebriefView;
  command_entry: CommandLogEntry;
  premises: PremisesInfo;
  home_fault: HomeFaultInfo;
  valle: ValleyMap;
}
/**
 * Puesto que se pide ocupar.
 */
export interface SeatRequest {
  role: Role;
  domain?: Domain | null;
  scenario?: string | null;
  premises?: Premises | null;
}
export interface JoinSessionRequest {
  role: Role;
  domain?: Domain | null;
  scenario?: string | null;
  premises?: Premises | null;
  join_code: string;
}
/**
 * Vale de admision al WebSocket.
 *
 * De un solo uso y con vida muy corta. Existe porque la API de WebSocket
 * del navegador no deja poner cabeceras: sin esto habria que mandar el
 * token en la URL, donde acaba en los registros del proxy y en el
 * historial del navegador.
 */
export interface WsTicketResponse {
  ticket: string;
  expires_in: number;
}
/**
 * Un escenario cargado de disco.
 */
export interface ScenarioInfo {
  key: string;
  name: string;
  summary?: string;
  domains?: Domain[];
  initial?: {
    [k: string]: {
      [k: string]: number;
    };
  };
  faults?: ScenarioFault[];
}
/**
 * Un fallo del guion, con el momento en que entra.
 */
export interface ScenarioFault {
  /**
   * Segundos desde el arranque de la partida
   */
  at: number;
  kind: string;
  domain?: Domain | null;
  target?: string;
  magnitude?: number;
  note?: string;
}
/**
 * Un tipo de fallo del catalogo, con su sintoma.
 */
export interface FaultInfo {
  kind: string;
  name: string;
  target: string;
  symptom: string;
}
/**
 * Un fallo vivo en un proceso.
 */
export interface ActiveFault {
  kind: string;
  name: string;
  domain: Domain;
  target: string;
  note: string;
}
/**
 * El registro de una partida.
 *
 * Lleva la semilla porque con ella y la cinta de mandos se reproduce la
 * ejecucion entera: el analisis no depende de lo que nadie recuerde.
 */
export interface DebriefView {
  session_id: string;
  join_code: string;
  scenario: string | null;
  seed: number;
  status: SessionStatus;
  started_at: string | null;
  ended_at: string | null;
  events: EventRecord[];
  commands: CommandLogEntry[];
}
/**
 * Un mando de la cinta. Los rechazados tambien estan.
 */
export interface CommandLogEntry {
  id: string;
  tick: number;
  at: string;
  kind: string;
  domain: Domain | null;
  actuator: string;
  value: number;
  accepted: boolean;
  reason: string | null;
}
/**
 * Un tipo de acometida, con lo que cuelga de el en cada servicio.
 */
export interface PremisesInfo {
  key: Premises;
  label: string;
  summary: string;
  energy_factor: number;
  gas_factor: number;
  water_factor: number;
}
/**
 * Una averia de acometida del catalogo, con su huella en el balance.
 */
export interface HomeFaultInfo {
  kind: string;
  name: string;
  service: string;
  symptom: string;
}
/**
 * El plano del valle: encuadre, contorno, rio, barrios y plantas.
 *
 * Se sirve una vez por REST y no viaja en cada trama porque no cambia
 * nunca. Lo que cambia —quien consume y cuanto de eso se mide— llega por
 * el socket y se dibuja encima.
 *
 * Son coordenadas, no un dibujo: ni rutas SVG ni pixeles. La pantalla
 * elige la proyeccion, y por eso el mismo plano vale para el mapa que hay
 * y para cualquier otro que venga despues.
 */
export interface ValleyMap {
  label: string;
  note: string;
  south: number;
  north: number;
  west: number;
  east: number;
  ridge: GeoPoint[];
  floor: GeoPoint[];
  river: GeoPoint[];
  river_label: string;
  barrios: MapBarrio[];
  sites: MapSite[];
}
/**
 * Un barrio del valle y su centro.
 */
export interface MapBarrio {
  key: string;
  label: string;
  location: GeoPoint;
}
/**
 * Una planta sobre el plano, con el motivo de estar donde esta.
 */
export interface MapSite {
  key: string;
  domain: Domain;
  label: string;
  short: string;
  note: string;
  location: GeoPoint;
}
/**
 * Agrupa los modelos de GIO para el generador de tipos.
 */
export interface GioSurface {
  signal: GioSignal;
  point: GioPoint;
  series: GioSeries;
  query: GioQuery;
  result: GioQueryResult;
  api: GioApi;
  api_spec: GioApiSpec;
  stats: GioStats;
}
/**
 * Una senal del catalogo, con lo ultimo que se sabe de ella.
 */
export interface GioSignal {
  senal_id: number;
  b1: string;
  b2: string;
  b3: string;
  element: string;
  unidades: string;
  created: string;
  activo: boolean;
  muestras: number;
  ultimo_valor: number | null;
  ultima_fecha: string | null;
}
/**
 * Un punto de una serie.
 */
export interface GioPoint {
  fecha: string;
  valor: number;
}
/**
 * La serie de una senal, ya resuelta y rotulada.
 */
export interface GioSeries {
  senal_id: number;
  etiqueta: string;
  unidades: string;
  puntos: GioPoint[];
}
/**
 * Una consulta historica.
 *
 * `intervalo` agrupa en cubos de N segundos. Sin agrupar, una hora de
 * datos a 1 Hz son 3600 puntos por senal y el navegador los dibuja todos;
 * agrupando a 60 s son 60. Elegirlo es parte de la consulta, no una
 * decision del servidor a espaldas de quien pregunta.
 */
export interface GioQuery {
  /**
   * @maxItems 40
   */
  senales?: number[];
  desde?: string | null;
  hasta?: string | null;
  agregado?: "raw" | "avg" | "min" | "max";
  intervalo?: number;
  limite?: number;
}
/**
 * Resultado de una consulta, con lo que costo obtenerlo.
 */
export interface GioQueryResult {
  series: GioSeries[];
  filas: number;
  truncado: boolean;
  desde: string | null;
  hasta: string | null;
  ms: number;
}
/**
 * Un punto de exposicion publicado, tal y como se le presenta al que lo creo.
 */
export interface GioApi {
  id: string;
  slug: string;
  nombre: string;
  descripcion: string;
  senales: number[];
  ventana: number;
  agregado: string;
  intervalo: number;
  limite: number;
  formato: string;
  publico: boolean;
  token: string;
  url: string;
  activo: boolean;
  creado: string;
  peticiones: number;
  ultima: string | null;
}
/**
 * Definicion de un punto de exposicion.
 *
 * Es una consulta guardada con un nombre y una direccion. Lo que la
 * convierte en una API y no en un marcador es que la ventana es
 * **relativa**: «la ultima hora», no «de las 10:00 a las 11:00». Quien la
 * llama manana recibe los datos de manana.
 */
export interface GioApiSpec {
  nombre: string;
  slug: string;
  descripcion?: string;
  /**
   * @maxItems 40
   */
  senales?: number[];
  ventana?: number;
  agregado?: "raw" | "avg" | "min" | "max";
  intervalo?: number;
  limite?: number;
  formato?: "json" | "csv";
  publico?: boolean;
}
/**
 * Estado del historiador. Lo primero que hay que poder mirar.
 */
export interface GioStats {
  senales: number;
  filas: number;
  desde: string | null;
  hasta: string | null;
  retraso: number;
  apis: number;
}
