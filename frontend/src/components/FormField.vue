<script setup lang="ts">
/**
 * Campo de formulario con etiqueta, ayuda y error.
 *
 * El error se asocia al campo con `aria-describedby` y se marca con
 * `aria-invalid`, para que un lector de pantalla lo anuncie al llegar y no
 * dependa solo de que el borde se ponga rojo.
 */
interface Props {
  id: string
  label: string
  type?: string
  autocomplete?: string
  hint?: string
  error?: string | null
  required?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  type: 'text',
  autocomplete: 'off',
  hint: '',
  error: null,
  required: false,
})

const model = defineModel<string>({ required: true })
</script>

<template>
  <div class="flex flex-col gap-1.5">
    <label :for="props.id" class="ind-label">{{ props.label }}</label>

    <input
      :id="props.id"
      v-model="model"
      :type="props.type"
      :autocomplete="props.autocomplete"
      :required="props.required"
      :aria-invalid="props.error ? 'true' : undefined"
      :aria-describedby="props.error ? `${props.id}-error` : props.hint ? `${props.id}-hint` : undefined"
      class="rounded border bg-panel-900 px-3 py-2 font-mono text-sm text-slate-100 placeholder:text-slate-600 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-signal-data"
      :class="
        props.error
          ? 'border-signal-alert/60'
          : 'border-slate-700 focus:border-signal-data/60'
      "
    />

    <p v-if="props.error" :id="`${props.id}-error`" class="font-mono text-[10px] text-signal-alert">
      {{ props.error }}
    </p>
    <p
      v-else-if="props.hint"
      :id="`${props.id}-hint`"
      class="font-mono text-[10px] text-slate-600"
    >
      {{ props.hint }}
    </p>
  </div>
</template>
