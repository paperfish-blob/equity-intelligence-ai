<script lang="ts">
	import SourceChip from './SourceChip.svelte';
	import { ago, etTime } from '../format.ts';
	import type { Brief, Evidence } from '../types.ts';

	let {
		brief, evidence, newsAge, freshDays, active = null, onselect
	}: {
		brief: Brief; evidence: Evidence[]; newsAge: Record<string, number>; freshDays: number;
		active?: string | null; onselect?: (id: string) => void;
	} = $props();

	const SHORT = 3;
	let all = $state(false);
	const news = $derived(evidence.filter((e) => e.kind === 'news'));
	const catalysts = $derived(brief.claims.filter((c) => c.section === 'catalyst'));
	const uses = $derived(new Map(news.map((n) => [
		n.source_id,
		catalysts.flatMap((c, i) => (c.source_ids.includes(n.source_id) ? [{ n: i + 1, ok: c.status === 'verified' }] : []))
	])));
	const nUsed = $derived(news.filter((n) => uses.get(n.source_id)?.length).length);
	// Short list: every headline the AI used, topped up with the newest, in the original order.
	const shown = $derived.by(() => {
		if (all) return news;
		const keep = new Set(news.filter((n) => uses.get(n.source_id)?.length).map((n) => n.source_id));
		for (const n of news) if (keep.size < SHORT) keep.add(n.source_id);
		return news.filter((n) => keep.has(n.source_id));
	});
</script>

<section class="card">
	<div class="card-hd">
		<h2>Headlines</h2>
		{#if news.length && brief.claims.length}<span class="muted s num">{nUsed} of {news.length} used</span>{/if}
	</div>
	{#if news.length}
		<ul>
			{#each shown as n (n.source_id)}
				{@const age = newsAge[n.source_id]}
				<li>
					<div><a class="h" href={n.url ?? undefined} target="_blank" rel="noopener noreferrer">{n.display}</a> <SourceChip id={n.source_id} active={active === n.source_id} {onselect} /></div>
					<div class="m">
						<span title={etTime(n.published_at, true)}>{n.source_name} · {ago(n.published_at)}{#if age !== undefined && age > freshDays}<span class="stale">too old to be a reason</span>{/if}</span>
						{#if brief.claims.length}
							<span class="use">
								{#each uses.get(n.source_id) ?? [] as u (u.n)}<span class={u.ok ? 'up' : 'no'}>Reason {u.n} · {u.ok ? 'passed' : 'blocked'}</span>{:else}Not used{/each}
							</span>
						{/if}
					</div>
				</li>
			{/each}
		</ul>
		{#if news.length > shown.length || all}
			<div class="foot"><button type="button" class="textbtn" onclick={() => (all = !all)}>{all ? 'Show fewer' : `Show ${news.length - shown.length} more`}</button></div>
		{/if}
	{:else}
		<div class="empty">No headlines found for this ticker.</div>
	{/if}
</section>

<style>
	.s { font-size: 12px; }
	ul { list-style: none; }
	li { padding: 12px 18px; border-bottom: 1px solid var(--border); }
	li:last-child { border-bottom: 0; }
	.h { font-weight: 560; text-decoration: none; }
	.h:hover { text-decoration: underline; }
	.m { display: flex; justify-content: space-between; gap: 12px; color: var(--muted); font-size: 12px; margin-top: 4px; }
	.use { display: flex; flex-direction: column; align-items: flex-end; white-space: nowrap; }
	.use .up, .no { font-weight: 560; }
	.no { color: var(--red); }
	.stale { margin-left: 6px; color: var(--amber); background: var(--amber-bg); padding: 1px 6px; border-radius: 5px; }
	.foot { padding: 13px 18px; border-top: 1px solid var(--border); }
</style>
