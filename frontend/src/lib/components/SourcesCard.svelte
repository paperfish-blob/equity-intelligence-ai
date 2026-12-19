<script lang="ts">
	import SourceChip from './SourceChip.svelte';
	import { etTime } from '../format.ts';
	import type { Brief, Evidence, SharedSource } from '../types.ts';

	let {
		brief, evidence, shared, active = null, onselect
	}: {
		brief: Brief; evidence: Evidence[]; shared?: SharedSource[];
		active?: string | null; onselect?: (id: string) => void;
	} = $props();

	type Group = { key: string; label: string; what: string; url: string | null; rows: Evidence[] };

	let open = $state(false);

	function host(url: string | null): string {
		if (!url) return '';
		try { return new URL(url).hostname.replace(/^www\./, ''); } catch { return ''; }
	}

	// The website's everyday name: the stored source name says which page or library, not the site.
	function site(url: string | null, sourceName: string): string {
		const h = host(url);
		if (h.endsWith('yahoo.com')) return 'Yahoo Finance';
		if (h.endsWith('finviz.com')) return 'Finviz';
		if (h === 'news.google.com') return 'Google News';
		return sourceName.split(' (')[0] || h;
	}

	const outlet = (e: Evidence) => e.source_name.split(' via ')[0];

	function listing(items: string[]): string {
		return items.length < 2 ? items.join('') : `${items.slice(0, -1).join(', ')} and ${items.at(-1)}`;
	}

	// One group per web page: a ticker's quote page holds both its quote and its statements.
	function groupKey(e: Evidence): string {
		if (e.kind === 'news') return `news:${e.source_id}`;
		if (e.kind === 'market') return 'market';
		return `${e.kind === 'theme' ? 'theme' : 'page'}:${e.url ?? e.source_name}`;
	}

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
				const etfs = e.source_name.match(/\(([^)]+)\)/)?.[1].split(/,\s*/) ?? [];
				g.label = etfs.length ? `${name} · ${listing(etfs)}` : name;
				const theme = e.field.split(' proxy ETFs')[0];
				const total = sharedCount('theme', e.url) || n;
				g.what = `The ${theme} theme's ETFs · ${n} of ${total} facts`;
			} else {
				const prices = g.rows.every((r) => r.kind === 'price');
				g.label = `${name} · ${brief.ticker} ${prices ? 'prices' : 'quote page'}`;
				const total = own.filter((r) => r.kind !== 'news' && groupKey(r) === g.key).length;
				g.what = `${n} of ${total} facts collected from here`;
			}
		}
		return [...out.values()];
	});

	const fetched = $derived.by(() => {
		const last = cited.map((e) => e.fetched_at).sort().at(-1);
		return last ? new Date(last).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'America/New_York' }) : null;
	});

	// What the AI was also given but no sentence cites.
	const unused = $derived.by(() => {
		const out: { text: string; n: number }[] = [];
		const news = own.filter((e) => e.kind === 'news' && !citedIds.has(e.source_id));
		if (news.length) {
			const by = new Map<string, number>();
			for (const e of news) by.set(outlet(e), (by.get(outlet(e)) ?? 0) + 1);
			const names = [...by].map(([o, k]) => (k > 1 ? `${o} (${k})` : o));
			out.push({ text: `Headlines from ${listing(names)}`, n: news.length });
		}
		const facts = own.filter((e) => e.kind !== 'news' && !citedIds.has(e.source_id));
		if (facts.length) {
			const sites = [...new Set(facts.map((e) => site(e.url, e.source_name)))];
			out.push({ text: `Other price and company facts from ${listing(sites)}`, n: facts.length });
		}
		if (shared) {
			const theme = sharedCount('theme') - cited.filter((e) => e.kind === 'theme').length;
			if (theme > 0) {
				const pages = shared.filter((s) => s.kind === 'theme');
				const sites = [...new Set(pages.map((s) => site(s.url, s.source_name)))];
				const more = cited.some((e) => e.kind === 'theme') ? ', apart from those cited above' : '';
				out.push({ text: `ETF prices for the ${pages.length} themes, from ${listing(sites)}${more}`, n: theme });
			}
			const market = sharedCount('market') - cited.filter((e) => e.kind === 'market').length;
			if (market > 0) {
				const s = shared.find((x) => x.kind === 'market')!;
				out.push({ text: `Whole-market breadth from ${site(s.url, s.source_name)} screener counts`, n: market });
			}
		}
		return out;
	});
	const unusedTotal = $derived(unused.reduce((n, u) => n + u.n, 0));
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

	{#if unusedTotal || !shared}
		<div class="unused">
			<button type="button" class="toggle" aria-expanded={open} onclick={() => (open = !open)}>
				<span>Collected but not used: {plural(unusedTotal, 'fact')}</span>
				<span class="muted">{open ? 'Hide ⌃' : 'Show ⌄'}</span>
			</button>
			{#if open}
				<p class="muted s">The AI saw these too, but no sentence cites them.</p>
				{#each unused as u (u.text)}
					<div class="un"><span>{u.text}</span><span class="muted num">{u.n}</span></div>
				{/each}
				{#if !shared}
					<p class="muted s">Restart the API to count the market and theme facts as well.</p>
				{/if}
			{/if}
		</div>
	{/if}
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
	.unused { padding: 4px 18px 10px; }
	.toggle {
		display: flex; justify-content: space-between; width: 100%; padding: 10px 0; border: 0; background: none;
		font: inherit; font-size: 13px; font-weight: 600; color: var(--ink); cursor: pointer; text-align: left;
	}
	.unused p { margin: 0 0 4px; }
	.un { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 12px; padding: 8px 0; border-top: 1px solid var(--border); font-size: 13px; }
</style>
