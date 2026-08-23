/**
 * Puntero grueso: hay dedo, no ratón.
 *
 * Es la señal honesta para decidir si hacen falta mandos táctiles y si los
 * blancos tienen que engordar. El ancho de la pantalla no lo es: una tableta
 * con ratón no necesita joystick y un móvil apaisado sí, midan lo que midan.
 *
 * Se sigue escuchando después de la primera lectura porque un teclado
 * bluetooth cambia el modo sin recargar la página, y entonces los carteles
 * de ayuda tienen que dejar de decir «pulsa» y volver a decir «ESPACIO».
 */
import { onBeforeUnmount, onMounted, ref, type Ref } from 'vue'

export function useCoarsePointer(onChange?: (coarse: boolean) => void): Ref<boolean> {
  const coarse = ref(false)
  let query: MediaQueryList | null = null

  function sync(): void {
    coarse.value = query?.matches ?? false
    onChange?.(coarse.value)
  }

  onMounted(() => {
    query = window.matchMedia('(pointer: coarse)')
    query.addEventListener('change', sync)
    sync()
  })

  onBeforeUnmount(() => {
    query?.removeEventListener('change', sync)
    query = null
  })

  return coarse
}
