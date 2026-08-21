<script setup lang="ts">
/**
 * Un emergente que también funciona sin ratón.
 *
 * Los `title` del navegador tardan un segundo largo en aparecer, no salen
 * nunca al tabular y en un móvil no existen. Aquí el disparador es un botón
 * de verdad: se abre al pasar el ratón, al recibir el foco y al pulsarlo,
 * y se cierra con Escape. Ese es todo el motivo de que este componente
 * exista en vez de un atributo.
 *
 * El texto no repite lo que dice el rótulo de al lado. Explica por qué ese
 * mando está ahí, que es lo que no cabe en un rótulo.
 */
import { computed, ref, useId } from 'vue'

import { TIPS } from '../lib/guide'

const props = withDefaults(
  defineProps<{
    /** Clave del diccionario de consejos, o texto suelto en `text`. */
    tip?: string
    text?: string
    /** Hacia dónde se abre. Arriba por defecto: es donde suele haber sitio. */
    placement?: 'top' | 'bottom' | 'left'
  }>(),
  { tip: '', text: '', placement: 'top' },
)

const id = useId()
const open = ref(false)
const body = computed(() => props.text || TIPS[props.tip] || '')

const box = computed(() => {
  if (props.placement === 'bottom') return 'top-full mt-1.5 left-1/2 -translate-x-1/2'
  if (props.placement === 'left') return 'right-full mr-2 top-1/2 -translate-y-1/2'
  return 'bottom-full mb-1.5 left-1/2 -translate-x-1/2'
})
</script>

<template>
  <span v-if="body" class="relative inline-flex">
    <button
      type="button"
      :aria-describedby="open ? id : undefined"
      aria-label="Por qué"
      class="flex h-3.5 w-3.5 items-center justify-center rounded-full border border-slate-600 font-mono text-[8px] leading-none text-slate-500 transition-colors hover:border-signal-data hover:text-signal-data focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
      @mouseenter="open = true"
      @mouseleave="open = false"
      @focus="open = true"
      @blur="open = false"
      @click.stop.prevent="open = !open"
      @keydown.esc="open = false"
    >
      ?
    </button>

    <span
      v-if="open"
      :id="id"
      role="tooltip"
      class="pointer-events-none absolute z-50 w-64 rounded border border-signal-data/40 bg-panel-900/98 px-2.5 py-2 text-left text-[11px] leading-snug text-slate-300 shadow-panel"
      :class="box"
    >
      {{ body }}
    </span>
  </span>
</template>
