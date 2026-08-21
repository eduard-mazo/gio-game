<script setup lang="ts">
/**
 * La nave de proceso, para el operario de campo.
 *
 * Solo pone el significado: que se rotula sobre cada equipo, cuando esta en
 * alarma y que pasa al accionarlo. Recorrerla es cosa de `RoomCanvas`.
 *
 * La diferencia con el modo individual no es el dibujo: es de donde salen
 * los datos y a donde van las ordenes. Aqui no hay simulacion en el
 * navegador. Cada 200 ms llega un `ProcessFrame` del servidor y esto lo
 * pinta; accionar un equipo emite el **mismo** mando que el boton del panel,
 * por el mismo camino, con la misma autorizacion. El personaje no es una via
 * alternativa: es otra forma de pulsar el mismo boton.
 *
 * Andar hasta el equipo es la parte que ensena. En el panel, arrancar la
 * bomba y rearmar el bloqueo estan a dos centimetros; en la nave estan a dos
 * extremos, y hay que decidir a cual se va primero.
 */
import { computed, ref } from 'vue'

import RoomCanvas from './RoomCanvas.vue'
import SetpointInput from './SetpointInput.vue'
import { PLANT_LAYOUTS, type Station, type Tone } from '../lib/plantLayouts'
import type { ActuatorView, Domain, ProcessFrame, VariableView } from '../contracts'

interface Props {
  domain: Domain
  frame: ProcessFrame | null
}

const props = defineProps<Props>()

const emit = defineEmits<{
  /** Mismo contrato que el panel: (clave del actuador, valor). */
  actuate: [actuator: string, value: number]
}>()

const layout = computed(() => PLANT_LAYOUTS[props.domain])

/** Puesto con el control local abierto. Solo los mandos continuos lo abren. */
const open = ref<Station | null>(null)

/** El actuador vivo de un puesto, tal y como viene en la ultima foto. */
function actuatorOf(station: Station | null): ActuatorView | null {
  if (!station?.actuator) return null
  return props.frame?.actuators.find((a) => a.key === station.actuator) ?? null
}

const openActuator = computed(() => actuatorOf(open.value))

/** Una lectura, como se rotula sobre el equipo. */
function format(v: VariableView): string {
  if (v.kind === 'digital') return `${v.value >= 0.5 ? '●' : '○'} ${v.tag}`
  return `${v.tag} ${v.value.toFixed(v.precision)}${v.unit ? ` ${v.unit}` : ''}`
}

const readouts = computed<Record<string, string[]>>(() => {
  const values = new Map(props.frame?.variables.map((v) => [v.tag, v]) ?? [])
  const out: Record<string, string[]> = {}
  for (const station of layout.value.stations) {
    out[station.id] = station.readouts
      .map((tag) => values.get(tag))
      .filter((v): v is VariableView => v !== undefined)
      .map(format)
  }
  return out
})

const tones = computed<Record<string, Tone>>(() => {
  const values = new Map(props.frame?.variables.map((v) => [v.tag, v]) ?? [])
  const active = new Set(props.frame?.alarms.filter((a) => a.active).map((a) => a.tag) ?? [])
  const out: Record<string, Tone> = {}

  for (const station of layout.value.stations) {
    if (station.readouts.some((tag) => active.has(tag))) {
      out[station.id] = 'alarm'
      continue
    }
    // Un transmisor averiado no dispara alarma: da un numero creible. Que
    // el equipo se marque en ambar es lo unico que avisa de que no hay que
    // fiarse de lo que se lee ahi.
    if (station.readouts.some((tag) => values.get(tag)?.good === false)) {
      out[station.id] = 'warn'
      continue
    }
    const actuator = actuatorOf(station)
    out[station.id] = actuator && actuator.value >= 0.5 ? 'ok' : 'idle'
  }
  return out
})

/** El pie dice lo que va a pasar, no «usar». */
function actionFor(station: Station): string | null {
  const actuator = actuatorOf(station)
  if (!actuator) return null
  if (actuator.kind === 'analog') return 'Ajustar'
  return actuator.value >= 0.5 ? actuator.off_label : actuator.on_label
}

function act(station: Station): void {
  const actuator = actuatorOf(station)
  if (!actuator) return

  if (actuator.kind === 'binary') {
    emit('actuate', actuator.key, actuator.value >= 0.5 ? 0 : 1)
    return
  }
  // Un mando continuo no se «pulsa»: se abre el control local del lazo, que
  // es lo que hay junto al equipo en una planta —un potenciometro, no un
  // interruptor—.
  open.value = station
}

/** La consola local emite la consigna ya acotada y cuadrada con el paso. */
function command(value: number): void {
  const actuator = openActuator.value
  if (actuator) emit('actuate', actuator.key, value)
}
</script>

<template>
  <RoomCanvas
    v-model:open="open"
    character="worker"
    :layout="layout"
    :title="frame?.name ?? 'Planta'"
    :readouts="readouts"
    :tones="tones"
    :action-for="actionFor"
    idle-hint="Recorre la planta hasta un equipo para accionarlo."
    @act="act"
  >
    <template #console>
      <div v-if="openActuator">
        <p class="font-mono text-3xl tabular-nums text-signal-data">
          {{ openActuator.value.toFixed(openActuator.step < 1 ? 1 : 0) }}
          <span class="text-sm text-slate-500">{{ openActuator.unit }}</span>
        </p>

        <SetpointInput
          class="mt-3"
          large
          :model-value="openActuator.value"
          :minimum="openActuator.minimum"
          :maximum="openActuator.maximum"
          :step="openActuator.step"
          :unit="openActuator.unit"
          :tag="openActuator.tag"
          @commit="command"
        />

        <div class="mt-2 flex justify-between font-mono text-[10px] text-slate-600">
          <span>{{ openActuator.minimum }}{{ openActuator.unit }}</span>
          <span>{{ openActuator.maximum }}{{ openActuator.unit }}</span>
        </div>
      </div>
    </template>
  </RoomCanvas>
</template>
