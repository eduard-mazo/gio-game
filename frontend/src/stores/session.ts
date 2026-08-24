/**
 * Estado de la partida.
 *
 * El cliente no calcula nada: pide, y pinta lo que el servidor difunde.
 * Cada cambio llega como un `session.state` completo, asi que basta con
 * sustituir la foto anterior — no hay que reconstruir nada por partes, que
 * es de donde salen las desincronizaciones.
 */

import { computed, ref, shallowRef } from 'vue'
import { defineStore } from 'pinia'

import { ApiRequestError, apiFetch } from '../api/client'
import {
  isSessionMessage,
  type AmiFrame,
  type Domain,
  type EnrolmentFrame,
  type HomeFaultInfo,
  type HomeFrame,
  type JoinSessionRequest,
  type Premises,
  type PremisesInfo,
  type CommandResult,
  type CommsFrame,
  type FaultInfo,
  type DebriefView,
  type ScenarioInfo,
  type ControlFrame,
  type EventRecord,
  type ProcessFrame,
  type Role,
  type SeatRequest,
  type SessionClientCommand,
  type SessionView,
  type SlotView,
  type ValleyMap,
  type WsTicketResponse,
} from '../contracts'
import { useAuthStore } from './auth'

export type SessionLinkStatus = 'offline' | 'connecting' | 'online'

/** Una linea del registro de la sala: avisos y chat mezclados por orden. */
export interface RoomEntry {
  id: string
  kind: 'notice' | 'chat' | 'error'
  text: string
  author?: string
  level: 'info' | 'ok' | 'warn' | 'alert'
  time: string
}

const MAX_ENTRIES = 100
const MAX_BACKOFF_MS = 15_000

/**
 * Mandos que esperan a que abra el socket en vez de perderse.
 *
 * Solo los que declaran **intencion sobre la sala**. Nada que mueva la
 * planta ni el enlace: un `actuate` reproducido cinco segundos tarde llega a
 * un proceso que ya no es el que el operario tenia delante, y ese es
 * exactamente el accidente que este simulador existe para ensenar. Lo que no
 * se pueda entregar ahora se pierde, y se dice.
 */
const QUEUEABLE: ReadonlySet<string> = new Set(['set_ready', 'set_seat', 'chat'])

/**
 * Caducidad de lo encolado.
 *
 * Si el enlace tarda mas que esto, la intencion ya no vale: quien pulso
 * «estoy listo» hace medio minuto puede haber cambiado de idea, y confirmar
 * la butaca a su espalda es peor que no confirmarla.
 */
const QUEUE_TTL_MS = 10_000
const MAX_QUEUED = 20

function wsBase(): string {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws'
  const host = import.meta.env.DEV ? `${location.hostname}:8000` : location.host
  return `${proto}://${host}`
}

export const useSessionStore = defineStore('session', () => {
  const view = ref<SessionView | null>(null)
  /**
   * Última foto del proceso propio.
   *
   * Solo llega a quien opera ese proceso: el servidor no la envía a las
   * demás butacas. Si aquí hay algo es porque este puesto es de campo.
   */
  const process = ref<ProcessFrame | null>(null)
  /**
   * Lo que entrega el enlace al puesto del centro de control.
   *
   * Nunca es el estado del motor: es lo que el enlace ha conseguido
   * traer, con su calidad y su sello de origen.
   */
  const control = ref<ControlFrame | null>(null)
  /** Sucesos operativos: alarmas, reconocimientos y cambios de enlace. */
  const events = ref<EventRecord[]>([])
  /** Consolas de enlace, una por dominio. Solo llegan al puesto de comms. */
  const comms = ref<CommsFrame[]>([])
  /**
   * Acuses de los mandos supervisores, el más reciente primero.
   *
   * A diferencia de los datos, un mando **siempre** responde: si no llegó,
   * hay que decirlo. Quedarse creyendo que el interruptor está abierto
   * cuando no lo está es peor que una lectura que falta.
   */
  const commandResults = ref<CommandResult[]>([])
  /**
   * Lo que ve el usuario del servicio: su acometida y nada más.
   *
   * Es lo MEDIDO, nunca lo real: si su medidor está frenado, esta pantalla
   * no lo dice. La diferencia solo existe en el balance del centro de
   * control, y encontrarla es su trabajo, no el nuestro.
   */
  const home = ref<HomeFrame | null>(null)
  /** La consola de medida avanzada. Solo llega al centro de control. */
  const ami = ref<AmiFrame | null>(null)
  /** La cola de altas. Solo llega al puesto de comunicaciones. */
  const enrolment = ref<EnrolmentFrame | null>(null)
  /** Catálogo de averías, para el panel del instructor. */
  const faultCatalogue = ref<FaultInfo[]>([])
  /** Tipos de acometida, para elegir predio al sentarse. */
  const premisesCatalogue = ref<PremisesInfo[]>([])
  /** Averías de acometida, para el panel del instructor. */
  const homeFaultCatalogue = ref<HomeFaultInfo[]>([])
  /** Escenarios disponibles, para elegir al crear la partida. */
  const scenarioCatalogue = ref<ScenarioInfo[]>([])
  /**
   * El plano del valle. Se pide una vez y no cambia en toda la partida.
   *
   * No viene por el socket porque el contorno del valle no se mueve:
   * mandarlo con cada trama sería repetirlo cinco veces por segundo.
   */
  const valleyMap = ref<ValleyMap | null>(null)
  /**
   * Por qué el plano no llegó, si es que no llegó.
   *
   * Hace falta distinguir «todavía no ha llegado» de «no va a llegar»: son
   * dos pantallas distintas y una de ellas necesita un botón. Y hace falta
   * el motivo escrito, porque quien mira la pantalla suele estar en otro
   * dispositivo y lo único que puede contar es lo que ponga ahí.
   */
  const valleyMapError = ref<string | null>(null)
  const status = ref<SessionLinkStatus>('offline')
  const entries = ref<RoomEntry[]>([])
  const lastError = ref<string | null>(null)
  /** Motivo por el que la partida se cerro, para explicarlo al volver. */
  const closedReason = ref<string | null>(null)

  const socket = shallowRef<WebSocket | null>(null)
  let retries = 0
  let retryTimer: ReturnType<typeof setTimeout> | undefined
  let closedByUs = false
  let currentCode: string | null = null
  /** Mandos de sala pulsados antes de que hubiera enlace. */
  let pending: Array<{ command: SessionClientCommand; at: number }> = []

  const auth = useAuthStore()

  /** La butaca del usuario que está mirando la pantalla. */
  const mySlot = computed<SlotView | null>(() => {
    const id = auth.user?.id
    if (!id || !view.value) return null
    return view.value.slots.find((slot) => slot.user_id === id) ?? null
  })

  const isHost = computed(() => mySlot.value?.is_host ?? false)
  const everyoneReady = computed(
    () => (view.value?.slots.length ?? 0) > 0 && (view.value?.slots.every((s) => s.ready) ?? false),
  )

  function log(entry: Omit<RoomEntry, 'id' | 'time'>): void {
    entries.value.push({
      ...entry,
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      time: new Date().toLocaleTimeString('es-ES', { hour12: false }),
    })
    if (entries.value.length > MAX_ENTRIES) {
      entries.value.splice(0, entries.value.length - MAX_ENTRIES)
    }
  }

  // --- REST ---------------------------------------------------------------

  async function create(seat: SeatRequest): Promise<SessionView> {
    const created = await apiFetch<SessionView>('/api/sessions', {
      method: 'POST',
      body: JSON.stringify(seat),
    })
    view.value = created
    return created
  }

  async function join(payload: JoinSessionRequest): Promise<SessionView> {
    const joined = await apiFetch<SessionView>('/api/sessions/join', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
    view.value = joined
    return joined
  }

  /**
   * Pide un catálogo, insistiendo un poco.
   *
   * Los catálogos se piden UNA vez y se guardan, así que un fallo pasajero
   * no se nota hasta mucho después: la pantalla que los necesitaba se queda
   * muerta el resto de la sesión y el motivo ya no está a la vista. Y en
   * desarrollo pasa constantemente, porque `uvicorn --reload` reinicia el
   * servidor cada vez que se guarda un fichero del backend — cualquier
   * pantalla que se abriera en ese medio segundo se quedaba sin su catálogo.
   *
   * Se reintenta con espera creciente, y solo ante lo que puede arreglarse
   * esperando: un fallo de red o un 5xx. Un 401 o un 404 no mejoran por
   * insistir, así que se propagan en el acto.
   */
  async function catalogue<T>(path: string, attempts = 4): Promise<T> {
    let last: unknown
    for (let attempt = 0; attempt < attempts; attempt += 1) {
      try {
        return await apiFetch<T>(path)
      } catch (error) {
        last = error
        if (error instanceof ApiRequestError && error.status < 500) throw error
        if (attempt < attempts - 1) {
          await new Promise((resume) => setTimeout(resume, 400 * 2 ** attempt))
        }
      }
    }
    throw last
  }

  async function loadScenarios(): Promise<void> {
    if (scenarioCatalogue.value.length) return
    scenarioCatalogue.value = await catalogue<ScenarioInfo[]>('/api/sessions/catalogue/scenarios')
  }

  async function loadDebrief(code: string): Promise<DebriefView> {
    return apiFetch<DebriefView>(`/api/sessions/${code}/debrief`)
  }

  async function loadFaultCatalogue(): Promise<void> {
    if (faultCatalogue.value.length) return
    faultCatalogue.value = await catalogue<FaultInfo[]>('/api/sessions/catalogue/faults')
  }

  async function loadPremisesCatalogue(): Promise<void> {
    if (premisesCatalogue.value.length) return
    premisesCatalogue.value = await catalogue<PremisesInfo[]>('/api/sessions/catalogue/premises')
  }

  async function loadValleyMap(): Promise<void> {
    if (valleyMap.value) return
    try {
      valleyMap.value = await catalogue<ValleyMap>('/api/sessions/catalogue/valle')
      valleyMapError.value = null
    } catch (error) {
      // Se guarda el motivo en vez de propagarlo: quien llama usa `void` y
      // una promesa rechazada sin dueño no la ve nadie. Y el motivo importa
      // — «no se ve nada» no se puede arreglar; «404 en /catalogue/valle»,
      // sí.
      valleyMapError.value = error instanceof Error ? error.message : 'error desconocido'
    }
  }

  async function loadHomeFaultCatalogue(): Promise<void> {
    if (homeFaultCatalogue.value.length) return
    homeFaultCatalogue.value = await catalogue<HomeFaultInfo[]>(
      '/api/sessions/catalogue/home-faults',
    )
  }

  async function load(code: string): Promise<SessionView> {
    const loaded = await apiFetch<SessionView>(`/api/sessions/${code}`)
    view.value = loaded
    return loaded
  }

  // --- Canal --------------------------------------------------------------

  function handle(raw: string): void {
    let parsed: unknown
    try {
      parsed = JSON.parse(raw)
    } catch {
      return
    }
    if (!isSessionMessage(parsed)) return

    switch (parsed.type) {
      case 'session.state':
        view.value = parsed.session
        return
      case 'session.process':
        process.value = parsed
        return
      case 'session.control':
        control.value = parsed
        return
      case 'session.home':
        home.value = parsed
        return
      case 'session.ami':
        ami.value = parsed
        return
      case 'session.enrolment':
        enrolment.value = parsed
        return
      case 'session.command_result':
        commandResults.value.unshift(parsed.result)
        if (commandResults.value.length > 20) commandResults.value.length = 20
        return
      case 'session.comms': {
        // Se sustituye la consola de ese dominio, conservando las demas.
        const rest = comms.value.filter((f) => f.domain !== parsed.domain)
        comms.value = [...rest, parsed].sort((a, b) => a.domain.localeCompare(b.domain))
        return
      }
      case 'session.event':
        events.value.push(parsed.event)
        if (events.value.length > MAX_ENTRIES) {
          events.value.splice(0, events.value.length - MAX_ENTRIES)
        }
        // Y al registro de sala, que es la narración compartida: una alarma
        // que salta o una avería que aparece la tiene que ver todo el
        // equipo, no solo quien está mirando el panel del centro de control.
        log({
          kind: 'notice',
          text: parsed.event.text,
          level: parsed.event.severity === 'alert' ? 'alert' : parsed.event.severity,
        })
        return
      case 'session.notice':
        log({ kind: 'notice', text: parsed.text, level: parsed.level })
        return
      case 'session.chat':
        log({ kind: 'chat', text: parsed.text, author: parsed.display_name, level: 'info' })
        return
      case 'session.error':
        lastError.value = parsed.message
        log({ kind: 'error', text: parsed.message, level: 'alert' })
        return
      case 'session.closed':
        closedReason.value = parsed.reason
        // Cierre limpio: el servidor va a colgar, no hay que reintentar.
        closedByUs = true
        log({ kind: 'notice', text: parsed.reason, level: 'warn' })
        return
    }
  }

  async function connect(code: string): Promise<void> {
    disconnect()
    closedByUs = false
    currentCode = code
    closedReason.value = null
    status.value = 'connecting'

    let ticket: string
    try {
      const response = await apiFetch<WsTicketResponse>(`/api/sessions/${code}/ticket`, {
        method: 'POST',
      })
      ticket = response.ticket
    } catch {
      status.value = 'offline'
      scheduleReconnect()
      return
    }
    if (closedByUs) return

    const ws = new WebSocket(
      `${wsBase()}/api/sessions/${code}/ws?ticket=${encodeURIComponent(ticket)}`,
    )
    socket.value = ws

    ws.onopen = () => {
      retries = 0
      status.value = 'online'
      flushPending()
    }
    ws.onmessage = (event: MessageEvent<unknown>) => {
      if (typeof event.data === 'string') handle(event.data)
    }
    ws.onclose = () => {
      socket.value = null
      status.value = 'offline'
      if (!closedByUs) scheduleReconnect()
    }
  }

  /**
   * Reintento con espera creciente.
   *
   * Reconectar devuelve al jugador a su misma butaca: el servidor la
   * conserva mientras la partida viva, asi que no hay nada que restaurar
   * desde aqui.
   */
  function scheduleReconnect(): void {
    clearTimeout(retryTimer)
    if (currentCode === null) return
    const delay = Math.min(1000 * 2 ** retries, MAX_BACKOFF_MS)
    retries += 1
    retryTimer = setTimeout(() => {
      if (currentCode) void connect(currentCode)
    }, delay)
  }

  /**
   * Cierra el socket sin tocar la cola.
   *
   * `connect()` empieza llamando aqui, asi que vaciarla borraria justo los
   * mandos que se estan esperando a que abra. Lo que caduque se descarta al
   * vaciar; lo que quede vivo cruza un corte breve, que es lo razonable:
   * pulsaste hace dos segundos y el enlace parpadeo.
   */
  function disconnect(): void {
    closedByUs = true
    clearTimeout(retryTimer)
    socket.value?.close()
    socket.value = null
    status.value = 'offline'
  }

  function reset(): void {
    disconnect()
    currentCode = null
    retries = 0
    // Salir de la partida invalida cualquier intencion pendiente.
    pending = []
    view.value = null
    process.value = null
    control.value = null
    home.value = null
    ami.value = null
    enrolment.value = null
    comms.value = []
    commandResults.value = []
    events.value = []
    entries.value = []
    lastError.value = null
  }

  /**
   * Envia un mando, o lo encola si el socket todavia no esta abierto.
   *
   * La sala se pinta con lo que trajo la peticion REST, que llega antes que
   * el WebSocket: durante esas decimas los botones ya estan ahi y responden.
   * Perder ese primer «estoy listo» dejaba la partida sin arrancar sin que
   * nadie supiera por que.
   *
   * Devuelve si el mando queda **aceptado para entrega**, no si ya viajo.
   */
  function send(command: SessionClientCommand): boolean {
    const ws = socket.value
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(command))
      return true
    }

    if (currentCode === null || !QUEUEABLE.has(command.action)) {
      lastError.value = 'Sin enlace con la partida'
      // Al registro, no solo a `lastError`: un mando que no sale tiene que
      // verse donde el jugador ya esta mirando. Callarlo es peor que el
      // propio corte —se queda esperando un efecto que no va a llegar—.
      log({
        kind: 'error',
        level: 'alert',
        text: `Sin enlace: el mando «${command.action}» no ha salido. Repitelo cuando vuelva.`,
      })
      return false
    }

    // Un segundo «estoy listo» sustituye al primero en vez de acumularse:
    // reproducir la pareja dejaria la butaca como estaba y el jugador
    // viendo lo contrario de lo que pulso. El chat si se acumula, que cada
    // mensaje es distinto.
    if (command.action !== 'chat') {
      pending = pending.filter((item) => item.command.action !== command.action)
    }
    pending.push({ command, at: Date.now() })
    if (pending.length > MAX_QUEUED) pending.shift()
    return true
  }

  /** Vacia la cola al abrir el socket, descartando lo que ya caduco. */
  function flushPending(): void {
    const ws = socket.value
    if (!ws || ws.readyState !== WebSocket.OPEN) return

    const queued = pending
    pending = []
    const now = Date.now()
    let expired = 0

    for (const { command, at } of queued) {
      if (now - at > QUEUE_TTL_MS) {
        expired += 1
        continue
      }
      ws.send(JSON.stringify(command))
    }

    if (expired > 0) {
      log({
        kind: 'notice',
        level: 'warn',
        text:
          expired === 1
            ? 'Se descarto un mando pulsado antes de haber enlace: llegaba demasiado tarde.'
            : `Se descartaron ${expired} mandos pulsados antes de haber enlace: llegaban demasiado tarde.`,
      })
    }
  }

  const setReady = (ready: boolean) => send({ action: 'set_ready', ready })
  const setSeat = (role: Role, domain: Domain | null, premises: Premises | null = null) =>
    send({ action: 'set_seat', role, domain, premises })
  const start = () => send({ action: 'start' })
  const pause = () => send({ action: 'pause' })
  const resume = () => send({ action: 'resume' })
  const end = () => send({ action: 'end' })
  const leave = () => send({ action: 'leave' })
  const chat = (text: string) => send({ action: 'chat', text })
  const actuate = (actuator: string, value: number) =>
    send({ action: 'actuate', actuator, value })
  const selectProtocol = (domain: Domain, protocol: string) =>
    send({ action: 'select_protocol', domain, protocol })
  const configureLink = (
    domain: Domain,
    settings: Record<string, string>,
    bindings: Record<string, Record<string, string>>,
  ) => send({ action: 'configure_link', domain, settings, bindings })
  const linkAction = (domain: Domain, operation: 'connect' | 'disconnect') =>
    send({ action: 'link_action', domain, operation })
  const injectFault = (domain: Domain, kind: string, target: string, magnitude: number) =>
    send({ action: 'inject_fault', domain, kind, target, magnitude })
  const clearFault = (domain: Domain, kind: string, target: string) =>
    send({ action: 'clear_fault', domain, kind, target })
  const supervisory = (actuator: string, value: number) => {
    const domain = mySlot.value?.domain
    return domain ? send({ action: 'supervisory', domain, actuator, value }) : false
  }
  const ackAlarm = (alarm: string) => {
    const domain = mySlot.value?.domain
    return domain ? send({ action: 'ack_alarm', domain, alarm }) : false
  }
  /** El usuario enciende o apaga un uso de su acometida. */
  const setAppliance = (appliance: string, on: boolean) =>
    send({ action: 'appliance', appliance, on })
  /** Comunicaciones ata un medidor anunciado a la cabecera de medida. */
  const routeMeter = (niu: string) => send({ action: 'route_meter', niu })
  /** El centro de control resuelve un alta. Rechazar no corta el servicio. */
  const authorizeMeter = (niu: string, allow: boolean) =>
    send({ action: 'authorize_meter', niu, allow })
  /** El anfitrión mete usuarios automáticos en el barrio. */
  const addBot = (premises: Premises, count = 1) =>
    send({ action: 'add_bot', premises, count })
  /** El instructor avería una acometida, o la normaliza. */
  const homeFault = (niu: string, kind: string, on: boolean, magnitude = 0) =>
    send({ action: 'home_fault', niu, kind, on, magnitude })

  /** Reajusta el límite de una alarma. `null` devuelve el de fábrica. */
  const retuneAlarm = (alarm: string, setpoint: number | null) => {
    const domain = mySlot.value?.domain
    return domain ? send({ action: 'retune_alarm', domain, alarm, setpoint }) : false
  }

  return {
    view,
    process,
    control,
    home,
    ami,
    enrolment,
    comms,
    commandResults,
    faultCatalogue,
    premisesCatalogue,
    homeFaultCatalogue,
    scenarioCatalogue,
    valleyMap,
    valleyMapError,
    loadValleyMap,
    loadFaultCatalogue,
    loadPremisesCatalogue,
    loadHomeFaultCatalogue,
    loadScenarios,
    loadDebrief,
    events,
    status,
    entries,
    lastError,
    closedReason,
    mySlot,
    isHost,
    everyoneReady,
    create,
    join,
    load,
    connect,
    disconnect,
    reset,
    setReady,
    setSeat,
    start,
    pause,
    resume,
    end,
    leave,
    chat,
    actuate,
    setAppliance,
    routeMeter,
    authorizeMeter,
    addBot,
    homeFault,
    ackAlarm,
    retuneAlarm,
    supervisory,
    injectFault,
    clearFault,
    selectProtocol,
    configureLink,
    linkAction,
  }
})
