<script setup lang="ts">
/**
 * La sala de comunicaciones, para el puesto que hace de puente.
 *
 * Cada armario abre el trozo del panel que le corresponde — el mismo
 * componente, filtrado por `section`, no una copia—. Lo que aporta
 * recorrerla es la separacion: el convertidor de protocolo esta en el
 * pasillo frio y el regletero al otro lado del tabique, asi que cambiar de
 * protocolo y rehacer el direccionamiento son dos viajes, que es
 * exactamente lo que son. En el panel estan a un scroll, y por eso es facil
 * cambiar de protocolo y olvidarse de que las direcciones volvieron a su
 * valor de fabrica.
 */
import { computed, ref } from 'vue'

import CommsPanel, { type CommsSection } from './CommsPanel.vue'
import RoomCanvas from './RoomCanvas.vue'
import { COMMS_LAYOUT, type Station, type Tone } from '../lib/plantLayouts'
import type { CommsFrame } from '../contracts'

interface Props {
  frames: CommsFrame[]
}

const props = defineProps<Props>()

const emit = defineEmits<{
  selectProtocol: [domain: string, protocol: string]
  configure: [
    domain: string,
    settings: Record<string, string>,
    bindings: Record<string, Record<string, string>>,
  ]
  linkAction: [domain: string, operation: 'connect' | 'disconnect']
}>()

const open = ref<Station | null>(null)

/**
 * El enlace que se esta atendiendo.
 *
 * La sala es una, aunque haya varios dominios: se muestra el primero, igual
 * que hace el panel. Quien atiende dos plantas cambia de dominio dentro de
 * la consola, no andando.
 */
const active = computed<CommsFrame | null>(() => props.frames[0] ?? null)

const protocolName = computed(
  () => active.value?.available.find((p) => p.key === active.value?.protocol)?.name ?? '—',
)

const readouts = computed<Record<string, string[]>>(() => {
  const out: Record<string, string[]> = {}
  const frame = active.value
  if (!frame) return out

  const { counters } = frame
  out.protocol = [protocolName.value]
  // Estado y contadores rotulados sobre el propio armario del enlace: es lo
  // que se mira desde la puerta antes de decidir a que puesto se va.
  out.link = [
    frame.health.state === 'established' ? '● ENTREGANDO' : '○ SIN ENTREGAR',
    `TX ${counters.published}`,
    `RX ${counters.received}`,
    ...(counters.errors ? [`ERR ${counters.errors}`] : []),
  ]
  out.bindings = [`${frame.bindings.length} señales`]
  out.monitor = [`${frame.frames.length} tramas`]
  return out
})

const tones = computed<Record<string, Tone>>(() => {
  const out: Record<string, Tone> = {}
  const frame = active.value
  if (!frame) return out

  // El enlace es lo unico con estado propio en esta sala, y es el que decide
  // si el centro de control ve algo o no ve nada. Los errores mandan sobre
  // «entregando»: se puede estar entregando y rechazando a la vez.
  const delivering = frame.health.state === 'established'
  out.link = frame.counters.errors > 0 ? 'alarm' : delivering ? 'ok' : 'warn'
  // Y si hay errores, el sitio donde se arreglan casi siempre es el
  // direccionamiento: se marca para que no haya que adivinarlo.
  out.bindings = frame.counters.errors > 0 ? 'warn' : 'idle'
  return out
})

const SECTION_ACTIONS: Record<string, string> = {
  protocol: 'Elegir protocolo',
  settings: 'Configurar',
  bindings: 'Direccionar',
  expected: 'Consultar',
  link: 'Abrir enlace',
  monitor: 'Ver tramas',
}

function actionFor(station: Station): string | null {
  return station.section ? (SECTION_ACTIONS[station.section] ?? 'Abrir') : null
}
</script>

<template>
  <RoomCanvas
    v-model:open="open"
    character="scientist"
    :layout="COMMS_LAYOUT"
    title="Comunicaciones"
    :readouts="readouts"
    :tones="tones"
    :action-for="actionFor"
    idle-hint="Recorre la sala hasta un armario para abrirlo."
    @act="(station) => (open = station)"
  >
    <template #console="{ station }">
      <CommsPanel
        :frames="frames"
        :section="station.section as CommsSection"
        @select-protocol="(d, p) => emit('selectProtocol', d, p)"
        @configure="(d, s, b) => emit('configure', d, s, b)"
        @link-action="(d, op) => emit('linkAction', d, op)"
      />
    </template>
  </RoomCanvas>
</template>
