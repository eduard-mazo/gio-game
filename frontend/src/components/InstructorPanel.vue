<script setup lang="ts">
/**
 * Panel del instructor: sólo lo ve el anfitrión.
 *
 * No es un cuarto puesto sino una capacidad: quien monta el ejercicio es
 * quien lo altera. Las averías que se inyectan aquí entran **por el mismo
 * sitio** que las del guion, así que para quien las sufre son
 * indistinguibles — y ese es justamente el objetivo.
 *
 * Tiene dos mitades porque hay dos mundos que averiar: la planta y el
 * barrio. La segunda no habla de instrumentos sino de acometidas, y por eso
 * su avería se elige por NIU y no por etiqueta ISA.
 */
import { computed, ref } from 'vue'

import type { AmiFrame, Domain, FaultInfo, HomeFaultInfo, Premises, SlotView } from '../contracts'
import { DOMAIN_LABELS, PREMISES, PREMISES_LABELS } from '../lib/labels'

interface Props {
  catalogue: FaultInfo[]
  slots: SlotView[]
  /** Averías de acometida. Vacío mientras el barrio no exista. */
  homeCatalogue?: HomeFaultInfo[]
  /** Para elegir a quién se le avería algo. Solo lo tiene el anfitrión. */
  ami?: AmiFrame | null
}

const props = withDefaults(defineProps<Props>(), { homeCatalogue: () => [], ami: null })

const emit = defineEmits<{
  inject: [domain: Domain, kind: string, target: string, magnitude: number]
  clear: [domain: Domain, kind: string, target: string]
  addBot: [premises: Premises, count: number]
  homeFault: [niu: string, kind: string, on: boolean]
}>()

const open = ref(false)
const kind = ref('')
const domain = ref<Domain>('water')
const target = ref('')
const magnitude = ref(0.5)

/** Dominios que alguien está operando: no tiene sentido averiar el resto. */
const domains = computed(() =>
  [...new Set(props.slots.filter((s) => s.role === 'process_operator' && s.domain).map((s) => s.domain!))],
)

const selected = computed(() => props.catalogue.find((f) => f.kind === kind.value))
const needsTarget = computed(() => selected.value?.target !== 'enlace')

function fire(): void {
  if (!kind.value) return
  emit('inject', domain.value, kind.value, target.value.trim(), magnitude.value)
}

// --- El barrio ------------------------------------------------------------

const botPremises = ref<Premises>('vivienda')
const botCount = ref(1)
const homeNiu = ref('')
const homeKind = ref('')

/**
 * A quién se le puede averiar algo.
 *
 * Solo las acometidas que la cabecera ya conoce: averiar una que nadie ha
 * enrutado sería poner un ejercicio que no se puede ni empezar a mirar.
 */
const acometidas = computed(() => props.ami?.meters ?? [])
const homeSelected = computed(() => props.homeCatalogue.find((f) => f.kind === homeKind.value))

function breakHome(on: boolean): void {
  if (!homeNiu.value || !homeKind.value) return
  emit('homeFault', homeNiu.value, homeKind.value, on)
}
</script>

<template>
  <section class="ind-card overflow-hidden">
    <button
      type="button"
      class="flex w-full items-center justify-between gap-2 border-b border-slate-700/60 bg-panel-700/60 px-3 py-2 text-left transition-colors hover:bg-panel-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-signal-data"
      @click="open = !open"
    >
      <span class="ind-label">Instructor · inyección de averías</span>
      <span class="font-mono text-[10px] text-slate-500" aria-hidden="true">
        {{ open ? '▾' : '▸' }}
      </span>
    </button>

    <div v-if="open" class="space-y-3 p-3">
      <p class="font-mono text-[10px] leading-relaxed text-slate-600">
        Lo que se inyecta aquí es indistinguible de lo que trae el guion. Nadie
        sabrá si estaba escrito o si lo acabas de hacer tú.
      </p>

      <div class="flex flex-col gap-1.5">
        <label for="fault-kind" class="ind-label">Avería</label>
        <select
          id="fault-kind"
          v-model="kind"
          class="rounded border border-slate-700 bg-panel-900 px-2.5 py-1.5 font-mono text-[11px] text-slate-100 focus:border-signal-data/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
        >
          <option value="">— elige una —</option>
          <option v-for="f in catalogue" :key="f.kind" :value="f.kind">{{ f.name }}</option>
        </select>
        <p v-if="selected" class="font-mono text-[10px] leading-relaxed text-slate-500">
          {{ selected.symptom }}
        </p>
      </div>

      <div class="flex gap-2">
        <div class="flex flex-1 flex-col gap-1.5">
          <label for="fault-domain" class="ind-label">Dominio</label>
          <select
            id="fault-domain"
            v-model="domain"
            class="rounded border border-slate-700 bg-panel-900 px-2.5 py-1.5 font-mono text-[11px] text-slate-100 focus:border-signal-data/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
          >
            <option v-for="d in domains" :key="d" :value="d">{{ DOMAIN_LABELS[d] }}</option>
          </select>
        </div>

        <div v-if="needsTarget" class="flex flex-1 flex-col gap-1.5">
          <label for="fault-target" class="ind-label">
            {{ selected?.target === 'mando' ? 'Actuador' : 'Etiqueta' }}
          </label>
          <input
            id="fault-target"
            v-model="target"
            spellcheck="false"
            placeholder="PT-102"
            class="rounded border border-slate-700 bg-panel-900 px-2.5 py-1.5 font-mono text-[11px] text-slate-100 placeholder:text-slate-700 focus:border-signal-data/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
          />
        </div>
      </div>

      <div v-if="kind === 'sensor_drift' || kind === 'link_latency'" class="flex flex-col gap-1.5">
        <label for="fault-mag" class="ind-label">
          {{ kind === 'sensor_drift' ? 'Deriva por minuto' : 'Retardo (s)' }}
        </label>
        <input
          id="fault-mag"
          v-model.number="magnitude"
          type="number"
          step="0.1"
          class="rounded border border-slate-700 bg-panel-900 px-2.5 py-1.5 font-mono text-[11px] text-slate-100 focus:border-signal-data/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
        />
      </div>

      <div class="flex gap-2">
        <button
          id="fault-inject"
          type="button"
          :disabled="!kind"
          class="flex-1 rounded border border-signal-alert/60 bg-signal-alert/15 px-3 py-2 font-mono text-[11px] font-semibold uppercase tracking-wider text-signal-alert transition-colors hover:bg-signal-alert/25 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data disabled:cursor-not-allowed disabled:border-slate-700 disabled:bg-panel-700 disabled:text-slate-600"
          @click="fire"
        >
          Inyectar
        </button>
        <button
          type="button"
          :disabled="!kind"
          class="rounded border border-slate-700 px-3 py-2 font-mono text-[11px] uppercase tracking-wider text-slate-400 transition-colors hover:border-signal-ok/50 hover:text-signal-ok focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data disabled:cursor-not-allowed disabled:text-slate-700"
          @click="emit('clear', domain, kind, target.trim())"
        >
          Retirar
        </button>
      </div>

      <!-- El barrio. Separado por una regla porque es otro mundo: aquí no se
           avería un instrumento, se avería una casa. -->
      <div class="space-y-3 border-t border-slate-700/60 pt-3">
        <p class="ind-label">El barrio</p>

        <div class="flex items-end gap-2">
          <div class="flex flex-1 flex-col gap-1.5">
            <label for="bot-premises" class="ind-label">Acometida nueva</label>
            <select
              id="bot-premises"
              v-model="botPremises"
              class="rounded border border-slate-700 bg-panel-900 px-2.5 py-1.5 font-mono text-[11px] text-slate-100 focus:border-signal-data/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
            >
              <option v-for="p in PREMISES" :key="p" :value="p">{{ PREMISES_LABELS[p] }}</option>
            </select>
          </div>
          <div class="flex w-16 flex-col gap-1.5">
            <label for="bot-count" class="ind-label">Nº</label>
            <input
              id="bot-count"
              v-model.number="botCount"
              type="number"
              min="1"
              max="6"
              class="rounded border border-slate-700 bg-panel-900 px-2.5 py-1.5 font-mono text-[11px] text-slate-100 focus:border-signal-data/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
            />
          </div>
          <button
            type="button"
            class="rounded border border-signal-data/60 bg-signal-data/15 px-3 py-1.5 font-mono text-[11px] uppercase tracking-wider text-signal-data transition-colors hover:bg-signal-data/25 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
            @click="emit('addBot', botPremises, botCount)"
          >
            Conectar
          </button>
        </div>
        <p class="font-mono text-[10px] leading-relaxed text-slate-600">
          Entra anunciada y sin enrutar, igual que un jugador: le da trabajo a
          comunicaciones y al centro de control.
        </p>

        <div class="flex flex-col gap-1.5">
          <label for="home-niu" class="ind-label">Averiar una acometida</label>
          <select
            id="home-niu"
            v-model="homeNiu"
            class="rounded border border-slate-700 bg-panel-900 px-2.5 py-1.5 font-mono text-[11px] text-slate-100 focus:border-signal-data/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
          >
            <option value="">— elige una —</option>
            <option v-for="m in acometidas" :key="m.niu" :value="m.niu">
              {{ m.display_name }} · {{ m.niu }}
            </option>
          </select>
          <select
            v-model="homeKind"
            aria-label="Tipo de avería de acometida"
            class="rounded border border-slate-700 bg-panel-900 px-2.5 py-1.5 font-mono text-[11px] text-slate-100 focus:border-signal-data/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
          >
            <option value="">— qué le pasa —</option>
            <option v-for="f in homeCatalogue" :key="f.kind" :value="f.kind">{{ f.name }}</option>
          </select>
          <p v-if="homeSelected" class="font-mono text-[10px] leading-relaxed text-slate-500">
            {{ homeSelected.symptom }}
          </p>
        </div>

        <div class="flex gap-2">
          <button
            type="button"
            :disabled="!homeNiu || !homeKind"
            class="flex-1 rounded border border-signal-alert/60 bg-signal-alert/15 px-3 py-2 font-mono text-[11px] font-semibold uppercase tracking-wider text-signal-alert transition-colors hover:bg-signal-alert/25 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data disabled:cursor-not-allowed disabled:border-slate-700 disabled:bg-panel-700 disabled:text-slate-600"
            @click="breakHome(true)"
          >
            Averiar
          </button>
          <button
            type="button"
            :disabled="!homeNiu || !homeKind"
            class="rounded border border-slate-700 px-3 py-2 font-mono text-[11px] uppercase tracking-wider text-slate-400 transition-colors hover:border-signal-ok/50 hover:text-signal-ok focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data disabled:cursor-not-allowed disabled:text-slate-700"
            @click="breakHome(false)"
          >
            Normalizar
          </button>
        </div>
      </div>
    </div>
  </section>
</template>
