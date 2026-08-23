/**
 * La cartilla: qué hace cada puesto y qué se espera de él.
 *
 * Es el único sitio del frontend donde vive texto largo, y está aquí por dos
 * motivos. Uno, que las cuatro pantallas lo comparten: el mismo consejo no
 * puede decir una cosa en la sala y otra en el panel. Y dos, que así se
 * puede leer entero de una vez y comprobar que las cuatro cartillas hablan
 * de la misma partida.
 *
 * Regla de estilo: nada de «simplemente» ni de «solo tienes que». Si algo se
 * pudiera hacer solo, no haría falta la cartilla. Cada consejo dice **qué
 * mirar** y **por qué**, nunca «pulsa aquí».
 */

import type { Role } from '../contracts'

export interface Watch {
  /** La etiqueta ISA, o el nombre de la cosa que se mira. */
  tag: string
  /** Por qué merece un ojo. Nunca qué valor tiene: eso lo dice la pantalla. */
  why: string
}

export interface Briefing {
  /** El puesto, en el vocabulario de quien lo ocupa. */
  title: string
  /** Una línea: qué eres en esta mesa. */
  pitch: string
  /** La condición de victoria del puesto. */
  objective: string
  /** Las primeras maniobras, en orden. Tres, no diez. */
  opening: readonly string[]
  /** Lo que hay que tener a la vista todo el turno. */
  watch: readonly Watch[]
  /** Los errores que comete todo el mundo la primera vez. */
  pitfalls: readonly string[]
  /** Lo que se dice por radio. Aprender el vocabulario es media partida. */
  phrases: readonly string[]
}

export const ROLE_GUIDE: Record<Role, Briefing> = {
  process_operator: {
    title: 'Campo',
    pitch: 'Estás delante del equipo. Eres el único que puede tocarlo.',
    objective:
      'Sostener el proceso dentro de sus límites y decir lo que ves. Nadie más ve la ' +
      'planta: si te la callas, para el resto de la mesa no está pasando.',
    opening: [
      'Recorre la nave antes de tocar nada y localiza los cuatro o cinco equipos: ' +
        'cuando algo se tuerza no vas a tener tiempo de buscarlos.',
      'Mira la señalización de retorno de cada mando. Un mando puesto y una ' +
        'señalización que no lo sigue es un actuador agarrotado, no un mando que falla.',
      'Pon el proceso en régimen y déjalo estar. La mitad de las averías de una ' +
        'partida las provoca alguien ajustando lo que ya estaba bien.',
    ],
    watch: [
      {
        tag: 'Alarmas',
        why: 'Llevan su punto y su retardo escritos: sabes por qué saltan y cuándo.',
      },
      { tag: 'Enclavamientos', why: 'Un bloqueo no repone solo. Hay que quitar la causa y rearmar.' },
      {
        tag: 'Palancas de rearme',
        why: 'Actúan al soltar. Sujetarlas rearma una vez y ninguna más.',
      },
    ],
    pitfalls: [
      'Estrangular para salir de una sobrepresión. En gas eso enfría el gas y te lleva ' +
        'a la zona de hidratos; en agua te sube la temperatura de línea.',
      'Reconocer una alarma creyendo que la has resuelto. La alarma es del centro de ' +
        'control; tú tienes que quitar la causa.',
      'Callarte una maniobra. El centro de control ve tu planta con retraso y por un ' +
        'enlace que puede estar roto.',
    ],
    phrases: [
      '«PT-102 en uno coma dos y bajando, voy a arrancar la bomba.»',
      '«El mando entró, la señalización no me sigue: lo tengo agarrotado.»',
      '«Tengo el 86 puesto; no cierro hasta rearmar.»',
    ],
  },

  comms_operator: {
    title: 'Comunicaciones',
    pitch: 'Eres el cable. Sin ti, el centro de control mira una pantalla en blanco.',
    objective:
      'Que el dato del campo llegue al centro de control con su sello de origen, y que ' +
      'cada medidor nuevo del barrio acabe enrutado hasta la cabecera.',
    opening: [
      'Monta el enlace: elige protocolo, pon el tema base y comprueba la lista de ' +
        'puntos que el centro de control espera recibir.',
      'Publica y mira los contadores. Publicadas sin recibidas es una errata en una ' +
        'dirección: nadie te va a avisar, porque no es un error.',
      'Abre la cola de altas. Cada medidor anunciado está publicando a nadie hasta que ' +
        'lo enrutes, y cada cinco minutos entra uno nuevo: no es una lista que se ' +
        'vacíe una vez.',
    ],
    watch: [
      { tag: 'Publicadas / recibidas', why: 'La única forma de ver una dirección mal escrita.' },
      { tag: 'Antigüedad del dato', why: 'El enlace puede seguir «arriba» y entregar datos viejos.' },
      {
        tag: 'Cola de altas',
        why: 'Un usuario que acaba de entrar espera ahí, invisible para la sala. Y llega uno nuevo cada cinco minutos, así que la cola se vuelve a llenar sola.',
      },
    ],
    pitfalls: [
      'Dar el enlace por bueno porque publica. Publicar es que salió, no que llegó.',
      'Usar comodines mentales: «pt_102 y pt-102 son lo mismo». No lo son, y esa errata ' +
        'es el fallo más común de todos.',
      'Dejar medidores anunciados. No es un aviso: es consumo que la cabecera no puede ' +
        'ni descubrir.',
    ],
    phrases: [
      '«Tema base puesto, cincuenta publicadas y cero recibidas: reviso el sufijo.»',
      '«Te acabo de enrutar el NIU cuatro-cuatro-siete-uno; míralo en altas.»',
      '«El dato que ves es mío pero tiene seis segundos: el enlace está atascado.»',
    ],
  },

  control_center: {
    title: 'Centro de control',
    pitch: 'No ves la planta. Ves lo que el enlace ha conseguido traerte, y su calidad.',
    objective:
      'Entender el proceso sin estar delante, mandar cuando haga falta y cuadrar el ' +
      'balance del circuito: encontrar de quién es la pérdida.',
    opening: [
      'Antes de leer un número, lee su calidad y su antigüedad. Un valor «bueno» de ' +
        'hace un minuto es peor que un hueco, porque parece actual.',
      'Resuelve las altas pendientes. Cada medidor sin autorizar es consumo que ' +
        'aparece entero en tus pérdidas.',
      'Anota el índice de pérdidas de los tres servicios al empezar. Sin una línea de ' +
        'partida, ningún número posterior significa nada.',
    ],
    watch: [
      { tag: 'Índice de pérdidas', why: 'Entregado contra medido. Lo que sobra tiene dueño.' },
      { tag: 'Mínimo sostenido', why: 'Un consumo de verdad baja a cero alguna vez. Una fuga, no.' },
      {
        tag: 'Medidores mudos',
        why: 'No son pérdida: son lectura que falta. Confundirlos manda al inspector al sitio equivocado.',
      },
      {
        tag: 'La vaina más gorda',
        why: 'En la vista Valle. El índice dice cuánto se pierde; el mapa, en qué barrio. Sin eso no hay a quién mandar.',
      },
      {
        tag: 'Acuse de mando',
        why: 'Un mando nunca falla en silencio. Si no dice «entregado», no entró.',
      },
    ],
    pitfalls: [
      'Reconocer alarmas en cadena para vaciar la lista. Reconocer es decir «lo he ' +
        'leído»; hacerlo en bloque es decirlo sin leer.',
      'Aflojar un límite en lugar de resolver la causa. Se puede hacer, queda anotado ' +
        'con tu nombre y el resto del turno lo ve.',
      'Culpar a la pérdida antes de mirar quién está mudo. La mitad de los saltos del ' +
        'índice son una antena, no un ladrón.',
    ],
    phrases: [
      '«Tengo PT-102 en calidad obsoleta desde hace ocho segundos, no me fío.»',
      '«El balance de agua se me abrió cuatro puntos sin que subiera la punta.»',
      '«Autorizo el alta del NIU cuatro-cuatro-siete-uno; queda a tu nombre.»',
    ],
  },

  consumer: {
    title: 'Usuario del servicio',
    pitch: 'Vives en el barrio. Abres un grifo y alguien, en otra pantalla, lo nota.',
    objective:
      'Vivir tu día. Encender lo que necesitas cuando lo necesitas — y entender por ' +
      'qué la punta de las seis de la tarde es un problema de otro.',
    opening: [
      'Mira tu registro antes de tocar nada: es el número que el centro de control va ' +
        'a discutir contigo.',
      'Enciende un uso y mira cuánto pesa. La ducha eléctrica se lleva agua y cuatro ' +
        'kilovatios a la vez: es el aparato que hace la punta de un barrio entero.',
      'Fíjate en tu sello de alta. Hasta que el centro de control te autorice, tu ' +
        'medidor publica y nadie lo cuenta.',
    ],
    watch: [
      { tag: 'Registro', why: 'Lo que dice tu medidor. Es lo que se factura, no lo que gastas.' },
      { tag: 'Sello de alta', why: 'Anunciado, pendiente o autorizado. Los tres consumen igual.' },
      { tag: 'Hora del barrio', why: 'A las seis de la tarde enciende todo el mundo. Tú también.' },
    ],
    pitfalls: [
      'Creer que tu casa no importa. Una vivienda sola no mueve el alimentador — por ' +
        'eso no se puede encontrar mirando el alimentador.',
      'Dejar la manguera abierta. Es caudal grande, sostenido y silencioso: exactamente ' +
        'lo que parece una fuga desde la sala.',
      'Pensar que un alta rechazada te corta el agua. No te corta nada. Solo deja de ' +
        'contarte.',
    ],
    phrases: [
      '«Aquí el NIU cuatro-cuatro-siete-uno, no me sube el agua al tercer piso.»',
      '«Llevo el registro en ciento veinte y no he encendido nada raro.»',
      '«¿Ya me dieron de alta o sigo sin enrutar?»',
    ],
  },
}

// ---------------------------------------------------------------------------
// Guiones
// ---------------------------------------------------------------------------

export interface ScenarioBriefing {
  /** El sobre cerrado: lo que se sabe al empezar. Nunca la solución. */
  brief: string
  /** Qué hace cada puesto en este guion concreto. */
  angle: Partial<Record<Role, string>>
}

/**
 * Instrucciones por guion.
 *
 * Deliberadamente **no** dicen qué avería va a caer ni cuándo. Un guion que
 * se anuncia deja de ser un ejercicio: el equipo se sienta a esperar en vez
 * de investigar. Lo que sí dicen es dónde mirar, que es otra cosa.
 */
export const SCENARIO_GUIDE: Record<string, ScenarioBriefing> = {
  'broker-caido': {
    brief:
      'Turno normal en la potabilizadora. En algún momento el enlace va a dejar de ' +
      'ser de fiar, y el centro de control tendrá que darse cuenta por sí mismo: ' +
      'nadie le va a mandar un aviso diciéndolo.',
    angle: {
      process_operator:
        'Sigue operando. Tu planta no se entera de que el enlace se cayó, y tú tampoco ' +
        'lo vas a ver: lo notarás porque dejen de contestarte.',
      comms_operator:
        'Tuyo es el arreglo. Mira los contadores y el estado antes de tocar nada, y di ' +
        'en voz alta cuándo vuelve: el centro no puede distinguir «reparado» de ' +
        '«quieto» sin que se lo digan.',
      control_center:
        'La pregunta no es «¿qué valor tiene?» sino «¿de cuándo es?». Un dato que no ' +
        'se refresca no cambia de color solo.',
      consumer: 'Tú no te enteras de nada de esto, y así es como debe ser. Sigue tu día.',
    },
  },
  'deriva-nocturna': {
    brief:
      'Un transmisor va a empezar a mentir despacio, sin perder calidad y sin ' +
      'saltar ninguna alarma. La única forma de cazarlo es cruzarlo con otra señal ' +
      'que mida algo relacionado.',
    angle: {
      process_operator:
        'Tú tienes dos ojos que el centro no tiene: el equipo y el resto de las ' +
        'lecturas. Si la presión sube y el caudal no la acompaña, una de las dos ' +
        'miente.',
      comms_operator:
        'Aquí el enlace no es el culpable, pero puede parecerlo: mira la antigüedad ' +
        'antes de que alguien te acuse.',
      control_center:
        'Un número marcado como bueno puede ser falso. La calidad dice que llegó bien, ' +
        'no que sea verdad.',
    },
  },
  'madrugada-en-la-erm': {
    brief:
      'La demanda de la red va a caer de golpe y la presión de salida subirá hacia ' +
      'el corte. Mientras tanto, algo del tren de odorización deja de responder a ' +
      'las órdenes.',
    angle: {
      process_operator:
        'Recuerda las dos palancas: la consigna del piloto mueve la presión, y el ' +
        'precalentador es lo único que te deja estrangular sin enfriar el gas.',
      control_center:
        'La concentración de odorante se divide entre el caudal. Con poca demanda ' +
        'sube sola, y eso puede tapar que la tasa no se esté moviendo.',
    },
  },
  'perdidas-en-el-barrio': {
    brief:
      'El índice de pérdidas del circuito lleva meses subiendo. Hay más de una causa ' +
      'y no se parecen: una se ve en el mínimo sostenido, otra en el balance, y una ' +
      'tercera no es una pérdida aunque lo aparente.',
    angle: {
      control_center:
        'Empieza por separar lo que no se mide de lo que no se lee. Después mira el ' +
        'mínimo sostenido de cada acometida: el que no baja nunca no está usando el ' +
        'agua, la está perdiendo.',
      comms_operator:
        'Un medidor mudo se parece mucho a un ladrón desde la sala. Tú eres el único ' +
        'que puede decir si el equipo dejó de publicar o si nunca lo enrutaste.',
      process_operator:
        'Vas a ver salir más de lo que nadie está pidiendo. No es tu planta: es la ' +
        'calle.',
      consumer:
        'Tu casa puede ser una de las que no cuadra sin que tú hayas hecho nada. O ' +
        'puede ser que sí.',
    },
  },
}

// ---------------------------------------------------------------------------
// Consejos al vuelo
// ---------------------------------------------------------------------------

/**
 * El diccionario de emergentes.
 *
 * Cada entrada explica **por qué existe** el mando que la lleva, no lo que
 * hace: lo que hace ya lo dice su rótulo, y repetirlo en un emergente es
 * ruido. Las claves son cortas a propósito, para que en la plantilla se lea
 * `tip="ami.balance"` y no un párrafo.
 */
export const TIPS: Record<string, string> = {
  'ami.balance':
    'Entregado es lo que las acometidas se llevaron de verdad. Medido es la suma de ' +
    'los medidores autorizados. Lo que sobra es pérdida no técnica, y tiene dueño.',
  'ami.baseline':
    'El mínimo sostenido de la última ventana. Un consumo de verdad baja a cero ' +
    'alguna vez; una fuga, no. Es el único número de esta lista que delata una.',
  'ami.silent':
    'El medidor está y la lectura no llega. No es pérdida: es un hueco. Se cuenta ' +
    'aparte porque se arregla con una antena, no con una visita.',
  'ami.unmetered':
    'Todo lo que se entregó y ningún medidor autorizado y vivo contó. Son dos ' +
    'cosas sumadas: acometidas sin alta —que consumen igual, lo que se les negó ' +
    'fue la medida— y medidores que cuentan de menos. Si el desglose de abajo no ' +
    'cubre este número, la diferencia está en alguien que sí tiene alta.',
  'ami.authorize':
    'Autorizar hace que sus lecturas cuenten en el balance. Rechazar no corta nada: ' +
    'deja el mismo consumo sin medir.',
  'mapa.banda':
    'El ancho de cada banda es lo que la planta entregó a ese barrio; el núcleo ' +
    'macizo, lo que se midió. La vaina hueca es la diferencia, y es lo que hay ' +
    'que ir a buscar. Sigue la más gorda.',
  'ami.topic':
    'El tema MQTT propio de este medidor. Bajo él publica su lectura, esté ' +
    'autorizado o no.',
  'enrolment.announced':
    'Publica y no lo escucha nadie. Hasta que lo enrutes, la cabecera no puede ni ' +
    'descubrirlo.',
  'enrolment.route':
    'Enrutar es suscribir la cabecera a su tema. No decide nada sobre el usuario: ' +
    'solo hace que se le oiga.',
  'home.register':
    'Lo que dice tu medidor. Es lo que se factura — no necesariamente lo que gastas.',
  'home.seal':
    'Tu expediente de alta. Los cuatro estados consumen exactamente igual; lo que ' +
    'cambia es quién lo está contando.',
  'home.locked':
    'El consumo de base del predio. No se apaga: es la línea de fondo contra la que ' +
    'se lee un mínimo sostenido.',
  'home.hour':
    'La hora del barrio. Un día entero pasa en diez minutos, y a las seis de la ' +
    'tarde enciende todo el mundo a la vez.',
  'home.dual':
    'Este uso se lleva dos servicios a la vez. Cuando el centro de control ve subir ' +
    'el alimentador y el caudal de agua en el mismo minuto, no son dos casualidades.',
  'premises.factor':
    'Cuántas viviendas equivalentes cuelgan de esta acometida, servicio por servicio. ' +
    'No es el mismo número para los tres: la punta eléctrica de un conjunto coincide ' +
    'mucho más que su punta de agua.',
}
