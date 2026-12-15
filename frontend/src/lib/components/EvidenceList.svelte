<script lang="ts">
	import SourceChip from './SourceChip.svelte';
	import type { Evidence } from '../types.ts';

	let {
		items, title = 'Evidence used', active = null, onselect
	}: { items: Evidence[]; title?: string; active?: string | null; onselect?: (id: string) => void } = $props();
</script>

<div class="card">
	<div class="card-hd"><h2>{title}</h2><span class="muted small">{items.length} items</span></div>
	{#if items.length}
		<table class="ev">
			<tbody>
				{#each items as e (e.source_id)}
					<tr class:on={active === e.source_id}>
						<td><SourceChip id={e.source_id} active={active === e.source_id} {onselect} /></td>
						<td title={e.display}>{e.display}</td>
						<td class="r muted s" title={e.source_name}>{e.source_name}</td>
					</tr>
				{/each}
			</tbody>
		</table>
	{:else}
		<div class="empty">No evidence cited.</div>
	{/if}
</div>

<style>
	.small { font-size: 12px; }
	.ev { table-layout: fixed; }
	.ev td { padding: 8px 12px; font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.ev td:first-child { width: 150px; padding-left: 15px; }
	.ev td:last-child { width: 130px; padding-right: 18px; }
	.s { font-size: 12px; }
	tr.on td { background: rgba(91, 108, 255, 0.05); }
</style>
