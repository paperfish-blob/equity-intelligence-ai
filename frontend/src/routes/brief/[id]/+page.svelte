<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { api } from '#lib/api.ts';
	import { SECTIONS, clock, pct, presetLabel, sessionDate, signClass, typing } from '#lib/format.ts';
	import BlockedReasons from '#lib/components/BlockedReasons.svelte';
	import ChecksCard from '#lib/components/ChecksCard.svelte';
	import ClaimRow from '#lib/components/ClaimRow.svelte';
	import DataCard from '#lib/components/DataCard.svelte';
	import FundamentalsTable from '#lib/components/FundamentalsTable.svelte';
	import Headlines from '#lib/components/Headlines.svelte';
	import PriceChart from '#lib/components/PriceChart.svelte';
	import RulesPanel from '#lib/components/RulesPanel.svelte';
	import Skeleton from '#lib/components/Skeleton.svelte';
	import SourcePanel from '#lib/components/SourcePanel.svelte';
	import SourcesCard from '#lib/components/SourcesCard.svelte';
	import StatusChip from '#lib/components/StatusChip.svelte';
	import ThemeSelect from '#lib/components/ThemeSelect.svelte';
	import type { BriefDetail, Theme } from '#lib/types.ts';

	const NO_THEME = 'No clear theme';
	const id = $derived(Number(page.params.id));

	let d = $state<BriefDetail | null>(null);
	let themes = $state<Theme[]>([]);
	let error = $state<string | null>(null);
	let busy = $state(false);
	let seconds = $state(0);
	let active = $state<string | null>(null);
	let editing = $state(false);
	let texts = $state<Record<string, string>>({});
	let removed = $state<Record<string, boolean>>({});
	let theme = $state(NO_THEME);
	let showRules = $state(false);

	$effect(() => {
		api.themes().then((t) => (themes = t)).catch(() => {});
	});

	// Load the brief whenever the route id changes, and restart the review timer.
	$effect(() => {
		const bid = id;
		d = null;
		error = null;
		active = null;
		editing = false;
		seconds = 0;
		showRules = false;
		api.brief(bid).then((r) => {
			if (bid !== id) return;
			d = r;
			texts = Object.fromEntries(r.brief.claims.map((c) => [c.id, c.text]));
			removed = Object.fromEntries(r.brief.claims.map((c) => [c.id, false]));
			theme = r.brief.theme_final ?? r.brief.theme_suggested ?? NO_THEME;
			const firstNews = r.brief.claims.find((c) => c.section === 'catalyst' && c.status === 'verified')?.source_ids[0];
			active = r.brief.mode === 'narrative' ? firstNews ?? null : null;
		}).catch((e) => (error = (e as Error).message));

		// Time spent with the brief in view: the north-star metric.
		const t = setInterval(() => { if (document.visibilityState === 'visible') seconds += 1; }, 1000);
		return () => clearInterval(t);
	});

	const brief = $derived(d?.brief);
	const why = $derived(new Map((d?.explain.blocked ?? []).map((b) => [b.claim_id, b])));
	const oldPrices = $derived(d?.explain.prices_as_of ?? null);
	// The unused shared facts are included so their chips in the sources card open the Source panel too.
	const ev = $derived(new Map([...(d?.evidence ?? []), ...(d?.unused_shared ?? [])].map((e) => [e.source_id, e])));
	const pos = $derived(d ? d.run_briefs.findIndex((b) => b.id === id) : -1);
	const claimsBy = $derived.by(() => {
		const out: Record<string, NonNullable<typeof brief>['claims']> = {};
		for (const c of brief?.claims ?? []) (out[c.section] ??= []).push(c);
		return out;
	});
	const activeClaim = $derived(brief?.claims.find((c) => active && c.source_ids.includes(active)) ?? null);
	const counts = $derived({
		ok: brief?.claims.filter((c) => c.status === 'verified').length ?? 0,
		total: brief?.claims.length ?? 0
	});

	function select(sid: string) {
		active = active === sid ? null : sid;
	}

	async function flag(claimId: string, on: boolean) {
		if (!d) return;
		const bid = id;
		try {
			const r = await api.flagBlock(bid, claimId, on);
			if (d && bid === id) d.flags = r.flags;
		} catch (e) {
			error = (e as Error).message;
		}
	}

	function neighbour(step: 1 | -1, pendingOnly = false) {
		if (!d) return null;
		const list = d.run_briefs;
		for (let i = pos + step; i >= 0 && i < list.length; i += step) {
			if (!pendingOnly || list[i].status === 'pending_review') return list[i];
		}
		return null;
	}

	async function submit(action: 'approve' | 'edit' | 'reject') {
		if (!brief || busy) return;
		busy = true;
		error = null;
		const narrative = brief.mode === 'narrative';
		try {
			await api.review(brief.id, {
				action,
				seconds_open: seconds,
				theme_final: narrative && action !== 'reject' ? theme : undefined,
				edits: action === 'edit'
					? brief.claims.filter((c) => !removed[c.id] && texts[c.id] !== c.text).map((c) => ({ id: c.id, text: texts[c.id].trim() }))
					: [],
				removed_claim_ids: action === 'edit' ? Object.keys(removed).filter((k) => removed[k]) : []
			});
			const next = neighbour(1, true) ?? neighbour(-1, true);
			goto(next ? `/brief/${next.id}` : '/');
		} catch (e) {
			error = (e as Error).message;
		} finally {
			busy = false;
		}
	}

	function cancelEdit() {
		editing = false;
		if (!brief) return;
		texts = Object.fromEntries(brief.claims.map((c) => [c.id, c.text]));
		removed = Object.fromEntries(brief.claims.map((c) => [c.id, false]));
	}

	function onkey(e: KeyboardEvent) {
		if (!brief || showRules) return;
		if (editing && e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); submit('edit'); return; }
		if (editing && e.key === 'Escape') { cancelEdit(); return; }
		if (typing(e) || e.metaKey || e.ctrlKey || e.altKey) return;
		// Enter on a focused button or link means that control, not "approve".
		if (e.key === 'Enter' && (e.target as HTMLElement | null)?.closest('button, a')) return;
		const k = e.key.toLowerCase();
		if (e.key === 'Enter') { e.preventDefault(); submit(editing ? 'edit' : 'approve'); }
		else if (k === 'e' && brief.mode === 'narrative') { e.preventDefault(); editing = true; }
		else if (k === 'r') submit('reject');
		else if (k === 'j') { const n = neighbour(1); if (n) goto(`/brief/${n.id}`); }
		else if (k === 'k') { const n = neighbour(-1); if (n) goto(`/brief/${n.id}`); }
	}
</script>

<svelte:window onkeydown={onkey} />

<main class="page">
	<div class="crumbs">
		<a href="/">← Tonight</a>
		{#if d && pos >= 0}<span>/</span><span>{pos + 1} of {d.run_briefs.length}</span>{/if}
	</div>

	{#if error}<div class="notice err"><b>Error</b><span>{error}</span></div>{/if}

	{#if !brief}
		{#if !error}<div class="card"><Skeleton lines={8} /></div>{/if}
	{:else}
		<div class="header-row">
			<div>
				<div class="title-row">
					<h1>{brief.ticker}</h1>
					<span class="big-move num {signClass(brief.change_pct)}">{pct(brief.change_pct)}</span>
					{#each brief.presets as p (p)}<span class="tag">{presetLabel(p)}</span>{/each}
					<StatusChip {brief} />
				</div>
				<div class="sub">
					{[brief.company, ev.get('fund:industry')?.display, ev.get('px:close') ? `close ${ev.get('px:close')?.display}${oldPrices ? ` on ${sessionDate(oldPrices)}` : ''}` : null,
						oldPrices ? null : sessionDate(brief.date)]
						.filter(Boolean).join(' · ')}
				</div>
			</div>
			<div class="tools">
				<button type="button" class="btn" onclick={() => (showRules = true)}>Checks on this brief</button>
				<div class="timer" title="Time with this brief open">⏱ {clock(seconds)} open</div>
			</div>
		</div>

		{#if oldPrices}
			<div class="notice">
				<b>Prices are from {sessionDate(oldPrices)}.</b>
				<span>The {sessionDate(brief.date)} close wasn't available for this run, so this isn't that day's move.</span>
			</div>
		{/if}

		<div class="grid">
			<div class:stack={brief.mode === 'data_card'}>
				{#if brief.mode === 'data_card'}
					<BlockedReasons {brief} explain={d!.explain} flags={d!.flags} {active} onselect={select} onflag={flag} />
					<DataCard {brief} evidence={d!.evidence} {active} onselect={select} />
					<p class="disclaimer">{brief.footer}</p>
				{:else}
					<div class="card brief">
						{#each SECTIONS as s (s.key)}
							{#if claimsBy[s.key]?.length || s.key === 'theme'}
								<section class="sec">
									<div class="eyebrow">{s.label}</div>
									{#if s.key === 'theme'}
										<div class="themepick"><ThemeSelect {themes} bind:value={theme} suggested={brief.theme_suggested ?? NO_THEME} /></div>
									{/if}
									{#each claimsBy[s.key] ?? [] as c (c.id)}
										<ClaimRow claim={c} {editing} bind:text={texts[c.id]} bind:removed={removed[c.id]} {active} onselect={select} big={s.key === 'move'} why={why.get(c.id)} />
									{/each}
									{#if s.key === 'fundamentals'}
										<FundamentalsTable evidence={d!.evidence} {active} onselect={select} />
									{/if}
								</section>
							{/if}
						{/each}
						<div class="meta">
							<span class="disclaimer">{brief.footer}</span>
							<span class="disclaimer">
								{[`${counts.ok} of ${counts.total} claims verified`, counts.total - counts.ok ? `${counts.total - counts.ok} blocked` : '',
									`prompt ${brief.prompt_version}`, brief.model ?? ''].filter(Boolean).join(' · ')}
							</span>
						</div>
					</div>
				{/if}
			</div>

			<aside class="side">
				{#snippet source()}
					<SourcePanel evidence={active ? ev.get(active) ?? null : null} claim={activeClaim} why={activeClaim ? why.get(activeClaim.id) : undefined}
						age={active ? d!.news_age[active] ?? null : null} freshDays={d!.freshness_days} />
				{/snippet}
				{#if brief.mode === 'data_card'}
					{#if active}{@render source()}{/if}
					<ChecksCard explain={d!.explain} total={brief.claims.length} onrules={() => (showRules = true)} />
					{#key brief.id}
						<Headlines {brief} evidence={d!.evidence} newsAge={d!.news_age} freshDays={d!.freshness_days} {active} onselect={select} />
					{/key}
					<PriceChart ticker={brief.ticker} until={brief.date} />
				{:else}
					<PriceChart ticker={brief.ticker} until={brief.date} />
					{@render source()}
					{#key brief.id}
						<SourcesCard {brief} evidence={d!.evidence} shared={d!.shared_sources} sharedUnused={d!.unused_shared}
							newsAge={d!.news_age} freshDays={d!.freshness_days} {active} onselect={select} />
					{/key}
				{/if}
			</aside>
		</div>
	{/if}
</main>

{#if brief}
	<RulesPanel bind:open={showRules} {brief} explain={d!.explain} evidence={ev} newsAge={d!.news_age} freshDays={d!.freshness_days} />
	<div class="actionbar">
		{#if editing}
			<button class="btn" onclick={cancelEdit} disabled={busy}>Cancel <span class="kbd">Esc</span></button>
			<span class="muted s">Edit claim text, or tick Remove to drop a claim. Numbers you add are not re-verified.</span>
			<span class="spacer"></span>
			<button class="btn primary" onclick={() => submit('edit')} disabled={busy}>Save &amp; approve <span class="kbd">⌘⏎</span></button>
		{:else}
			<button class="btn danger" onclick={() => submit('reject')} disabled={busy}>Reject <span class="kbd">R</span></button>
			<span class="muted s">J / K next · previous</span>
			<span class="spacer"></span>
			{#if brief.mode === 'narrative'}
				<button class="btn" onclick={() => (editing = true)} disabled={busy}>Edit <span class="kbd">E</span></button>
			{/if}
			<button class="btn primary" onclick={() => submit('approve')} disabled={busy}>
				{brief.mode === 'data_card' ? 'Approve card' : 'Approve'} <span class="kbd">⏎</span>
			</button>
		{/if}
	</div>
{/if}

<style>
	.page { padding-bottom: 96px; }
	.crumbs { display: flex; align-items: center; gap: 10px; color: var(--muted); margin-bottom: 14px; }
	.crumbs a { text-decoration: none; }
	.crumbs a:hover { color: var(--ink); }
	.title-row { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; }
	.big-move { font-size: 22px; font-weight: 650; }
	.header-row { flex-wrap: wrap; }
	.tools { display: flex; align-items: center; gap: 10px; }
	.timer { font: 13px var(--mono); color: var(--muted); padding: 6px 10px; border: 1px solid var(--border); border-radius: 8px; background: var(--surface); }
	.grid { display: grid; grid-template-columns: minmax(0, 1fr) 440px; gap: 20px; align-items: start; }
	.grid > div { min-width: 0; }
	.brief { padding: 6px 26px 22px; }
	.sec { padding: 18px 0; border-bottom: 1px solid var(--border); }
	.sec .eyebrow { margin-bottom: 10px; }
	.themepick { margin-bottom: 10px; }
	.meta { display: flex; justify-content: space-between; gap: 16px; padding-top: 16px; }
	.side { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
	.stack { display: flex; flex-direction: column; gap: 20px; }
	.s { font-size: 12px; }
	@media (max-width: 1100px) {
		.grid { grid-template-columns: 1fr; }
	}
</style>
