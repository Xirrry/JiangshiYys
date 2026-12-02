<script setup>
defineProps({kind:{type:String,default:'launch'}});
</script>
<template><svg class="member-action-icon" :class="{'member-action-spinner':kind==='pending'}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">
<path v-if="kind==='launch'" d="M8 5.5a1 1 0 0 1 1.5-.86l10 6.5a1 1 0 0 1 0 1.72l-10 6.5A1 1 0 0 1 8 18.5z" fill="currentColor" stroke="none"/>
<path v-else-if="kind==='pending'" d="M20 12a8 8 0 1 1-8-8"/>
<template v-else-if="kind==='focus'"><rect x="5" y="5" width="14" height="14" rx="3"/><path d="M12 2v5m0 10v5M2 12h5m10 0h5"/></template>
<template v-else-if="kind==='settings'"><path d="M3 7h9m5 0h4M3 17h4m5 0h9"/><circle cx="14.5" cy="7" r="2.5"/><circle cx="9.5" cy="17" r="2.5"/></template>
<path v-else-if="kind==='close'" d="m7 7 10 10M17 7 7 17"/>
<path v-else-if="kind==='remove'" d="M9 5H5a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h4m2-7h10m-4-4 4 4-4 4"/>
<template v-else-if="kind==='more'"><circle cx="5" cy="12" r="1.5" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.5" fill="currentColor" stroke="none"/><circle cx="19" cy="12" r="1.5" fill="currentColor" stroke="none"/></template>
</svg></template>
