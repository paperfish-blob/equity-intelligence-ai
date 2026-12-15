<script lang="ts">
	import SourceChip from './SourceChip.svelte';
	import { pct, quarterLabel } from '../format.ts';
	import type { Evidence } from '../types.ts';

	let { evidence, active = null, onselect }: { evidence: Evidence[]; active?: string | null; onselect?: (id: string) => void } = $props();

	const rows = $derived.by(() => {
		const by = new Map(evidence.map((e) => [e.source_id, e]));
		const out = [];
		for (let i = 0; i < 8; i++) {
			const period = by.get(`fund:q${i}:period`);
			if (!period) break;
			const yoy = by.get(`fund:q${i}:sales_yoy`);
			out.push({
				i,
				period: quarterLabel(String(period.value)),
				sales: by.get(`fund:q${i}:sales`)?.display ?? '—',
				salesYoy: typeof yoy?.value === 'number' ? yoy.value : null,
				eps: by.get(`fund:q${i}:eps`)?.display ?? '—',
				epsYoy: by.get(`fund:q${i}:eps_yoy`)?.display ?? '—'
			});
		}
		return out;
	});
	const maxYoy = $derived(Math.max(1, ...rows.map((r) => Math.abs(r.salesYoy ?? 0))));
</script>

{#if rows.length}
	<div class="ftable">
		<table>
			<thead>
				<tr><th>Quarter</th><th class="r">Sales</th><th>Sales YoY</th><th class="r">EPS</th><th class="r">EPS YoY</th><th class="r">Source</th></tr>
			</thead>
			<tbody>
				{#each rows as r (r.i)}
					<tr>
						<td>{r.period}</td>
						<td class="r num">{r.sales}</td>
						<td class="num">
							{#if r.salesYoy !== null}
								<span class="yoybar" class:neg={r.salesYoy < 0} style="width:{Math.round((Math.abs(r.salesYoy) / maxYoy) * 90)}px"></span>{pct(r.salesYoy)}
							{:else}—{/if}
						</td>
						<td class="r num">{r.eps}</td>
						<td class="r num muted">{r.epsYoy.startsWith('n/m') ? 'n/m' : r.epsYoy}</td>
						<td class="r"><SourceChip id={`fund:q${r.i}:sales_yoy`} active={active === `fund:q${r.i}:sales_yoy`} {onselect} /></td>
					</tr>
				{/each}
			</tbody>
		</table>
	</div>
{/if}

<style>
	.ftable { margin-top: 10px; border: 1px solid var(--border); border-radius: 10px; overflow: hidden; }
	.ftable th { background: var(--surface-alt); padding: 8px 14px; }
	.ftable td { padding: 9px 14px; }
	.yoybar { display: inline-block; height: 8px; border-radius: 2px; background: var(--up); vertical-align: middle; margin-right: 8px; opacity: 0.75; }
	.yoybar.neg { background: var(--down); }
</style>
