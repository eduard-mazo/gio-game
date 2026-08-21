/**
 * Como esta dispuesta cada planta.
 *
 * Es una tabla, no codigo: el mismo criterio que sigue el motor, donde
 * anadir un dominio es escribir una clase y registrarla. Aqui, anadir un
 * dominio es anadir una entrada. La escena no sabe nada de agua, gas ni
 * electricidad — solo lee esto.
 *
 * Las posiciones no son decorativas. Un equipo esta donde estaria en la
 * planta real y con lo que tiene al lado: la bomba junto al colector de
 * impulsion, el precalentador ANTES del regulador (porque el gas se enfria
 * al expandirse, no despues), el seccionador detras del interruptor. Andar
 * de uno a otro ensena el orden del proceso sin un solo cartel.
 */

import type { Domain } from '../contracts'
import type { ShapeKey } from './plantSprites'

export interface Station {
  /** Identificador estable del puesto dentro de su sala. */
  id: string
  /** Nombre rotulado en la carcasa, como esta pintado en el equipo. */
  name: string
  /** Casilla del centro del equipo. */
  x: number
  y: number
  shape: ShapeKey
  /**
   * Clave del actuador que se opera aqui, tal y como la nombra el motor.
   * Vacia si el equipo solo se mira: no todo lo que hay en una planta se
   * toca, y hacer creer lo contrario seria mentir sobre el oficio.
   */
  actuator?: string
  /** Etiquetas ISA cuyo valor se rotula sobre el equipo. */
  readouts: string[]
  /**
   * Que parte del panel abre este puesto. Solo en comunicaciones y control,
   * donde no se acciona nada in situ: se abre la consola que corresponde.
   */
  section?: string
}

export interface FloorPatch {
  x: number
  y: number
  w: number
  h: number
  tile: 'grate' | 'gravel'
}

export interface PipeRun {
  x: number
  y: number
  /** Longitud en casillas. */
  length: number
  axis: 'h' | 'v'
}

export interface PlantLayout {
  /** Titulo de la nave, para el encabezado del visor. */
  area: string
  /** Ancho y alto del mundo, en casillas. */
  width: number
  height: number
  /** Casilla donde entra el operario al empezar el turno. */
  spawn: [number, number]
  /** Tabiques interiores. El perimetro se dibuja solo. */
  walls: Array<[number, number]>
  floors: FloorPatch[]
  pipes: PipeRun[]
  stations: Station[]
}

/** Tabique vertical con un vano de paso, que es lo que hace navegable la nave. */
function partition(x: number, height: number, gapFrom: number, gapTo: number): Array<[number, number]> {
  const cells: Array<[number, number]> = []
  for (let y = 1; y < height - 1; y++) {
    if (y < gapFrom || y > gapTo) cells.push([x, y])
  }
  return cells
}

const WATER: PlantLayout = {
  area: 'Nave de tratamiento',
  width: 30,
  height: 22,
  spawn: [7, 8],
  walls: partition(15, 22, 9, 11),
  floors: [
    // Pasillo de transito, que ademas marca por donde se cruza el tabique.
    { x: 0, y: 9, w: 30, h: 3, tile: 'grate' },
  ],
  pipes: [
    { x: 2, y: 5, length: 12, axis: 'h' },
    { x: 11, y: 5, length: 4, axis: 'v' },
    { x: 17, y: 14, length: 8, axis: 'h' },
  ],
  stations: [
    {
      actuator: 'pump_run',
      id: 'pump',
      name: 'PMP-01 · Bomba de impulsion',
      readouts: ['PMP-01', 'PT-102', 'PMP-01-86'],
      x: 5,
      y: 4,
      shape: 'pump',
    },
    {
      id: 'tank',
      name: 'TK-01 · Deposito',
      readouts: ['LT-104'],
      x: 11,
      y: 3,
      shape: 'tank',
    },
    {
      actuator: 'valve_position',
      id: 'valve',
      name: 'FCV-101 · Valvula de regulacion',
      readouts: ['FCV-101', 'FT-101'],
      x: 21,
      y: 15,
      shape: 'valve',
    },
    {
      actuator: 'backwash',
      id: 'filter',
      name: 'BW-01 · Filtro',
      readouts: ['BW-01', 'AT-105'],
      x: 21,
      y: 5,
      shape: 'filter',
    },
    {
      id: 'outlet',
      name: 'TT-103 · Linea de salida',
      readouts: ['TT-103'],
      x: 25,
      y: 10,
      shape: 'meter',
    },
    {
      // La salida a la calle. Es el único instrumento de la nave que no
      // mide la planta: mide lo que le pasa al barrio con lo que la planta
      // entrega. Está pegado al cerramiento a propósito — se va a leer
      // cuando alguien llama para decir que no le sube el agua.
      id: 'network',
      name: 'PT-106 · Salida a la red',
      readouts: ['PT-106'],
      x: 27,
      y: 14,
      shape: 'meter',
    },
    {
      id: 'hmi',
      name: 'Panel HMI local',
      readouts: [],
      x: 6,
      y: 17,
      shape: 'panel',
    },
  ],
}

const GAS: PlantLayout = {
  area: 'Estacion de regulacion y medida',
  width: 32,
  height: 20,
  spawn: [4, 10],
  walls: partition(17, 20, 8, 10),
  floors: [
    { x: 0, y: 8, w: 32, h: 3, tile: 'grate' },
    // Patio de valvulas: grava, porque una ERM esta a la intemperie.
    { x: 18, y: 1, w: 13, h: 6, tile: 'gravel' },
  ],
  pipes: [
    { x: 2, y: 10, length: 14, axis: 'h' },
    { x: 18, y: 10, length: 12, axis: 'h' },
  ],
  stations: [
    {
      id: 'inlet',
      name: 'PT-200 · Acometida',
      readouts: ['PT-200'],
      x: 3,
      y: 5,
      shape: 'meter',
    },
    {
      // El precalentador va ANTES del regulador: el gas se enfria al
      // expandirse, y si entra frio se forman hidratos aguas abajo.
      actuator: 'preheat',
      id: 'preheater',
      name: 'TIC-203 · Precalentador',
      readouts: ['TT-203', 'TIC-203'],
      x: 8,
      y: 5,
      shape: 'heater',
    },
    {
      actuator: 'setpoint',
      id: 'regulator',
      name: 'PIC-201 · Regulador',
      readouts: ['PT-201', 'PCV-201', 'PIC-201'],
      x: 13,
      y: 13,
      shape: 'regulator',
    },
    {
      actuator: 'reset_ssv',
      id: 'slamshut',
      name: 'SSV-201 · Valvula de corte',
      readouts: ['SSV-201'],
      x: 21,
      y: 4,
      shape: 'valve',
    },
    {
      actuator: 'odorant_rate',
      id: 'odorizer',
      name: 'FIC-204 · Odorizador',
      readouts: ['AT-204', 'FIC-204'],
      x: 26,
      y: 13,
      shape: 'dosing',
    },
    {
      id: 'metering',
      name: 'FT-202 · Medida',
      readouts: ['FT-202', 'FQ-205'],
      x: 21,
      y: 16,
      shape: 'meter',
    },
  ],
}

const ENERGY: PlantLayout = {
  area: 'Subestacion 110/44/13,2 kV',
  width: 30,
  height: 22,
  spawn: [5, 11],
  walls: partition(14, 22, 10, 12),
  floors: [
    { x: 0, y: 10, w: 30, h: 3, tile: 'grate' },
    // Parque de intemperie: todo lo de alta tension vive sobre grava.
    { x: 15, y: 1, w: 14, h: 9, tile: 'gravel' },
  ],
  pipes: [],
  stations: [
    {
      // El transformador de tres devanados: una entrada de 110 y dos
      // salidas. Se anda alrededor de el porque de el cuelga todo lo demas.
      id: 'transformer',
      name: 'TR-01 · Transformador 110/44/13,2 kV',
      readouts: ['TT-305', 'PT-303', 'QT-304'],
      x: 22,
      y: 4,
      shape: 'transformer',
    },
    {
      actuator: 'tap',
      id: 'tapchanger',
      name: 'TC-306 · Cambiador de tap',
      readouts: ['TC-306', 'VT-401'],
      x: 22,
      y: 8,
      shape: 'switchgear',
    },
    {
      actuator: 'breaker',
      id: 'breaker',
      name: 'CB-301 · Interruptor de linea 110 kV',
      readouts: ['CB-301', 'CT-302', 'VT-301'],
      x: 17,
      y: 15,
      shape: 'breaker',
    },
    {
      // El seccionador va detras del interruptor por una razon que se paga
      // cara: solo se maniobra sin carga, y el enclavamiento lo impide.
      actuator: 'disconnector',
      id: 'disconnector',
      name: 'DS-301 · Seccionador de linea 110 kV',
      readouts: ['DS-301', 'DS-301-I'],
      x: 22,
      y: 15,
      shape: 'switchgear',
    },
    {
      // Celda de 44 kV: la salida gorda, y la unica palanca que descarga de
      // verdad el transformador.
      actuator: 'feeder_44',
      id: 'feeder44',
      name: 'CB-401 · Celda de salida 44 kV',
      readouts: ['CB-401', 'VT-401', 'CT-402', 'PT-403'],
      x: 26,
      y: 12,
      shape: 'breaker',
    },
    {
      // Celda de 13,2 kV: la que lleva la 51 y, por tanto, la que dispara.
      actuator: 'feeder_13',
      id: 'feeder13',
      name: 'CB-131 · Celda de salida 13,2 kV',
      readouts: ['CB-131', 'VT-131', 'CT-132', 'PT-133'],
      x: 26,
      y: 18,
      shape: 'breaker',
    },
    {
      actuator: 'reset_lockout',
      id: 'lockout',
      name: 'CB-131-86 · Rele de bloqueo',
      readouts: ['CB-131-86'],
      x: 6,
      y: 5,
      shape: 'panel',
    },
    {
      id: 'controlroom',
      name: 'Sala de mando',
      readouts: ['VT-301'],
      x: 6,
      y: 17,
      shape: 'panel',
    },
  ],
}

export const PLANT_LAYOUTS: Record<Domain, PlantLayout> = {
  water: WATER,
  gas: GAS,
  energy: ENERGY,
}

/* ------------------------------------------------------------------ *
 * Las otras dos salas
 *
 * Aqui no se acciona nada in situ: cada puesto abre la consola que le
 * corresponde, y esa consola es literalmente el trozo del panel de
 * siempre. Lo que aporta recorrerla es la separacion fisica —el armario
 * de protocolo no esta al lado del regletero, y el anunciador de alarmas
 * no esta encima del puesto de mando— porque en las salas de verdad
 * tampoco lo estan, y esa distancia es la que ordena el trabajo.
 * ------------------------------------------------------------------ */

export const COMMS_LAYOUT: PlantLayout = {
  area: 'Sala de comunicaciones',
  width: 24,
  height: 16,
  spawn: [8, 8],
  // Sin tabiques: una sala de equipos son filas de armarios, y lo que
  // estorba el paso son los propios armarios. El tabique con vano lo copie
  // de la nave sin pensarlo, y alli existe por una razon —separar zonas de
  // proceso— que aqui no se da.
  walls: [],
  // Pasillo frio y pasillo caliente, que es la separacion que si es real.
  floors: [{ x: 0, y: 6, w: 24, h: 4, tile: 'grate' }],
  pipes: [],
  stations: [
    {
      id: 'protocol',
      section: 'protocol',
      name: 'GW-01 · Convertidor de protocolo',
      readouts: [],
      x: 5,
      y: 3,
      shape: 'rack',
    },
    {
      id: 'settings',
      section: 'settings',
      name: 'CFG-01 · Puesto de configuracion',
      readouts: [],
      x: 9,
      y: 12,
      shape: 'console',
    },
    {
      // El regletero es donde cada senal se lleva a su borna. En un
      // armario de verdad es exactamente esto: una fila de terminales con
      // una etiqueta al lado, y equivocarse de borna no avisa.
      id: 'bindings',
      section: 'bindings',
      name: 'XT-01 · Regletero de senales',
      readouts: [],
      x: 17,
      y: 3,
      shape: 'frame',
    },
    {
      id: 'expected',
      section: 'expected',
      name: 'DOC · Documentacion del centro',
      readouts: [],
      x: 21,
      y: 12,
      shape: 'desk',
    },
    {
      id: 'link',
      section: 'link',
      name: 'SW-01 · Enlace y contadores',
      readouts: [],
      x: 16,
      y: 12,
      shape: 'switchgear',
    },
    {
      id: 'monitor',
      section: 'monitor',
      name: 'MON-01 · Monitor de tramas',
      readouts: [],
      x: 5,
      y: 12,
      shape: 'console',
    },
  ],
}

export const CONTROL_LAYOUT: PlantLayout = {
  area: 'Sala de control',
  width: 24,
  height: 16,
  spawn: [12, 9],
  walls: [],
  // Tarima de consolas frente al sinoptico, que es como se monta una sala
  // de control: todo el mundo mira a la misma pared.
  floors: [{ x: 4, y: 8, w: 16, h: 5, tile: 'grate' }],
  pipes: [],
  stations: [
    {
      id: 'mimic',
      section: 'mimic',
      name: 'MIM-01 · Panel sinoptico',
      readouts: [],
      x: 12,
      y: 3,
      shape: 'mimic',
    },
    {
      id: 'alarms',
      section: 'alarms',
      name: 'ANN-01 · Anunciador de alarmas',
      readouts: [],
      x: 5,
      y: 3,
      shape: 'annunciator',
    },
    {
      id: 'trends',
      section: 'trends',
      name: 'TRD-01 · Consola de tendencias',
      readouts: [],
      x: 7,
      y: 11,
      shape: 'console',
    },
    {
      id: 'commands',
      section: 'commands',
      name: 'SUP-01 · Puesto de mando',
      readouts: [],
      x: 12,
      y: 11,
      shape: 'desk',
    },
    {
      id: 'events',
      section: 'events',
      name: 'LOG-01 · Registro de sucesos',
      readouts: [],
      x: 17,
      y: 11,
      shape: 'console',
    },
    {
      // Aparte de la tarima y contra la pared, como el armario que es. Todo
      // lo demas de la sala mira al proceso de ahora; esto mira al de antes,
      // y tener que levantarse para consultarlo es una diferencia que la
      // disposicion puede ensenar y una pestana no.
      id: 'gio',
      section: 'gio',
      name: 'GIO-01 · Informacion operativa',
      readouts: [],
      x: 21,
      y: 6,
      shape: 'archive',
    },
  ],
}

/**
 * Estado visible de un puesto.
 *
 * Nunca va solo en el color: tine el aura y ademas el rotulo, porque un
 * estado que solo se distingue por el tono desaparece para quien no
 * distingue ese tono, y en una sala de control eso es media plantilla.
 */
export type Tone = 'idle' | 'ok' | 'warn' | 'alarm'
