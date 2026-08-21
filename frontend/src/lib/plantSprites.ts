/**
 * Texturas de la planta, generadas por codigo.
 *
 * No hay ni un fichero de imagen en el proyecto: todo se dibuja con
 * `Phaser.Graphics` al arrancar la escena. Es lo que permite que la planta
 * de agua, la ERM y la subestacion compartan el mismo vocabulario visual
 * cambiando dos colores, y que anadir un equipo nuevo sea una fila en una
 * tabla y no un encargo a alguien que sepa dibujar.
 *
 * Lo usan tanto el modo individual (`GameCanvas`) como el puesto de campo
 * de una partida (`FieldCanvas`).
 */

import Phaser from 'phaser'

/** Lado de la casilla. Todo el mundo se mide en estas unidades. */
export const TILE = 32

/** Velocidad del operario, en pixeles por segundo. */
export const WALK_SPEED = 150

/** Orientaciones del personaje. Cada una tiene 2 texturas de paso. */
export type Facing = 'down' | 'up' | 'left' | 'right'
export const FACINGS: readonly Facing[] = ['down', 'up', 'left', 'right']

/** Carcasa de un equipo: tamano y color, sin mas semantica. */
export interface ShapeSpec {
  width: number
  height: number
  body: number
  accent: number
}

/**
 * Catalogo de carcasas.
 *
 * El acento no es decoracion: distingue de un vistazo la familia del
 * equipo (giratorio, recipiente, regulacion, maniobra) desde el otro
 * extremo de la nave, que es como se orienta uno en una planta de verdad.
 */
export const SHAPES = {
  pump: { width: 64, height: 64, body: 0x3f3f46, accent: 0x22c55e },
  tank: { width: 64, height: 96, body: 0x1e3a5f, accent: 0x38bdf8 },
  filter: { width: 96, height: 64, body: 0x2c3b34, accent: 0x84cc16 },
  valve: { width: 64, height: 64, body: 0x374151, accent: 0x22c55e },
  heater: { width: 96, height: 64, body: 0x7c2d12, accent: 0xf97316 },
  regulator: { width: 64, height: 64, body: 0x334155, accent: 0x0ea5e9 },
  meter: { width: 64, height: 32, body: 0x111827, accent: 0x64748b },
  press: { width: 96, height: 64, body: 0x3f3f46, accent: 0xa1a1aa },
  dosing: { width: 64, height: 64, body: 0x3b2f4a, accent: 0xa855f7 },
  breaker: { width: 64, height: 64, body: 0x27272a, accent: 0xef4444 },
  switchgear: { width: 64, height: 64, body: 0x27272a, accent: 0xfacc15 },
  transformer: { width: 96, height: 96, body: 0x44403c, accent: 0xf59e0b },
  panel: { width: 64, height: 32, body: 0x111827, accent: 0x64748b },

  // --- Sala de comunicaciones y sala de control -------------------------
  // Aqui no hay proceso: hay armarios, consolas y regleteros. El acento los
  // separa igual que en la nave, y por la misma razon.
  rack: { width: 64, height: 96, body: 0x1c1f26, accent: 0x0ea5e9 },
  frame: { width: 96, height: 64, body: 0x24262e, accent: 0xa3a3a3 },
  console: { width: 96, height: 64, body: 0x14181f, accent: 0x38bdf8 },
  desk: { width: 96, height: 64, body: 0x2a2118, accent: 0xf59e0b },
  annunciator: { width: 96, height: 64, body: 0x1a1a1a, accent: 0xef4444 },
  mimic: { width: 128, height: 64, body: 0x101820, accent: 0x22c55e },
  // El historiador. Alto y estrecho como un armario de servidores, y de otro
  // color que las consolas: no mira al proceso de ahora, mira al de antes.
  archive: { width: 64, height: 96, body: 0x1b2430, accent: 0xa855f7 },
} as const

export type ShapeKey = keyof typeof SHAPES

/** Baldosa de suelo con junta, para dar sensacion de rejilla. */
function floorTile(scene: Phaser.Scene, key: string, base: number, line: number): void {
  const g = scene.make.graphics({}, false)
  g.fillStyle(base, 1).fillRect(0, 0, TILE, TILE)
  g.lineStyle(1, line, 1).strokeRect(0.5, 0.5, TILE - 1, TILE - 1)
  g.fillStyle(line, 0.35).fillRect(4, 4, 3, 3).fillRect(TILE - 7, TILE - 7, 3, 3)
  g.generateTexture(key, TILE, TILE)
  g.destroy()
}

/** Bloque de muro con bisel superior. */
function wallTile(scene: Phaser.Scene, key: string, base: number, top: number): void {
  const g = scene.make.graphics({}, false)
  g.fillStyle(base, 1).fillRect(0, 0, TILE, TILE)
  g.fillStyle(top, 1).fillRect(0, 0, TILE, 6)
  g.lineStyle(1, 0x0b0f14, 1).strokeRect(0.5, 0.5, TILE - 1, TILE - 1)
  g.generateTexture(key, TILE, TILE)
  g.destroy()
}

/** Carcasa de maquina: cuerpo + faja de acento + remaches. */
function machine(scene: Phaser.Scene, key: string, spec: ShapeSpec): void {
  const { width: w, height: h, body, accent } = spec
  const g = scene.make.graphics({}, false)
  g.fillStyle(0x000000, 0.45).fillRect(3, h - 6, w - 6, 6) // sombra base
  g.fillStyle(body, 1).fillRect(0, 0, w, h - 4)
  g.fillStyle(accent, 0.85).fillRect(0, 8, w, 6)
  g.lineStyle(2, 0x0b0f14, 1).strokeRect(1, 1, w - 2, h - 6)
  g.fillStyle(0x0b0f14, 0.7)
  for (let x = 6; x < w - 4; x += 12) {
    g.fillRect(x, h - 14, 4, 4)
  }
  g.generateTexture(key, w, h)
  g.destroy()
}

function pipe(scene: Phaser.Scene, key: string, w: number, h: number, color: number): void {
  const g = scene.make.graphics({}, false)
  g.fillStyle(color, 1).fillRect(0, 0, w, h)
  g.fillStyle(0xffffff, 0.12).fillRect(0, 0, w, Math.max(2, h * 0.25))
  g.generateTexture(key, w, h)
  g.destroy()
}

/**
 * El reparto: quien ocupa cada sala.
 *
 * Tres puestos, tres oficios, y se distinguen desde lejos. No es adorno:
 * cuando se cambia de butaca lo primero que hay que saber es en cual se
 * esta, y un personaje distinto lo dice antes que cualquier rotulo.
 */
export type CharacterKey = 'worker' | 'scientist' | 'chief'

/** Ancho y alto del personaje, en pixeles de textura. */
const CHAR_W = 22
const CHAR_H = 30

const SKIN = 0xf2c9a0
const BOOT = 0x1e293b

/**
 * Tipografia de 3x5 para rotular la ropa.
 *
 * Solo las tres letras que hacen falta. Un mapa de bits a mano parece
 * excesivo hasta que se intenta lo contrario: `Graphics` no escribe texto,
 * y meter un `Text` dentro de cada fotograma obligaria a componer una
 * textura por render en vez de generarlas una vez en `preload`.
 *
 * Tres de ancho es lo justo para una M, y por eso se dibuja con las dos
 * filas centrales llenas: es como la resuelve cualquier tipo de mapa de
 * bits pequena.
 */
const GLYPHS: Record<string, readonly string[]> = {
  E: ['###', '#..', '##.', '#..', '###'],
  P: ['###', '#.#', '###', '#..', '#..'],
  M: ['#.#', '###', '###', '#.#', '#.#'],
}

/** Escribe una palabra en el mapa de bits, a un pixel por punto. */
function letter(
  g: Phaser.GameObjects.Graphics,
  word: string,
  x: number,
  y: number,
  color: number,
): void {
  g.fillStyle(color, 1)
  let cursor = x
  for (const character of word) {
    const glyph = GLYPHS[character]
    if (glyph) {
      glyph.forEach((row, dy) => {
        ;[...row].forEach((dot, dx) => {
          if (dot === '#') g.fillRect(cursor + dx, y + dy, 1, 1)
        })
      })
    }
    cursor += 4
  }
}

/** Como viste y como se corona cada oficio. */
interface Outfit {
  /** Cuerpo: mono, bata o americana. */
  torso: number
  /** Piernas. */
  legs: number
  /** Que lleva en la cabeza y de que color. */
  head: 'helmet' | 'hair'
  crown: number
  /** Rotulo de la empresa y donde va: en el casco o en el pecho. */
  markOn: 'helmet' | 'chest' | 'none'
  markColor: number
  /** Detalle que remata el oficio. */
  detail?: 'glasses' | 'tie'
  detailColor?: number
}

const CAST: Record<CharacterKey, Outfit> = {
  // Campo: mono de alta visibilidad y casco con el nombre de la empresa,
  // que es donde va rotulado en una planta de verdad.
  worker: {
    torso: 0xf97316,
    legs: 0x1e293b,
    head: 'helmet',
    crown: 0xfacc15,
    markOn: 'helmet',
    markColor: 0x1c1206,
  },
  // Comunicaciones: bata de laboratorio con el logotipo bordado al pecho y
  // gafas. Quien atiende el enlace no pisa el patio de valvulas.
  scientist: {
    torso: 0xe8edf3,
    legs: 0x64748b,
    head: 'hair',
    crown: 0x3f3f46,
    markOn: 'chest',
    markColor: 0x0f4c81,
    detail: 'glasses',
    detailColor: 0x0b0f14,
  },
  // Centro de control: americana y corbata. No lleva casco porque no baja a
  // la planta, y esa es exactamente la distancia que separa su puesto del
  // de campo.
  chief: {
    torso: 0x1f2a44,
    legs: 0x111827,
    head: 'hair',
    crown: 0x8a8a94,
    markOn: 'none',
    markColor: 0x000000,
    detail: 'tie',
    detailColor: 0xb91c1c,
  },
}

/**
 * Un personaje: 4 direcciones x 2 fotogramas de paso.
 *
 * Se generan como texturas independientes (`worker-down-0`…) y se
 * intercambian en el bucle, evitando depender de un spritesheet fisico.
 */
function characterFrames(scene: Phaser.Scene, key: CharacterKey): void {
  const W = CHAR_W
  const H = CHAR_H
  const kit = CAST[key]

  for (const dir of FACINGS) {
    for (let f = 0; f < 2; f++) {
      const g = scene.make.graphics({}, false)
      const bob = f === 1 ? 1 : 0
      // De espaldas no se ve ni la cara ni lo que lleve escrito delante.
      const front = dir !== 'up'

      // Sombra
      g.fillStyle(0x000000, 0.35).fillEllipse(W / 2, H - 2, 15, 5)

      // Piernas y botas
      g.fillStyle(kit.legs, 1)
      g.fillRect(6, H - 11, 4, 9 - bob)
      g.fillRect(12, H - 11, 4, 9 + bob - 1)
      g.fillStyle(BOOT, 1)
      g.fillRect(6, H - 3 - bob, 4, 2)
      g.fillRect(12, H - 4 + bob, 4, 2)

      // Torso
      g.fillStyle(kit.torso, 1).fillRect(5, 13 + bob, 12, 10)

      // Brazos
      g.fillStyle(kit.torso, 1)
      g.fillRect(3, 13 + bob, 2, 6)
      g.fillRect(17, 13 + bob, 2, 6)
      g.fillStyle(SKIN, 1)
      g.fillRect(3, 19 + bob, 2, 3)
      g.fillRect(17, 19 + bob, 2, 3)

      // Corbata: dos pixeles de ancho por el centro de la americana.
      if (kit.detail === 'tie' && front) {
        g.fillStyle(0xe2e8f0, 1).fillRect(9, 13 + bob, 4, 3)
        g.fillStyle(kit.detailColor ?? 0xb91c1c, 1).fillRect(10, 15 + bob, 2, 6)
      }

      // Rotulo al pecho
      if (kit.markOn === 'chest' && front) {
        letter(g, 'EPM', 6, 16 + bob, kit.markColor)
      }

      // Cabeza
      g.fillStyle(SKIN, 1).fillRect(6, 5 + bob, 10, 9)

      if (kit.head === 'helmet') {
        // Casco con ala: la copa arriba y el ala sobresaliendo, que es lo
        // que hace que se lea como casco y no como gorro.
        // La copa, 14 de ancho: con 12 el rotulo tocaba los dos bordes y la
        // M se leia cortada.
        g.fillStyle(kit.crown, 1)
        g.fillRect(4, 1 + bob, 14, 7)
        g.fillRect(2, 8 + bob, 18, 2)
        if (kit.markOn === 'helmet' && front) {
          letter(g, 'EPM', 6, 2 + bob, kit.markColor)
        }
      } else {
        g.fillStyle(kit.crown, 1)
        g.fillRect(5, 3 + bob, 12, 4)
        g.fillRect(5, 7 + bob, 2, 3)
        g.fillRect(15, 7 + bob, 2, 3)
      }

      // Cara. Con casco los ojos quedan bajo el ala; sin el, mas arriba.
      const eyes = (kit.head === 'helmet' ? 11 : 9) + bob
      g.fillStyle(0x0b0f14, 1)
      if (dir === 'down') {
        g.fillRect(8, eyes, 2, 2).fillRect(12, eyes, 2, 2)
      } else if (dir === 'left') {
        g.fillRect(7, eyes, 2, 2)
      } else if (dir === 'right') {
        g.fillRect(13, eyes, 2, 2)
      }

      // Gafas: montura sobre los ojos, para que se lean como gafas y no
      // como cejas.
      if (kit.detail === 'glasses' && front) {
        g.fillStyle(kit.detailColor ?? 0x0b0f14, 1)
        g.fillRect(7, eyes - 1, 8, 1)
        if (dir === 'down') {
          g.fillRect(7, eyes - 1, 1, 3).fillRect(14, eyes - 1, 1, 3)
        }
      }

      g.generateTexture(`${key}-${dir}-${f}`, W, H)
      g.destroy()
    }
  }
}

/**
 * Genera todo el atlas de la planta. Se llama desde `preload()`.
 *
 * Las carcasas se registran con la clave `machine-<forma>`, de modo que
 * una tabla de disposicion solo necesita nombrar la forma.
 */
export function buildPlantTextures(scene: Phaser.Scene): void {
  floorTile(scene, 'tile-floor', 0x1d2630, 0x243040)
  floorTile(scene, 'tile-grate', 0x1a2b25, 0x24413a)
  floorTile(scene, 'tile-gravel', 0x241f1a, 0x3a3128)
  wallTile(scene, 'tile-wall', 0x2f3a47, 0x3d4b5a)

  for (const [key, spec] of Object.entries(SHAPES)) {
    machine(scene, `machine-${key}`, spec)
  }

  pipe(scene, 'pipe-h', TILE, 12, 0x475569)
  pipe(scene, 'pipe-v', 12, TILE, 0x475569)

  for (const key of Object.keys(CAST) as CharacterKey[]) characterFrames(scene, key)
}
