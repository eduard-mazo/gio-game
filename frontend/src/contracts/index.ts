/**
 * Capa escrita a mano sobre los tipos generados.
 *
 * `generated.ts` sale de los modelos de Pydantic y no se toca. Aqui se le
 * anaden las uniones con nombre y los guardas de tipo que necesita el
 * cliente, todo derivado del contrato en lugar de repetido.
 */

import type { ApiSurface } from './generated'

export type {
  AckMessage,
  Alarms,
  ApiError,
  ApiSurface,
  AuthSession,
  Domain,
  ErrorMessage,
  JoinSessionRequest,
  Limits,
  LoginRequest,
  PingCommand,
  PongMessage,
  AlarmRecord,
  ActuatorView,
  AmiFrame,
  ApplianceView,
  BarrioBalance,
  GeoPoint,
  MapBarrio,
  MapSite,
  ValleyMap,
  EnrolmentFrame,
  HomeFaultInfo,
  HomeFrame,
  HomeReading,
  MeterDemand,
  MeterState,
  MeterView,
  Premises,
  PremisesInfo,
  ServiceBalance,
  ActiveFault,
  CommandLogEntry,
  CommandResult,
  DebriefView,
  FaultInfo,
  CommsFrame,
  AlarmView,
  ControlFrame,
  EventRecord,
  ProcessFrame,
  RegisterRequest,
  Role,
  SeatRequest,
  SessionChatMessage,
  SessionView,
  SetValveCommand,
  SlotView,
  TelemetryFrame,
  ToggleValveCommand,
  ConfigField,
  ExpectedPoint,
  FrameLogEntry,
  GioApi,
  GioApiSpec,
  GioPoint,
  GioQuery,
  GioQueryResult,
  GioSeries,
  GioSignal,
  GioStats,
  LinkCounters,
  PointBinding,
  ProtocolInfo,
  ScenarioInfo,
  Quality,
  TagSample,
  UserProfile,
  VariableView,
  WsTicketResponse,
} from './generated'

/** Cualquier mensaje que el backend puede enviar por /ws/sensors. */
export type ServerMessage = ApiSurface['server']

/** Cualquier mando que el cliente puede enviar por /ws/sensors. */
export type ClientCommand = ApiSurface['client']

/** Cualquier mensaje del canal de partida. */
export type SessionServerMessage = ApiSurface['session_server']

/** Cualquier mando del canal de partida. */
export type SessionClientCommand = ApiSurface['session_client']

/** El discriminador de la union del servidor: 'telemetry' | 'ack' | ... */
export type ServerMessageType = ServerMessage['type']

/** El discriminador del canal de partida: 'session.state' | 'session.chat' | ... */
export type SessionServerMessageType = SessionServerMessage['type']

/**
 * Tabla exhaustiva de discriminadores conocidos.
 *
 * Es un `Record` sobre la union y no un array a proposito: si el backend
 * anade un mensaje, falta una clave y esto deja de compilar. Un array solo
 * detectaria las claves invalidas, no las que faltan.
 */
const SERVER_MESSAGE_TYPES: Record<ServerMessageType, true> = {
  telemetry: true,
  ack: true,
  error: true,
  pong: true,
}

/**
 * Comprueba que un valor recien salido de `JSON.parse` es un mensaje del
 * protocolo. Lo que llega por el cable es `unknown` hasta que se demuestre
 * lo contrario, incluso viniendo de nuestro propio backend.
 */
export function isServerMessage(value: unknown): value is ServerMessage {
  if (typeof value !== 'object' || value === null || !('type' in value)) return false
  const { type } = value as { type: unknown }
  return typeof type === 'string' && Object.hasOwn(SERVER_MESSAGE_TYPES, type)
}

/** Misma tabla exhaustiva para el canal de partida. */
const SESSION_MESSAGE_TYPES: Record<SessionServerMessageType, true> = {
  'session.state': true,
  'session.notice': true,
  'session.chat': true,
  'session.error': true,
  'session.closed': true,
  'session.process': true,
  'session.control': true,
  'session.event': true,
  'session.comms': true,
  'session.command_result': true,
  'session.home': true,
  'session.ami': true,
  'session.enrolment': true,
}

export function isSessionMessage(value: unknown): value is SessionServerMessage {
  if (typeof value !== 'object' || value === null || !('type' in value)) return false
  const { type } = value as { type: unknown }
  return typeof type === 'string' && Object.hasOwn(SESSION_MESSAGE_TYPES, type)
}

/**
 * Rama inalcanzable de un `switch` exhaustivo.
 *
 * Si algun dia una rama deja de estar cubierta, el argumento deja de ser
 * `never` y el error salta en compilacion, no en produccion.
 */
export function assertNever(value: never): never {
  throw new Error(`Caso no contemplado del protocolo: ${JSON.stringify(value)}`)
}
