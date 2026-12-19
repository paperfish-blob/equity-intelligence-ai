<script lang="ts">
	import { RULES } from '../rules.ts';
	import type { Explain } from '../types.ts';

	let { explain, total, onrules }: { explain: Explain; total: number; onrules: () => void } = $props();
</script>

<section class="card">
	<div class="card-hd">
		<h2>Checks on this draft</h2>
		{#if explain.checks}<span class="muted s num">{total - explain.blocked.length} of {total} sentences passed</span>{/if}
	</div>
	{#if explain.checks}
		{#each RULES as r (r.key)}
			{@const n = explain.checks[r.key]}
			<div class="chk" class:bad={n} class:na={n === null}>
				<span class="m">{n === null ? '–' : n ? '✗' : '✓'}</span><span>{r.label}</span>
				<span class="res num">{n === null ? (r.key === 'news' ? 'No reason given' : 'Nothing to check') : n ? `${n} blocked` : 'Passed'}</span>
			</div>
		{/each}
	{:else}
		<div class="none muted">The AI didn't write anything to check.</div>
	{/if}
	<div class="foot"><button type="button" class="textbtn" onclick={onrules}>See details and how each check works</button></div>
</section>

<style>
	.s { font-size: 12px; }
	.chk { display: grid; grid-template-columns: 20px 1fr auto; gap: 8px; padding: 11px 18px; border-bottom: 1px solid var(--border); font-size: 13px; }
	.m { color: var(--up); font-weight: 700; }
	.res { color: var(--muted); }
	.bad { background: var(--red-bg); font-weight: 600; }
	.bad .m, .bad .res { color: var(--red); }
	.na .m { color: var(--faint); }
	.none { padding: 14px 18px; border-bottom: 1px solid var(--border); font-size: 13px; }
	.foot { padding: 13px 18px; }
</style>
