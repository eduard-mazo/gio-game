/**
 * Lo que comparten el P&ID y el unifilar: la tinta y como se lee un valor.
 *
 * Son dos dibujos distintos a propósito —una potabilizadora no se parece a
 * una subestación y dibujarlas igual sería enseñar mal el oficio— pero la
 * lectura es la misma en los dos: el mismo gris cuando todo va bien, el
 * mismo ámbar cuando se acerca al límite, el mismo rojo cuando salta y el
 * mismo hueco cuando no llega el dato. Si eso viviera duplicado, en la
 * segunda pantalla el ámbar acabaría siendo otro ámbar.
 */

/** Una lectura, venga del motor o del enlace. */
export interface DiagramValue {
  tag: string
  /** `null` = no ha llegado. No es cero. */
  value: number | null
  unit: string
  kind: 'analog' | 'digital'
  minimum: number
  maximum: number
  precision: number
  /** Falso si el transmisor está averiado o el dato es viejo. */
  good: boolean
}

/** Un punto de alarma que vigila una etiqueta. */
export interface DiagramAlarm {
  tag: string
  setpoint: number
  comparison: 'high' | 'low'
  active: boolean
}

/* --- Tinta ---------------------------------------------------------- *
 * Cinco grises, dos pilotos y dos excepciones. Que la lista sea tan corta
 * es el punto: cada color de más es un sitio donde una alarma se esconde. */
export const INK = {
  bg: '#171c23',
  line: '#7c8798',
  fill: '#2b323c',
  stroke: '#8a94a3',
  text: '#cfd6e0',
  dim: '#6b7480',
  rail: '#3a424e',
  /** Relleno de un equipo en servicio. Es valor, no tono: contrasta en gris. */
  live: '#525c6a',
  /** Y el de uno que ha disparado, teñido de lo que le pasa. */
  tripped: '#3d2226',
  /** Piloto en servicio. */
  on: '#22c55e',
  /** Piloto parado, abierto o bloqueado. Un rojo más apagado que la alarma:
   *  un equipo parado es operación, no incidente. */
  off: '#e0574f',
  warn: '#f59e0b',
  alarm: '#ef4444',
} as const

/**
 * Color por nivel de tensión, para el unifilar.
 *
 * Es la convención de las salas de despacho: cada tensión su color, y se
 * sabe de un vistazo qué está unido a qué sin seguir la línea con el dedo.
 * Van deliberadamente apagados —tintes, no colores— porque compiten con la
 * regla de esta casa: el color saturado es de las alarmas. Un morado de
 * bajo croma dice «44 kV» sin quitarle sitio a un ámbar.
 */
export type LevelKey = 'hv' | 'mv' | 'lv'

export const LEVEL_INK: Record<LevelKey, string> = {
  hv: '#8a94a3',
  mv: '#b98ad4',
  lv: '#5f9fd0',
}

/** Piloto de estado: color y palabra. */
export interface Pilot {
  ink: string
  word: string
}

export interface Reading {
  tag: string
  /** Lo que se escribe: el número, o `——` si no hay dato. */
  text: string
  unit: string
  tone: 'idle' | 'warn' | 'alarm' | 'bad'
  /** Piloto de la señal digital, si lo es y hay dato. */
  pilot: Pilot | null
  /** Posición 0-1 dentro de la escala, o null si no hay lectura. */
  position: number | null
  /** Muescas de alarma, en la misma escala 0-1. */
  notches: Array<{ at: number; active: boolean }>
}

export const TONE_INK: Record<Reading['tone'], string> = {
  idle: INK.text,
  warn: INK.warn,
  alarm: INK.alarm,
  bad: INK.dim,
}

/** Qué significa un 1 en una señal digital. */
export interface DigitalSense {
  /**
   * `run`  — 1 es equipo en servicio: verde arriba, rojo abajo.
   * `trip` — 1 es enclavamiento, bloqueo o disparo: rojo arriba, verde
   *          abajo. Es la inversión que evita el error más caro de un
   *          sinóptico: pintar de verde un bloqueo puesto.
   */
  sense?: 'run' | 'trip'
  /** Las dos palabras del piloto, en el orden 1 / 0. */
  on?: string
  off?: string
}

/**
 * ¿Se está acercando al punto de alarma?
 *
 * Un décimo de la escala antes de saltar. Es el aviso que un número no da:
 * cuando la alarma suena ya es tarde para actuar despacio.
 */
function nearing(sample: DiagramValue, alarms: DiagramAlarm[]): boolean {
  if (sample.value === null || sample.kind === 'digital') return false
  const margin = (sample.maximum - sample.minimum) * 0.1
  return alarms.some((a) =>
    a.comparison === 'high'
      ? sample.value! > a.setpoint - margin
      : sample.value! < a.setpoint + margin,
  )
}

/** Monta una lectura a partir de la señal y de las alarmas que la vigilan. */
export function readingFor(
  tag: string,
  values: Map<string, DiagramValue>,
  alarms: DiagramAlarm[],
  digital: DigitalSense = {},
): Reading {
  const sample = values.get(tag)
  const watching = alarms.filter((a) => a.tag === tag)
  const firing = watching.some((a) => a.active)

  if (!sample || sample.value === null) {
    return {
      tag,
      // Ni «0» ni en blanco: un hueco explícito. Un cero es un dato, y aquí
      // lo que hay es ausencia de dato.
      text: '——',
      unit: sample?.unit ?? '',
      tone: 'bad',
      pilot: null,
      position: null,
      notches: [],
    }
  }

  if (sample.kind === 'digital') {
    const active = sample.value >= 0.5
    // En un bloqueo el 1 es la mala noticia: el piloto se lee al revés.
    const bad = digital.sense === 'trip' ? active : !active
    return {
      tag,
      text: '',
      unit: '',
      tone:
        firing || (digital.sense === 'trip' && active)
          ? 'alarm'
          : !sample.good
            ? 'bad'
            : 'idle',
      pilot: {
        ink: digital.sense === 'trip' && active ? INK.alarm : bad ? INK.off : INK.on,
        word: active ? (digital.on ?? 'ACTIVO') : (digital.off ?? 'PARO'),
      },
      position: null,
      notches: [],
    }
  }

  const span = sample.maximum - sample.minimum || 1
  const scale = (v: number): number => Math.min(1, Math.max(0, (v - sample.minimum) / span))

  return {
    tag,
    text: sample.value.toFixed(sample.precision),
    unit: sample.unit,
    tone: firing ? 'alarm' : !sample.good ? 'bad' : nearing(sample, watching) ? 'warn' : 'idle',
    pilot: null,
    position: scale(sample.value),
    notches: watching.map((a) => ({ at: scale(a.setpoint), active: a.active })),
  }
}

/* --- Ajuste del texto ------------------------------------------------ *
 * Nada de esto es cosmética: una unidad montada sobre su número es una
 * lectura que hay que descifrar, y descifrar cuesta segundos que en una
 * alarma no hay.                                                          */

/** Ancho de una tirada monoespaciada, que aquí se puede calcular a mano. */
export const runWidth = (text: string, size: number): number => text.length * size * 0.6

/** El número se achica antes que salirse: 3120 y m³/h caben, 3120 fuera no. */
export function fitSize(text: string, unit: string, boxWidth: number, sizes: number[]): number {
  const room = boxWidth - 14 - runWidth(unit, 7) - (unit ? 5 : 0)
  for (const size of sizes) {
    if (runWidth(text, size) <= room) return size
  }
  return sizes[sizes.length - 1]!
}
