<script setup lang="ts">
/**
 * La sala de una partida.
 *
 * Mientras está en espera muestra las butacas y los mandos del anfitrión.
 * En marcha da paso a la planta, con la barra de la partida encima. El
 * estado siempre viene del servidor: aquí no se calcula nada.
 */
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import AmiPanel from '../components/AmiPanel.vue'
import CommsCanvas from '../components/CommsCanvas.vue'
import CommsPanel from '../components/CommsPanel.vue'
import ControlCanvas from '../components/ControlCanvas.vue'
import EnrolmentQueue from '../components/EnrolmentQueue.vue'
import FieldCanvas from '../components/FieldCanvas.vue'
import HomePanel from '../components/HomePanel.vue'
import RoleGuide from '../components/RoleGuide.vue'
import InstructorPanel from '../components/InstructorPanel.vue'
import ControlPanel from '../components/ControlPanel.vue'
import GioPanel from '../components/GioPanel.vue'
import ProcessPanel from '../components/ProcessPanel.vue'
import SeatPicker from '../components/SeatPicker.vue'
import ValleyPanel from '../components/ValleyPanel.vue'
import type { Domain, Premises, Role } from '../contracts'
import { ROLE_LABELS, formatCode, seatLabel } from '../lib/labels'
import { useSessionStore } from '../stores/session'

const route = useRoute()
const router = useRouter()
const session = useSessionStore()

const code = String(route.params.code ?? '').toUpperCase()

const chatText = ref('')
const roomLog = ref<HTMLElement | null>(null)
const copied = ref(false)

const running = computed(
  () => session.view?.status === 'running' || session.view?.status === 'paused',
)

// El proceso viaja por el propio canal de la partida: no hace falta un
// segundo socket. Y solo llega si esta butaca opera un proceso — el resto
// de puestos no reciben nada porque el servidor no se lo envia.
const isFieldOperator = computed(() => session.mySlot?.role === 'process_operator')
const isControlCentre = computed(() => session.mySlot?.role === 'control_center')
const isCommsOperator = computed(() => session.mySlot?.role === 'comms_operator')
/**
 * El usuario del servicio.
 *
 * No tiene nave que recorrer ni panel que conmutar: tiene un recibo. Por eso
 * es el único puesto sin selector de vista — ofrecerle uno con una sola
 * opción sería enseñar un mando que no hace nada.
 */
const isConsumer = computed(() => session.mySlot?.role === 'consumer')

/**
 * Como mira su puesto cada jugador.
 *
 * «Sala» es recorrerla con el personaje: hay que llegar hasta el equipo o el
 * armario para tocarlo, y eso ensena el sitio que ocupa cada cosa y lo que
 * cuesta ir de una a otra. «Panel» es la lista completa de un vistazo, y
 * sigue siendo la vista de trabajo cuando algo se tuerce.
 *
 * Ninguna sustituye a la otra y las dos emiten los mismos mandos por el
 * mismo camino, asi que se conmuta y se recuerda la eleccion. Vale para los
 * tres puestos: campo, comunicaciones y centro de control.
 *
 * «GIO» es una tercera y solo la tiene el centro de control: el historiador
 * mira hacia atras y las otras dos miran a lo que esta pasando. Tambien se
 * llega a el andando, en el armario GIO-01 de la sala.
 */
type SeatView = 'room' | 'panel' | 'gio' | 'ami' | 'mapa' | 'altas'
const seatView = ref<SeatView>(
  (localStorage.getItem('irs.seatView') as SeatView | null) ?? 'room',
)
watch(seatView, (v) => localStorage.setItem('irs.seatView', v))

/**
 * Las vistas que ofrece esta butaca.
 *
 * Si alguien dejo guardado «gio» y luego se sienta en campo, la vista
 * guardada no existe en su puesto: se cae a la sala en vez de dejar la
 * pantalla en blanco.
 */
const seatViews = computed<readonly SeatView[]>(() => {
  // El barrio es una vista más, no un panel escondido: el centro de control
  // tiene su balance de pérdidas y comunicaciones, su cola de altas.
  if (isControlCentre.value) return ['room', 'panel', 'ami', 'mapa', 'gio'] as const
  if (isCommsOperator.value) return ['room', 'panel', 'altas'] as const
  if (isConsumer.value) return [] as const
  return ['room', 'panel'] as const
})
watch(
  seatViews,
  (disponibles) => {
    if (!disponibles.includes(seatView.value)) seatView.value = 'room'
  },
  { immediate: true },
)

const VIEW_LABELS: Record<SeatView, string> = {
  room: '',  // lo pone `roomLabel`: la nave y la sala no se llaman igual
  panel: 'Panel',
  gio: 'GIO',
  ami: 'Barrio',
  mapa: 'Valle',
  altas: 'Altas',
}

/** El operario de campo no esta en una sala: esta en la nave. */
const roomLabel = computed(() => (isFieldOperator.value ? 'Planta' : 'Sala'))

void session.connect(code)
void session.loadFaultCatalogue()
void session.loadPremisesCatalogue()
void session.loadHomeFaultCatalogue()

/**
 * El plano del valle se pide al abrir su pestaña, no al entrar en la sala.
 *
 * Dos motivos. Uno, que solo lo mira el centro de control: cargarlo para un
 * operario de campo es tráfico que nadie va a ver. Y dos, el importante: si
 * la petición falla —el backend reiniciándose, un CORS mal puesto— pedirla
 * una sola vez al montar la vista dejaba esa pantalla muerta hasta recargar
 * la página. Volver a la pestaña vuelve a intentarlo.
 */
watch(
  seatView,
  (vista) => {
    if (vista === 'mapa') void session.loadValleyMap()
  },
  { immediate: true },
)

/** Vuelve al vestíbulo cuando el anfitrión cierra la partida. */
watch(
  () => session.closedReason,
  async (reason) => {
    // Al terminar se va al debriefing, no al vestíbulo: el repaso es parte
    // del ejercicio, no un extra que haya que ir a buscar.
    if (reason) await router.push({ name: 'debrief', params: { code } })
  },
)

watch(
  () => session.entries.length,
  async () => {
    await nextTick()
    if (roomLog.value) roomLog.value.scrollTop = roomLog.value.scrollHeight
  },
)

const seatRole = ref<Role>('process_operator')
const seatDomain = ref<Domain | null>('water')
const seatPremises = ref<Premises | null>(null)
const changingSeat = ref(false)

// Al abrir el cambio de puesto, parte del que ya se ocupa.
watch(changingSeat, (open) => {
  if (open && session.mySlot) {
    seatRole.value = session.mySlot.role
    seatDomain.value = session.mySlot.domain ?? null
    seatPremises.value = session.mySlot.premises ?? null
  }
})

function applySeat(): void {
  session.setSeat(seatRole.value, seatDomain.value, seatPremises.value)
  changingSeat.value = false
}

function sendChat(): void {
  const text = chatText.value.trim()
  if (!text) return
  session.chat(text)
  chatText.value = ''
}

async function copyCode(): Promise<void> {
  try {
    await navigator.clipboard.writeText(code)
    copied.value = true
    setTimeout(() => (copied.value = false), 1500)
  } catch {
    // Sin permiso de portapapeles el código sigue visible para copiarlo a mano.
  }
}

async function leaveSession(): Promise<void> {
  session.leave()
  session.reset()
  await router.push({ name: 'lobby' })
}

onBeforeUnmount(() => session.disconnect())

const logColor: Record<'info' | 'ok' | 'warn' | 'alert', string> = {
  info: 'text-slate-400',
  ok: 'text-signal-ok',
  warn: 'text-signal-warn',
  alert: 'text-signal-alert',
}

const statusLabel: Record<string, string> = {
  lobby: 'En espera',
  running: 'En marcha',
  paused: 'En pausa',
  ended: 'Terminada',
}
</script>

<template>
  <div class="flex h-[100dvh] flex-col bg-panel-900">
    <!-- Barra de la partida -->
    <nav
      class="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-slate-800 bg-panel-800 px-5 py-2.5"
    >
      <div class="flex items-center gap-4">
        <button
          type="button"
          class="flex items-center gap-2 rounded border border-slate-700 px-2.5 py-1 transition-colors hover:border-signal-data/50 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
          :title="copied ? 'Copiado' : 'Copiar el código'"
          @click="copyCode"
        >
          <span class="ind-label">Código</span>
          <span class="font-mono text-sm tracking-[0.2em] text-slate-100">
            {{ formatCode(code) }}
          </span>
          <span class="font-mono text-[9px] text-slate-500">{{ copied ? '✓' : '⧉' }}</span>
        </button>

        <span
          class="flex items-center gap-1.5 rounded border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider"
          :class="
            session.status === 'online'
              ? 'border-signal-ok/40 bg-signal-ok/10 text-signal-ok'
              : 'border-signal-warn/40 bg-signal-warn/10 text-signal-warn'
          "
        >
          <span class="h-1.5 w-1.5 rounded-full bg-current"></span>
          {{ statusLabel[session.view?.status ?? 'lobby'] }}
        </span>
      </div>

      <div class="flex items-center gap-2">
        <!-- La cartilla del puesto. Se abre sola la primera vez que alguien
             se sienta aquí y luego vive en este botón. -->
        <RoleGuide
          v-if="session.mySlot"
          :role="session.mySlot.role"
          :domain="session.mySlot.domain"
          :premises="session.mySlot.premises"
          :scenario="session.view?.scenario"
          :code="code"
        />

        <!-- Mandos del anfitrión -->
        <template v-if="session.isHost">
          <button
            v-if="session.view?.status === 'lobby'"
            type="button"
            :disabled="!session.everyoneReady"
            class="rounded border border-signal-ok/60 bg-signal-ok/15 px-3 py-1.5 font-mono text-[11px] font-semibold uppercase tracking-wider text-signal-ok transition-colors hover:bg-signal-ok/25 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data disabled:cursor-not-allowed disabled:border-slate-700 disabled:bg-panel-700 disabled:text-slate-600"
            :title="session.everyoneReady ? '' : 'Faltan jugadores por confirmar'"
            @click="session.start()"
          >
            Empezar
          </button>
          <button
            v-else-if="session.view?.status === 'running'"
            type="button"
            class="rounded border border-signal-warn/60 bg-signal-warn/15 px-3 py-1.5 font-mono text-[11px] uppercase tracking-wider text-signal-warn transition-colors hover:bg-signal-warn/25 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
            @click="session.pause()"
          >
            Pausar
          </button>
          <button
            v-else-if="session.view?.status === 'paused'"
            type="button"
            class="rounded border border-signal-ok/60 bg-signal-ok/15 px-3 py-1.5 font-mono text-[11px] uppercase tracking-wider text-signal-ok transition-colors hover:bg-signal-ok/25 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
            @click="session.resume()"
          >
            Reanudar
          </button>
          <button
            type="button"
            class="rounded border border-slate-700 px-3 py-1.5 font-mono text-[11px] uppercase tracking-wider text-slate-400 transition-colors hover:border-signal-alert/50 hover:text-signal-alert focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
            @click="session.end()"
          >
            Terminar
          </button>
        </template>

        <button
          type="button"
          class="rounded border border-slate-700 px-3 py-1.5 font-mono text-[11px] uppercase tracking-wider text-slate-400 transition-colors hover:border-signal-alert/50 hover:text-signal-alert focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
          @click="leaveSession"
        >
          Abandonar
        </button>
      </div>
    </nav>

    <!-- Aviso de pausa -->
    <p
      v-if="session.view?.status === 'paused'"
      role="status"
      class="shrink-0 border-b border-signal-warn/30 bg-signal-warn/10 px-5 py-1.5 text-center font-mono text-[11px] uppercase tracking-wider text-signal-warn"
    >
      Partida en pausa — esperando al anfitrión
    </p>

    <!--
      En escritorio esto es una sala de control: varios paneles a la vez,
      porque eso es una sala de control. En un movil no cabe, y encogerla es
      lo que la rompia — el puesto se quedaba sin altura y el mando tactil
      acababa cortado por el borde de su tarjeta.

      En vertical se trata la pantalla como lo que el operario lleva de
      verdad: un terminal de mano. El puesto ocupa la pantalla entera y el
      equipo, el instructor y el registro quedan debajo, a un dedo de
      distancia. La rejilla de dos columnas vuelve a partir de `lg`.
    -->
    <main
      class="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4 lg:grid lg:grid-cols-[minmax(0,1fr)_360px] lg:overflow-hidden"
    >
      <!-- Zona principal: sala de espera o planta -->
      <section
        v-if="!running"
        class="ind-card flex min-h-[60svh] shrink-0 flex-col overflow-hidden lg:min-h-0 lg:shrink"
      >
        <header class="shrink-0 border-b border-slate-700/60 bg-panel-700/60 px-4 py-2.5">
          <h2 class="font-mono text-xs uppercase tracking-[0.2em] text-slate-300">
            Sala de espera · {{ session.view?.slots.length ?? 0 }} en la mesa
          </h2>
        </header>

        <ul class="min-h-0 flex-1 divide-y divide-slate-800 overflow-y-auto">
          <li
            v-for="slot in session.view?.slots ?? []"
            :key="slot.id"
            class="flex items-center gap-3 px-4 py-3"
          >
            <!-- Conexión: icono + texto, nunca solo color -->
            <span
              class="flex h-2 w-2 shrink-0 rounded-full"
              :class="slot.connected ? 'bg-signal-ok' : 'bg-slate-600'"
              aria-hidden="true"
            ></span>

            <div class="min-w-0 flex-1">
              <p class="flex items-center gap-2 font-mono text-sm text-slate-100">
                {{ slot.display_name }}
                <span
                  v-if="slot.is_host"
                  class="rounded border border-signal-data/40 bg-signal-data/10 px-1.5 py-px font-mono text-[9px] uppercase tracking-wider text-signal-data"
                >
                  Anfitrión
                </span>
              </p>
              <p class="font-mono text-[11px] text-slate-500">
                {{ seatLabel(slot.role, slot.domain, slot.premises) }}
                <span v-if="slot.niu" class="text-slate-600"> · NIU {{ slot.niu }}</span>
                <span v-if="!slot.connected" class="text-signal-warn"> · sin conexión</span>
              </p>
            </div>

            <span
              class="shrink-0 rounded border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider"
              :class="
                slot.ready
                  ? 'border-signal-ok/40 bg-signal-ok/10 text-signal-ok'
                  : 'border-slate-700 text-slate-500'
              "
            >
              {{ slot.ready ? '✓ Listo' : 'Sin confirmar' }}
            </span>
          </li>
        </ul>

        <!-- Mandos del jugador -->
        <footer class="shrink-0 border-t border-slate-700/60 bg-panel-700/40 p-4">
          <div v-if="changingSeat" class="flex flex-col gap-4">
            <SeatPicker
              v-model:role="seatRole"
              v-model:domain="seatDomain"
              v-model:premises="seatPremises"
              :premises-catalogue="session.premisesCatalogue"
            />
            <div class="flex gap-2">
              <button
                type="button"
                class="flex-1 rounded border border-signal-ok/60 bg-signal-ok/15 px-3 py-2 font-mono text-[11px] uppercase tracking-wider text-signal-ok hover:bg-signal-ok/25 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
                @click="applySeat"
              >
                Ocupar puesto
              </button>
              <button
                type="button"
                class="rounded border border-slate-700 px-3 py-2 font-mono text-[11px] uppercase tracking-wider text-slate-400 hover:text-slate-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
                @click="changingSeat = false"
              >
                Cancelar
              </button>
            </div>
          </div>

          <div v-else class="flex items-center gap-2">
            <button
              type="button"
              class="flex-1 rounded border px-3 py-2.5 font-mono text-xs font-semibold uppercase tracking-wider transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
              :class="
                session.mySlot?.ready
                  ? 'border-signal-warn/60 bg-signal-warn/15 text-signal-warn hover:bg-signal-warn/25'
                  : 'border-signal-ok/60 bg-signal-ok/15 text-signal-ok hover:bg-signal-ok/25'
              "
              @click="session.setReady(!session.mySlot?.ready)"
            >
              {{ session.mySlot?.ready ? 'Ya no estoy listo' : 'Estoy listo' }}
            </button>
            <button
              type="button"
              class="rounded border border-slate-700 px-3 py-2.5 font-mono text-[11px] uppercase tracking-wider text-slate-400 transition-colors hover:border-signal-data/50 hover:text-slate-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
              @click="changingSeat = true"
            >
              Cambiar puesto
            </button>
          </div>
        </footer>
      </section>

      <!-- Partida en marcha: el puesto que ocupa esta butaca -->
      <!-- El puesto manda: su altura la fija el suelo de su propia escena y
           no una fraccion de pantalla, para que en apaisado el mando tactil
           siga cayendo por encima del pliegue. Lo que asome del equipo por
           debajo hace de aviso de que hay mas. -->
      <div v-else class="flex shrink-0 flex-col gap-2 lg:min-h-0 lg:flex-1">
        <div v-if="seatViews.length > 1" class="flex shrink-0 justify-end">
          <div class="inline-flex rounded border border-slate-700 p-0.5">
            <button
              v-for="option in seatViews"
              :key="option"
              type="button"
              :aria-pressed="seatView === option"
              class="rounded px-3 py-1 font-mono text-[10px] uppercase tracking-wider transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
              :class="
                seatView === option
                  ? 'bg-signal-data/15 text-signal-data'
                  : 'text-slate-500 hover:text-slate-300'
              "
              @click="seatView = option"
            >
              {{ option === 'room' ? roomLabel : VIEW_LABELS[option] }}
            </button>
          </div>
        </div>

        <!--
          Campo. La clave por dominio reconstruye la escena al cambiar de
          butaca: cada planta tiene su propia disposicion y reaprovechar el
          mundo anterior dejaria equipos de agua en una subestacion.
        -->
        <template v-if="isFieldOperator">
          <FieldCanvas
            v-if="seatView === 'room' && session.mySlot?.domain"
            :key="session.mySlot.domain"
            :domain="session.mySlot.domain"
            :frame="session.process"
            @actuate="session.actuate"
          />
          <ProcessPanel v-else :frame="session.process" @actuate="session.actuate" />
        </template>

        <!-- El usuario del servicio: su recibo, y nada más -->
        <template v-else-if="isConsumer">
          <HomePanel :frame="session.home" @appliance="session.setAppliance" />
        </template>

        <!-- Centro de control: lo que el enlace entrega, con calidad -->
        <template v-else-if="isControlCentre">
          <ControlCanvas
            v-if="seatView === 'room'"
            :frame="session.control"
            :events="session.events"
            :actuators="session.control?.commands ?? []"
            :results="session.commandResults"
            @ack="session.ackAlarm"
            @command="session.supervisory"
            @retune="session.retuneAlarm"
          />
          <ControlPanel
            v-else-if="seatView === 'panel'"
            :frame="session.control"
            :events="session.events"
            :actuators="session.control?.commands ?? []"
            :results="session.commandResults"
            @ack="session.ackAlarm"
            @command="session.supervisory"
            @retune="session.retuneAlarm"
          />
          <!-- El barrio: quién consume, cuánto de eso se está midiendo y
               qué falta por cuadrar. -->
          <AmiPanel
            v-else-if="seatView === 'ami'"
            :frame="session.ami"
            @authorize="session.authorizeMeter"
          />
          <!-- El mismo balance, sobre el valle: el panel dice cuánto se
               pierde y el mapa dice dónde ir a buscarlo. -->
          <ValleyPanel
            v-else-if="seatView === 'mapa'"
            :map="session.valleyMap"
            :failed="session.valleyMapFailed"
            :frame="session.ami"
            @authorize="session.authorizeMeter"
            @reload="session.loadValleyMap()"
          />
          <!-- El historiador. No recibe nada por el socket de la partida:
               consulta por HTTP, porque pregunta por lo que ya paso. -->
          <GioPanel v-else />
        </template>

        <!-- Comunicaciones: el puente entre campo y control -->
        <template v-else-if="isCommsOperator">
          <CommsCanvas
            v-if="seatView === 'room'"
            :frames="session.comms"
            @select-protocol="(d, p) => session.selectProtocol(d as Domain, p)"
            @configure="(d, s, b) => session.configureLink(d as Domain, s, b)"
            @link-action="(d, op) => session.linkAction(d as Domain, op)"
          />
          <EnrolmentQueue
            v-else-if="seatView === 'altas'"
            :frame="session.enrolment"
            @route="session.routeMeter"
          />
          <CommsPanel
            v-else
            :frames="session.comms"
            @select-protocol="(d, p) => session.selectProtocol(d as Domain, p)"
            @configure="(d, s, b) => session.configureLink(d as Domain, s, b)"
            @link-action="(d, op) => session.linkAction(d as Domain, op)"
          />
        </template>
      </div>

      <!-- Columna derecha: quién está, averías y registro -->
      <aside class="flex shrink-0 flex-col gap-4 lg:min-h-0">
        <section
          class="ind-card flex flex-col overflow-hidden"
          :class="running ? 'h-[220px] shrink-0 lg:h-auto lg:min-h-0 lg:flex-1' : 'h-[220px] shrink-0'"
        >
          <header
            class="flex shrink-0 items-center justify-between border-b border-slate-700/60 bg-panel-700/60 px-3 py-1.5"
          >
            <span class="ind-label">Equipo</span>
            <span class="font-mono text-[10px] text-slate-600">
              {{ session.mySlot ? ROLE_LABELS[session.mySlot.role] : 'Puesto' }}
            </span>
          </header>

          <ul class="min-h-0 flex-1 divide-y divide-slate-800 overflow-y-auto">
            <li
              v-for="slot in session.view?.slots ?? []"
              :key="slot.id"
              class="flex items-center gap-2.5 px-3 py-2"
            >
              <!-- Conexión: icono + texto, nunca solo color -->
              <span
                class="flex h-2 w-2 shrink-0 rounded-full"
                :class="slot.connected ? 'bg-signal-ok' : 'bg-slate-600'"
                aria-hidden="true"
              ></span>

              <div class="min-w-0 flex-1">
                <p class="truncate font-mono text-xs text-slate-200">
                  {{ slot.display_name }}
                </p>
                <p class="ind-label mt-0.5">
                  {{ seatLabel(slot.role, slot.domain, slot.premises) }}
                </p>
              </div>

              <span
                v-if="!slot.connected"
                class="shrink-0 font-mono text-[9px] uppercase tracking-wider text-signal-warn"
              >
                sin conexión
              </span>
            </li>
          </ul>
        </section>

        <InstructorPanel
          v-if="session.isHost && running"
          class="shrink-0"
          :catalogue="session.faultCatalogue"
          :home-catalogue="session.homeFaultCatalogue"
          :ami="session.ami"
          :slots="session.view?.slots ?? []"
          @inject="(d, k, t, m) => session.injectFault(d as Domain, k, t, m)"
          @clear="(d, k, t) => session.clearFault(d as Domain, k, t)"
          @add-bot="(p, n) => session.addBot(p, n)"
          @home-fault="(niu, k, on) => session.homeFault(niu, k, on)"
        />

        <!-- Registro de la sala y chat -->
        <section
          class="ind-card flex flex-col overflow-hidden"
          :class="running ? 'h-[240px] shrink-0' : 'min-h-0 flex-1'"
        >
          <header
            class="flex shrink-0 items-center justify-between border-b border-slate-700/60 bg-panel-700/60 px-3 py-1.5"
          >
            <span class="ind-label">sala.log</span>
            <span class="font-mono text-[10px] text-slate-600">
              {{ session.view?.slots.filter((s) => s.connected).length ?? 0 }} en línea
            </span>
          </header>

          <div
            ref="roomLog"
            class="min-h-0 flex-1 overflow-y-auto bg-black/40 px-3 py-2 font-mono text-[11px] leading-[1.5]"
          >
            <p v-for="entry in session.entries" :key="entry.id" class="break-words">
              <span class="text-slate-700">{{ entry.time }}</span>
              <template v-if="entry.kind === 'chat'">
                <span class="text-signal-data"> {{ entry.author }}:</span>
                <span class="text-slate-200"> {{ entry.text }}</span>
              </template>
              <span v-else :class="logColor[entry.level]"> {{ entry.text }}</span>
            </p>
            <p v-if="!session.entries.length" class="text-slate-700">
              Sin actividad todavía.
            </p>
          </div>

          <form
            class="flex shrink-0 gap-2 border-t border-slate-700/60 p-2"
            @submit.prevent="sendChat"
          >
            <label for="chat" class="sr-only">Mensaje para el equipo</label>
            <input
              id="chat"
              v-model="chatText"
              maxlength="280"
              autocomplete="off"
              placeholder="Mensaje al equipo…"
              class="min-w-0 flex-1 rounded border border-slate-700 bg-panel-900 px-2.5 py-1.5 font-mono text-[11px] text-slate-100 placeholder:text-slate-600 focus:border-signal-data/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
            />
            <button
              type="submit"
              :disabled="!chatText.trim()"
              class="rounded border border-slate-700 px-3 font-mono text-[10px] uppercase tracking-wider text-slate-400 transition-colors hover:border-signal-data/50 hover:text-slate-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data disabled:cursor-not-allowed disabled:text-slate-700"
            >
              Enviar
            </button>
          </form>
        </section>
      </aside>
    </main>
  </div>
</template>
