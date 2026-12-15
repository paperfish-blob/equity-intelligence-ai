<script lang="ts">
	import type { Theme } from '../types.ts';

	let {
		themes, value = $bindable(''), suggested = null, disabled = false
	}: { themes: Theme[]; value?: string; suggested?: string | null; disabled?: boolean } = $props();

	const def = $derived(themes.find((t) => t.name === value));
</script>

<div class="row">
	<select class="select-native" bind:value {disabled} aria-label="Theme">
		{#each themes as t (t.name)}
			<option value={t.name}>{t.name}</option>
		{/each}
	</select>
	{#if suggested && value === suggested}
		<span class="suggest">Suggested</span>
	{:else if suggested}
		<span class="changed">Changed from {suggested}</span>
	{/if}
</div>
{#if def}
	<div class="def muted">{[def.definition.replace(/\.$/, ''), def.etfs.length ? `proxies ${def.etfs.join(', ')}` : ''].filter(Boolean).join(' · ')}</div>
{/if}

<style>
	.row { display: flex; align-items: center; gap: 12px; }
	select { font-weight: 560; min-width: 220px; }
	.suggest { font-size: 11px; font-weight: 600; color: var(--accent); background: var(--accent-bg); padding: 2px 7px; border-radius: 5px; }
	.changed { font-size: 11px; font-weight: 600; color: var(--amber); background: var(--amber-bg); padding: 2px 7px; border-radius: 5px; }
	.def { font-size: 12px; margin-top: 8px; }
</style>
