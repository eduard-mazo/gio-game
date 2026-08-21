<script setup lang="ts">
/**
 * Medida avanzada, desde el centro de control.
 *
 * Tres cosas, en el orden en que se usan:
 *
 *   1. las altas pendientes, porque cada una que se queda sin resolver es
 *      consumo que aparecerá entero en el balance de abajo;
 *   2. el balance de los tres servicios, que es la pregunta del puesto;
 *   3. la lista de acometidas, que es donde está la respuesta.
 *
 * La barra del balance es un medidor de proporción, no un gráfico: una sola
 * razón contra un límite. Sus tres tramos van con hueco entre ellos, con el
 * rótulo puesto encima de cada uno y con la paleta validada contra el fondo
 * del panel — el color no distingue nada por sí solo, y la tabla de abajo
 * dice lo mismo en texto.
 */
import { computed } from 'vue'

import HintTip from './HintTip.vue'
import type { AmiFrame, Domain, MeterView, ServiceBalance } from '../contracts'
import { DOMAIN_LABELS, METER_STATE_LABELS } from '../lib/labels'

const props = defineProps<{ frame: AmiFrame | null }>()
const emit = defineEmits<{ (e: 'authorize', niu: string, allow: boolean): void }>()

const ORDER: readonly Domain[] = ['energy', 'water', 'gas']

const pending = computed(() => (props.frame?.meters ?? []).filter((m) => m.state === 'pending'))

const balance = computed<ServiceBalance[]>(() =>
  ORDER.map((d) => props.frame?.balance.find((b) => b.domain === d)).filter(
    (b): b is ServiceBalance => b !== undefined,
  ),
)

/**
 * Orden de la lista: primero lo que exige una decisión.
 *
 * Pendiente, luego sin normalizar, luego mudo, y al final lo que está en
 * orden. Ordenar por nombre dejaría lo que hay que mirar repartido por toda
 * la tabla.
 */
const RANK: Record<string, number> = { pending: 0, rejected: 1, authorized: 3 }

const meters = computed(() =>
  [...(props.frame?.meters ?? [])].sort((a, b) => {
    const ra = a.state === 'authorized' && a.silent ? 2 : (RANK[a.state] ?? 4)
    const rb = b.state === 'authorized' && b.silent ? 2 : (RANK[b.state] ?? 4)
    return ra - rb || a.display_name.localeCompare(b.display_name)
  }),
)

function demand(meter: MeterView, domain: Domain) {
  return meter.demand.find((d) => d.domain === domain)
}

/**
 * Los tres tramos del medidor, y sus tres cifras.
 *
 * Se reparte lo entregado en las tres únicas cosas que puede ser, y las tres
 * suman exactamente eso:
 *
 *   medido      lo que un medidor autorizado y vivo contó
 *   sin medida  todo lo demás que se entregó y nadie contó — acometidas sin
 *               alta y medidores que cuentan de menos
 *   sin leer    lo de un medidor autorizado que dejó de publicar
 *
 * «Sin medida» NO es lo mismo que `unmetered`: ese es solo la parte de las
 * acometidas sin alta. La diferencia entre los dos es justamente lo que se
 * está perdiendo en medidores que sí están dados de alta, que es el hallazgo
 * que este panel existe para provocar — y por eso el desglose lo dice abajo
 * en vez de esconderlo dentro del tramo.
 */
function split(b: ServiceBalance): { medido: number; sinMedida: number; mudo: number } {
  return {
    medido: Math.max(0, b.measured),
    sinMedida: Math.max(0, b.losses - b.silent),
    mudo: Math.max(0, b.silent),
  }
}

function widths(b: ServiceBalance): { medido: number; sinMedida: number; mudo: number } {
  const parts = split(b)
  const total = Math.max(parts.medido + parts.sinMedida + parts.mudo, 0.0001)
  return {
    medido: (parts.medido / total) * 100,
    sinMedida: (parts.sinMedida / total) * 100,
    mudo: (parts.mudo / total) * 100,
  }
}

/**
 * Cómo de mal está el índice.
 *
 * Los cortes son los de un circuito de distribución real: por debajo del 8 %
 * casi todo es pérdida técnica y no hay a quién llamar; por encima del 20 %
 * hay alguien detrás. Devuelve palabra además de color, porque un número sin
 * criterio no es un indicador.
 */
function verdict(index: number): { word: string; tone: string } {
  if (index < 8) return { word: 'En rango', tone: 'text-signal-ok' }
  if (index < 20) return { word: 'Fuera de rango', tone: 'text-signal-warn' }
  return { word: 'Circuito perdido', tone: 'text-signal-alert' }
}
</script>

<template>
  <section class="ind-card flex min-h-0 flex-col overflow-hidden">
    <header
      class="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-slate-700/60 bg-panel-700/60 px-4 py-2.5"
    >
      <h2 class="font-mono text-xs uppercase tracking-[0.2em] text-slate-300">
        Medida avanzada
      </h2>
      <p class="font-mono text-[10px] text-slate-600">
        cabecera {{ frame?.base_topic ?? '—' }} ·
        {{ frame?.meters.length ?? 0 }} acometidas enrutadas
      </p>
    </header>

    <div v-if="!frame" class="flex-1 p-8 text-center font-mono text-sm text-slate-600">
      Sin acometidas todavía. Comunicaciones tiene que enrutarlas.
    </div>

    <div v-else class="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
      <!-- 1. Altas pendientes. Arriba del todo porque es lo único de esta
           pantalla que caduca: mientras espera, el balance de abajo miente. -->
      <section
        v-if="pending.length"
        class="rounded border border-signal-warn/50 bg-signal-warn/5"
      >
        <header class="flex items-center justify-between border-b border-signal-warn/25 px-3 py-2">
          <span class="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.2em] text-signal-warn">
            Altas pendientes · {{ pending.length }}
            <HintTip tip="ami.authorize" placement="bottom" />
          </span>
          <span class="font-mono text-[10px] text-slate-500">
            Descubiertas en la cabecera, sin resolver
          </span>
        </header>

        <ul class="divide-y divide-signal-warn/15">
          <li
            v-for="meter in pending"
            :key="meter.niu"
            class="flex flex-wrap items-center gap-3 px-3 py-2.5"
          >
            <div class="min-w-0 flex-1">
              <p class="font-mono text-[13px] text-slate-100">
                {{ meter.display_name }}
                <span class="text-slate-500">· NIU {{ meter.niu }}</span>
              </p>
              <p class="ind-label mt-0.5 normal-case tracking-normal">
                {{ meter.premises_label }} · {{ meter.topic }}
              </p>
            </div>
            <div class="flex shrink-0 gap-2">
              <button
                type="button"
                class="rounded border border-signal-ok/60 bg-signal-ok/15 px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider text-signal-ok transition-colors hover:bg-signal-ok/25 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
                @click="emit('authorize', meter.niu, true)"
              >
                Autorizar
              </button>
              <button
                type="button"
                class="rounded border border-slate-600 px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider text-slate-400 transition-colors hover:border-signal-alert/60 hover:text-signal-alert focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
                title="No corta el servicio: deja el consumo sin medir"
                @click="emit('authorize', meter.niu, false)"
              >
                Rechazar
              </button>
            </div>
          </li>
        </ul>
      </section>

      <!-- 2. El balance. Una tarjeta por servicio: cifra de cabecera, medidor
           de proporción y el desglose en texto. -->
      <section>
        <p class="ind-label mb-2 flex items-center gap-1.5">
          Balance del circuito
          <HintTip tip="ami.balance" placement="bottom" />
        </p>

        <div class="grid gap-3 lg:grid-cols-3">
          <article
            v-for="b in balance"
            :key="b.domain"
            class="rounded border border-slate-700/70 bg-panel-900/60 p-3.5"
          >
            <header class="flex items-baseline justify-between">
              <h3 class="font-mono text-[11px] uppercase tracking-wider text-slate-400">
                {{ DOMAIN_LABELS[b.domain] }}
              </h3>
              <span class="font-mono text-[10px] uppercase tracking-wider" :class="verdict(b.index).tone">
                {{ verdict(b.index).word }}
              </span>
            </header>

            <!-- La cifra que lidera. Grande porque es la pregunta. -->
            <p class="mt-1.5 flex items-baseline gap-1.5">
              <span class="font-mono text-[2.6rem] font-semibold leading-none tabular-nums text-slate-100">
                {{ b.index.toFixed(1) }}
              </span>
              <span class="font-mono text-sm text-slate-500">% de pérdida</span>
            </p>

            <!-- El medidor. Tres tramos con hueco, en el orden en que se
                 validó la paleta: medido, sin medir, sin leer. -->
            <div class="mt-3 flex h-2.5 gap-[2px] overflow-hidden rounded-sm bg-panel-700">
              <span
                v-if="widths(b).medido > 0"
                class="rounded-sm bg-balance-medido"
                :style="{ width: `${widths(b).medido}%` }"
              ></span>
              <span
                v-if="widths(b).sinMedida > 0"
                class="rounded-sm bg-balance-hurtado"
                :style="{ width: `${widths(b).sinMedida}%` }"
              ></span>
              <span
                v-if="widths(b).mudo > 0"
                class="rounded-sm bg-balance-mudo"
                :style="{ width: `${widths(b).mudo}%` }"
              ></span>
            </div>

            <!-- Rótulos directos. El color no distingue nada solo. -->
            <dl class="mt-2.5 space-y-1">
              <div class="flex items-center gap-2 text-[11px]">
                <span class="h-2 w-2 shrink-0 rounded-sm bg-balance-medido"></span>
                <dt class="text-slate-400">Medido</dt>
                <dd class="ml-auto font-mono tabular-nums text-slate-200">
                  {{ split(b).medido.toFixed(2) }} {{ b.unit }}
                </dd>
              </div>
              <div class="flex items-center gap-2 text-[11px]">
                <span class="h-2 w-2 shrink-0 rounded-sm bg-balance-hurtado"></span>
                <dt class="flex items-center gap-1 text-slate-400">
                  Sin medida
                  <HintTip tip="ami.unmetered" />
                </dt>
                <dd class="ml-auto font-mono tabular-nums text-slate-200">
                  {{ split(b).sinMedida.toFixed(2) }} {{ b.unit }}
                </dd>
              </div>
              <div class="flex items-center gap-2 text-[11px]">
                <span class="h-2 w-2 shrink-0 rounded-sm bg-balance-mudo"></span>
                <dt class="flex items-center gap-1 text-slate-400">
                  Sin leer
                  <HintTip tip="ami.silent" />
                </dt>
                <dd class="ml-auto font-mono tabular-nums text-slate-200">
                  {{ split(b).mudo.toFixed(2) }} {{ b.unit }}
                </dd>
              </div>
            </dl>

            <!-- El desglose de «sin medida». Cuando estos dos números no
                 coinciden, la diferencia está en medidores que SÍ tienen
                 alta: alguien cuenta de menos. -->
            <p class="mt-2.5 border-t border-slate-800 pt-2 font-mono text-[10px] leading-relaxed tabular-nums text-slate-600">
              Entregado {{ b.delivered.toFixed(2) }} {{ b.unit }} ·
              {{ b.authorized }} de {{ b.meters }} medidores dados de alta<br />
              De lo que no se mide, {{ b.unmetered.toFixed(2) }} {{ b.unit }} son
              acometidas sin alta
            </p>
          </article>
        </div>
      </section>

      <!-- 3. Las acometidas. La misma información en texto, y el mínimo
           sostenido, que es lo único que delata una fuga. -->
      <section>
        <p class="ind-label mb-2 flex items-center gap-1.5">
          Acometidas · ahora / mínimo sostenido
          <HintTip tip="ami.baseline" placement="bottom" />
        </p>

        <div class="overflow-x-auto rounded border border-slate-700/70">
          <table class="w-full min-w-[46rem] border-collapse text-left">
            <thead class="bg-panel-700/50">
              <tr>
                <th class="px-3 py-2 font-mono text-[9px] font-normal uppercase tracking-[0.16em] text-slate-500">
                  Acometida
                </th>
                <th class="px-3 py-2 font-mono text-[9px] font-normal uppercase tracking-[0.16em] text-slate-500">
                  Alta
                </th>
                <th
                  v-for="d in ORDER"
                  :key="d"
                  class="px-3 py-2 text-right font-mono text-[9px] font-normal uppercase tracking-[0.16em] text-slate-500"
                >
                  {{ DOMAIN_LABELS[d] }}
                </th>
              </tr>
            </thead>
            <tbody class="divide-y divide-slate-800">
              <tr v-for="meter in meters" :key="meter.niu" class="hover:bg-panel-700/30">
                <td class="px-3 py-2">
                  <p class="font-mono text-[12px] text-slate-100">
                    {{ meter.display_name }}
                    <span
                      v-if="!meter.is_bot"
                      class="ml-1 rounded border border-signal-data/40 px-1 py-px font-mono text-[8px] uppercase tracking-wider text-signal-data"
                    >
                      jugador
                    </span>
                  </p>
                  <p class="font-mono text-[10px] text-slate-600">
                    NIU {{ meter.niu }} · {{ meter.premises_label }}
                  </p>
                </td>

                <td class="px-3 py-2">
                  <span
                    class="rounded border px-1.5 py-0.5 font-mono text-[9px] uppercase tracking-wider"
                    :class="{
                      'border-signal-ok/40 bg-signal-ok/10 text-signal-ok':
                        meter.state === 'authorized' && !meter.silent,
                      'border-signal-warn/40 bg-signal-warn/10 text-signal-warn':
                        meter.state === 'pending',
                      'border-signal-alert/40 bg-signal-alert/10 text-signal-alert':
                        meter.state === 'rejected',
                      'border-balance-mudo/60 bg-balance-mudo/10 text-balance-mudo':
                        meter.state === 'authorized' && meter.silent,
                    }"
                  >
                    {{ meter.silent && meter.state === 'authorized' ? 'Sin leer' : METER_STATE_LABELS[meter.state] }}
                  </span>
                </td>

                <td v-for="d in ORDER" :key="d" class="px-3 py-2 text-right">
                  <template v-if="demand(meter, d)">
                    <p class="font-mono text-[12px] tabular-nums text-slate-200">
                      {{ demand(meter, d)!.instant.toFixed(2) }}
                      <span class="text-slate-600">{{ demand(meter, d)!.unit }}</span>
                    </p>
                    <!-- El mínimo sostenido. Se resalta cuando no baja de
                         cero: eso, y no la punta, es lo que delata una fuga. -->
                    <p
                      class="font-mono text-[10px] tabular-nums"
                      :class="
                        demand(meter, d)!.baseline > 0.05 && d !== 'energy'
                          ? 'text-signal-warn'
                          : 'text-slate-600'
                      "
                    >
                      mín {{ demand(meter, d)!.baseline.toFixed(2) }}
                    </p>
                  </template>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </div>
  </section>
</template>
