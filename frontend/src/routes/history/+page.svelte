<script lang="ts">
	import { goto } from '$app/navigation';
	import { api } from '#lib/api.ts';
	import { pct, sessionDate, signClass } from '#lib/format.ts';
	import Skeleton from '#lib/components/Skeleton.svelte';
	import StatusChip from '#lib/components/StatusChip.svelte';
	import type { Brief, Forward, Theme } from '#lib/types.ts';

	const RANGES = [
		{ days: 7, label: 'Last 7 days' }, { days: 30, label: 'Last 30 days' },
		{ days: 90, label: 'Last 90 days' }, { days: 365, label: 'Last year' }
	];
	const STATUSES = [
		{ v: '', label: 'Any status' }, { v: 'approved,edited', label: 'Approved or edited' },
		{ v: 'pending_review', label: 'Pending review' }, { v: 'rejected', label: 'Rejected' }
	];

	let ticker = $state('');
	let theme = $state('');
	let status = $state('');
	let days = $state(30);
	let themes = $state<Theme[]>([]);
	let briefs = $state<Brief[] | null>(null);
	let fwd = $state<Forward | null>(null);
	let fwdError = $state<string | null>(null);
	let error = $state<string | null>(null);

	const since = $derived(new Date(Date.now() - days * 86400000).toISOString().slice(0, 10));

	$effect(() => {
		api.themes().then((t) => (themes = t)).catch(() => {});
	});

	// Refetch when a filter changes; a short delay keeps typing in the ticker box cheap.
	$effect(() => {
		const f = { ticker: ticker.trim(), theme, status, since, limit: 500 };
		const t = setTimeout(() => {
			api.briefs(f).then((b) => { briefs = b; error = null; }).catch((e) => (error = (e as Error).message));
		}, 200);
		return () => clearTimeout(t);
	});

	// Forward returns need price downloads, so load them separately and only per range.
	$effect(() => {
		const s = since;
		fwd = null;
		fwdError = null;
		api.forward(s).then((f) => (fwd = f)).catch((e) => (fwdError = (e as Error).message));
	});

	const groups = $derived.by(() => {
		const out: { date: string; items: Brief[] }[] = [];
		for (const b of briefs ?? []) {
			const last = out[out.length - 1];
			if (last?.date === b.date) last.items.push(b);
			else out.push({ date: b.date, items: [b] });
		}
		return out;
	});
	const stats = $derived.by(() => {
		const list = briefs ?? [];
		const kept = list.filter((b) => b.status === 'approved' || b.status === 'edited');
		const themed = kept.filter((b) => b.mode === 'narrative');
		const agree = themed.filter((b) => b.theme_final === b.theme_suggested).length;
		return { n: list.length, kept: kept.length, agree: themed.length ? Math.round((agree / themed.length) * 100) : null };
	});

	function f(b: Brief, h: string): number | null | undefined {
		if (!fwd) return undefined;            // still loading
		return fwd[String(b.id)]?.[h] ?? null;  // null = not due yet or no price
	}
</script>

<main class="page">
	<div class="header-row">
		<div>
			<div class="eyebrow">History</div>
			<h1>Past briefs</h1>
			<div class="sub">Every brief with its final theme and what the stock did afterwards.</div>
		</div>
	</div>

	<div class="filters">
		<input class="input" placeholder="Ticker" bind:value={ticker} aria-label="Ticker" />
		<select class="select-native" bind:value={theme} aria-label="Theme">
			<option value="">Any theme</option>
			{#each themes as t (t.name)}<option value={t.name}>{t.name}</option>{/each}
		</select>
		<select class="select-native" bind:value={status} aria-label="Status">
			{#each STATUSES as s (s.v)}<option value={s.v}>{s.label}</option>{/each}
		</select>
		<select class="select-native" bind:value={days} aria-label="Range">
			{#each RANGES as r (r.days)}<option value={r.days}>{r.label}</option>{/each}
		</select>
		<div class="summary">
			<span><b>{stats.n}</b> briefs</span>·<span><b>{stats.kept}</b> approved</span>
			{#if stats.agree !== null}·<span>theme agreement <b>{stats.agree}%</b></span>{/if}
		</div>
	</div>

	{#if error}<div class="notice err"><b>Error</b><span>{error}</span></div>{/if}
	{#if fwdError}<div class="notice"><b>Forward returns unavailable.</b><span>{fwdError}</span></div>{/if}

	<div class="card">
		{#if briefs === null}
			<Skeleton lines={6} />
		{:else if !briefs.length}
			<div class="empty">No briefs match these filters.</div>
		{:else}
			<table>
				<thead>
					<tr>
						<th>Ticker</th><th>Final theme</th><th class="r">Move</th>
						<th class="r">+5D</th><th class="r">+20D</th><th class="r">+60D</th><th>Status</th><th></th>
					</tr>
				</thead>
				<tbody>
					{#each groups as g (g.date)}
						<tr class="daterow"><td colspan="8">{sessionDate(g.date)}</td></tr>
						{#each g.items as b (b.id)}
							<tr class="click" onclick={() => goto(`/brief/${b.id}`)}>
								<td><div class="tk">{b.ticker}</div><div class="co">{b.company}</div></td>
								<td>
									{#if b.mode === 'data_card'}<span class="faint">Data card</span>
									{:else}
										{b.theme_final ?? b.theme_suggested ?? 'No clear theme'}
										{#if b.status === 'approved' || b.status === 'edited'}
											{#if b.theme_final === b.theme_suggested}<span class="match yes">✓ agreed</span>
											{:else}<span class="match no">changed from {b.theme_suggested ?? 'none'}</span>{/if}
										{/if}
									{/if}
								</td>
								<td class="r num {signClass(b.change_pct)}">{pct(b.change_pct)}</td>
								{#each ['5', '20', '60'] as h (h)}
									{@const v = f(b, h)}
									<td class="r num {signClass(v)}">{v === undefined ? '…' : v === null ? '' : pct(v)}{#if v === null}<span class="pending">—</span>{/if}</td>
								{/each}
								<td><StatusChip brief={b} /></td>
								<td class="r"><a class="link" href="/brief/{b.id}" onclick={(e) => e.stopPropagation()}>Open →</a></td>
							</tr>
						{/each}
					{/each}
				</tbody>
			</table>
		{/if}
	</div>
	<p class="disclaimer foot">Forward returns are close-to-close over NYSE sessions after the brief date. A research check on the theme calls, not a trading signal.</p>
</main>

<style>
	.filters { display: flex; gap: 10px; margin-bottom: 16px; align-items: center; flex-wrap: wrap; }
	.filters .input { width: 140px; text-transform: uppercase; }
	.filters .input::placeholder { text-transform: none; }
	.summary { display: flex; gap: 8px; margin-left: auto; font-size: 13px; color: var(--muted); }
	.summary b { color: var(--ink); }
	.match { font-size: 12px; margin-left: 6px; }
	.match.no { color: var(--amber); }
	.match.yes { color: var(--up); }
	.pending { color: var(--faint); }
	.daterow td { background: var(--surface-alt); font-size: 11px; font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase; color: var(--muted); padding: 7px 16px; }
	.foot { margin-top: 14px; }
</style>
