/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{vue,js,ts,jsx,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      fontFamily: {
        mono: ['JetBrains Mono', 'Fira Code', 'ui-monospace', 'monospace'],
      },
      colors: {
        // Paleta "Dark Mode Industrial"
        panel: {
          900: '#0b0f14',
          800: '#111820',
          700: '#18212b',
          600: '#22303d',
        },
        signal: {
          ok: '#22c55e',
          warn: '#f59e0b',
          alert: '#ef4444',
          data: '#38bdf8',
        },
        // Las tres partes en que se reparte lo que la planta entrega al
        // barrio. Son un juego categorico de tres y estan validadas contra
        // el fondo del panel (#111820) para daltonismo: el peor par
        // adyacente queda en dE 8,1 deutan y 18,2 con vision normal, dentro
        // de la banda de luminosidad del modo oscuro. Cambiar uno de estos
        // tres numeros a ojo rompe eso, asi que si hay que tocarlos se
        // vuelven a validar.
        //
        // El orden de la barra es el orden en que se validaron los pares:
        // medido, sin medir, sin leer. Y ninguno viaja solo — los tres van
        // rotulados, porque un color no dice cual es cual.
        balance: {
          medido: '#2394c4',
          hurtado: '#c93c46',
          mudo: '#ad8412',
        },
        // El mapa del valle. Va MAS oscuro que el panel a proposito: es un
        // hueco en el escritorio, no una tarjeta encima de el, y lo que se
        // dibuja sobre el son las mismas tres tintas del balance. La unica
        // linea con derecho a color propio es el rio, porque orienta el
        // plano — con el puesto no hace falta rosa de los vientos.
        mapa: {
          fondo: '#090d11',
          ladera: '#16202a',
          valle: '#0f1720',
          rio: '#2c5c6b',
          malla: '#1d2731',
          hito: '#e6edf3',
        },
        // El recibo del usuario del servicio. Es la unica pantalla del
        // simulador que NO es una consola: es un papel impreso sobre el
        // escritorio, y su paleta es la de una impresion a dos tintas —
        // cian de registro y carmin para lo que hay que mirar. Que no se
        // parezca a las demas no es un descuido: la asimetria de
        // informacion entre el barrio y la sala de control es el tema del
        // puesto, y aqui se ve antes de leer nada.
        recibo: {
          papel: '#e9e3d6',
          trama: '#dcd4c2',
          sombra: '#b9ae99',
          tinta: '#1b1f24',
          cian: '#0e6e8c',
          carmin: '#a4243b',
        },
      },
      boxShadow: {
        panel: '0 0 0 1px rgba(56,189,248,0.08), 0 8px 24px rgba(0,0,0,0.5)',
        glow: '0 0 12px rgba(34,197,94,0.45)',
        'glow-alert': '0 0 12px rgba(239,68,68,0.55)',
      },
      animation: {
        'pulse-slow': 'pulse 2.5s cubic-bezier(0.4, 0, 0.6, 1) infinite',
        flicker: 'flicker 3s linear infinite',
      },
      keyframes: {
        flicker: {
          '0%, 100%': { opacity: '1' },
          '92%': { opacity: '1' },
          '94%': { opacity: '0.82' },
          '96%': { opacity: '1' },
        },
      },
    },
  },
  plugins: [],
}
