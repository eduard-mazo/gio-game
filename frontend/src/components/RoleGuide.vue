<script setup lang="ts">
/**
 * La cartilla del puesto: qué eres, qué se espera de ti y qué falla siempre.
 *
 * Se abre sola **una vez por puesto y partida** y luego queda en un botón de
 * la barra. Abrirla en cada arranque acabaría en un reflejo de cerrarla sin
 * leer, que es como se pierde una instrucción; no abrirla nunca deja a quien
 * se sienta por primera vez mirando una pantalla que no le dice de qué va.
 *
 * La estructura no es decorativa: las cuatro secciones son las cuatro
 * preguntas que hace todo el mundo en su primer turno, y en ese orden.
 * «Primeras maniobras» va numerada porque **sí** es una secuencia; el resto
 * no lleva número porque no lo es.
 */
import { computed, ref, watch } from 'vue'

import type { Role } from '../contracts'
import { ROLE_GUIDE, SCENARIO_GUIDE } from '../lib/guide'
import { seatLabel } from '../lib/labels'

const props = defineProps<{
  role: Role
  domain?: string | null
  premises?: string | null
  /** Clave del guion cargado, si la partida tiene uno. */
  scenario?: string | null
  /** Código de la partida: la marca de «ya leída» es por partida. */
  code: string
}>()

const open = ref(false)
const briefing = computed(() => ROLE_GUIDE[props.role])
const script = computed(() => (props.scenario ? SCENARIO_GUIDE[props.scenario] : undefined))
const angle = computed(() => script.value?.angle[props.role])

/**
 * Marca de leída: puesto + partida.
 *
 * Cambiar de puesto vuelve a abrirla, y con razón: la cartilla de campo no
 * sirve para el centro de control.
 */
const seen = computed(() => `irs.guide.${props.code}.${props.role}`)

watch(
  seen,
  (key) => {
    if (!localStorage.getItem(key)) open.value = true
  },
  { immediate: true },
)

function close(): void {
  localStorage.setItem(seen.value, '1')
  open.value = false
}
</script>

<template>
  <button
    type="button"
    class="rounded border border-slate-700 px-2.5 py-1.5 font-mono text-[10px] uppercase tracking-wider text-slate-400 transition-colors hover:border-signal-data/60 hover:text-signal-data focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
    title="Cómo se juega este puesto"
    @click="open = true"
  >
    Cartilla
  </button>

  <Teleport to="body">
    <div
      v-if="open"
      class="fixed inset-0 z-50 flex justify-end bg-black/70"
      role="dialog"
      aria-modal="true"
      aria-labelledby="cartilla-titulo"
      @click.self="close"
      @keydown.esc="close"
    >
      <article
        class="flex h-full w-full max-w-lg flex-col overflow-hidden border-l border-slate-700 bg-panel-800 shadow-panel"
      >
        <header class="shrink-0 border-b border-slate-700/60 bg-panel-700/60 px-5 py-3.5">
          <p class="ind-label">Cartilla del puesto</p>
          <h2 id="cartilla-titulo" class="mt-1 font-mono text-lg text-slate-100">
            {{ briefing.title }}
          </h2>
          <p class="mt-0.5 font-mono text-[11px] text-slate-500">
            {{ seatLabel(role, domain as never, premises as never) }}
          </p>
          <p class="mt-2 text-[13px] leading-snug text-signal-data">{{ briefing.pitch }}</p>
        </header>

        <div class="min-h-0 flex-1 space-y-6 overflow-y-auto px-5 py-5">
          <!-- El guion primero: es lo que cambia de una partida a otra. -->
          <section v-if="script" class="rounded border border-signal-warn/30 bg-signal-warn/5 p-3.5">
            <p class="ind-label text-signal-warn">El sobre de hoy</p>
            <p class="mt-1.5 text-[13px] leading-relaxed text-slate-300">{{ script.brief }}</p>
            <p v-if="angle" class="mt-2.5 border-t border-signal-warn/20 pt-2.5 text-[13px] leading-relaxed text-slate-200">
              <span class="font-mono text-[10px] uppercase tracking-wider text-signal-warn">
                Tú ·
              </span>
              {{ angle }}
            </p>
          </section>

          <section>
            <p class="ind-label">Qué se espera de ti</p>
            <p class="mt-1.5 text-[13px] leading-relaxed text-slate-300">
              {{ briefing.objective }}
            </p>
          </section>

          <!-- Numerada porque es una secuencia de verdad, no una lista. -->
          <section>
            <p class="ind-label">Primeras maniobras</p>
            <ol class="mt-2 space-y-2.5">
              <li
                v-for="(step, i) in briefing.opening"
                :key="step"
                class="flex gap-3 text-[13px] leading-relaxed text-slate-300"
              >
                <span class="mt-0.5 shrink-0 font-mono text-[11px] tabular-nums text-signal-data">
                  {{ String(i + 1).padStart(2, '0') }}
                </span>
                <span>{{ step }}</span>
              </li>
            </ol>
          </section>

          <section>
            <p class="ind-label">Ten esto a la vista</p>
            <dl class="mt-2 divide-y divide-slate-800 border-y border-slate-800">
              <div v-for="item in briefing.watch" :key="item.tag" class="py-2">
                <dt class="font-mono text-[11px] text-slate-100">{{ item.tag }}</dt>
                <dd class="mt-0.5 text-[12px] leading-snug text-slate-500">{{ item.why }}</dd>
              </div>
            </dl>
          </section>

          <section>
            <p class="ind-label text-signal-alert">Lo que falla siempre</p>
            <ul class="mt-2 space-y-2">
              <li
                v-for="item in briefing.pitfalls"
                :key="item"
                class="border-l-2 border-signal-alert/40 pl-3 text-[13px] leading-relaxed text-slate-400"
              >
                {{ item }}
              </li>
            </ul>
          </section>

          <!-- El vocabulario es la mitad del puesto: si no se dice igual, no
               se entiende, y por radio no hay pantalla que valga. -->
          <section>
            <p class="ind-label">Cómo se dice por radio</p>
            <ul class="mt-2 space-y-1.5">
              <li
                v-for="line in briefing.phrases"
                :key="line"
                class="font-mono text-[12px] leading-relaxed text-slate-400"
              >
                {{ line }}
              </li>
            </ul>
          </section>
        </div>

        <footer class="shrink-0 border-t border-slate-700/60 bg-panel-700/40 px-5 py-3">
          <button
            type="button"
            class="w-full rounded border border-signal-ok/60 bg-signal-ok/15 px-3 py-2.5 font-mono text-[11px] font-semibold uppercase tracking-wider text-signal-ok transition-colors hover:bg-signal-ok/25 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
            @click="close"
          >
            Entendido, a mi puesto
          </button>
          <p class="mt-2 text-center font-mono text-[10px] text-slate-600">
            Vuelve a abrirse desde «Cartilla», en la barra de arriba.
          </p>
        </footer>
      </article>
    </div>
  </Teleport>
</template>
