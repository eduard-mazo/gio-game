<script setup lang="ts">
/**
 * Una sala que se recorre con el personaje.
 *
 * No sabe de agua, de protocolos ni de alarmas: recibe una disposicion, unas
 * lineas que rotular sobre cada puesto y un tono por puesto, y avisa cuando
 * el operario acciona lo que tiene delante. Todo lo que significa algo lo
 * decide quien la usa.
 *
 * Esa frontera es lo que permite que la nave de proceso, la sala de
 * comunicaciones y la de control compartan escena sin que ninguna sepa de
 * las otras — y que anadir una cuarta sea una tabla mas.
 */
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import Phaser from 'phaser'

import TouchPad from './TouchPad.vue'
import { useTouchPad } from '../composables/useTouchPad'
import type { PlantLayout, Station, Tone } from '../lib/plantLayouts'
import {
  SHAPES,
  TILE,
  WALK_SPEED,
  buildPlantTextures,
  type CharacterKey,
  type Facing,
} from '../lib/plantSprites'

interface Props {
  layout: PlantLayout
  /** Encabezado del visor: lo que hay escrito en la puerta. */
  title: string
  /** Lineas rotuladas sobre cada puesto, por identificador. */
  readouts?: Record<string, string[]>
  /** Estado de cada puesto, por identificador. */
  tones?: Record<string, Tone>
  /** Que dice el boton frente a un puesto. `null` = solo se mira. */
  actionFor?: (station: Station) => string | null
  /** Que poner en el pie cuando no hay nada al alcance. */
  idleHint?: string
  /**
   * Quien ocupa esta sala.
   *
   * Tres puestos, tres oficios. Al cambiar de butaca lo primero que hay que
   * saber es en cual se esta, y el personaje lo dice antes que el rotulo de
   * la puerta.
   */
  character?: CharacterKey
}

const props = withDefaults(defineProps<Props>(), {
  readouts: () => ({}),
  tones: () => ({}),
  actionFor: () => () => null,
  idleHint: 'Recorre la sala hasta un puesto para abrirlo.',
  character: 'worker',
})

const emit = defineEmits<{ act: [station: Station] }>()

/**
 * Puesto con la consola abierta.
 *
 * Lo gobierna quien usa el componente: aqui solo se sabe que mientras haya
 * uno abierto el operario no camina —tiene las manos en el equipo— y que
 * ESC lo cierra.
 */
const open = defineModel<Station | null>('open', { default: null })

const SCENE_KEY = 'RoomScene'
/**
 * Teclas que el juego le quita al navegador.
 *
 * Las flechas y el espacio, porque si no la pagina hace scroll con cada
 * paso. Las letras NO se capturan: mover al personaje con WASD no exige
 * quitarle la «a» al resto de la pagina, y hacerlo era la mitad del
 * problema.
 */
const CAPTURED_KEYS = ['UP', 'DOWN', 'LEFT', 'RIGHT', 'SPACE']
/** Alcance de la mano, en pixeles. */
const REACH = TILE * 2.2

const container = ref<HTMLElement | null>(null)
let game: Phaser.Game | null = null
let scene: RoomScene | null = null

/** Puesto al alcance. Lo escribe la escena, lo lee la interfaz. */
const near = ref<Station | null>(null)

const TONE_COLORS: Record<Tone, { label: string; glow: number; alpha: number }> = {
  idle: { label: '#38bdf8', glow: 0x22c55e, alpha: 0 },
  ok: { label: '#38bdf8', glow: 0x22c55e, alpha: 0.12 },
  warn: { label: '#f59e0b', glow: 0xf59e0b, alpha: 0.14 },
  alarm: { label: '#ef4444', glow: 0xef4444, alpha: 0.2 },
}

function actionOf(station: Station | null): string | null {
  return station ? props.actionFor(station) : null
}

/** Acciona lo que haya delante. Teclado y dedo pasan los dos por aqui. */
function act(): void {
  const station = near.value
  if (station && actionOf(station) !== null) emit('act', station)
}

/* ------------------------------------------------------------------ *
 * Escena
 * ------------------------------------------------------------------ */

type PlantKeys = Record<'W' | 'A' | 'S' | 'D' | 'SPACE' | 'E', Phaser.Input.Keyboard.Key>

interface Marker {
  sprite: Phaser.Types.Physics.Arcade.SpriteWithStaticBody
  name: Phaser.GameObjects.Text
  readout: Phaser.GameObjects.Text
  glow: Phaser.GameObjects.Rectangle
  /** Media altura de la carcasa: de donde cuelga la pila de rotulos. */
  half: number
}

class RoomScene extends Phaser.Scene {
  facing: Facing = 'down'
  frameIndex: 0 | 1 = 0
  coarsePointer = false

  private plan: PlantLayout
  private cast: CharacterKey
  private markers = new Map<Station, Marker>()
  private stepTimer = 0
  private alarmed = new Set<string>()
  private keyboardReleased = false

  private walls!: Phaser.Physics.Arcade.StaticGroup
  private equipment!: Phaser.Physics.Arcade.StaticGroup
  private player!: Phaser.Types.Physics.Arcade.SpriteWithDynamicBody
  private hint!: Phaser.GameObjects.Text

  private cursors?: Phaser.Types.Input.Keyboard.CursorKeys
  private keys?: PlantKeys

  constructor(plan: PlantLayout, cast: CharacterKey) {
    super(SCENE_KEY)
    this.plan = plan
    this.cast = cast
  }

  preload(): void {
    buildPlantTextures(this)
  }

  create(): void {
    const worldW = this.plan.width * TILE
    const worldH = this.plan.height * TILE

    this.add.tileSprite(0, 0, worldW, worldH, 'tile-floor').setOrigin(0)
    for (const patch of this.plan.floors) {
      this.add
        .tileSprite(
          patch.x * TILE,
          patch.y * TILE,
          patch.w * TILE,
          patch.h * TILE,
          `tile-${patch.tile}`,
        )
        .setOrigin(0)
        .setAlpha(0.9)
    }

    // --- Cerramiento -------------------------------------------------
    this.walls = this.physics.add.staticGroup()
    for (let x = 0; x < this.plan.width; x++) {
      this.addWall(x, 0)
      this.addWall(x, this.plan.height - 1)
    }
    for (let y = 1; y < this.plan.height - 1; y++) {
      this.addWall(0, y)
      this.addWall(this.plan.width - 1, y)
    }
    for (const [x, y] of this.plan.walls) this.addWall(x, y)

    // --- Trazado de tuberia (decorativo) -----------------------------
    for (const run of this.plan.pipes) {
      for (let i = 0; i < run.length; i++) {
        const x = run.axis === 'h' ? run.x + i : run.x
        const y = run.axis === 'v' ? run.y + i : run.y
        this.add
          .image(x * TILE + TILE / 2, y * TILE + TILE / 2, run.axis === 'h' ? 'pipe-h' : 'pipe-v')
          .setDepth(0.5)
      }
    }

    // --- Puestos -----------------------------------------------------
    this.equipment = this.physics.add.staticGroup()
    for (const station of this.plan.stations) this.addStation(station)

    // --- Operario ----------------------------------------------------
    const [sx, sy] = this.plan.spawn
    this.player = this.physics.add.sprite(sx * TILE, sy * TILE, `${this.cast}-down-0`)
    this.player.setCollideWorldBounds(true)
    this.player.body.setSize(14, 12).setOffset(4, 17) // pies: colision baja
    this.player.setDepth(10)

    this.physics.add.collider(this.player, this.walls)
    this.physics.add.collider(this.player, this.equipment)
    this.physics.world.setBounds(0, 0, worldW, worldH)

    this.cameras.main.setBounds(0, 0, worldW, worldH)
    this.cameras.main.startFollow(this.player, true, 0.12, 0.12)
    this.cameras.main.setZoom(2)
    this.cameras.main.roundPixels = true
    this.cameras.main.setBackgroundColor(0x0b0f14)

    const keyboard = this.input.keyboard
    if (keyboard) {
      this.cursors = keyboard.createCursorKeys()
      const keys = keyboard.addKeys('W,A,S,D,SPACE,E') as PlantKeys
      this.keys = keys
      keyboard.addCapture(CAPTURED_KEYS)

      const interact = (): void => {
        // El manejador sigue registrado aunque el teclado este suelto: si
        // no se comprueba aqui, escribir una «e» en un buscador abriria la
        // consola de al lado.
        if (this.keyboardReleased) return
        act()
      }
      keys.SPACE.on('down', interact)
      keys.E.on('down', interact)
      // ESC no se ata aqui: con una consola abierta el teclado es de la
      // pagina y Phaser no ve nada. Lo cierra el propio dialogo, que es
      // ademas donde debe vivir —cerrar un modal es cosa del modal—.
    }

    this.hint = this.add
      .text(0, 0, '', {
        fontFamily: 'monospace',
        fontSize: '10px',
        color: '#0b0f14',
        backgroundColor: '#facc15',
        padding: { x: 4, y: 2 },
      })
      .setOrigin(0.5, 1)
      .setDepth(20)
      .setVisible(false)

    this.applyLabels()
  }

  /**
   * Suelta o recupera el teclado.
   *
   * Phaser captura W/A/S/D/E/espacio **en toda la ventana** y les llama a
   * `preventDefault()`: `addKey` activa la captura por omision. Mientras la
   * escena vive, esas teclas no llegan a ningun campo de texto de la pagina
   * — ni al buscador de GIO, ni al chat de la sala, ni al nombre de una API—.
   * El sintoma es exacto: se escribe «asdwe» y no aparece nada.
   *
   * No basta con dejar de mover al personaje, que es lo unico que hacia
   * antes el `if (open.value)` de `update()`: para entonces el navegador ya
   * ha descartado la pulsacion. Hay que quitar la captura de verdad, y
   * ademas apagar el gestor del juego, que es quien llama a `preventDefault`.
   */
  releaseKeyboard(released: boolean): void {
    if (this.keyboardReleased === released) return
    this.keyboardReleased = released

    const keyboard = this.input?.keyboard
    if (!keyboard) return

    keyboard.enabled = !released
    // Y sobre todo el gestor, que es del juego y no de la escena: es quien
    // llama a `preventDefault()` sobre las teclas capturadas. Apagarlo es
    // lo que devuelve el espacio y las flechas al campo de texto.
    //
    // No se toca la lista de capturas. Vaciarla y rehacerla parecia mas
    // limpio y no lo era: tras el primer ciclo, el espacio dejaba de abrir
    // consolas —la «E» seguia funcionando, porque no esta capturada—. La
    // lista se declara una vez en `create()` y se queda quieta; lo que se
    // enciende y se apaga es quien la mira.
    const manager = keyboard.manager
    if (manager) manager.enabled = !released

    // Al soltar se sueltan tambien las teclas pulsadas: sin esto el
    // personaje se queda andando contra una pared si se abre una consola
    // mientras se anda.
    if (released) keyboard.resetKeys()
  }

  private addWall(tx: number, ty: number): void {
    const wall = this.walls.create(tx * TILE + TILE / 2, ty * TILE + TILE / 2, 'tile-wall')
    wall.setDepth(1)
  }

  private addStation(station: Station): void {
    const sprite = this.equipment.create(
      station.x * TILE,
      station.y * TILE,
      `machine-${station.shape}`,
    ) as Phaser.Types.Physics.Arcade.SpriteWithStaticBody
    sprite.setDepth(2)
    sprite.refreshBody()

    const shape = SHAPES[station.shape]
    const half = shape.height / 2

    const glow = this.add
      .rectangle(sprite.x, sprite.y, shape.width + 22, shape.height + 22, 0xef4444, 0)
      .setDepth(0.4)

    // Los rotulos se apilan hacia arriba desde el borde superior del puesto,
    // con el origen abajo: asi el bloque crece sin invadir la carcasa por
    // muchas lineas que lleve, y el nombre siempre queda por encima.
    const name = this.add
      .text(sprite.x, sprite.y - half - 6, station.name, {
        fontFamily: 'monospace',
        fontSize: '9px',
        color: '#cbd5e1',
        backgroundColor: '#0b0f14aa',
        padding: { x: 3, y: 1 },
      })
      .setOrigin(0.5, 1)
      .setDepth(3)

    const readout = this.add
      .text(sprite.x, sprite.y - half - 6, '', {
        fontFamily: 'monospace',
        fontSize: '10px',
        color: '#38bdf8',
        backgroundColor: '#0b0f14cc',
        padding: { x: 3, y: 1 },
        align: 'center',
      })
      .setOrigin(0.5, 1)
      .setDepth(4)

    this.markers.set(station, { sprite, name, readout, glow, half })
  }

  applyPointerMode(isCoarse: boolean): void {
    this.coarsePointer = isCoarse
  }

  /** Vuelca en la escena los rotulos y los tonos que llegan por props. */
  applyLabels(): void {
    if (!this.scene.isActive() || this.markers.size === 0) return

    const alarms = new Set<string>()

    for (const [station, marker] of this.markers) {
      const lines = props.readouts[station.id] ?? []
      marker.readout.setText(lines.join('\n')).setVisible(lines.length > 0)

      // El nombre se recoloca porque la pila cambia de alto cuando una
      // linea aparece o desaparece.
      const stack = lines.length > 0 ? marker.readout.height + 2 : 0
      marker.name.setY(marker.sprite.y - marker.half - 6 - stack)

      const tone = props.tones[station.id] ?? 'idle'
      const colours = TONE_COLORS[tone]
      marker.readout.setColor(colours.label)
      marker.glow.setFillStyle(colours.glow, colours.alpha)
      marker.sprite.setTint(tone === 'alarm' ? 0xffc9c9 : 0xffffff)
      marker.name.setColor(tone === 'alarm' ? '#fca5a5' : '#cbd5e1')

      if (tone === 'alarm') alarms.add(station.id)
    }

    // Sacudida solo cuando la alarma es NUEVA: repetirla en cada foto seria
    // ruido, y el operario dejaria de mirar.
    for (const id of alarms) {
      if (!this.alarmed.has(id)) this.cameras.main.shake(200, 0.002)
    }
    this.alarmed = alarms
  }

  override update(_time: number, delta: number): void {
    const body = this.player.body
    const c = this.cursors
    const k = this.keys

    // Con una consola abierta —o con el foco en un campo de texto— el
    // operario no anda: tiene las manos en otra cosa.
    if (open.value || this.keyboardReleased) {
      body.setVelocity(0, 0)
      this.updateReach()
      return
    }

    const left = c?.left.isDown || k?.A.isDown || false
    const right = c?.right.isDown || k?.D.isDown || false
    const up = c?.up.isDown || k?.W.isDown || false
    const down = c?.down.isDown || k?.S.isDown || false

    // Vector unitario, no velocidad: el joystick es analogico y el teclado
    // no, asi que se resuelven en la misma escala y se escala una sola vez.
    let vx = 0
    let vy = 0
    if (left) vx = -1
    else if (right) vx = 1
    if (up) vy = -1
    else if (down) vy = 1

    // Con el dedo puesto manda el joystick: mezclarlo con el teclado daria
    // saltos de velocidad al soltar uno de los dos.
    if (pad.stick.x !== 0 || pad.stick.y !== 0) {
      vx = pad.stick.x
      vy = pad.stick.y
    }

    // Normaliza solo lo que se sale del circulo unidad, para que la diagonal
    // no corra mas y el joystick conserve sus medios gases.
    const mag = Math.hypot(vx, vy)
    if (mag > 1) {
      vx /= mag
      vy /= mag
    }
    body.setVelocity(vx * WALK_SPEED, vy * WALK_SPEED)

    const moving = vx !== 0 || vy !== 0
    if (moving) {
      if (Math.abs(vx) >= Math.abs(vy)) this.facing = vx < 0 ? 'left' : 'right'
      else this.facing = vy < 0 ? 'up' : 'down'

      this.stepTimer += delta
      if (this.stepTimer > 160) {
        this.stepTimer = 0
        this.frameIndex = this.frameIndex === 0 ? 1 : 0
      }
    } else {
      this.stepTimer = 0
      this.frameIndex = 0
    }
    this.player.setTexture(`${this.cast}-${this.facing}-${this.frameIndex}`)

    this.updateReach()
  }

  /** Que puesto tiene el operario al alcance, y que cartel le corresponde. */
  private updateReach(): void {
    let best: Station | null = null
    let bestDist = REACH

    for (const [station, marker] of this.markers) {
      const dist = Phaser.Math.Distance.Between(
        this.player.x,
        this.player.y,
        marker.sprite.x,
        marker.sprite.y,
      )
      if (dist < bestDist) {
        best = station
        bestDist = dist
      }
    }

    if (near.value !== best) near.value = best

    if (!best) {
      this.hint.setVisible(false)
      return
    }

    const action = actionOf(best)
    const key = this.coarsePointer ? 'PULSA' : '[ESPACIO]'
    this.hint
      .setText(action ? `${key} ${action.toUpperCase()}` : 'SOLO LECTURA')
      .setVisible(true)
      .setPosition(this.player.x, this.player.y - 20)
    this.hint.setBackgroundColor(action ? '#facc15' : '#475569')
    this.hint.setColor(action ? '#0b0f14' : '#e2e8f0')
  }
}

const pad = useTouchPad((coarse) => scene?.applyPointerMode(coarse))

/* ------------------------------------------------------------------ *
 * El teclado: del juego o de la pagina, nunca de los dos
 * ------------------------------------------------------------------ */

/** Elementos donde se escribe, y donde el juego no pinta nada. */
function isTypingTarget(node: EventTarget | null): boolean {
  if (!(node instanceof HTMLElement)) return false
  if (node.isContentEditable) return true
  return ['INPUT', 'TEXTAREA', 'SELECT'].includes(node.tagName)
}

/**
 * Decide de quien es el teclado ahora mismo.
 *
 * Dos motivos para soltarlo, y los dos hacen falta:
 *
 *   - hay una consola abierta — la de GIO tiene buscador, la de
 *     comunicaciones tiene campos de configuracion;
 *   - el foco esta en un campo de texto de la pagina, aunque no haya
 *     consola: el chat de la sala esta a la derecha de la escena y se
 *     escribe en el con el personaje a la vista.
 */
function syncKeyboard(): void {
  scene?.releaseKeyboard(open.value !== null || isTypingTarget(document.activeElement))
}

// `focusin`/`focusout` y no `focus`/`blur` porque estos ultimos no burbujean
// y habria que engancharlos campo a campo. El `setTimeout` de `focusout` deja
// que el foco aterrice donde vaya antes de mirarlo: entre dos campos pasa un
// instante en el que `activeElement` es el `body`.
const onFocusIn = (): void => syncKeyboard()
const onFocusOut = (): void => {
  setTimeout(syncKeyboard, 0)
}

/**
 * ESC cierra la consola.
 *
 * En el DOM y no en Phaser: mientras hay una consola abierta el teclado es
 * de la pagina, asi que el juego no llega a ver la pulsacion. Cerrar un
 * modal es cosa del modal de todas formas — dentro puede haber un campo de
 * texto, y ESC tiene que cerrarlo estando el cursor dentro.
 */
function onKeyDown(event: KeyboardEvent): void {
  if (event.key === 'Escape' && open.value) {
    event.preventDefault()
    open.value = null
  }
}

watch(open, syncKeyboard)

/* ------------------------------------------------------------------ *
 * Ciclo de vida
 * ------------------------------------------------------------------ */
onMounted(() => {
  game = new Phaser.Game({
    type: Phaser.AUTO,
    parent: container.value ?? undefined,
    backgroundColor: '#0b0f14',
    pixelArt: true,
    scale: { mode: Phaser.Scale.RESIZE, autoCenter: Phaser.Scale.CENTER_BOTH },
    physics: { default: 'arcade', arcade: { gravity: { x: 0, y: 0 }, debug: false } },
    scene: [new RoomScene(props.layout, props.character)],
  })

  const instance = game
  instance.events.once('ready', () => {
    scene = instance.scene.getScene(SCENE_KEY) as RoomScene | null
    scene?.applyLabels()
    scene?.applyPointerMode(pad.coarse.value)
    syncKeyboard()
  })

  document.addEventListener('focusin', onFocusIn)
  document.addEventListener('focusout', onFocusOut)
  document.addEventListener('keydown', onKeyDown)
})

watch(
  () => [props.readouts, props.tones],
  () => {
    scene ??= (game?.scene.getScene(SCENE_KEY) as RoomScene | null) ?? null
    scene?.applyLabels()
  },
  { deep: true },
)

onBeforeUnmount(() => {
  document.removeEventListener('focusin', onFocusIn)
  document.removeEventListener('focusout', onFocusOut)
  document.removeEventListener('keydown', onKeyDown)
  game?.destroy(true)
  game = null
  scene = null
})

defineExpose({ near })
</script>

<template>
  <section class="ind-card relative flex h-full min-h-0 flex-col overflow-hidden">
    <header
      class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-700/60 bg-panel-700/60 px-4 py-2"
    >
      <div class="min-w-0">
        <h2 class="truncate font-mono text-xs uppercase tracking-[0.2em] text-slate-300">
          {{ title }}
        </h2>
        <p class="ind-label mt-0.5">{{ layout.area }}</p>
      </div>
      <div
        v-if="!pad.coarse.value"
        class="hidden shrink-0 items-center gap-2 font-mono text-[10px] text-slate-500 sm:flex"
      >
        <span class="rounded border border-slate-600 px-1.5 py-0.5">↑ ↓ ← →</span>
        <span>Recorrer</span>
        <span class="rounded border border-slate-600 px-1.5 py-0.5">Espacio</span>
        <span>Abrir</span>
      </div>
    </header>

    <!-- El suelo de la escena se mide en altura de ventana, no en puntos
           de ruptura de ancho: un movil apaisado es ancho y bajo, y con un
           suelo fijo en pixeles el mando tactil se iba debajo del pliegue.
           El tope en rem evita que en un monitor alto la escena crezca sola. -->
      <div class="relative min-h-[min(30rem,58svh)] flex-1">
      <div ref="container" class="absolute inset-0 bg-panel-900" tabindex="0"></div>

      <TouchPad
        :pad="pad"
        :action="actionOf(near) ?? 'Sin mando'"
        :enabled="actionOf(near) !== null"
        @act="act"
      />

      <!-- Consola del puesto: la pone quien usa la sala -->
      <div
        v-if="open"
        class="absolute inset-0 z-20 flex items-end justify-center bg-panel-900/70 p-3 backdrop-blur-sm sm:items-center"
        role="dialog"
        aria-modal="true"
        :aria-label="open.name"
      >
        <div
          class="flex max-h-full w-full max-w-2xl flex-col overflow-hidden rounded border border-slate-600 bg-panel-800 shadow-xl"
        >
          <header
            class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-700 px-4 py-2.5"
          >
            <div class="min-w-0">
              <p class="ind-label">Consola local</p>
              <h3 class="truncate font-mono text-sm text-slate-100">{{ open.name }}</h3>
            </div>
            <button
              type="button"
              class="shrink-0 rounded border border-slate-700 px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider text-slate-400 transition-colors hover:border-signal-data/50 hover:text-slate-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
              @click="open = null"
            >
              Cerrar
            </button>
          </header>
          <div class="min-h-0 flex-1 overflow-y-auto p-4">
            <slot name="console" :station="open" />
          </div>
        </div>
      </div>
    </div>

    <footer
      class="shrink-0 border-t border-slate-700/60 bg-panel-700/60 px-4 py-2 font-mono text-[11px]"
    >
      <span class="text-slate-500">&gt;</span>
      <template v-if="near">
        <span class="text-slate-300">{{ near.name }}</span>
        <span class="text-slate-600"> · </span>
        <span v-if="actionOf(near)" class="text-signal-ok">{{ actionOf(near) }}</span>
        <span v-else class="text-slate-500">solo lectura</span>
      </template>
      <template v-else>
        <span class="text-slate-500">{{ idleHint }}</span>
      </template>
    </footer>
  </section>
</template>
