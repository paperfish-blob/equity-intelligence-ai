<script lang="ts">
	import { RULES } from '../rules.ts';
	import type { CauseKey, Explain } from '../types.ts';

	let { open = $bindable(false), explain, freshDays }: { open?: boolean; explain: Explain; freshDays: number } = $props();

	let dialog: HTMLDialogElement;
	$effect(() => {
		if (open && !dialog.open) dialog.showModal();
		else if (!open && dialog.open) dialog.close();
	});

	const causes = $derived(new Set(explain.causes.map((c) => c.key)));
	const when: { key: CauseKey; label: string; about: string }[] = $derived([
		{ key: 'no_reason', label: 'No reason passes', about: 'Every reason the AI gave was blocked, or it found none.' },
		{ key: 'too_many', label: `More than ${explain.max_blocked} sentences are blocked`, about: "Too much of the draft can't be trusted." },
		{ key: 'move', label: 'The sentence about the move is blocked', about: 'If the basic price move is wrong, nothing else is shown.' },
		{ key: 'old_prices', label: "The day's closing price isn't available", about: "The AI doesn't write about a move until it has the right day's price." },
		{ key: 'no_draft', label: "The AI couldn't write a draft", about: 'For example, a missing API key or a rate limit.' }
	]);
</script>

<!-- A click on the dialog itself, not its contents, is a click on the backdrop. -->
<dialog bind:this={dialog} aria-labelledby="rules-title" onclose={() => (open = false)} onclick={(e) => { if (e.target === dialog) open = false; }}>
	<div class="in">
		<div class="hd">
			<div>
				<h2 id="rules-title">Blocking rules</h2>
				<p class="muted">What the app checks before it shows you anything the AI wrote.</p>
			</div>
			<button type="button" class="btn" onclick={() => (open = false)}>Close</button>
		</div>

		<section>
			<div class="eyebrow">Each sentence must pass</div>
			{#each RULES as r (r.key)}
				{@const n = explain.checks?.[r.key] ?? 0}
				<div class="rule">
					<div class="t"><span>{r.label}</span>{#if n}<span class="hit">Blocked {n} here</span>{/if}</div>
					<p>{r.about(freshDays)}</p>
					{#each r.examples ?? [] as x (x.text)}
						<div class="ex"><span class:ok={x.ok} class:no={!x.ok}>{x.ok ? '✓' : '✗'}</span> {x.text}</div>
					{/each}
				</div>
			{/each}
		</section>

		<section>
			<div class="eyebrow">You get a data card instead of a brief when</div>
			{#each when as w (w.key)}
				<div class="rule">
					<div class="t"><span>{w.label}</span>{#if causes.has(w.key)}<span class="hit">This happened here</span>{/if}</div>
					<p>{w.about}</p>
				</div>
			{/each}
		</section>
	</div>
</dialog>

<style>
	dialog {
		margin: 0 0 0 auto; width: min(560px, 100vw); height: 100dvh; max-width: none; max-height: none; border: 0;
		background: var(--surface); color: var(--ink); box-shadow: -12px 0 40px rgba(12, 13, 16, 0.14);
	}
	dialog[open] { animation: slide 0.2s ease-out; }
	dialog::backdrop { background: rgba(12, 13, 16, 0.32); }
	@keyframes slide { from { transform: translateX(40px); opacity: 0; } }
	@media (prefers-reduced-motion: reduce) { dialog[open] { animation: none; } }
	.hd {
		position: sticky; top: 0; background: var(--surface); padding: 20px 24px 16px; border-bottom: 1px solid var(--border);
		display: flex; justify-content: space-between; align-items: flex-start; gap: 16px;
	}
	.hd h2 { font-size: 18px; }
	.hd p { font-size: 12px; margin-top: 3px; }
	section { padding: 20px 24px 8px; }
	.rule { padding: 14px 0; border-bottom: 1px solid var(--border); }
	.rule:last-child { border-bottom: 0; }
	.rule p { margin-top: 3px; font-size: 13px; color: var(--muted); }
	.t { display: flex; justify-content: space-between; gap: 10px; font-weight: 620; }
	.ex { margin-top: 6px; font-size: 13px; }
	.ok { color: var(--up); font-weight: 700; }
	.no { color: var(--red); font-weight: 700; }
	.hit { font-size: 12px; font-weight: 600; color: var(--red); background: var(--red-bg); padding: 2px 8px; border-radius: 6px; white-space: nowrap; }
</style>
