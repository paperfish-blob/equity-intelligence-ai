<script lang="ts">
	import SourceChip from './SourceChip.svelte';
	import UnusedFacts from './UnusedFacts.svelte';
	import { etTime } from '../format.ts';
	import { etfs, groupKey, listing, outlet, pageLabel, site, themeName } from '../sources.ts';
	import type { Brief, Evidence, SharedSource } from '../types.ts';

	let {
		brief, evidence, shared, sharedUnused, newsAge, freshDays, active = null, onselect
	}: {
		brief: Brief; evidence: Evidence[]; shared?: SharedSource[]; sharedUnused?: Evidence[];
		newsAge: Record<string, number>; freshDays: number; active?: string | null; onselect?: (id: string) => void;
	} = $props();

	type Group = { key: string; label: string; what: string; url: string | null; rows: Evidence[] };

	const own = $derived(evidence.filter((e) => e.ticker !== null && e.kind !== 'missing'));
	const citedIds = $derived(new Set(brief.claims.flatMap((c) => c.source_ids)));
	const cited = $derived.by(() => {
		const byId = new Map(evidence.map((e) => [e.source_id, e]));
		return [...citedIds].flatMap((s) => {
			const e = byId.get(s);
			return e && e.kind !== 'missing' ? [e] : [];
		});
	});
	const sharedCount = (kind: string, url?: string | null) =>
		(shared ?? []).filter((s) => s.kind === kind && (url === undefined || s.url === url)).reduce((n, s) => n + s.count, 0);

	const groups = $derived.by(() => {
		const out = new Map<string, Group>();
		for (const e of cited) {
			const k = groupKey(e);
			const g = out.get(k) ?? { key: k, label: '', what: '', url: e.url, rows: [] };
			g.rows.push(e);
			out.set(k, g);
		}
		for (const g of out.values()) {
			const e = g.rows[0];
			const name = site(e.url, e.source_name);
			const n = g.rows.length;
			if (e.kind === 'news') {
				const via = e.source_name.split(' via ')[1];
				g.label = via ? `${outlet(e)}, via ${via}` : outlet(e);
				const why = brief.claims.some((c) => c.section === 'catalyst' && c.source_ids.includes(e.source_id));
				g.what = why ? 'The reason for the move' : 'A headline';
			} else if (e.kind === 'market') {
				g.label = `${name} · market breadth`;
				const total = sharedCount('market') || n;
				g.what = `Whole-market counts · ${n} of ${total} facts`;
			} else if (e.kind === 'theme') {
				const list = etfs(e);
				g.label = list.length ? `${name} · ${listing(list)}` : name;
				const theme = themeName(e);
				const total = sharedCount('theme', e.url) || n;
				g.what = `The ${theme} theme's ETFs · ${n} of ${total} facts`;
			} else {
				const all = own.filter((r) => r.kind !== 'news' && groupKey(r) === g.key);
				g.label = pageLabel(all, brief.ticker);
				const total = all.length;
				g.what = `${n} of ${total} facts collected from here`;
			}
		}
		return [...out.values()];
	});

	const fetched = $derived.by(() => {
		const last = cited.map((e) => e.fetched_at).sort().at(-1);
		return last ? new Date(last).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'America/New_York' }) : null;
	});

	const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
</script>

<section class="card">
	<div class="card-hd hd">
		<h2>Sources used in this brief</h2>
		{#if cited.length}
			<span class="muted s num">{[plural(groups.length, 'source'), `${plural(cited.length, 'fact')} cited`, fetched && `fetched ${fetched}`].filter(Boolean).join(' · ')}</span>
		{/if}
	</div>

	{#each groups as g (g.key)}
		<div class="grp">
			<div class="gn">
				<span>{g.label}</span>
				{#if g.url}<a class="open" href={g.url} target="_blank" rel="noopener noreferrer">Open ↗</a>{/if}
			</div>
			<div class="what">{g.what}</div>
			{#each g.rows as e (e.source_id)}
				<div class="fact" class:on={active === e.source_id}>
					<SourceChip id={e.source_id} active={active === e.source_id} {onselect} />
					{#if e.kind === 'news'}
						<span class="val news">“{e.display}”{#if e.published_at}<span class="muted s when">{etTime(e.published_at, true)}</span>{/if}</span>
					{:else}
						<span class="val num" title={e.field}>{e.display}</span>
					{/if}
				</div>
			{/each}
		</div>
	{:else}
		<div class="empty">No sentence cites a source.</div>
	{/each}

	{#if brief.missing_sources.length}
		<div class="grp miss">
			<div class="gn"><span>Couldn't collect tonight</span></div>
			{#each brief.missing_sources as m (m)}<div class="what">{m}</div>{/each}
		</div>
	{/if}

	<UnusedFacts ticker={brief.ticker} {own} {cited} {shared} {sharedUnused} {newsAge} {freshDays} {active} {onselect} />
</section>

<style>
	.s { font-size: 12px; }
	.num { font-variant-numeric: tabular-nums; }
	.grp { padding: 12px 18px; border-bottom: 1px solid var(--border); }
	.gn { display: flex; justify-content: space-between; align-items: baseline; gap: 10px; font-weight: 650; font-size: 14px; }
	.open { font-size: 12.5px; font-weight: 500; color: var(--accent); text-decoration: none; white-space: nowrap; }
	.open:hover { text-decoration: underline; }
	.what { font-size: 12px; color: var(--muted); margin: 1px 0 4px; }
	.fact { display: grid; grid-template-columns: auto minmax(0, 1fr); align-items: center; gap: 10px; padding: 4px 6px; margin: 0 -6px; border-radius: 6px; font-size: 13px; }
	.fact.on { background: rgba(91, 108, 255, 0.05); }
	.val { text-align: right; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.val.news { text-align: left; white-space: normal; line-height: 1.4; }
	.when { display: block; margin-top: 2px; }
	.fact:has(.news) { align-items: start; }
	.hd { flex-direction: column; align-items: flex-start; gap: 2px; }
	.miss .gn { color: var(--amber); }
</style>
