<script setup lang="ts">
import { ref, watch, onMounted, onBeforeUnmount } from 'vue'
import Phaser from 'phaser'

import TouchPad from './TouchPad.vue'
import { useTouchPad } from '../composables/useTouchPad'
import { TILE, WALK_SPEED, buildPlantTextures, type Facing } from '../lib/plantSprites'
import type { TelemetryFrame } from '../contracts'

interface Props {
  telemetry?: TelemetryFrame | null
}

const props = withDefaults(defineProps<Props>(), { telemetry: null })

const emit = defineEmits<{
  /** El operario acciona la valvula desde dentro del juego. */
  'toggle-valve': []
}>()

const container = ref<HTMLElement | null>(null)
let game: Phaser.Game | null = null
let scene: PlantScene | null = null

/** Proximidad a la valvula, espejo del estado de la escena. */
const nearValve = ref(false)

const pad = useTouchPad((coarse) => scene?.applyPointerMode(coarse))

/** Boton de accion: mismo camino que ESPACIO, y la misma condicion. */
function pressAction(): void {
  if (scene?.nearValve) game?.events.emit(TOGGLE_VALVE_EVENT)
}

/* ------------------------------------------------------------------ *
 * Constantes de mundo (estilo GBA: tiles de 32px, camara con zoom)
 * ------------------------------------------------------------------ */
const MAP_W = 30
const MAP_H = 22

/** Clave de la escena, compartida por el registro y el puente de Vue. */
const SCENE_KEY = 'PlantScene'

/** Evento interno de Phaser que reemite el componente hacia Vue. */
const TOGGLE_VALVE_EVENT = 'player-toggle-valve'

/** Teclas registradas ademas de los cursores. */
interface PlantKeys {
  W: Phaser.Input.Keyboard.Key
  A: Phaser.Input.Keyboard.Key
  S: Phaser.Input.Keyboard.Key
  D: Phaser.Input.Keyboard.Key
  SPACE: Phaser.Input.Keyboard.Key
  E: Phaser.Input.Keyboard.Key
}

type StaticSprite = Phaser.Types.Physics.Arcade.SpriteWithStaticBody
type DynamicSprite = Phaser.Types.Physics.Arcade.SpriteWithDynamicBody

/* ------------------------------------------------------------------ *
 * Escena principal — planta industrial
 *
 * No hay assets en disco: todas las texturas se generan por codigo con
 * Phaser.Graphics como marcadores de posicion geometricos.
 * ------------------------------------------------------------------ */
class PlantScene extends Phaser.Scene {
  telemetry: TelemetryFrame | null = null
  stepTimer = 0
  facing: Facing = 'down'
  frameIndex: 0 | 1 = 0
  nearValve = false
  coarsePointer = false

  // Se construyen en create(); antes de eso la escena no esta viva.
  private walls!: Phaser.Physics.Arcade.StaticGroup
  private machines!: Phaser.Physics.Arcade.StaticGroup
  private valve!: StaticSprite
  private player!: DynamicSprite
  private tempLabel!: Phaser.GameObjects.Text
  private pressLabel!: Phaser.GameObjects.Text
  private valveLabel!: Phaser.GameObjects.Text
  private valveGlow!: Phaser.GameObjects.Rectangle
  private hint!: Phaser.GameObjects.Text

  // Opcionales de verdad: sin teclado disponible, el resto de la escena
  // sigue funcionando y solo se pierde el control del operario.
  private cursors?: Phaser.Types.Input.Keyboard.CursorKeys
  private keys?: PlantKeys

  constructor() {
    super(SCENE_KEY)
  }

  preload(): void {
    buildPlantTextures(this)
  }

  // ---------------------------------------------------------------- //
  // Construccion del escenario
  // ---------------------------------------------------------------- //
  create(): void {
    const worldW = MAP_W * TILE
    const worldH = MAP_H * TILE

    // --- Suelo ------------------------------------------------------
    this.add.tileSprite(0, 0, worldW, worldH, 'tile-floor').setOrigin(0)

    // Pasillo central de rejilla (zona de transito)
    this.add
      .tileSprite(0, 9 * TILE, worldW, 3 * TILE, 'tile-grate')
      .setOrigin(0)
      .setAlpha(0.9)

    // --- Muros perimetrales ----------------------------------------
    this.walls = this.physics.add.staticGroup()
    for (let x = 0; x < MAP_W; x++) {
      this.addWall(x, 0)
      this.addWall(x, MAP_H - 1)
    }
    for (let y = 1; y < MAP_H - 1; y++) {
      this.addWall(0, y)
      this.addWall(MAP_W - 1, y)
    }
    // Tabique interior con vano de paso
    for (let y = 1; y < MAP_H - 1; y++) {
      if (y < 9 || y > 11) this.addWall(15, y)
    }

    // --- Tuberias decorativas --------------------------------------
    for (let x = 2; x < 14; x++) {
      this.add.image(x * TILE + TILE / 2, 5 * TILE, 'pipe-h').setDepth(0.5)
    }
    for (let y = 5; y < 9; y++) {
      this.add.image(11 * TILE + TILE / 2, y * TILE, 'pipe-v').setDepth(0.5)
    }

    // --- Maquinaria (solidos) --------------------------------------
    this.machines = this.physics.add.staticGroup()
    // Solo la caldera, el deposito y la valvula llevan etiqueta viva; la
    // prensa y el panel son decorado solido.
    const boiler = this.addMachine(5, 3, 'machine-heater', 'CALDERA')
    const tank = this.addMachine(11, 3, 'machine-tank', 'DEPOSITO')
    this.addMachine(21, 4, 'machine-press', 'PRENSA')
    this.valve = this.addMachine(21, 15, 'machine-valve', 'VALVULA V-01')
    this.addMachine(6, 17, 'machine-panel', 'PANEL HMI')

    // --- Etiquetas de telemetria flotantes -------------------------
    this.tempLabel = this.makeLabel(boiler, '--- C')
    this.pressLabel = this.makeLabel(tank, '--- PSI')
    this.valveLabel = this.makeLabel(this.valve, 'CERRADA')

    // Aura de la valvula: cambia de color con el estado del actuador
    this.valveGlow = this.add
      .rectangle(this.valve.x, this.valve.y, TILE * 2.4, TILE * 2.4, 0xef4444, 0.16)
      .setDepth(0.4)

    // --- Jugador ----------------------------------------------------
    // Arranca junto a la caldera, con la maquinaria ya en cuadro.
    this.player = this.physics.add.sprite(7 * TILE, 8 * TILE, 'hero-down-0')
    this.player.setCollideWorldBounds(true)
    this.player.body.setSize(14, 12).setOffset(3, 15) // pies: colision baja
    this.player.setDepth(10)

    this.physics.add.collider(this.player, this.walls)
    this.physics.add.collider(this.player, this.machines)
    this.physics.world.setBounds(0, 0, worldW, worldH)

    // --- Camara -----------------------------------------------------
    this.cameras.main.setBounds(0, 0, worldW, worldH)
    this.cameras.main.startFollow(this.player, true, 0.12, 0.12)
    this.cameras.main.setZoom(2)
    this.cameras.main.roundPixels = true
    this.cameras.main.setBackgroundColor(0x0b0f14)

    // --- Entrada ----------------------------------------------------
    // El plugin de teclado puede no existir si se desactiva en la config.
    const keyboard = this.input.keyboard
    if (keyboard) {
      this.cursors = keyboard.createCursorKeys()
      const keys = keyboard.addKeys('W,A,S,D,SPACE,E') as PlantKeys
      this.keys = keys

      // El canvas no roba el foco al hacer click en el dashboard, pero
      // sin esto las flechas hacen scroll de la pagina.
      keyboard.addCapture(['UP', 'DOWN', 'LEFT', 'RIGHT', 'SPACE'])

      // Interaccion con la valvula (SPACE / E estando cerca)
      const interact = (): void => {
        if (this.nearValve) this.game.events.emit(TOGGLE_VALVE_EVENT)
      }
      keys.SPACE.on('down', interact)
      keys.E.on('down', interact)
    }

    // Cartel de ayuda contextual, estilo caja de dialogo
    this.hint = this.add
      .text(0, 0, '[ESPACIO] ACCIONAR VALVULA', {
        fontFamily: 'monospace',
        fontSize: '10px',
        color: '#0b0f14',
        backgroundColor: '#facc15',
        padding: { x: 4, y: 2 },
      })
      .setOrigin(0.5, 1)
      .setDepth(20)
      .setVisible(false)

    // Aplica el ultimo dato recibido antes de que la escena existiera
    if (this.telemetry) this.applyTelemetry(this.telemetry)
    this.applyPointerMode(pad.coarse.value)
  }

  /**
   * El cartel de ayuda nombra el control que el jugador tiene delante.
   * Se puede cambiar en caliente: un movil al que se le enchufa un
   * teclado bluetooth pasa a puntero fino sin recargar la pagina.
   */
  applyPointerMode(isCoarse: boolean): void {
    this.coarsePointer = isCoarse
    this.hint?.setText(isCoarse ? 'PULSA ACCIONAR' : '[ESPACIO] ACCIONAR VALVULA')
  }

  private addWall(tx: number, ty: number): StaticSprite {
    const w: StaticSprite = this.walls.create(
      tx * TILE + TILE / 2,
      ty * TILE + TILE / 2,
      'tile-wall',
    )
    w.setDepth(1)
    return w
  }

  private addMachine(tx: number, ty: number, key: string, name: string): StaticSprite {
    const m: StaticSprite = this.machines.create(tx * TILE, ty * TILE, key)
    m.setDepth(2)
    m.refreshBody()
    m.setData('name', name)

    this.add
      .text(m.x, m.y - m.height / 2 - 21, name, {
        fontFamily: 'monospace',
        fontSize: '9px',
        color: '#94a3b8',
      })
      .setOrigin(0.5)
      .setDepth(3)

    return m
  }

  private makeLabel(target: StaticSprite, text: string): Phaser.GameObjects.Text {
    return this.add
      .text(target.x, target.y - target.height / 2 - 3, text, {
        fontFamily: 'monospace',
        fontSize: '11px',
        color: '#38bdf8',
        backgroundColor: '#0b0f14cc',
        padding: { x: 3, y: 1 },
      })
      .setOrigin(0.5)
      .setDepth(4)
  }

  // ---------------------------------------------------------------- //
  // Puente Vue -> Phaser
  // ---------------------------------------------------------------- //
  applyTelemetry(t: TelemetryFrame): void {
    this.telemetry = t
    if (!this.scene.isActive() || !this.tempLabel) return

    const tempAlarm = t.alarms.temperature
    const pressAlarm = t.alarms.pressure

    this.tempLabel.setText(`${Math.round(t.temperature)} C`)
    this.tempLabel.setColor(tempAlarm ? '#ef4444' : '#38bdf8')

    this.pressLabel.setText(`${Math.round(t.pressure)} PSI`)
    this.pressLabel.setColor(pressAlarm ? '#ef4444' : '#38bdf8')

    this.valveLabel.setText(t.valve_open ? 'ABIERTA' : 'CERRADA')
    this.valveLabel.setColor(t.valve_open ? '#22c55e' : '#f59e0b')

    this.valveGlow.setFillStyle(t.valve_open ? 0x22c55e : 0xef4444, 0.16)
    this.valve.setTint(t.valve_open ? 0x9cffc4 : 0xffffff)

    // Sacudida de camara cuando la caldera entra en alarma termica
    if (tempAlarm) this.cameras.main.shake(180, 0.0018)
  }

  // ---------------------------------------------------------------- //
  // Bucle de juego
  // ---------------------------------------------------------------- //
  override update(_time: number, delta: number): void {
    const body = this.player.body
    const c = this.cursors
    const k = this.keys

    // El teclado puede no existir (movil, o plugin desactivado). Entonces
    // solo manda el joystick, y si tampoco lo hay el operario se queda
    // quieto mientras la escena sigue viva.
    const left = c?.left.isDown || k?.A.isDown || false
    const right = c?.right.isDown || k?.D.isDown || false
    const up = c?.up.isDown || k?.W.isDown || false
    const down = c?.down.isDown || k?.S.isDown || false

    // Vector unitario, no velocidad: el joystick es analogico y el
    // teclado no, asi que se resuelven en la misma escala y se escala al
    // final una sola vez.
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

    // Normaliza solo lo que se pasa del circulo unidad, para que la
    // diagonal no corra mas y el joystick conserve sus medios gases.
    const mag = Math.hypot(vx, vy)
    if (mag > 1) {
      vx /= mag
      vy /= mag
    }
    body.setVelocity(vx * WALK_SPEED, vy * WALK_SPEED)

    // Orientacion: gana el eje dominante y, en empate, el horizontal,
    // como en los RPG 2D clasicos.
    const moving = vx !== 0 || vy !== 0
    if (moving) {
      if (Math.abs(vx) >= Math.abs(vy)) this.facing = vx < 0 ? 'left' : 'right'
      else this.facing = vy < 0 ? 'up' : 'down'
    }

    // Animacion de paso por temporizador (2 fotogramas)
    if (moving) {
      this.stepTimer += delta
      if (this.stepTimer > 160) {
        this.stepTimer = 0
        this.frameIndex = this.frameIndex === 0 ? 1 : 0
      }
    } else {
      this.stepTimer = 0
      this.frameIndex = 0
    }
    this.player.setTexture(`hero-${this.facing}-${this.frameIndex}`)

    this.updateValveProximity()
  }

  /** Proximidad a la valvula -> muestra el cartel de accion. */
  private updateValveProximity(): void {
    const dist = Phaser.Math.Distance.Between(
      this.player.x,
      this.player.y,
      this.valve.x,
      this.valve.y,
    )
    this.nearValve = dist < TILE * 2
    // El boton tactil vive en Vue, asi que necesita el estado aqui. Vue
    // ignora la asignacion cuando el valor no cambia, que es casi siempre.
    nearValve.value = this.nearValve
    this.hint.setVisible(this.nearValve)
    if (this.nearValve) {
      this.hint.setPosition(this.player.x, this.player.y - 20)
    }
  }
}

/* ------------------------------------------------------------------ *
 * Ciclo de vida del componente
 * ------------------------------------------------------------------ */
onMounted(() => {
  game = new Phaser.Game({
    type: Phaser.AUTO,
    parent: container.value ?? undefined,
    backgroundColor: '#0b0f14',
    pixelArt: true,
    scale: {
      mode: Phaser.Scale.RESIZE,
      autoCenter: Phaser.Scale.CENTER_BOTH,
    },
    physics: {
      default: 'arcade',
      arcade: { gravity: { x: 0, y: 0 }, debug: false },
    },
    scene: [PlantScene],
  })

  const instance = game

  // La escena no existe hasta que Phaser termina de arrancar: hasta
  // entonces la telemetria recibida se queda esperando en props.
  instance.events.once('ready', () => {
    scene = instance.scene.getScene(SCENE_KEY) as PlantScene | null
    if (scene && props.telemetry) scene.applyTelemetry(props.telemetry)
    scene?.applyPointerMode(pad.coarse.value)
  })

  instance.events.on(TOGGLE_VALVE_EVENT, () => emit('toggle-valve'))
})

watch(
  () => props.telemetry,
  (t) => {
    if (!t) return
    scene ??= (game?.scene.getScene(SCENE_KEY) as PlantScene | null) ?? null
    scene?.applyTelemetry(t)
  },
)

onBeforeUnmount(() => {
  game?.destroy(true)
  game = null
  scene = null
})
</script>

<template>
  <section class="ind-card relative flex h-full flex-col overflow-hidden">
    <!-- Cabecera del visor -->
    <header
      class="flex shrink-0 items-center justify-between border-b border-slate-700/60 bg-panel-700/60 px-4 py-2"
    >
      <div class="flex items-center gap-2">
        <span class="h-2 w-2 animate-pulse rounded-full bg-signal-ok shadow-glow"></span>
        <h2 class="font-mono text-xs uppercase tracking-[0.2em] text-slate-300">
          Planta / Sector A — Vista de Operario
        </h2>
      </div>
      <div
        v-if="!pad.coarse.value"
        class="hidden items-center gap-3 font-mono text-[10px] text-slate-500 sm:flex"
      >
        <span class="rounded border border-slate-600 px-1.5 py-0.5">↑ ↓ ← →</span>
        <span>MOVER</span>
        <span class="rounded border border-slate-600 px-1.5 py-0.5">ESPACIO</span>
        <span>ACCIONAR</span>
      </div>
    </header>

    <!-- Contenedor del canvas de Phaser, con el mando encima -->
    <!-- El suelo de la escena se mide en altura de ventana, no en puntos
           de ruptura de ancho: un movil apaisado es ancho y bajo, y con un
           suelo fijo en pixeles el mando tactil se iba debajo del pliegue.
           El tope en rem evita que en un monitor alto la escena crezca sola. -->
      <div class="relative min-h-[min(30rem,58svh)] flex-1">
      <div ref="container" class="absolute inset-0 bg-panel-900" tabindex="0"></div>

      <TouchPad
        :pad="pad"
        action="Accionar"
        :enabled="nearValve"
        @act="pressAction"
      />
    </div>

    <!-- Barra de estado inferior, estilo caja de dialogo de RPG -->
    <footer
      class="shrink-0 border-t border-slate-700/60 bg-panel-700/60 px-4 py-2 font-mono text-[11px]"
    >
      <span class="text-slate-500">&gt;</span>
      <span v-if="telemetry" class="text-slate-300">
        VALVULA V-01:
        <span :class="telemetry.valve_open ? 'text-signal-ok' : 'text-signal-warn'">
          {{ telemetry.valve_open ? 'ABIERTA' : 'CERRADA' }}
        </span>
        <span class="text-slate-600"> · </span>
        {{
          pad.coarse.value
            ? 'Acercate a la valvula y pulsa ACCIONAR.'
            : 'Acercate a la valvula y pulsa ESPACIO para accionarla.'
        }}
      </span>
      <span v-else class="text-slate-500">Esperando enlace con la planta…</span>
    </footer>
  </section>
</template>
