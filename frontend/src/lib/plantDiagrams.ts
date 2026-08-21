/**
 * El sinóptico de cada proceso: un P&ID vivo.
 *
 * Es una tabla, como `plantLayouts.ts`, y por la misma razón: añadir un
 * dominio no debe obligar a escribir SVG a mano. Aquí se declara la
 * topología —qué equipo hay, por dónde va la línea, qué instrumento mide
 * qué— y el componente la dibuja.
 *
 * Es un dibujo distinto del de la nave, no una vista de lo mismo. La nave
 * es planta: dónde está cada cosa y cuánto se tarda en llegar. Esto es
 * esquema: en qué orden atraviesa el producto el proceso. Un P&ID no
 * respeta distancias y no debe hacerlo — se lee de izquierda a derecha
 * siguiendo el flujo, y esa secuencia es la información.
 *
 * Las etiquetas ISA son las mismas en los tres sitios (modelo, nave y
 * esquema), y `layout_test.py` lo comprueba: un instrumento rotulado con
 * una etiqueta que el modelo no tiene sale dibujado y sin lectura, que es
 * el fallo que más tarda en notarse.
 *
 * Reglas de trazado que este fichero respeta y conviene no romper:
 *
 *   1. Ninguna toma de instrumento cruza por encima de un equipo. Si el
 *      globo no cabe cerca de su punto de medida, se mueve el globo, no
 *      se estira la toma por encima del depósito.
 *   2. El rótulo de un equipo va del lado por el que no le sale la toma
 *      (`labelAt`). Un rótulo tachado por una línea de puntos no es un
 *      rótulo.
 *   3. Las líneas terminan en el borde del símbolo, nunca dentro. Una
 *      punta de flecha metida bajo un cuadro se lee como un símbolo raro.
 */

import type { Domain } from '../contracts'
import type { LevelKey } from './diagramReadings'

/**
 * Símbolos disponibles.
 *
 * Los seis primeros son de proceso (ISO 10628); los cinco últimos, de
 * esquema unifilar eléctrico. Una subestación no se dibuja con un P&ID
 * —no hay fluido— y fingir que sí sería enseñar mal el oficio.
 */
export type NodeKind =
  | 'pump'
  | 'valve'
  | 'filter'
  | 'tank'
  | 'heater'
  | 'regulator'
  | 'dosing'
  | 'meter'
  | 'terminal'
  | 'busbar'
  | 'disconnector'
  | 'breaker'
  | 'transformer'
  /** Transformador de tres devanados: una entrada y dos salidas. */
  | 'transformer3'
  /** Transformador de intensidad: el toroide del que cuelga la lectura. */
  | 'ct'
  /** Llegada de la red. Es de donde viene la energia, no un equipo. */
  | 'source'
  | 'load'

export interface DiagramNode {
  id: string
  kind: NodeKind
  /** Centro del símbolo, en coordenadas del dibujo. */
  x: number
  y: number
  /** Rótulo del equipo, como está pintado en la carcasa. */
  label?: string
  /** De qué lado del símbolo se rotula. Por defecto, debajo. */
  labelAt?: 'above' | 'below'
  /**
   * Señal digital que vale 1 cuando el equipo está en servicio.
   *
   * Rellena el símbolo. Es la convención de toda la vida —lleno es cerrado
   * o en marcha, hueco es abierto o parado— y tiene la ventaja de que
   * sobrevive a una fotocopia en blanco y negro, que es la prueba de fuego
   * de un plano. Encima de eso, y solo encima, va el piloto de estado.
   */
  state?: string
  /**
   * Señal digital que vale 1 cuando el equipo **ha actuado**.
   *
   * Distinta de `state` a propósito: una bomba parada es una situación de
   * operación normal, pero una válvula de seguridad cerrada no lo es. Esto
   * marca lo segundo, y es de lo poco que se pinta en rojo.
   */
  trip?: string
  /**
   * Cómo se llama cada estado en la carcasa de ESTE equipo.
   *
   * Un seccionador no está «en marcha», está cerrado; una bomba no está
   * «cerrada», está parada. El piloto dice la palabra del oficio o no
   * dice nada útil.
   */
  on?: string
  off?: string
  /**
   * Etiqueta analógica que da el llenado del símbolo, de 0 a 100 %.
   *
   * Solo para depósitos: el nivel se ve en el dibujo, que es donde se
   * mira cuando se decide si arrancar la bomba. La regleta del LT dice lo
   * mismo con precisión; esto lo dice de un vistazo.
   */
  fill?: string
  /** Solo barras: dónde se derivan las salidas, para marcar el nudo. */
  taps?: number[]
  /** Solo barras: media longitud del trazo, a cada lado del centro. */
  span?: number
  /**
   * Nivel de tensión al que pertenece el símbolo, en el unifilar.
   *
   * Da el color, y el color hace un trabajo que en un plano eléctrico no
   * hace ningún otro elemento: decir qué está unido a qué sin seguir la
   * línea con el dedo.
   */
  level?: LevelKey
  /**
   * Señal digital de enclavamiento que se señaliza junto al símbolo.
   *
   * No es lo mismo que `trip`: un seccionador enclavado no ha actuado, es
   * que no se le deja actuar. Sale como una banderita al lado, no tiñendo
   * el símbolo.
   */
  interlock?: string
  /** Rótulo de esa banderita cuando vale 1: lo que impide maniobrar. */
  interlockWord?: string
  /** Y cuando vale 0: lo que se puede hacer porque no lo impide nada. */
  interlockFree?: string
  /** Una frase de por qué existe ese enclavamiento, para el emergente. */
  interlockHint?: string
}

export interface DiagramLine {
  /** Recorrido ortogonal: solo tramos horizontales y verticales. */
  points: Array<[number, number]>
  /** Punta de flecha al final, para dar el sentido del flujo. */
  arrow?: boolean
  /**
   * Traza fina y discontinua. En un P&ID una línea así es **señal**, no
   * producto: una toma de instrumento, no una tubería.
   */
  signal?: boolean
  /** Nivel de tensión del tramo, en el unifilar. */
  level?: LevelKey
}

export interface DiagramInstrument {
  /** Etiqueta ISA. Es la clave contra el modelo. */
  tag: string
  /** Centro del globo. */
  x: number
  y: number
  /** Punto de la línea de proceso del que sale la toma. */
  anchor?: [number, number]
  /** Por qué lado sale la caja de lectura. */
  align?: 'left' | 'right'
  /**
   * Qué significa un 1 en una señal digital.
   *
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
 * Una barra del unifilar.
 *
 * Es el único elemento que no es un equipo: es el sitio donde se juntan
 * todas las celdas de una tensión. Por eso lleva su propia lectura de
 * tensión rotulada al extremo, como en el plano de una sala de despacho:
 * la tensión no es de un aparato, es de la barra.
 */
export interface DiagramBusbar {
  id: string
  level: LevelKey
  y: number
  x1: number
  x2: number
  label: string
  /**
   * Por qué extremo se rotula la barra.
   *
   * Por el que no le baje nada encima: un nombre de barra tachado por la
   * bajada de un transformador no es un nombre, es una mancha.
   */
  labelAt?: 'left' | 'right'
  /** Etiqueta de la tensión de esa barra. */
  meter?: string
  /** Abscisas donde se derivan las celdas, para marcar el nudo. */
  taps?: number[]
}

/**
 * La columna de lecturas de una celda.
 *
 * En un unifilar de sala de control las lecturas no van en globos: van en
 * una columna al lado de su celda, en el mismo orden en todas. Puesto así,
 * comparar dos salidas es leer dos columnas, no buscar dos globos.
 */
export interface DiagramPanel {
  id: string
  /** Nombre de la celda, como está rotulada en el frente. */
  title: string
  level: LevelKey
  /** Esquina superior izquierda de la columna. */
  x: number
  y: number
  /** Etiquetas apiladas, en el orden en que se leen. */
  tags: string[]
}

/** El cajetín: lo que está escrito en la placa de características. */
export interface DiagramPlate {
  x: number
  y: number
  lines: string[]
}

export interface ProcessDiagram {
  /** Lo que va escrito en el cajetín del plano. */
  title: string
  width: number
  height: number
  nodes: DiagramNode[]
  lines: DiagramLine[]
  instruments: DiagramInstrument[]
  /**
   * Los tres campos del unifilar. Vacíos en un P&ID, que no tiene barras
   * ni celdas: un dibujo no se convierte en el otro por rellenarlos.
   */
  busbars?: DiagramBusbar[]
  panels?: DiagramPanel[]
  plate?: DiagramPlate
}

/* ------------------------------------------------------------------ *
 * La retícula
 * ------------------------------------------------------------------ *
 *
 * Los tres planos comparten lienzo y las mismas tres bandas: instrumentos
 * arriba, proceso en medio, instrumentos abajo. No es maquetación: es lo
 * que permite mirar dos dominios seguidos sin recolocar el ojo.
 *
 * Cada instrumento ocupa 120 px —globo de 32, caja de 88 y aire— así que
 * caben cinco por banda. La caja creció de 76 a 88 cuando se vio que
 * «3120» y «m³/h» se pisaban: una unidad montada sobre su número no es un
 * detalle estético, es una lectura que hay que descifrar.
 */
const W = 1040
const H = 330
const LINE = 150
const TOP = 52
const BOTTOM = 270

/* ------------------------------------------------------------------ *
 * Agua — potabilizadora
 * ------------------------------------------------------------------ */

const WATER: ProcessDiagram = {
  title: 'P&ID · Potabilizadora',
  width: W,
  height: H,
  nodes: [
    { id: 'feed', kind: 'terminal', x: 40, y: LINE, label: 'AGUA BRUTA' },
    {
      id: 'pump',
      kind: 'pump',
      x: 170,
      y: LINE,
      label: 'PMP-01',
      state: 'PMP-01',
      on: 'EN MARCHA',
      off: 'PARADA',
      // El 86 cuelga por debajo: el rótulo se va arriba para no cruzarse
      // con su toma.
      labelAt: 'above',
    },
    { id: 'valve', kind: 'valve', x: 330, y: LINE, label: 'FCV-101', labelAt: 'above' },
    // El lavado entra al filtro por abajo, así que el rótulo va arriba.
    { id: 'filter', kind: 'filter', x: 490, y: LINE, label: 'FILTRO', labelAt: 'above' },
    { id: 'tank', kind: 'tank', x: 700, y: 140, label: 'DEPOSITO', fill: 'LT-104' },
    { id: 'out', kind: 'terminal', x: 990, y: LINE, label: 'RED' },
    // El lavado sale del propio depósito y entra al filtro por abajo, en
    // sentido contrario al servicio. Dibujarlo aparte es lo que hace ver
    // por qué lavar cuesta nivel: el agua de lavado sale del que se acaba
    // de llenar.
    {
      id: 'backwash',
      kind: 'valve',
      x: 620,
      y: 262,
      label: 'BW-01',
      state: 'BW-01',
      on: 'LAVANDO',
      off: 'CERRADA',
      labelAt: 'above',
    },
  ],
  lines: [
    { points: [[62, LINE], [152, LINE]], arrow: true },
    { points: [[188, LINE], [313, LINE]], arrow: true },
    { points: [[347, LINE], [462, LINE]], arrow: true },
    { points: [[518, LINE], [662, LINE]], arrow: true },
    { points: [[738, LINE], [968, LINE]], arrow: true },
    // Retorno de lavado: del fondo del depósito al fondo del filtro. El
    // ramal sube por dentro de la huella del filtro (462–518) para que se
    // vea que entra por abajo y no por un lado.
    { points: [[700, 186], [700, 262], [638, 262]], arrow: true },
    { points: [[602, 262], [478, 262], [478, 172]], arrow: true },
  ],
  instruments: [
    // Aguas abajo de la bomba, con el globo apartado del rótulo: la toma
    // pasaba justo por encima de «PMP-01 EN MARCHA».
    { tag: 'PT-102', x: 230, y: TOP, anchor: [230, LINE] },
    { tag: 'FT-101', x: 400, y: TOP, anchor: [400, LINE] },
    { tag: 'TT-103', x: 560, y: TOP, anchor: [560, LINE] },
    // La turbidez se mide en el agua tratada, a la salida del depósito.
    // Estaba con la toma aguas arriba y el globo aguas abajo, con la línea
    // de puntos cruzando el depósito por encima: se leía al revés.
    { tag: 'AT-105', x: 860, y: TOP, anchor: [860, LINE] },
    {
      tag: 'PMP-01-86',
      x: 160,
      y: BOTTOM,
      anchor: [170, 168],
      sense: 'trip',
      on: 'BLOQUEO',
      off: 'LIBRE',
    },
    { tag: 'FCV-101', x: 330, y: BOTTOM, anchor: [330, 176] },
    // El nivel sale por el fondo del depósito, por debajo de la línea de
    // servicio: así la toma no cruza la tubería de salida.
    { tag: 'LT-104', x: 880, y: BOTTOM, anchor: [738, 178], align: 'left' },
    // La presión de red se toma DESPUÉS del último tramo, ya en la calle.
    // Es la única lectura del plano que no habla de la planta: habla de lo
    // que el barrio recibe, y por eso cuelga del terminal «RED».
    { tag: 'PT-106', x: 960, y: BOTTOM, anchor: [960, LINE] },
  ],
}

/* ------------------------------------------------------------------ *
 * Gas — estación de regulación y medida
 * ------------------------------------------------------------------ */

const GAS: ProcessDiagram = {
  title: 'P&ID · Estacion de regulacion y medida',
  width: W,
  height: H,
  nodes: [
    { id: 'inlet', kind: 'terminal', x: 40, y: LINE, label: 'TRANSPORTE' },
    // El corte va ANTES del regulador: una válvula de seguridad corta la
    // alimentación, no la salida. Por eso al dispararse el caudal se va a
    // cero aunque el regulador siga abierto, y por eso rearmarla sin bajar
    // la consigna la vuelve a disparar.
    {
      id: 'ssv',
      kind: 'valve',
      x: 160,
      y: LINE,
      label: 'SSV-201',
      trip: 'SSV-201',
      on: 'DISPARADA',
      off: 'EN SERVICIO',
    },
    // El precalentador, ANTES del regulador. El gas se enfría al
    // expandirse, no después: calentarlo aguas abajo llegaría tarde.
    { id: 'heater', kind: 'heater', x: 300, y: LINE, label: 'TIC-203' },
    { id: 'regulator', kind: 'regulator', x: 470, y: LINE, label: 'PCV-201', labelAt: 'above' },
    { id: 'meter', kind: 'meter', x: 640, y: LINE, label: 'FT-202', labelAt: 'above' },
    { id: 'outlet', kind: 'terminal', x: 990, y: LINE, label: 'DISTRIBUCION' },
    // La odorización se inyecta después de medir: se factura gas, no
    // odorante. El rótulo lo pone su propio globo.
    { id: 'dosing', kind: 'dosing', x: 800, y: 212 },
  ],
  lines: [
    { points: [[62, LINE], [142, LINE]], arrow: true },
    { points: [[178, LINE], [272, LINE]], arrow: true },
    { points: [[328, LINE], [452, LINE]], arrow: true },
    { points: [[488, LINE], [612, LINE]], arrow: true },
    { points: [[668, LINE], [968, LINE]], arrow: true },
    { points: [[800, 194], [800, LINE]], arrow: true },
  ],
  instruments: [
    { tag: 'PT-200', x: 100, y: TOP, anchor: [100, LINE] },
    { tag: 'TT-203', x: 380, y: TOP, anchor: [380, LINE] },
    { tag: 'PT-201', x: 540, y: TOP, anchor: [540, LINE] },
    { tag: 'FQ-205', x: 700, y: TOP, anchor: [700, LINE] },
    { tag: 'AT-204', x: 950, y: TOP, anchor: [880, LINE], align: 'left' },
    // La toma sale del costado del precalentador, no de su vertical: así
    // baja limpia hasta el globo sin pasar por el rótulo de la SSV.
    { tag: 'TIC-203', x: 160, y: BOTTOM, anchor: [274, LINE] },
    // Regulador y consigna apuntan al mismo equipo: uno es la carrera de la
    // válvula, el otro lo que se le ha pedido. Que sean dos globos y no uno
    // es la diferencia entre lo que se manda y lo que hace.
    { tag: 'PCV-201', x: 400, y: BOTTOM, anchor: [470, 168] },
    { tag: 'PIC-201', x: 570, y: BOTTOM, anchor: [470, 172] },
    { tag: 'FT-202', x: 740, y: BOTTOM, anchor: [640, 176] },
    { tag: 'FIC-204', x: 980, y: BOTTOM, anchor: [800, 228], align: 'left' },
  ],
}

/* ------------------------------------------------------------------ *
 * Energía — subestación de transformación 110/44/13,2 kV
 * ------------------------------------------------------------------ *
 *
 * Esto NO es un P&ID: es un esquema unifilar, y se dibuja como se dibuja
 * uno de verdad en una sala de despacho.
 *
 * Se lee **de arriba abajo**, no de izquierda a derecha, porque de arriba
 * abajo es como baja la tensión: la línea de 110 entra por la celda de
 * arriba, la barra de 110 la reparte, el transformador la parte en dos y
 * cada mitad cae a su barra y sale por su celda. Un P&ID se lee siguiendo
 * el fluido; un unifilar, siguiendo el escalón de tensión.
 *
 * Y cada tensión lleva su color —110 gris, 44 morado, 13,2 azul—, que es la
 * convención de las salas de despacho y hace un trabajo que ningún otro
 * elemento hace: decir qué está unido a qué sin seguir la línea con el
 * dedo. Son tintes de bajo croma a propósito: el color saturado sigue
 * siendo de las alarmas.
 *
 * El lienzo es más alto que el de los dos P&ID (620 frente a 330) porque
 * hay tres niveles de tensión que apilar. No comparte con ellos la retícula
 * de tres bandas y no debe: son dos idiomas.
 */

const EW = 1040
const EH = 620

/** Las tres alturas: barra de 110, barras de salida y remate de las celdas. */
const HV = 210
const MV = 430
const FEEDER_END = 556

const ENERGY: ProcessDiagram = {
  title: 'Esquema unifilar · S/E 110/44/13,2 kV',
  width: EW,
  height: EH,
  plate: {
    x: 764,
    y: 44,
    lines: [
      'TR-01 · 40 MVA',
      '110 / 44 / 13,2 kV',
      'Tres devanados · un cambiador de tap',
      'OLTC ±8 taps · 1,25 %/tap',
    ],
  },
  busbars: [
    {
      id: 'bus110',
      level: 'hv',
      y: HV,
      x1: 150,
      x2: 900,
      label: 'BARRA 110 kV',
      labelAt: 'right',
      meter: 'VT-301',
      taps: [250, 560],
    },
    {
      id: 'bus44',
      level: 'mv',
      y: MV,
      x1: 130,
      x2: 500,
      label: 'BARRA 44 kV',
      labelAt: 'right',
      meter: 'VT-401',
      taps: [250, 330],
    },
    {
      id: 'bus13',
      level: 'lv',
      y: MV,
      x1: 620,
      x2: 980,
      label: 'BARRA 13,2 kV',
      labelAt: 'left',
      meter: 'VT-131',
      taps: [700, 940],
    },
  ],
  nodes: [
    // --- Celda de línea de 110 kV -------------------------------------
    { id: 'grid', kind: 'source', x: 250, y: 62, label: 'LINEA 110 kV · RED', level: 'hv' },
    {
      // El seccionador va ANTES del interruptor visto desde la línea, y esa
      // es la razón de que solo se maniobre sin carga: lo que corta la
      // corriente es el interruptor, no él.
      id: 'ds301',
      kind: 'disconnector',
      x: 250,
      y: 108,
      label: 'DS-301',
      level: 'hv',
      state: 'DS-301',
      on: 'CERRADO',
      off: 'ABIERTO',
      interlock: 'DS-301-I',
      interlockWord: 'ENCLAVADO',
      interlockFree: 'LIBRE',
      interlockHint:
        'DS-301-I · Enclavamiento del seccionador. LIBRE es que puede maniobrarse: ' +
        'no hay corriente que cortar. Se pone en ENCLAVADO en cuanto pasa corriente ' +
        'con el interruptor cerrado, y entonces la orden de abrir no se obedece.',
    },
    {
      id: 'cb301',
      kind: 'breaker',
      x: 250,
      y: 158,
      label: 'CB-301',
      level: 'hv',
      state: 'CB-301',
      on: 'CERRADO',
      off: 'ABIERTO',
    },
    { id: 'ct302', kind: 'ct', x: 250, y: 190, label: 'CT-302', level: 'hv' },

    // --- Transformador de tres devanados -------------------------------
    {
      id: 'tr01',
      kind: 'transformer3',
      x: 560,
      y: 320,
      label: 'TR-01 · TC-306',
      level: 'hv',
    },

    // --- Celda de salida de 44 kV --------------------------------------
    {
      id: 'cb401',
      kind: 'breaker',
      x: 250,
      y: 478,
      label: 'CB-401',
      level: 'mv',
      state: 'CB-401',
      on: 'CERRADO',
      off: 'ABIERTO',
    },
    { id: 'ct402', kind: 'ct', x: 250, y: 516, label: 'CT-402', level: 'mv' },
    { id: 'out44', kind: 'load', x: 250, y: FEEDER_END, label: 'SALIDA 44 kV', level: 'mv' },

    // --- Celda de salida de 13,2 kV ------------------------------------
    {
      // La que lleva la 51 y, por tanto, la que dispara. El 86 cuelga de
      // ella: enclava esta salida, no la línea.
      id: 'cb131',
      kind: 'breaker',
      x: 700,
      y: 478,
      label: 'CB-131',
      level: 'lv',
      state: 'CB-131',
      on: 'CERRADO',
      off: 'ABIERTO',
      interlock: 'CB-131-86',
      interlockWord: 'BLOQUEO',
      interlockFree: 'LIBRE',
      interlockHint:
        'CB-131-86 · Relé de bloqueo de la 51. LIBRE es que el interruptor cerrará ' +
        'si se le manda. Tras un disparo pasa a BLOQUEO y no cierra ni con la orden ' +
        'puesta: hay que rearmar con CB-131-R, pulsando y soltando.',
    },
    { id: 'ct132', kind: 'ct', x: 700, y: 516, label: 'CT-132', level: 'lv' },
    { id: 'out13', kind: 'load', x: 700, y: FEEDER_END, label: 'SALIDA 13,2 kV', level: 'lv' },
  ],
  lines: [
    // Celda de línea: de la red a la barra de 110.
    { points: [[250, 78], [250, 92]], level: 'hv' },
    { points: [[250, 124], [250, 145]], level: 'hv' },
    { points: [[250, 171], [250, HV]], level: 'hv' },
    // Bajada del transformador desde la barra de 110.
    { points: [[560, HV], [560, 276]], level: 'hv' },
    // Secundario de 44: baja del devanado izquierdo y entra a su barra.
    { points: [[536, 366], [536, 396], [330, 396], [330, MV]], level: 'mv' },
    // Secundario de 13,2: por el otro lado, sin cruzar la barra de 44.
    { points: [[584, 366], [584, 396], [940, 396], [940, MV]], level: 'lv' },
    // Celdas de salida.
    { points: [[250, MV], [250, 465]], level: 'mv' },
    { points: [[250, 491], [250, FEEDER_END - 14]], level: 'mv' },
    { points: [[700, MV], [700, 465]], level: 'lv' },
    { points: [[700, 491], [700, FEEDER_END - 14]], level: 'lv' },
  ],
  // En el unifilar no hay globos ISA: las lecturas van en la columna de su
  // celda, que es como se leen en una sala de despacho.
  instruments: [],
  panels: [
    {
      id: 'linea',
      title: 'CELDA DE LINEA 110 kV',
      level: 'hv',
      x: 330,
      y: 62,
      tags: ['CT-302', 'PT-303', 'QT-304'],
    },
    {
      id: 'trafo',
      title: 'TRANSFORMADOR TR-01',
      level: 'hv',
      x: 660,
      y: 250,
      tags: ['TT-305', 'TC-306'],
    },
    {
      id: 'salida44',
      title: 'SALIDA 44 kV',
      level: 'mv',
      x: 330,
      y: 466,
      tags: ['CT-402', 'PT-403'],
    },
    {
      id: 'salida13',
      title: 'SALIDA 13,2 kV',
      level: 'lv',
      x: 820,
      y: 466,
      tags: ['CT-132', 'PT-133'],
    },
  ],
}

export const PROCESS_DIAGRAMS: Record<Domain, ProcessDiagram> = {
  water: WATER,
  gas: GAS,
  energy: ENERGY,
}
