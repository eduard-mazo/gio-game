<script setup lang="ts">
/**
 * GIO — Gestor de Informacion Operativa.
 *
 * El puesto del centro de control que mira **hacia atras**. Todo lo demas
 * de la sala responde a «que esta pasando»; esto responde a «que paso», que
 * es una pregunta con otras herramientas: catalogo de senales, rango de
 * fechas, agregacion y —lo que lo convierte en un gestor y no en un visor—
 * la posibilidad de publicar una consulta como API.
 *
 * Por que se publica una consulta y no una tabla
 * -----------------------------------------------
 * Exponer la tabla obligaria a quien consume a saber el modelo de datos, a
 * unir catalogo y valores por su cuenta y a acertar con el rango. Exponer
 * una consulta guardada expone una *pregunta ya resuelta*: «la presion de
 * la ERM de la ultima hora, promediada por minuto». Quien la consume no
 * necesita saber nada del historiador, y quien la publica puede cambiar por
 * dentro como se resuelve sin romper a nadie.
 *
 * La ventana es relativa a proposito —«los ultimos N segundos», no dos
 * fechas fijas—: una API con fechas fijas es un fichero.
 */
import { computed, onMounted, ref } from 'vue'

import GioChart from './GioChart.vue'
import * as gio from '../api/gio'
import { ApiRequestError } from '../api/client'
import type { GioApi, GioQueryResult, GioSignal, GioStats } from '../contracts'

/** Que trozo mostrar. Sin valor, todo. Igual que el resto de consolas. */
export type GioSection = 'catalogo' | 'consulta' | 'apis'

interface Props {
  section?: GioSection
}

const props = defineProps<Props>()
const shows = (part: GioSection): boolean => !props.section || props.section === part

/* --- Estado -------------------------------------------------------------- */

const estado = ref<GioStats | null>(null)
const senales = ref<GioSignal[]>([])
const seleccion = ref<number[]>([])
const resultado = ref<GioQueryResult | null>(null)
const apis = ref<GioApi[]>([])

const cargando = ref(false)
const consultando = ref(false)
const error = ref<string | null>(null)
const aviso = ref<string | null>(null)

const buscar = ref('')
const instalacion = ref('')

/* --- Parametros de la consulta ------------------------------------------- */

const VENTANAS = [
  { etiqueta: '15 min', segundos: 900 },
  { etiqueta: '1 h', segundos: 3600 },
  { etiqueta: '6 h', segundos: 21600 },
  { etiqueta: '24 h', segundos: 86400 },
] as const

const ventana = ref<number>(3600)
const agregado = ref<'raw' | 'avg' | 'min' | 'max'>('avg')
const intervalo = ref(30)
const limite = ref(2000)

/**
 * Encoger el eje de tiempo a lo que hay archivado.
 *
 * Se enciende solo cuando el dato ocupa una rendija del rango pedido —una
 * partida de tres minutos consultada a seis horas—, porque si no la serie
 * sale aplastada contra el borde derecho y no se lee. Encenderlo solo y
 * decirlo es mejor que las dos alternativas: dejarla ilegible, o ajustar
 * siempre y esconder que se pidio un rango mucho mayor del que hay.
 */
const ajustarEje = ref(false)
const ejeAutomatico = ref(false)

/* --- Formulario de publicacion ------------------------------------------- */

const nombre = ref('')
const slug = ref('')
const descripcion = ref('')
const formato = ref<'json' | 'csv'>('json')
const publicando = ref(false)

/** Slug propuesto a partir del nombre, hasta que se toque a mano. */
const slugTocado = ref(false)
function alEscribirNombre(): void {
  if (slugTocado.value) return
  slug.value = nombre.value
    .toLowerCase()
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 60)
}

/* --- Carga --------------------------------------------------------------- */

function fallo(exc: unknown): void {
  error.value = exc instanceof ApiRequestError ? exc.message : 'No se pudo hablar con GIO'
}

async function cargar(): Promise<void> {
  cargando.value = true
  error.value = null
  try {
    const [e, s, a] = await Promise.all([
      gio.stats(),
      gio.listSignals({ b1: instalacion.value || undefined, buscar: buscar.value || undefined }),
      gio.listApis(),
    ])
    estado.value = e
    senales.value = s
    apis.value = a
    // Lo que ya no esta en el catalogo no puede seguir seleccionado: se
    // consultaria un identificador que el servidor rechazaria con un 404.
    const vivos = new Set(s.map((x) => x.senal_id))
    seleccion.value = seleccion.value.filter((id) => vivos.has(id))
  } catch (exc) {
    fallo(exc)
  } finally {
    cargando.value = false
  }
}

async function recargarCatalogo(): Promise<void> {
  try {
    senales.value = await gio.listSignals({
      b1: instalacion.value || undefined,
      buscar: buscar.value || undefined,
    })
  } catch (exc) {
    fallo(exc)
  }
}

onMounted(cargar)

/* --- Catalogo ------------------------------------------------------------ */

/** Las instalaciones presentes, para el filtro de primer nivel. */
const instalaciones = computed(() =>
  [...new Set(senales.value.map((s) => s.b1))].sort(),
)

/**
 * El catalogo agrupado por instalacion y partida.
 *
 * Un historiador se navega por su jerarquia, no por una lista plana: con
 * tres dominios y varias partidas archivadas, una lista de trescientas
 * filas no permite encontrar nada.
 */
const agrupado = computed(() => {
  const grupos = new Map<string, GioSignal[]>()
  for (const s of senales.value) {
    const clave = `${s.b1} / ${s.b2}`
    const lista = grupos.get(clave)
    if (lista) lista.push(s)
    else grupos.set(clave, [s])
  }
  return [...grupos.entries()].map(([clave, lista]) => ({ clave, lista }))
})

function alternar(id: number): void {
  const i = seleccion.value.indexOf(id)
  if (i === -1) seleccion.value.push(id)
  else seleccion.value.splice(i, 1)
}

function seleccionarGrupo(lista: GioSignal[]): void {
  const ids = lista.map((s) => s.senal_id)
  const todos = ids.every((id) => seleccion.value.includes(id))
  seleccion.value = todos
    ? seleccion.value.filter((id) => !ids.includes(id))
    : [...new Set([...seleccion.value, ...ids])]
}

const hora = (iso: string | null): string =>
  iso ? new Date(iso).toLocaleString('es-ES', { hour12: false }) : '—'

/* --- Consulta ------------------------------------------------------------ */

async function consultar(): Promise<void> {
  if (!seleccion.value.length) {
    error.value = 'Elige al menos una senal en el catalogo'
    return
  }
  consultando.value = true
  error.value = null
  try {
    const hasta = new Date()
    resultado.value = await gio.query({
      senales: seleccion.value,
      desde: new Date(hasta.getTime() - ventana.value * 1000).toISOString(),
      hasta: hasta.toISOString(),
      agregado: agregado.value,
      // El intervalo solo tiene sentido con agregado: en crudo no hay nada
      // que agrupar, y mandarlo confundiria a quien lea la peticion.
      intervalo: agregado.value === 'raw' ? 0 : intervalo.value,
      limite: limite.value,
    })

    const instantes = resultado.value.series
      .flatMap((s) => s.puntos)
      .map((p) => Date.parse(p.fecha))
    const cubierto = instantes.length > 1 ? Math.max(...instantes) - Math.min(...instantes) : 0
    ejeAutomatico.value = cubierto > 0 && cubierto < ventana.value * 1000 * 0.1
    if (ejeAutomatico.value) ajustarEje.value = true
  } catch (exc) {
    fallo(exc)
  } finally {
    consultando.value = false
  }
}

/** Descarga lo consultado en CSV largo, el mismo formato que sirven las APIs. */
function descargar(): void {
  if (!resultado.value) return
  const filas = [['senal_id', 'etiqueta', 'unidades', 'fecha', 'valor'].join(',')]
  for (const serie of resultado.value.series) {
    for (const punto of serie.puntos) {
      filas.push(
        [serie.senal_id, `"${serie.etiqueta}"`, serie.unidades, punto.fecha, punto.valor].join(','),
      )
    }
  }
  const url = URL.createObjectURL(new Blob([filas.join('\n')], { type: 'text/csv' }))
  const enlace = document.createElement('a')
  enlace.href = url
  enlace.download = `gio-${Date.now()}.csv`
  enlace.click()
  URL.revokeObjectURL(url)
}

/* --- Publicacion --------------------------------------------------------- */

async function publicar(): Promise<void> {
  if (!seleccion.value.length) {
    error.value = 'Una API sin senales no expone nada'
    return
  }
  publicando.value = true
  error.value = null
  aviso.value = null
  try {
    const api = await gio.publishApi({
      nombre: nombre.value,
      slug: slug.value,
      descripcion: descripcion.value,
      senales: seleccion.value,
      ventana: ventana.value,
      agregado: agregado.value,
      intervalo: agregado.value === 'raw' ? 0 : intervalo.value,
      limite: limite.value,
      formato: formato.value,
    })
    apis.value = [api, ...apis.value]
    aviso.value = `Publicada en ${api.url}`
    nombre.value = ''
    slug.value = ''
    descripcion.value = ''
    slugTocado.value = false
  } catch (exc) {
    fallo(exc)
  } finally {
    publicando.value = false
  }
}

async function revocar(api: GioApi): Promise<void> {
  error.value = null
  try {
    await gio.revokeApi(api.slug)
    apis.value = apis.value.filter((a) => a.slug !== api.slug)
    aviso.value = `Revocada /${api.slug}: la llave ya no vale`
  } catch (exc) {
    fallo(exc)
  }
}

const copiado = ref<string | null>(null)
async function copiar(api: GioApi): Promise<void> {
  try {
    await navigator.clipboard.writeText(gio.curlFor(api))
    copiado.value = api.slug
    setTimeout(() => (copiado.value = null), 2000)
  } catch {
    error.value = 'El navegador no dejo copiar al portapapeles'
  }
}

const curl = gio.curlFor
</script>

<template>
  <section class="flex min-h-0 flex-col" :class="section ? '' : 'ind-card h-full overflow-hidden'">
    <header
      v-if="!section"
      class="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-slate-700/60 bg-panel-700/60 px-4 py-2.5"
    >
      <div>
        <h2 class="font-mono text-xs uppercase tracking-[0.2em] text-slate-300">
          GIO · Gestor de Informacion Operativa
        </h2>
        <p class="ind-label mt-0.5">Historico de proceso · consulta y exposicion</p>
      </div>
      <button
        type="button"
        class="rounded border border-slate-600 px-2.5 py-1 font-mono text-[10px] uppercase tracking-wider text-slate-300 transition-colors hover:border-signal-data/60 hover:text-signal-data focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
        :disabled="cargando"
        @click="cargar"
      >
        {{ cargando ? 'Leyendo…' : 'Refrescar' }}
      </button>
    </header>

    <div class="min-h-0 flex-1 space-y-5" :class="section ? '' : 'overflow-y-auto p-4'">
      <!-- Estado del historiador. Lo primero: sin esto no se sabe si hay
           datos que consultar, y una consulta vacia parece un fallo. -->
      <div class="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <div
          v-for="dato in [
            { rotulo: 'Senales', valor: estado ? String(estado.senales) : '—' },
            { rotulo: 'Muestras', valor: estado ? estado.filas.toLocaleString('es-ES') : '—' },
            {
              rotulo: 'Retraso ingesta',
              valor: estado ? `${(estado.retraso * 1000).toFixed(0)} ms` : '—',
            },
            { rotulo: 'APIs', valor: estado ? String(estado.apis) : '—' },
          ]"
          :key="dato.rotulo"
          class="rounded border border-slate-700/60 bg-panel-900/60 px-3 py-2"
        >
          <p class="ind-label">{{ dato.rotulo }}</p>
          <p class="font-mono text-sm tabular-nums text-slate-200">{{ dato.valor }}</p>
        </div>
      </div>

      <p
        v-if="estado && estado.desde"
        class="font-mono text-[10px] text-slate-600"
      >
        Archivado desde {{ hora(estado.desde) }} hasta {{ hora(estado.hasta) }}. El retraso de
        ingesta es la diferencia media entre la fecha del dato y la de su llegada: si sube, las
        tendencias van por detras del proceso aunque los numeros parezcan bien.
      </p>

      <p
        v-if="error"
        role="alert"
        class="rounded border border-signal-alert/50 bg-signal-alert/10 px-3 py-2 font-mono text-[11px] text-signal-alert"
      >
        {{ error }}
      </p>
      <p
        v-if="aviso"
        role="status"
        class="rounded border border-signal-ok/50 bg-signal-ok/10 px-3 py-2 font-mono text-[11px] text-signal-ok"
      >
        {{ aviso }}
      </p>

      <!-- =============== Catalogo =============== -->
      <section v-if="shows('catalogo')">
        <h3 class="ind-label mb-2">
          Catalogo de senales
          <span v-if="seleccion.length" class="text-signal-data">
            · {{ seleccion.length }} elegidas
          </span>
        </h3>

        <div class="mb-2 flex flex-wrap gap-2">
          <label class="sr-only" for="gio-buscar">Buscar senal</label>
          <input
            id="gio-buscar"
            v-model="buscar"
            type="search"
            placeholder="PT-201, nivel…"
            class="min-w-0 flex-1 rounded border border-slate-700 bg-panel-900 px-2.5 py-1.5 font-mono text-xs text-slate-200 placeholder:text-slate-600 focus:border-signal-data focus:outline-none"
            @keyup.enter="recargarCatalogo"
          />
          <label class="sr-only" for="gio-instalacion">Instalacion</label>
          <select
            id="gio-instalacion"
            v-model="instalacion"
            class="rounded border border-slate-700 bg-panel-900 px-2 py-1.5 font-mono text-xs text-slate-200 focus:border-signal-data focus:outline-none"
            @change="recargarCatalogo"
          >
            <option value="">Todas</option>
            <option v-for="i in instalaciones" :key="i" :value="i">{{ i }}</option>
          </select>
          <button
            type="button"
            class="rounded border border-slate-600 px-2.5 py-1.5 font-mono text-[10px] uppercase tracking-wider text-slate-300 transition-colors hover:border-signal-data/60 hover:text-signal-data focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
            @click="recargarCatalogo"
          >
            Filtrar
          </button>
        </div>

        <p
          v-if="!senales.length"
          class="rounded border border-slate-700/60 bg-panel-900/40 px-3 py-2.5 font-mono text-[11px] text-slate-600"
        >
          El historiador no tiene nada archivado todavia. Se da de alta solo en cuanto una
          partida empieza a mover un proceso.
        </p>

        <div v-else class="max-h-80 space-y-3 overflow-y-auto">
          <div v-for="grupo in agrupado" :key="grupo.clave">
            <button
              type="button"
              class="mb-1 w-full text-left font-mono text-[10px] uppercase tracking-wider text-slate-500 transition-colors hover:text-signal-data focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
              @click="seleccionarGrupo(grupo.lista)"
            >
              {{ grupo.clave }} · {{ grupo.lista.length }} puntos
            </button>
            <ul class="divide-y divide-slate-800 overflow-hidden rounded border border-slate-700/60">
              <li
                v-for="s in grupo.lista"
                :key="s.senal_id"
                class="flex items-center gap-2 px-2.5 py-1.5"
                :class="seleccion.includes(s.senal_id) ? 'bg-signal-data/10' : ''"
              >
                <input
                  :id="`gio-senal-${s.senal_id}`"
                  type="checkbox"
                  :checked="seleccion.includes(s.senal_id)"
                  class="accent-signal-data"
                  @change="alternar(s.senal_id)"
                />
                <label
                  :for="`gio-senal-${s.senal_id}`"
                  class="flex min-w-0 flex-1 cursor-pointer flex-wrap items-baseline gap-x-2"
                >
                  <span class="font-mono text-[11px] font-bold text-signal-data">{{ s.b3 }}</span>
                  <span class="font-mono text-[11px] text-slate-400">{{ s.element }}</span>
                </label>
                <span class="shrink-0 font-mono text-[10px] tabular-nums text-slate-500">
                  {{ s.ultimo_valor !== null ? s.ultimo_valor : '—' }} {{ s.unidades }}
                </span>
                <span
                  class="shrink-0 font-mono text-[9px] text-slate-600"
                  :title="`${s.muestras} muestras archivadas · ultima ${hora(s.ultima_fecha)}`"
                >
                  {{ s.muestras.toLocaleString('es-ES') }} m
                </span>
              </li>
            </ul>
          </div>
        </div>
      </section>

      <!-- =============== Consulta =============== -->
      <section v-if="shows('consulta')">
        <h3 class="ind-label mb-2">Consulta historica</h3>

        <div class="mb-2 flex flex-wrap items-end gap-3">
          <div>
            <p class="ind-label mb-1">Ventana</p>
            <div class="inline-flex rounded border border-slate-700 p-0.5">
              <button
                v-for="v in VENTANAS"
                :key="v.segundos"
                type="button"
                :aria-pressed="ventana === v.segundos"
                class="rounded px-2.5 py-1 font-mono text-[10px] uppercase tracking-wider transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
                :class="
                  ventana === v.segundos
                    ? 'bg-signal-data/15 text-signal-data'
                    : 'text-slate-500 hover:text-slate-300'
                "
                @click="ventana = v.segundos"
              >
                {{ v.etiqueta }}
              </button>
            </div>
          </div>

          <div>
            <label class="ind-label mb-1 block" for="gio-agregado">Agregado</label>
            <select
              id="gio-agregado"
              v-model="agregado"
              class="rounded border border-slate-700 bg-panel-900 px-2 py-1.5 font-mono text-xs text-slate-200 focus:border-signal-data focus:outline-none"
            >
              <option value="raw">En crudo</option>
              <option value="avg">Media</option>
              <option value="min">Minimo</option>
              <option value="max">Maximo</option>
            </select>
          </div>

          <div v-if="agregado !== 'raw'">
            <label class="ind-label mb-1 block" for="gio-intervalo">Cubo (s)</label>
            <input
              id="gio-intervalo"
              v-model.number="intervalo"
              type="number"
              min="1"
              max="86400"
              class="w-20 rounded border border-slate-700 bg-panel-900 px-2 py-1.5 font-mono text-xs tabular-nums text-slate-200 focus:border-signal-data focus:outline-none"
            />
          </div>

          <button
            type="button"
            class="rounded border border-signal-data/50 bg-signal-data/10 px-3 py-1.5 font-mono text-[11px] uppercase tracking-wider text-signal-data transition-colors hover:bg-signal-data/20 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data disabled:opacity-40"
            :disabled="consultando || !seleccion.length"
            @click="consultar"
          >
            {{ consultando ? 'Consultando…' : 'Consultar' }}
          </button>

          <button
            v-if="resultado && resultado.filas"
            type="button"
            class="rounded border border-slate-600 px-3 py-1.5 font-mono text-[11px] uppercase tracking-wider text-slate-300 transition-colors hover:border-signal-data/60 hover:text-signal-data focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
            @click="descargar"
          >
            Descargar CSV
          </button>

          <label class="flex items-center gap-1.5 font-mono text-[10px] text-slate-400">
            <input v-model="ajustarEje" type="checkbox" class="accent-signal-data" />
            Ajustar el eje al dato
          </label>
        </div>

        <p
          v-if="resultado"
          class="mb-2 font-mono text-[10px] text-slate-600"
          data-resumen
        >
          {{ resultado.filas.toLocaleString('es-ES') }} filas en {{ resultado.ms }} ms ·
          {{ hora(resultado.desde) }} → {{ hora(resultado.hasta) }}
        </p>

        <!-- Que se corto se DICE. Una grafica que llega hasta el tope del
             limite y calla parece que los datos acaban ahi. -->
        <p
          v-if="resultado?.truncado"
          role="alert"
          class="mb-2 rounded border border-signal-warn/50 bg-signal-warn/10 px-3 py-2 font-mono text-[10px] text-signal-warn"
        >
          Se alcanzo el limite de {{ limite.toLocaleString('es-ES') }} filas: lo que se ve esta
          cortado por el principio del rango, no porque los datos acaben ahi. Agrega en cubos o
          acorta la ventana.
        </p>

        <p
          v-if="ejeAutomatico && ajustarEje"
          class="mb-2 font-mono text-[10px] text-slate-500"
        >
          Lo archivado ocupa menos de la decima parte de la ventana pedida, asi que el eje se ha
          encogido a la extension del dato. Sin encoger, la serie saldria aplastada contra el
          borde derecho. Desmarca la casilla para ver el rango entero.
        </p>

        <div v-if="resultado" class="space-y-3">
          <GioChart
            v-for="serie in resultado.series"
            :key="serie.senal_id"
            :series="serie"
            :desde="resultado.desde"
            :hasta="resultado.hasta"
            :ajustar="ajustarEje"
          />
        </div>

        <p
          v-else
          class="rounded border border-slate-700/60 bg-panel-900/40 px-3 py-2.5 font-mono text-[11px] text-slate-600"
        >
          Elige senales en el catalogo y consulta un rango.
        </p>
      </section>

      <!-- =============== APIs =============== -->
      <section v-if="shows('apis')">
        <h3 class="ind-label mb-2">Exposicion de datos</h3>
        <p class="mb-2 max-w-[62ch] font-mono text-[10px] leading-relaxed text-slate-600">
          Publica la consulta de arriba —senales, ventana y agregacion— en una direccion propia
          con su llave. La ventana es relativa: quien la llame manana recibira los datos de
          manana. Se consume sin sesion, con `curl` o desde cualquier otro sistema.
        </p>

        <form class="mb-3 space-y-2" @submit.prevent="publicar">
          <div class="flex flex-wrap gap-2">
            <div class="min-w-[12rem] flex-1">
              <label class="ind-label mb-1 block" for="gio-nombre">Nombre</label>
              <input
                id="gio-nombre"
                v-model="nombre"
                type="text"
                required
                maxlength="120"
                placeholder="Presion de la ERM"
                class="w-full rounded border border-slate-700 bg-panel-900 px-2.5 py-1.5 font-mono text-xs text-slate-200 placeholder:text-slate-600 focus:border-signal-data focus:outline-none"
                @input="alEscribirNombre"
              />
            </div>
            <div class="min-w-[10rem] flex-1">
              <label class="ind-label mb-1 block" for="gio-slug">Direccion</label>
              <input
                id="gio-slug"
                v-model="slug"
                type="text"
                required
                pattern="[a-z0-9][a-z0-9-]*"
                maxlength="60"
                class="w-full rounded border border-slate-700 bg-panel-900 px-2.5 py-1.5 font-mono text-xs text-slate-200 focus:border-signal-data focus:outline-none"
                @input="slugTocado = true"
              />
            </div>
            <div>
              <label class="ind-label mb-1 block" for="gio-formato">Formato</label>
              <select
                id="gio-formato"
                v-model="formato"
                class="rounded border border-slate-700 bg-panel-900 px-2 py-1.5 font-mono text-xs text-slate-200 focus:border-signal-data focus:outline-none"
              >
                <option value="json">JSON</option>
                <option value="csv">CSV</option>
              </select>
            </div>
          </div>

          <div>
            <label class="ind-label mb-1 block" for="gio-descripcion">Para que sirve</label>
            <input
              id="gio-descripcion"
              v-model="descripcion"
              type="text"
              maxlength="300"
              placeholder="Salida de PT-201, ultima hora, media por minuto"
              class="w-full rounded border border-slate-700 bg-panel-900 px-2.5 py-1.5 font-mono text-xs text-slate-200 placeholder:text-slate-600 focus:border-signal-data focus:outline-none"
            />
          </div>

          <div class="flex flex-wrap items-center gap-3">
            <button
              type="submit"
              class="rounded border border-signal-data/50 bg-signal-data/10 px-3 py-1.5 font-mono text-[11px] uppercase tracking-wider text-signal-data transition-colors hover:bg-signal-data/20 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data disabled:opacity-40"
              :disabled="publicando || !seleccion.length || !nombre || !slug"
            >
              {{ publicando ? 'Publicando…' : 'Publicar API' }}
            </button>
            <span class="font-mono text-[10px] text-slate-600">
              {{ seleccion.length }} senales · ventana {{ ventana }} s ·
              {{ agregado === 'raw' ? 'en crudo' : `${agregado} por ${intervalo} s` }}
            </span>
          </div>
        </form>

        <ul v-if="apis.length" class="space-y-2">
          <li
            v-for="api in apis"
            :key="api.id"
            class="rounded border border-slate-700/60 bg-panel-900/60 px-3 py-2.5"
          >
            <div class="flex flex-wrap items-baseline justify-between gap-2">
              <div class="min-w-0">
                <p class="font-mono text-xs text-slate-200">
                  {{ api.nombre }}
                  <span class="text-slate-600">· /{{ api.slug }}</span>
                </p>
                <p v-if="api.descripcion" class="font-mono text-[10px] text-slate-500">
                  {{ api.descripcion }}
                </p>
              </div>
              <span class="shrink-0 font-mono text-[10px] text-slate-600">
                {{ api.senales.length }} senales · {{ api.formato.toUpperCase() }} ·
                {{ api.peticiones }} llamadas
              </span>
            </div>

            <pre
              class="mt-1.5 overflow-x-auto rounded bg-black/50 px-2 py-1.5 font-mono text-[10px] leading-relaxed text-slate-400"
            >{{ curl(api) }}</pre>

            <div class="mt-1.5 flex flex-wrap items-center gap-2">
              <button
                type="button"
                class="rounded border border-slate-600 px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider text-slate-300 transition-colors hover:border-signal-data/60 hover:text-signal-data focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
                @click="copiar(api)"
              >
                {{ copiado === api.slug ? 'Copiado' : 'Copiar curl' }}
              </button>
              <button
                type="button"
                class="rounded border border-slate-600 px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider text-slate-300 transition-colors hover:border-signal-alert/60 hover:text-signal-alert focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-alert"
                @click="revocar(api)"
              >
                Revocar
              </button>
              <span class="font-mono text-[10px] text-slate-700">
                ultima llamada {{ hora(api.ultima) }}
              </span>
            </div>
          </li>
        </ul>

        <p
          v-else
          class="rounded border border-slate-700/60 bg-panel-900/40 px-3 py-2.5 font-mono text-[11px] text-slate-600"
        >
          No has publicado ninguna API todavia.
        </p>
      </section>
    </div>
  </section>
</template>
