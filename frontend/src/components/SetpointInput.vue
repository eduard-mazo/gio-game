<script setup lang="ts">
/**
 * Consigna analogica: barra **y** casilla.
 *
 * La barra es para buscar, la casilla para acertar. Con una escala de 0 a
 * 5 bar y paso 0,1 la barra tiene cincuenta posiciones en unos cien
 * pixeles: pedir 4,3 con el raton es una punteria que nadie deberia tener
 * que tener, y en un movil es imposible. Un puesto de consigna real lleva
 * teclado numerico por esta razon exacta.
 *
 * El problema de una casilla en esta pantalla
 * -------------------------------------------
 * El valor llega del servidor cinco veces por segundo. Si la casilla
 * estuviera atada a el, cada tecla que se escribiera se borraria en el
 * fotograma siguiente: se teclea «4», llega la foto y vuelve a poner «4.0»
 * con el cursor al final, se teclea «.3» y sale «4.0.3».
 *
 * Asi que mientras el campo tiene el foco manda lo que hay escrito, y en
 * cuanto se suelta vuelve a mandar el servidor. Es la misma regla que
 * gobierna un teclado de consigna de verdad: lo que se teclea no es la
 * consigna hasta que se valida.
 */
import { computed, ref, watch } from 'vue'

interface Props {
  /** Posicion actual, tal y como la cuenta el proceso. */
  modelValue: number
  minimum: number
  maximum: number
  step: number
  unit?: string
  /** Etiqueta ISA del lazo, para nombrar los campos a un lector de pantalla. */
  tag: string
  /** Version alta, para la consola local que se abre junto al equipo. */
  large?: boolean
}

const props = withDefaults(defineProps<Props>(), { unit: '', large: false })

/** Se emite una consigna ya acotada y ajustada al paso. */
const emit = defineEmits<{ commit: [value: number] }>()

const editing = ref(false)
const draft = ref('')
const input = ref<HTMLInputElement | null>(null)

/** Decimales que exige el paso: 0,1 pide uno; 5 no pide ninguno. */
const decimals = computed(() => {
  const [, fraction = ''] = String(props.step).split('.')
  return fraction.length
})

const shown = computed(() =>
  editing.value ? draft.value : props.modelValue.toFixed(decimals.value),
)

/** Acota al rango y cuadra con el paso, que es lo que hara el proceso. */
function settle(raw: number): number {
  const clamped = Math.min(props.maximum, Math.max(props.minimum, raw))
  const snapped = props.minimum + Math.round((clamped - props.minimum) / props.step) * props.step
  return Number(snapped.toFixed(decimals.value))
}

function commit(): void {
  const parsed = Number(draft.value.replace(',', '.'))
  editing.value = false
  // Un campo vacio o con letras no es una consigna de cero: se descarta y
  // el campo vuelve a lo que dice el proceso.
  if (draft.value.trim() === '' || Number.isNaN(parsed)) return
  const value = settle(parsed)
  if (value !== props.modelValue) emit('commit', value)
}

function begin(): void {
  editing.value = true
  draft.value = props.modelValue.toFixed(decimals.value)
}

function cancel(): void {
  editing.value = false
  input.value?.blur()
}

function nudge(direction: 1 | -1): void {
  emit('commit', settle(props.modelValue + direction * props.step))
}

function slide(event: Event): void {
  emit('commit', settle(Number((event.target as HTMLInputElement).value)))
}

// Si el proceso deja de existir bajo el campo —cambio de butaca, partida
// cerrada— no tiene sentido seguir editando algo que ya no esta.
watch(
  () => props.tag,
  () => (editing.value = false),
)
</script>

<template>
  <div class="flex items-center gap-2" :class="large ? 'gap-3' : ''">
    <button
      type="button"
      :aria-label="`Bajar ${tag}`"
      class="shrink-0 rounded border border-slate-600 font-mono text-slate-200 transition-colors hover:border-signal-data/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data disabled:opacity-30"
      :class="large ? 'h-11 w-11 text-lg' : 'h-7 w-7 text-sm'"
      :disabled="modelValue <= minimum"
      @click="nudge(-1)"
    >
      −
    </button>

    <input
      type="range"
      :class="large ? 'h-11 flex-1' : 'w-20 sm:w-24'"
      class="accent-signal-data focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
      :min="minimum"
      :max="maximum"
      :step="step"
      :value="modelValue"
      :aria-label="`Consigna de ${tag}, deslizador`"
      @change="slide"
    />

    <button
      type="button"
      :aria-label="`Subir ${tag}`"
      class="shrink-0 rounded border border-slate-600 font-mono text-slate-200 transition-colors hover:border-signal-data/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data disabled:opacity-30"
      :class="large ? 'h-11 w-11 text-lg' : 'h-7 w-7 text-sm'"
      :disabled="modelValue >= maximum"
      @click="nudge(1)"
    >
      +
    </button>

    <!-- La casilla: teclear el valor y validarlo. El borde cambia mientras
         se edita porque en ese momento lo que se ve NO es lo que hace el
         proceso, y eso hay que decirlo. -->
    <label class="sr-only" :for="`sp-${tag}`">Consigna de {{ tag }} en {{ unit || 'unidades' }}</label>
    <input
      :id="`sp-${tag}`"
      ref="input"
      type="text"
      inputmode="decimal"
      autocomplete="off"
      :value="shown"
      :class="[
        large ? 'h-11 w-24 text-base' : 'h-7 w-16 text-xs',
        editing ? 'border-signal-warn text-signal-warn' : 'border-slate-600 text-slate-100',
      ]"
      class="shrink-0 rounded border bg-panel-900 px-2 text-right font-mono tabular-nums focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
      @focus="begin"
      @input="draft = ($event.target as HTMLInputElement).value"
      @keydown.enter.prevent="commit(); input?.blur()"
      @keydown.esc.prevent="cancel"
      @blur="commit"
    />
    <span
      class="shrink-0 font-mono text-slate-500"
      :class="large ? 'text-sm' : 'text-[10px]'"
      >{{ unit }}</span
    >
  </div>
</template>
