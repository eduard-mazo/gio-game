<script setup lang="ts">
/**
 * Marco comun de las pantallas de acceso y alta.
 *
 * Mantiene el mismo lenguaje visual que el panel SCADA (tarjeta oscura,
 * etiquetas monoespaciadas, acentos de señal) para que entrar al sistema no
 * parezca otra aplicacion distinta.
 */
interface Props {
  title: string
  subtitle: string
}

defineProps<Props>()
</script>

<template>
  <div class="flex min-h-screen items-center justify-center bg-panel-900 px-4 py-10">
    <div class="w-full max-w-[400px]">
      <!-- Identidad del sistema -->
      <div class="mb-6 flex items-center gap-3">
        <div class="flex h-9 w-9 items-center justify-center rounded bg-signal-data/15">
          <span class="font-mono text-sm font-bold text-signal-data">IR</span>
        </div>
        <div>
          <p class="font-mono text-sm font-semibold tracking-wide text-slate-100">
            INDUSTRIAL RPG SYSTEM
          </p>
          <p class="ind-label mt-0.5">Control de acceso · Planta A</p>
        </div>
      </div>

      <section class="ind-card overflow-hidden">
        <!-- Filete de acento: el mismo recurso que encabeza la maquinaria -->
        <div class="h-0.5 bg-signal-data/60"></div>

        <div class="p-6">
          <h1 class="font-mono text-base font-semibold text-slate-100">{{ title }}</h1>
          <p class="mt-1 text-xs text-slate-500">{{ subtitle }}</p>

          <slot />
        </div>
      </section>

      <p class="mt-5 text-center font-mono text-[10px] text-slate-600">
        <slot name="footer" />
      </p>
    </div>
  </div>
</template>
