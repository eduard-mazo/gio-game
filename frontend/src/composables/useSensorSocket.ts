import { ref, shallowRef, onMounted, onBeforeUnmount, type Ref } from 'vue'

import { apiFetch } from '../api/client'
import {
  assertNever,
  isServerMessage,
  type ClientCommand,
  type TelemetryFrame,
  type WsTicketResponse,
} from '../contracts'

/** Estado del enlace con el backend. */
export type LinkStatus = 'connecting' | 'online' | 'offline'

/** Severidad de una linea del terminal retro. */
export type LogLevel = 'info' | 'ok' | 'warn' | 'alert' | 'data'

/** Una linea del terminal `bus_sensores.log`. */
export interface LogEntry {
  id: string
  time: string
  line: string
  level: LogLevel
}

/** Un punto del historico que alimenta las graficas. */
export interface HistoryPoint {
  cycle: number
  pressure: number
  temperature: number
}

export interface SensorSocketOptions {
  /** Cuantos puntos conserva el historico de las graficas. */
  historySize?: number
}

export interface SensorSocket {
  status: Ref<LinkStatus>
  telemetry: Ref<TelemetryFrame | null>
  history: Ref<HistoryPoint[]>
  log: Ref<LogEntry[]>
  /** URL resuelta del WebSocket. La barra superior la muestra tal cual. */
  url: string
  toggleValve: () => boolean
  setValve: (value: boolean) => boolean
  send: (command: ClientCommand) => boolean
}

const MAX_LOG_LINES = 120
const MAX_BACKOFF_MS = 15_000

/**
 * Cliente WebSocket para /ws/sensors con reconexion automatica
 * (backoff exponencial acotado) e historico en memoria para las graficas.
 */
export function useSensorSocket(options: SensorSocketOptions = {}): SensorSocket {
  const { historySize = 60 } = options

  // En desarrollo la SPA vive en :5173 y el backend en :8000. Compilada y
  // embebida, se sirve desde el propio backend, asi que basta el mismo origen.
  const proto = location.protocol === 'https:' ? 'wss' : 'ws'
  const host = import.meta.env.DEV ? `${location.hostname}:8000` : location.host
  const url = import.meta.env.VITE_WS_URL ?? `${proto}://${host}/ws/sensors`

  const status = ref<LinkStatus>('connecting')
  const telemetry = ref<TelemetryFrame | null>(null)
  const history = ref<HistoryPoint[]>([])
  const log = ref<LogEntry[]>([])

  const socket = shallowRef<WebSocket | null>(null)
  let retries = 0
  let retryTimer: ReturnType<typeof setTimeout> | undefined
  let closedByUs = false

  function pushLog(line: string, level: LogLevel = 'info'): void {
    log.value.push({
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      time: new Date().toLocaleTimeString('es-ES', { hour12: false }),
      line,
      level,
    })
    if (log.value.length > MAX_LOG_LINES) {
      log.value.splice(0, log.value.length - MAX_LOG_LINES)
    }
  }

  function onTelemetry(frame: TelemetryFrame): void {
    telemetry.value = frame
    history.value.push({
      cycle: frame.cycle,
      pressure: frame.pressure,
      temperature: frame.temperature,
    })
    if (history.value.length > historySize) history.value.shift()

    pushLog(
      `T=${String(Math.round(frame.temperature)).padStart(3, ' ')}C ` +
        `[${frame.temperature_binary}]  ` +
        `P=${String(Math.round(frame.pressure)).padStart(3, ' ')}PSI ` +
        `[${frame.pressure_binary}]  V=${frame.valve_binary}`,
      frame.alarms.temperature || frame.alarms.pressure ? 'alert' : 'data',
    )
  }

  /**
   * Encaminador de mensajes entrantes.
   *
   * El `switch` es exhaustivo sobre la union del contrato: si el backend
   * anade un tipo de mensaje, `assertNever` deja de compilar y obliga a
   * contemplarlo aqui.
   */
  function onMessage(raw: string): void {
    let parsed: unknown
    try {
      parsed = JSON.parse(raw)
    } catch {
      pushLog('!! TRAMA ILEGIBLE DESCARTADA', 'alert')
      return
    }

    if (!isServerMessage(parsed)) {
      pushLog('!! MENSAJE FUERA DE CONTRATO DESCARTADO', 'alert')
      return
    }

    switch (parsed.type) {
      case 'telemetry':
        onTelemetry(parsed)
        return
      case 'ack':
        pushLog(`>> ACK: ${parsed.message}`, 'ok')
        return
      case 'error':
        pushLog(`!! ERROR: ${parsed.message}`, 'alert')
        return
      case 'pong':
        pushLog('<< PONG', 'info')
        return
      default:
        assertNever(parsed)
    }
  }

  /**
   * Abre el canal.
   *
   * Desde la Fase 2 el canal exige identificacion, y la API de WebSocket
   * del navegador no deja poner cabeceras. Por eso se pide antes un vale
   * de un solo uso por REST y se presenta en la URL: dura 30 segundos, asi
   * que aunque acabe en un registro no sirve de nada.
   *
   * Cada reintento pide un vale nuevo, precisamente porque el anterior ya
   * se consumio.
   */
  async function connect(): Promise<void> {
    status.value = 'connecting'
    pushLog(`CONECTANDO A ${url}`, 'info')

    let ticket: string
    try {
      const response = await apiFetch<WsTicketResponse>('/api/ws-ticket', { method: 'POST' })
      ticket = response.ticket
    } catch {
      pushLog('!! SIN CREDENCIAL PARA EL BUS — REINTENTANDO', 'alert')
      scheduleReconnect()
      return
    }

    // Si el componente se desmonto mientras se pedia el vale, no se abre.
    if (closedByUs) return

    let ws: WebSocket
    try {
      ws = new WebSocket(`${url}?ticket=${encodeURIComponent(ticket)}`)
    } catch {
      scheduleReconnect()
      return
    }
    socket.value = ws

    ws.onopen = () => {
      retries = 0
      status.value = 'online'
      pushLog('ENLACE ESTABLECIDO — BUS DE SENSORES ACTIVO', 'ok')
    }

    ws.onmessage = (event: MessageEvent<unknown>) => {
      if (typeof event.data === 'string') onMessage(event.data)
    }

    ws.onerror = () => pushLog('FALLO EN EL ENLACE', 'alert')

    ws.onclose = () => {
      socket.value = null
      if (closedByUs) return
      status.value = 'offline'
      pushLog('ENLACE PERDIDO', 'alert')
      scheduleReconnect()
    }
  }

  function scheduleReconnect(): void {
    clearTimeout(retryTimer)
    const delay = Math.min(1000 * 2 ** retries, MAX_BACKOFF_MS)
    retries += 1
    pushLog(`REINTENTO EN ${(delay / 1000).toFixed(0)}s`, 'warn')
    retryTimer = setTimeout(() => void connect(), delay)
  }

  function send(command: ClientCommand): boolean {
    const ws = socket.value
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      pushLog('!! SIN ENLACE — ORDEN DESCARTADA', 'alert')
      return false
    }
    ws.send(JSON.stringify(command))
    return true
  }

  const toggleValve = (): boolean => send({ action: 'toggle_valve' })
  const setValve = (value: boolean): boolean => send({ action: 'set_valve', value })

  onMounted(() => void connect())
  onBeforeUnmount(() => {
    closedByUs = true
    clearTimeout(retryTimer)
    socket.value?.close()
  })

  return { status, telemetry, history, log, url, toggleValve, setValve, send }
}
