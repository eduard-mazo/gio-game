<script setup lang="ts">
/**
 * La sala de control, para el puesto de supervision.
 *
 * Cada consola abre su trozo del panel de siempre, filtrado por `section`.
 * La disposicion es la de una sala real: el sinoptico y el anunciador en la
 * pared, las consolas en la tarima, todo el mundo mirando al mismo sitio.
 *
 * Que el anunciador de alarmas este en la pared y no encima del puesto de
 * mando no es adorno: obliga a levantarse para reconocer una alarma, y esa
 * es justo la diferencia entre reconocerla y entenderla.
 */
import { computed, ref } from 'vue'

import ControlPanel, { type ControlSection } from './ControlPanel.vue'
import GioPanel from './GioPanel.vue'
import RoomCanvas from './RoomCanvas.vue'
import { CONTROL_LAYOUT, type Station, type Tone } from '../lib/plantLayouts'
import type { ActuatorView, CommandResult, ControlFrame, EventRecord } from '../contracts'

interface Props {
  frame: ControlFrame | null
  events: EventRecord[]
  actuators: ActuatorView[]
  results: CommandResult[]
}

const props = defineProps<Props>()

const emit = defineEmits<{
  ack: [alarm: string]
  command: [actuator: string, value: number]
  retune: [alarm: string, setpoint: number | null]
}>()

const open = ref<Station | null>(null)

const pending = computed(
  () => props.frame?.alarms.filter((a) => a.state !== 'norm').length ?? 0,
)
const unacked = computed(
  () => props.frame?.alarms.filter((a) => a.state === 'unack' || a.state === 'rtn_unack').length ?? 0,
)
const linked = computed(() => props.frame?.link.state === 'established')

const readouts = computed<Record<string, string[]>>(() => {
  const out: Record<string, string[]> = {}
  const frame = props.frame
  if (!frame) return out

  out.mimic = [
    linked.value ? '● ENLACE' : '○ SIN ENLACE',
    `${frame.tags.length} puntos`,
  ]
  // El anunciador dice cuantas hay y cuantas sin reconocer, que son dos
  // cuentas distintas: una alarma reconocida sigue activa.
  out.alarms = pending.value
    ? [`${pending.value} en alarma`, ...(unacked.value ? [`${unacked.value} sin acusar`] : [])]
    : ['Sin alarmas']
  out.commands = [`${props.actuators.length} mandos`]
  out.events = [`${props.events.length} sucesos`]
  out.gio = ['HISTORICO']
  return out
})

const tones = computed<Record<string, Tone>>(() => {
  const out: Record<string, Tone> = {}
  if (!props.frame) return out

  out.alarms = unacked.value > 0 ? 'alarm' : pending.value > 0 ? 'warn' : 'idle'
  // El sinoptico se pone en ambar cuando no llega nada: sus numeros siguen
  // ahi, y esa es justo la situacion en la que no hay que fiarse de ellos.
  out.mimic = linked.value ? 'ok' : 'warn'
  return out
})

const SECTION_ACTIONS: Record<string, string> = {
  mimic: 'Ver puntos',
  alarms: 'Atender alarmas',
  trends: 'Ver tendencias',
  commands: 'Mandar',
  events: 'Ver registro',
  gio: 'Consultar historico',
}

function actionFor(station: Station): string | null {
  return station.section ? (SECTION_ACTIONS[station.section] ?? 'Abrir') : null
}
</script>

<template>
  <RoomCanvas
    v-model:open="open"
    character="chief"
    :layout="CONTROL_LAYOUT"
    :title="frame?.name ?? 'Centro de control'"
    :readouts="readouts"
    :tones="tones"
    :action-for="actionFor"
    idle-hint="Recorre la sala hasta una consola para abrirla."
    @act="(station) => (open = station)"
  >
    <template #console="{ station }">
      <!--
        GIO no es una seccion del panel de supervision: es otro componente,
        con su propio origen de datos. La consola del historiador no se come
        el estado del proceso, y el panel de supervision no sabe consultar
        hacia atras. Por eso se ramifica aqui en vez de anadirle una seccion
        mas a ControlPanel.
      -->
      <GioPanel v-if="station.section === 'gio'" />
      <ControlPanel
        v-else
        :frame="frame"
        :events="events"
        :actuators="actuators"
        :results="results"
        :section="station.section as ControlSection"
        @ack="(alarm) => emit('ack', alarm)"
        @command="(actuator, value) => emit('command', actuator, value)"
        @retune="(alarm, setpoint) => emit('retune', alarm, setpoint)"
      />
    </template>
  </RoomCanvas>
</template>
