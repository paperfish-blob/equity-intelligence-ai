<script lang="ts">
	import FundamentalsTable from './FundamentalsTable.svelte';
	import SourceChip from './SourceChip.svelte';
	import { ago, etTime } from '../format.ts';
	import type { Brief, Evidence } from '../types.ts';

	let {
		brief, evidence, newsAge, freshDays, active = null, onselect
	}: {
		brief: Brief; evidence: Evidence[]; newsAge: Record<string, number>; freshDays: number;
		active?: string | null; onselect?: (id: string) => void;
	} = $props();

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
	const news = $derived(evidence.filter((e) => e.kind === 'news'));
	const failed = $derived(brief.claims.filter((c) => c.status === 'unverified'));
</script>

<div class="banner">
	<div class="ic">!</div>
	<div>
		<b>No narrative tonight: data only.</b>
		<div class="why">
			{#each brief.fallback_reasons as r, i (i)}<div>{r}</div>{/each}
		</div>
	</div>
</div>

<div class="card stats">
	{#each stats as s (s.id)}
		<div class="stat">
			<div class="eyebrow">{s.label}</div>
			<div class="v num">{s.e?.display ?? '—'}</div>
			{#if s.e}<SourceChip id={s.id} active={active === s.id} {onselect} />{/if}
		</div>
	{/each}
</div>

<div class="grid">
	<div class="col">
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

		{#if failed.length}
			<div class="card">
				<div class="card-hd"><h2>Claims that failed checks</h2><span class="muted s">{failed.length} of {brief.claims.length}</span></div>
				{#each failed as c (c.id)}
					<div class="fail">
						<div class="t">{c.text}</div>
						<div class="whyline"><span class="kind">{c.fail_kind ?? 'check'}</span>{c.fail_reasons.join(' · ')}</div>
					</div>
				{/each}
			</div>
		{/if}
	</div>

	<div class="col">
		<div class="card">
			<div class="card-hd"><h2>Headlines</h2><span class="muted s">{freshDays} trading days to the close</span></div>
			{#if news.length}
				<ul class="news">
					{#each news as n (n.source_id)}
						{@const age = newsAge[n.source_id]}
						<li>
							<a class="h" href={n.url ?? undefined} target="_blank" rel="noopener noreferrer">{n.display}</a>
							<SourceChip id={n.source_id} active={active === n.source_id} {onselect} />
							<span class="m">{n.source_name} · {etTime(n.published_at, true)} · {ago(n.published_at)}</span>
							{#if age !== undefined && age > freshDays}<span class="stale">stale · {age} days</span>{:else}<span></span>{/if}
						</li>
					{/each}
				</ul>
			{:else}
				<div class="empty">No headlines found for this ticker.</div>
			{/if}
		</div>

		{#if brief.missing_sources.length}
			<div class="card">
				<div class="card-hd"><h2>Missing sources</h2></div>
				{#each brief.missing_sources as m, i (i)}<div class="fail"><span class="kind">missing</span>{m}</div>{/each}
			</div>
		{/if}
	</div>
</div>

<style>
	.banner { display: flex; gap: 14px; padding: 16px 20px; border-radius: var(--radius); background: var(--amber-bg); border: 1px solid rgba(180, 83, 9, 0.2); margin-bottom: 20px; }
	.ic { width: 28px; height: 28px; border-radius: 8px; background: var(--amber); color: #fff; display: grid; place-items: center; font-weight: 700; flex: none; }
	.banner b { color: var(--amber); }
	.why { margin-top: 4px; font-size: 13px; }
	.stats { display: grid; grid-template-columns: repeat(5, 1fr); margin-bottom: 20px; }
	.stat { padding: 16px 20px; border-right: 1px solid var(--border); }
	.stat:last-child { border-right: 0; }
	.stat .v { font-size: 22px; font-weight: 650; margin: 4px 0 6px; }
	.stat :global(.src) { margin-left: 0; }
	.grid { display: grid; grid-template-columns: minmax(0, 1fr); gap: 20px; }
	.col { display: flex; flex-direction: column; gap: 20px; }
	.s { font-size: 12px; }
	.snap { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px 32px; font-size: 13px; margin-bottom: 6px; }
	.kv { display: flex; justify-content: space-between; align-items: center; gap: 10px; padding: 5px 0; border-bottom: 1px dashed var(--border); min-width: 0; }
	.kv > span:last-child { white-space: nowrap; }
	.news li { list-style: none; padding: 12px 18px; border-bottom: 1px solid var(--border); display: grid; grid-template-columns: 1fr auto; gap: 4px 12px; }
	.news li:last-child { border-bottom: 0; }
	.news .h { font-weight: 560; text-decoration: none; }
	.news .h:hover { text-decoration: underline; }
	.news .m { color: var(--muted); font-size: 12px; }
	.stale { font-size: 11px; color: var(--amber); background: var(--amber-bg); padding: 2px 7px; border-radius: 5px; justify-self: end; }
	.fail { padding: 12px 18px; border-bottom: 1px solid var(--border); font-size: 13px; }
	.fail:last-child { border-bottom: 0; }
	.fail .t { text-decoration: line-through; color: var(--faint); }
	.whyline { margin-top: 5px; font-size: 12px; }
	.kind { font: 11px var(--mono); padding: 2px 6px; border-radius: 5px; background: var(--red-bg); color: var(--red); margin-right: 6px; }
</style>
