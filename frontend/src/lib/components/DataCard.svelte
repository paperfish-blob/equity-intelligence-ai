<script lang="ts">
	import FundamentalsTable from './FundamentalsTable.svelte';
	import SourceChip from './SourceChip.svelte';
	import type { Brief, Evidence } from '../types.ts';

	let {
		brief, evidence, active = null, onselect
	}: { brief: Brief; evidence: Evidence[]; active?: string | null; onselect?: (id: string) => void } = $props();

	const by = $derived(new Map(evidence.map((e) => [e.source_id, e])));
	const stats = $derived(
		[
			['px:1d', 'Move'], ['px:vol_ratio', 'Volume vs 50d avg'], ['px:vs_sma50', 'vs 50-day avg'],
			['px:vs_sma200', 'vs 200-day avg'], ['px:52wh', 'New 52-week high']
		].map(([id, label]) => ({ id, label, e: by.get(id) }))
	);
	const snapshot = $derived(
		[
			['fund:eps_qoq', 'EPS Q/Q'], ['fund:sales_qoq', 'Sales Q/Q'], ['fund:eps_surprise', 'EPS surprise'],
			['fund:sales_surprise', 'Sales surprise'], ['fund:short_float', 'Short float'], ['fund:mktcap', 'Market cap'],
			['fund:earn_date', 'Earnings date'], ['fund:days_to_earn', 'Next earnings'], ['fund:days_since_earn', 'Since earnings']
		].flatMap(([id, label]) => (by.get(id) ? [{ id, label, e: by.get(id)! }] : []))
	);
</script>

<div class="card stats">
	{#each stats as s (s.id)}
		<div class="stat">
			<div class="eyebrow">{s.label}</div>
			<div class="v num">{s.e?.display ?? '—'}</div>
			{#if s.e}<SourceChip id={s.id} active={active === s.id} {onselect} />{/if}
		</div>
	{/each}
</div>

<div class="card">
	<div class="card-hd"><h2>Fundamentals</h2><span class="muted s">Finviz</span></div>
	<div class="card-bd">
		<div class="snap">
			{#each snapshot as s (s.id)}
				<div class="kv"><span class="muted">{s.label}</span><span class="num">{s.e.display}<SourceChip id={s.id} active={active === s.id} {onselect} /></span></div>
			{/each}
		</div>
		<FundamentalsTable {evidence} {active} {onselect} />
	</div>
</div>

{#if brief.missing_sources.length}
	<div class="card">
		<div class="card-hd"><h2>Missing sources</h2></div>
		{#each brief.missing_sources as m, i (i)}<div class="miss">{m}</div>{/each}
	</div>
{/if}

<style>
	.stats { display: grid; grid-template-columns: repeat(5, 1fr); }
	.stat { padding: 16px 20px; border-right: 1px solid var(--border); }
	.stat:last-child { border-right: 0; }
	.stat .v { font-size: 22px; font-weight: 650; margin: 4px 0 6px; }
	.stat :global(.src) { margin-left: 0; }
	.s { font-size: 12px; }
	.snap { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px 32px; font-size: 13px; margin-bottom: 6px; }
	.kv { display: flex; justify-content: space-between; align-items: center; gap: 10px; padding: 5px 0; border-bottom: 1px dashed var(--border); min-width: 0; }
	.kv > span:last-child { white-space: nowrap; }
	.miss { padding: 12px 18px; border-bottom: 1px solid var(--border); font-size: 13px; }
	.miss:last-child { border-bottom: 0; }
	@media (max-width: 700px) { .stats { grid-template-columns: repeat(2, 1fr); } }
</style>
