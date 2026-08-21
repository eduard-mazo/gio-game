<script setup lang="ts">
/**
 * Selector de puesto: rol y, según cuál sea, dominio o predio.
 *
 * El segundo campo cambia de identidad en vez de acumularse: un puesto de
 * campo elige planta y un usuario del servicio elige qué hay detrás de su
 * acometida. Enseñar los dos a la vez, con uno apagado, sugiere que existe
 * alguna forma de encenderlo.
 *
 * El predio no es cosmético y por eso lleva sus factores a la vista: son la
 * única explicación de por qué una vivienda no mueve el alimentador y un
 * conjunto sí. Quien elige tiene derecho a saber qué está eligiendo.
 */
import { watch } from 'vue'

import HintTip from './HintTip.vue'
import type { Domain, Premises, PremisesInfo, Role } from '../contracts'
import {
  DOMAINS,
  DOMAIN_DESCRIPTIONS,
  DOMAIN_LABELS,
  PREMISES,
  PREMISES_LABELS,
  ROLES,
  ROLE_DESCRIPTIONS,
  ROLE_LABELS,
  ROLE_NEEDS_DOMAIN,
  ROLE_NEEDS_PREMISES,
} from '../lib/labels'

const props = withDefaults(
  defineProps<{
    /** Catálogo de acometidas, para enseñar los factores de coincidencia. */
    premisesCatalogue?: readonly PremisesInfo[]
  }>(),
  { premisesCatalogue: () => [] },
)

const role = defineModel<Role>('role', { required: true })
const domain = defineModel<Domain | null>('domain', { required: true })
const premises = defineModel<Premises | null>('premises', { default: null })

// Cada rol deja puesto lo que necesita y en nulo lo que no: un puesto de
// comunicaciones con un dominio guardado a la espalda es un dominio que
// alguien acabará mandando por accidente.
watch(role, (value) => {
  domain.value = ROLE_NEEDS_DOMAIN[value] ? (domain.value ?? 'water') : null
  premises.value = ROLE_NEEDS_PREMISES[value] ? (premises.value ?? 'vivienda') : null
})

function info(key: Premises): PremisesInfo | undefined {
  return props.premisesCatalogue.find((p) => p.key === key)
}
</script>

<template>
  <div class="flex flex-col gap-4">
    <fieldset class="flex flex-col gap-2">
      <legend class="ind-label mb-1">Puesto</legend>
      <label
        v-for="option in ROLES"
        :key="option"
        class="flex cursor-pointer items-start gap-2.5 rounded border px-3 py-2 transition-colors"
        :class="
          role === option
            ? 'border-signal-data/60 bg-signal-data/10'
            : 'border-slate-700 hover:border-slate-600'
        "
      >
        <input
          v-model="role"
          type="radio"
          :value="option"
          name="role"
          class="mt-0.5 accent-signal-data focus-visible:ring-2 focus-visible:ring-signal-data"
        />
        <span class="leading-tight">
          <span class="block font-mono text-xs text-slate-100">{{ ROLE_LABELS[option] }}</span>
          <span class="block text-[11px] text-slate-500">{{ ROLE_DESCRIPTIONS[option] }}</span>
        </span>
      </label>
    </fieldset>

    <fieldset v-if="ROLE_NEEDS_DOMAIN[role]" class="flex flex-col gap-2">
      <legend class="ind-label mb-1">Dominio</legend>
      <div class="grid grid-cols-3 gap-2">
        <label
          v-for="option in DOMAINS"
          :key="option"
          class="flex cursor-pointer flex-col items-center gap-0.5 rounded border px-2 py-2 text-center transition-colors"
          :class="
            domain === option
              ? 'border-signal-ok/60 bg-signal-ok/10'
              : 'border-slate-700 hover:border-slate-600'
          "
        >
          <input v-model="domain" type="radio" :value="option" name="domain" class="sr-only" />
          <span class="font-mono text-xs text-slate-100">{{ DOMAIN_LABELS[option] }}</span>
          <span class="text-[10px] leading-tight text-slate-500">
            {{ DOMAIN_DESCRIPTIONS[option] }}
          </span>
        </label>
      </div>
    </fieldset>

    <fieldset v-if="ROLE_NEEDS_PREMISES[role]" class="flex flex-col gap-2">
      <legend class="ind-label mb-1 flex items-center gap-1.5">
        Tu acometida
        <HintTip tip="premises.factor" placement="bottom" />
      </legend>
      <div class="grid grid-cols-2 gap-2">
        <label
          v-for="option in PREMISES"
          :key="option"
          class="flex cursor-pointer flex-col gap-1 rounded border px-2.5 py-2 transition-colors"
          :class="
            premises === option
              ? 'border-signal-ok/60 bg-signal-ok/10'
              : 'border-slate-700 hover:border-slate-600'
          "
        >
          <input v-model="premises" type="radio" :value="option" name="premises" class="sr-only" />
          <span class="font-mono text-xs text-slate-100">{{ PREMISES_LABELS[option] }}</span>
          <span class="text-[10px] leading-tight text-slate-500">
            {{ info(option)?.summary ?? '' }}
          </span>
          <!-- Los factores, en el idioma del que los va a sufrir: cuántas
               viviendas equivalentes cuelgan de aquí en cada servicio. -->
          <span
            v-if="info(option)"
            class="font-mono text-[10px] tabular-nums text-signal-data/80"
          >
            ×{{ info(option)!.energy_factor }} luz · ×{{ info(option)!.gas_factor }} gas ·
            ×{{ info(option)!.water_factor }} agua
          </span>
        </label>
      </div>
    </fieldset>
  </div>
</template>
