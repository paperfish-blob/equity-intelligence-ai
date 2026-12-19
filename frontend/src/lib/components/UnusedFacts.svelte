<script lang="ts">
	import SourceChip from './SourceChip.svelte';
	import { etTime, quarterLabel } from '../format.ts';
	import { etfs, groupKey, listing, outlet, pageLabel, sentence, site, themeName } from '../sources.ts';
	import type { Evidence, SharedSource } from '../types.ts';

	let {
		ticker, own, cited, shared, sharedUnused, newsAge, freshDays, active = null, onselect
	}: {
		ticker: string; own: Evidence[]; cited: Evidence[]; shared?: SharedSource[]; sharedUnused?: Evidence[];
		newsAge: Record<string, number>; freshDays: number; active?: string | null; onselect?: (id: string) => void;
	} = $props();

	type Key = 'news' | 'facts' | 'themes' | 'market';
	type Quarter = { i: number; period: string; cells: Record<string, Evidence | undefined> };
	type Page = { key: string; label: string; url: string | null; rows: Evidence[]; quarters: Quarter[]; n: number };
	type Theme = { key: string; name: string; etfs: string; url: string | null; cells: Record<string, Evidence | undefined>; rank: number };

	let open = $state(false);
	let shown = $state<Partial<Record<Key, boolean>>>({});

	const citedIds = $derived(new Set(cited.map((e) => e.source_id)));
	const isCited = (e?: Evidence) => !!e && citedIds.has(e.source_id);
	const STATEMENT = /^fund:q(\d+):(\w+)$/;

	const news = $derived(own.filter((e) => e.kind === 'news' && !citedIds.has(e.source_id))
		.sort((a, b) => (b.published_at ?? '').localeCompare(a.published_at ?? '')));
	const facts = $derived(own.filter((e) => e.kind !== 'news' && !citedIds.has(e.source_id)));
	const sharedCount = (kind: string) => (shared ?? []).filter((s) => s.kind === kind).reduce((n, s) => n + s.count, 0);
	const unusedOf = (kind: string) => sharedUnused
		? sharedUnused.filter((e) => e.kind === kind).length
		: shared ? sharedCount(kind) - cited.filter((e) => e.kind === kind).length : 0;
	const nThemeFacts = $derived(unusedOf('theme'));
	const nMarket = $derived(unusedOf('market'));
	const market = $derived((sharedUnused ?? []).filter((e) => e.kind === 'market'));

	// Unused company facts by page. Statements show as a quarter table, cited cells included and marked.
	const pages = $derived.by(() => {
		const out = new Map<string, Page>();
		for (const e of facts) {
			const k = groupKey(e);
			const p = out.get(k) ?? { key: k, label: '', url: e.url, rows: [], quarters: [], n: 0 };
			p.n += 1;
			if (!STATEMENT.test(e.source_id)) p.rows.push(e);
			out.set(k, p);
		}
		for (const p of out.values()) {
			const all = own.filter((e) => e.kind !== 'news' && groupKey(e) === p.key);
			p.label = pageLabel(all, ticker);
			const qs = new Map<number, Quarter>();
			for (const e of all) {
				const m = e.source_id.match(STATEMENT);
				if (!m) continue;
				const i = Number(m[1]);
				const q = qs.get(i) ?? { i, period: '', cells: {} };
				q.cells[m[2]] = e;
				if (m[2] === 'period') q.period = quarterLabel(String(e.value ?? e.display));
				qs.set(i, q);
			}
			if (facts.some((e) => groupKey(e) === p.key && STATEMENT.test(e.source_id))) {
				p.quarters = [...qs.values()].sort((a, b) => a.i - b.i);
			}
		}
		return [...out.values()];
	});
	const quarterCited = $derived(pages.some((p) => p.quarters.some((q) => Object.values(q.cells).some(isCited))));

	// Every theme's row, cited facts included and marked, ranked by 5-day change.
	const themes = $derived.by(() => {
		if (!sharedUnused) return [];
		const out = new Map<string, Theme>();
		for (const e of [...sharedUnused, ...cited].filter((x) => x.kind === 'theme')) {
			const [, key, metric] = e.source_id.split(':');
			const t = out.get(key) ?? { key, name: themeName(e), etfs: etfs(e).join(', '), url: e.url, cells: {}, rank: 99 };
			t.cells[metric] = e;
			if (metric === 'rank') t.rank = parseInt(e.display, 10) || 99;
			out.set(key, t);
		}
		return [...out.values()].sort((a, b) => a.rank - b.rank);
	});
	const themeCited = $derived(themes.some((t) => Object.values(t.cells).some(isCited)));

	const items = $derived.by(() => {
		const out: { key: Key; text: string; n: number }[] = [];
		if (news.length) {
			const by = new Map<string, number>();
			for (const e of news) by.set(outlet(e), (by.get(outlet(e)) ?? 0) + 1);
			const names = [...by].map(([o, k]) => (k > 1 ? `${o} (${k})` : o));
			out.push({ key: 'news', text: `Headlines from ${listing(names)}`, n: news.length });
		}
		if (facts.length) {
			const sites = [...new Set(facts.map((e) => site(e.url, e.source_name)))];
			out.push({ key: 'facts', text: `Other price and company facts from ${listing(sites)}`, n: facts.length });
		}
		if (nThemeFacts > 0) {
			const pagesT = (shared ?? []).filter((s) => s.kind === 'theme');
			const sites = [...new Set(pagesT.map((s) => site(s.url, s.source_name)))];
			const more = cited.some((e) => e.kind === 'theme') ? ', apart from those cited above' : '';
			out.push({ key: 'themes', text: `ETF prices for the ${pagesT.length} themes, from ${listing(sites)}${more}`, n: nThemeFacts });
		}
		if (nMarket > 0) {
			const s = (shared ?? []).find((x) => x.kind === 'market');
			out.push({ key: 'market', text: `Whole-market breadth from ${s ? site(s.url, s.source_name) : 'Finviz'} screener counts`, n: nMarket });
		}
		return out;
	});
	const total = $derived(items.reduce((n, u) => n + u.n, 0));

	const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
	const short = (e?: Evidence) => (!e ? '—' : e.display.startsWith('n/m') ? 'n/m' : e.display);
	const tone = (e?: Evidence) => (typeof e?.value === 'number' ? (e.value > 0 ? 'up' : e.value < 0 ? 'down' : '') : '');
	function age(id: string): { text: string; old: boolean } | null {
		const a = newsAge[id];
		if (a === undefined) return null;
		return { text: a === 0 ? 'same session' : `${plural(a, 'trading day')} old`, old: a > freshDays };
	}
</script>

{#snippet fact(e: Evidence)}
	<div class="f" class:on={active === e.source_id}>
		<SourceChip id={e.source_id} active={active === e.source_id} {onselect} />
		<span class="l" title={e.field}>{sentence(e.field)}</span>
		<span class="num">{e.display}</span>
	</div>
{/snippet}

{#snippet cell(e: Evidence | undefined, colour = false)}
	<td class="num {colour ? tone(e) : ''}" class:cited={isCited(e)} title={e?.source_id}>{short(e)}</td>
{/snippet}

{#if total || !shared}
	<div class="unused">
		<button type="button" class="toggle" aria-expanded={open} onclick={() => (open = !open)}>
			<span>Collected but not used: {plural(total, 'fact')}</span>
			<span class="muted">{open ? 'Hide ⌃' : 'Show ⌄'}</span>
		</button>
		{#if open}
			<p class="muted s">The AI saw these too, but no sentence cites them. Open a row to see each fact.</p>
			{#each items as u (u.key)}
				<button type="button" class="row" aria-expanded={!!shown[u.key]} onclick={() => (shown[u.key] = !shown[u.key])}>
					<span>{u.text}</span><span class="muted num">{u.n}</span><span class="muted chev">{shown[u.key] ? '⌃' : '⌄'}</span>
				</button>
				{#if shown[u.key]}
					<div class="box">
						{#if u.key === 'news'}
							<div class="sub"><span>Newest first</span></div>
							{#each news as e (e.source_id)}
								{@const a = age(e.source_id)}
								<div class="h" class:on={active === e.source_id}>
									<SourceChip id={e.source_id} active={active === e.source_id} {onselect} />
									<div>
										<div>“{e.display}”</div>
										<div class="meta">
											{[e.source_name, e.published_at && etTime(e.published_at, true)].filter(Boolean).join(' · ')}
											{#if a}· <span class:old={a.old}>{a.text}{a.old ? ', too old to cite' : ''}</span>{/if}
											{#if e.url}· <a href={e.url} target="_blank" rel="noopener noreferrer">Open ↗</a>{/if}
										</div>
									</div>
								</div>
							{/each}
						{:else if u.key === 'facts'}
							{#each pages as p (p.key)}
								<div class="sub">
									<span>{p.label} · {p.n}</span>
									{#if p.url}<a href={p.url} target="_blank" rel="noopener noreferrer">Open ↗</a>{/if}
								</div>
								{#each p.rows as e (e.source_id)}{@render fact(e)}{/each}
								{#if p.quarters.length}
									<div class="tt">Quarterly statements</div>
									<table>
										<thead><tr><th>Quarter</th><th>Sales</th><th>YoY</th><th>EPS</th><th>YoY</th></tr></thead>
										<tbody>
											{#each p.quarters as q (q.i)}
												<tr>
													<td class:cited={isCited(q.cells.period)}>{q.period || '—'}</td>
													{@render cell(q.cells.sales)}{@render cell(q.cells.sales_yoy, true)}
													{@render cell(q.cells.eps)}{@render cell(q.cells.eps_yoy, true)}
												</tr>
											{/each}
										</tbody>
									</table>
									<p class="note">
										{#if quarterCited}<span class="cited">Highlighted</span> cells are cited in the brief.{' '}{/if}n/m: the year-ago EPS wasn't positive, so a change isn't meaningful. The quarterly table on the left shows these too.
									</p>
								{/if}
							{/each}
						{:else if u.key === 'themes'}
							{#if themes.length}
								<div class="sub"><span>Ranked by 5-day change</span></div>
								<table>
									<thead><tr><th class="rk">#</th><th class="tl">Theme</th><th>5-day</th><th>1-month</th></tr></thead>
									<tbody>
										{#each themes as t (t.key)}
											<tr>
												<td class="rk muted" class:cited={isCited(t.cells.rank)}>{t.rank === 99 ? '—' : t.rank}</td>
												<td class="tl">
													<b>{t.name}</b>
													{#if t.url}<a class="etf" href={t.url} target="_blank" rel="noopener noreferrer">{t.etfs}</a>{:else}<span class="etf muted">{t.etfs}</span>{/if}
												</td>
												{@render cell(t.cells['5d'], true)}{@render cell(t.cells['1m'], true)}
											</tr>
										{/each}
									</tbody>
								</table>
								<p class="note">{#if themeCited}<span class="cited">Highlighted</span> cells are cited in the brief.{' '}{/if}Each theme is the average of its ETFs, from Yahoo Finance price history.</p>
							{:else}
								<p class="note">Restart the API to see these facts.</p>
							{/if}
						{:else if u.key === 'market'}
							{#if market.length}
								<div class="sub"><span>Finviz screener counts, US stocks only</span></div>
								{#each market as e (e.source_id)}{@render fact(e)}{/each}
								<p class="note">The same numbers as the tiles on the Tonight page.</p>
							{:else}
								<p class="note">Restart the API to see these facts.</p>
							{/if}
						{/if}
					</div>
				{/if}
			{/each}
			{#if !shared}
				<p class="muted s">Restart the API to count the market and theme facts as well.</p>
			{/if}
		{/if}
	</div>
{/if}

<style>
	.s { font-size: 12px; }
	.num { font-variant-numeric: tabular-nums; }
	.unused { padding: 4px 18px 10px; }
	.unused > p { margin: 0 0 4px; }
	.toggle, .row {
		width: 100%; border: 0; background: none; font: inherit; color: var(--ink); cursor: pointer; text-align: left;
	}
	.toggle { display: flex; justify-content: space-between; padding: 10px 0; font-size: 13px; font-weight: 600; }
	.row {
		display: grid; grid-template-columns: minmax(0, 1fr) auto 14px; gap: 10px; align-items: start;
		padding: 9px 0; border-top: 1px solid var(--border); font-size: 13px;
	}
	.row:hover span:first-child { text-decoration: underline; text-decoration-color: var(--border-strong); }
	.chev { text-align: right; font-size: 12px; }
	.box { background: var(--surface-alt); border-radius: 8px; padding: 4px 12px 8px; margin-bottom: 10px; }
	.sub {
		display: flex; justify-content: space-between; gap: 8px; margin: 10px 0 2px;
		font-size: 11px; font-weight: 600; letter-spacing: 0.05em; text-transform: uppercase; color: var(--muted);
	}
	.sub a { text-transform: none; letter-spacing: 0; font-weight: 500; font-size: 12px; }
	a { color: var(--accent); text-decoration: none; }
	a:hover { text-decoration: underline; }
	.f { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 10px; align-items: center; padding: 5px 0; font-size: 12.5px; border-top: 1px solid var(--border); }
	.f .l { color: var(--muted); line-height: 1.35; }
	.h { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 10px; align-items: start; padding: 8px 0; border-top: 1px solid var(--border); font-size: 12.5px; line-height: 1.4; }
	.f.on, .h.on { background: rgba(91, 108, 255, 0.06); }
	.meta { font-size: 11.5px; color: var(--muted); margin-top: 2px; }
	.old { color: var(--amber); }
	.tt { font-size: 12px; font-weight: 600; margin: 10px 0 2px; }
	table { width: 100%; border-collapse: collapse; font-size: 12px; }
	th { font-size: 10.5px; font-weight: 600; color: var(--muted); text-align: right; padding: 5px 0 4px 8px; text-transform: uppercase; letter-spacing: 0.04em; }
	td { padding: 5px 0 5px 8px; text-align: right; border-top: 1px solid var(--border); }
	th:first-child, td:first-child { text-align: left; padding-left: 0; }
	th.tl, td.tl { text-align: left; }
	.rk { width: 22px; }
	td.tl b { font-weight: 600; }
	.etf { font-size: 11px; margin-left: 4px; white-space: nowrap; }
	.cited { color: var(--accent); background: var(--accent-bg); border-radius: 3px; }
	span.cited { padding: 0 3px; }
	.note { font-size: 11.5px; color: var(--muted); margin: 6px 0 2px; }
</style>
