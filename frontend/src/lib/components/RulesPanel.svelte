<script lang="ts">
	import { RULES } from '../rules.ts';
	import { sessionDate } from '../format.ts';
	import type { Brief, CheckKey, Evidence, Explain } from '../types.ts';

	let {
		open = $bindable(false), brief, explain, evidence, newsAge, freshDays
	}: {
		open?: boolean; brief: Brief; explain: Explain; evidence: Map<string, Evidence>;
		newsAge: Record<string, number>; freshDays: number;
	} = $props();

	let dialog: HTMLDialogElement;
	$effect(() => {
		if (open && !dialog.open) dialog.showModal();
		else if (!open && dialog.open) dialog.close();
	});

	// Which "How it works" boxes are open. They start closed, so the brief's own results come first.
	let shown = $state<Partial<Record<CheckKey, boolean>>>({});

	type Seg = { t: string; code?: boolean };
	type Tone = 'ok' | 'bad' | 'na';

	const count = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
	const words = (t: string): Seg[] => [{ t }];

	const n = $derived(brief.claims.length);
	const blockedN = $derived(explain.blocked.length);
	const res = $derived(explain.results);

	const summary = $derived.by((): { tone: Tone | 'warn'; title: string; text: string } => {
		if (!n) return {
			tone: 'bad', title: "The AI didn't write anything to check",
			text: explain.causes.map((c) => c.text).join(' ') || brief.fallback_reasons.join('; ')
		};
		if (brief.mode === 'data_card') return {
			tone: 'bad', title: `${n - blockedN} of ${count(n, 'sentence')} passed`,
			text: 'This is a data card, not a full brief. The reason is below.'
		};
		if (!blockedN) return {
			tone: 'ok', title: `All ${count(n, 'sentence')} passed every check`,
			text: "Nothing was blocked, so this is the AI's full draft. You still decide whether it's right."
		};
		return {
			tone: 'warn', title: `${n - blockedN} of ${count(n, 'sentence')} passed`,
			text: `${count(blockedN, 'blocked sentence')} ${blockedN === 1 ? 'is' : 'are'} left out of the brief.`
		};
	});

	/** A passed reason's headline and how old it was, in words. */
	function newsDetail(): Seg[] {
		const passed = brief.claims.filter((c) => c.section === 'catalyst' && c.status === 'verified' && !c.edited);
		if (passed.length !== 1) {
			return words(`Each cites a headline from the last ${freshDays} trading days, and a second AI found the claim in it.`);
		}
		const id = passed[0].source_ids.find((s) => s.startsWith('news:'));
		const age = id ? newsAge[id] : undefined;
		if (!id || age === undefined) return words('It cites a recent headline, and a second AI found the claim in it.');
		const when = age === 0 ? 'the same day' : `${count(age, 'trading day')} earlier`;
		return [{ t: id, code: true },
			{ t: ` was published ${when} (limit: ${freshDays} trading days), and a second AI found the claim in the headline.` }];
	}

	function themeDetail(): Seg[] {
		const c = brief.claims.find((x) => x.section === 'theme' && x.status === 'verified');
		const id = c?.source_ids.find((s) => s.startsWith('theme:') || s === 'fund:industry');
		if (!id) return words('It cites the industry or the theme’s ETFs.');
		const e = evidence.get(id);
		return [{ t: 'Cites ' }, { t: id, code: true }, { t: e ? ` (${e.display}).` : '.' }];
	}

	const blockedText: Record<CheckKey, (b: number) => string> = {
		source: (b) => `${count(b, 'sentence')} cited nothing, or a source the app never collected.`,
		number: (b) => `${count(b, 'sentence')} had a number that didn't match its source.`,
		date: (b) => `${count(b, 'sentence')} mentioned a date that isn't in its source.`,
		news: (b) => `${b === 1 ? "1 reason wasn't" : `${b} reasons weren't`} backed by a recent headline.`,
		theme: () => "The theme sentence didn't cite the industry or the theme's ETFs.",
		advice: (b) => `${count(b, 'sentence')} sounded like advice.`
	};

	/** What one check found on this brief: a short result and a line with real values from it. */
	function result(key: CheckKey): { tone: Tone; outcome: string; detail: Seg[] } {
		if (!res) return { tone: 'na', outcome: '', detail: [] };
		const { applies, passed, blocked } = res.per_check[key];
		const notRun = applies - passed - blocked;
		const unit = key === 'news' ? 'reason' : 'sentence';
		const skipped = notRun
			? ` ${count(notRun, `more ${unit}`, `more ${unit}s`)} ${notRun === 1 ? "wasn't" : "weren't"} checked: already blocked by an earlier check.`
			: '';

		if (!applies) {
			if (!n) return { tone: 'na', outcome: 'Nothing to check', detail: words("The AI didn't write anything to check.") };
			if (key === 'news') return { tone: 'na', outcome: 'No reason given', detail: words("The AI didn't give a reason for the move.") };
			if (key === 'theme') return { tone: 'na', outcome: 'Nothing to check', detail: words("There's no theme sentence.") };
			return { tone: 'na', outcome: 'Nothing to check', detail: words("The AI didn't write anything to check.") };
		}
		if (blocked) return { tone: 'bad', outcome: `✗ ${blocked} blocked`, detail: words(blockedText[key](blocked) + skipped) };
		if (!passed) {
			return { tone: 'na', outcome: 'Not checked', detail: words(notRun === 1
				? `The only ${unit} it applies to was already blocked by an earlier check.`
				: `All ${notRun} ${unit}s it applies to were already blocked by an earlier check.`) };
		}
		if (key === 'date' && !res.date_sentences) return { tone: 'na', outcome: 'Nothing to check', detail: words('No sentence mentions a date.') };
		if (key === 'number' && !res.numbers.total) return { tone: 'na', outcome: 'Nothing to check', detail: words('No sentence has a number to check.') };

		const outcome = notRun ? `✓ ${passed} passed`
			: key === 'number' ? `✓ ${res.numbers.ok} of ${count(res.numbers.total, 'number')}`
			: key === 'theme' ? '✓ Passed'
			: `✓ ${passed} of ${count(applies, unit)}`;
		const ex = res.number_example;
		const detail: Seg[] = {
			source: () => words(`${count(res.source_tags, 'source tag')}, all pointing to data the app collected.`),
			number: () => ex
				? [{ t: `For example, “${ex.text}” matches ` }, { t: ex.source_id, code: true }, { t: ` = ${ex.display}.` }]
				: words(`${count(res.numbers.total, 'number')}, each matching its source.`),
			date: () => words(`${count(res.date_sentences, 'sentence')} ${res.date_sentences === 1 ? 'mentions' : 'mention'} a date, each found in its source.`),
			news: newsDetail,
			theme: themeDetail,
			advice: () => words('The word filter and the AI check found no buy, sell, target or entry language.')
		}[key]();
		return { tone: 'ok', outcome, detail: skipped ? [...detail, { t: skipped }] : detail };
	}

	const rows = $derived(RULES.map((r) => ({ ...r, ...result(r.key) })));

	const card = $derived.by(() => {
		const reasons = brief.claims.filter((c) => c.section === 'catalyst' && c.status === 'verified').length;
		const moveOk = brief.claims.find((c) => c.section === 'move')?.status === 'verified';
		const fewBlocked = blockedN <= explain.max_blocked;
		return [
			{ label: 'At least one reason for the move passed', ok: reasons > 0, value: reasons ? `✓ ${reasons}` : '✗ None' },
			{ label: 'The price-move sentence passed', ok: moveOk, value: moveOk ? '✓' : '✗' },
			{ label: `No more than ${explain.max_blocked} sentences blocked`, ok: fewBlocked, value: `${fewBlocked ? '✓' : '✗'} ${blockedN} blocked` }
		];
	});
</script>

<!-- A click on the dialog itself, not its contents, is a click on the backdrop. -->
<dialog bind:this={dialog} aria-labelledby="rules-title" onclose={() => (open = false)} onclick={(e) => { if (e.target === dialog) open = false; }}>
	<div class="in">
		<div class="hd">
			<div>
				<h2 id="rules-title">Checks on this brief</h2>
				<p class="muted">
					{brief.ticker} · {sessionDate(brief.date)} ·
					{n ? `the ${count(n, 'sentence')} the AI wrote, checked before you saw them` : 'no AI draft to check'}
				</p>
			</div>
			<button type="button" class="btn" onclick={() => (open = false)}>Close</button>
		</div>

		<div class="summary {summary.tone}">
			<span class="icon" aria-hidden="true">{summary.tone === 'ok' ? '✓' : summary.tone === 'warn' ? '!' : '✗'}</span>
			<div>
				<div class="st">{summary.title}</div>
				<div class="sx">{summary.text}</div>
			</div>
		</div>

		{#if !res}
			<div class="notice stale"><b>Restart the API to see this brief's results.</b><span>Until then, only the rules are shown.</span></div>
		{/if}

		<section>
			<h3>Each check, on this brief</h3>
			{#each rows as r (r.key)}
				<div class="rule">
					<div class="t">
						<span>{r.label}</span>
						{#if r.outcome}<span class="res {r.tone}">{r.outcome}</span>{/if}
					</div>
					{#if r.detail.length}
						<p>{#each r.detail as s, i (i)}{#if s.code}<code>{s.t}</code>{:else}{s.t}{/if}{/each}</p>
					{/if}
					<button type="button" class="how" aria-expanded={!!shown[r.key]} aria-controls="how-{r.key}"
						onclick={() => (shown[r.key] = !shown[r.key])}>
						{shown[r.key] ? 'Hide how it works' : 'How it works'}<span aria-hidden="true">{shown[r.key] ? ' ⌃' : ' ›'}</span>
					</button>
					{#if shown[r.key]}
						<div class="box" id="how-{r.key}">
							<div>{r.about(freshDays)}</div>
							<div class="lbl">{r.examples.length === 1 ? 'Made-up example' : 'Made-up examples'}, not from this brief</div>
							{#each r.examples as x (x.text)}
								<div class="ex"><span class:xok={x.ok} class:xno={!x.ok}>{x.ok ? '✓' : '✗'}</span> {x.text}</div>
							{/each}
						</div>
					{/if}
				</div>
			{/each}
		</section>

		<section class="card-q">
			<div class="t">
				<h3>Would this be a data card?</h3>
				<span class="res {brief.mode === 'data_card' ? 'bad' : 'ok'}">
					{brief.mode === 'data_card' ? "Yes, it's a data card" : "No, it's a full brief"}
				</span>
			</div>
			{#if n}
				<p>A brief needs all three of these.</p>
				{#each card as c (c.label)}
					<div class="cond"><span>{c.label}</span><span class:okv={c.ok} class:nov={!c.ok}>{c.value}</span></div>
				{/each}
				{#if brief.mode === 'narrative'}
					<p>The AI wrote a draft and the day's closing price was available, so neither of the other fallbacks applied.</p>
				{/if}
			{:else}
				{#each explain.causes as c (c.key)}<p>{c.text}</p>{:else}{#each brief.fallback_reasons as r, i (i)}<p>{r}</p>{/each}{/each}
			{/if}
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
		position: sticky; top: 0; z-index: 1; background: var(--surface); padding: 20px 24px 16px; border-bottom: 1px solid var(--border);
		display: flex; justify-content: space-between; align-items: flex-start; gap: 16px;
	}
	.hd h2 { font-size: 18px; }
	.hd p { font-size: 12px; margin-top: 3px; }
	.summary { margin: 20px 24px 0; padding: 14px 16px; border-radius: var(--radius); display: flex; gap: 12px; align-items: flex-start; }
	.summary.ok { background: var(--up-bg); }
	.summary.warn { background: var(--amber-bg); }
	.summary.bad, .summary.na { background: var(--red-bg); }
	.icon { flex: none; display: grid; place-items: center; width: 24px; height: 24px; border-radius: 50%; color: #fff; font-weight: 700; font-size: 13px; }
	.ok .icon { background: var(--up); }
	.warn .icon { background: var(--amber); }
	.bad .icon, .na .icon { background: var(--red); }
	.st { font-size: 15px; font-weight: 650; }
	.sx { font-size: 13px; color: var(--muted); margin-top: 2px; }
	.stale { margin: 12px 24px 0; }
	section { padding: 18px 24px 8px; }
	h3 { font-size: 14px; font-weight: 650; }
	.rule { padding: 14px 0; border-bottom: 1px solid var(--border); }
	.rule:last-child { border-bottom: 0; }
	p { margin-top: 4px; font-size: 13px; color: var(--muted); }
	.t { display: flex; justify-content: space-between; align-items: baseline; gap: 10px; font-weight: 620; }
	.res { font-size: 12px; font-weight: 600; padding: 2px 8px; border-radius: 6px; white-space: nowrap; }
	.res.ok { color: var(--up); background: var(--up-bg); }
	.res.bad { color: var(--red); background: var(--red-bg); }
	.res.na { color: var(--muted); background: var(--surface-alt); }
	code { color: var(--accent); background: var(--accent-bg); }
	.how { margin-top: 4px; min-height: 28px; padding: 0; border: 0; background: none; color: var(--accent); font-size: 13px; font-weight: 600; }
	.how:hover { text-decoration: underline; }
	.box { margin-top: 4px; padding: 12px 14px; border-radius: 10px; background: var(--surface-alt); font-size: 13px; }
	.lbl { margin-top: 10px; font-size: 12px; font-weight: 650; color: var(--muted); }
	.ex { margin-top: 4px; }
	.xok { color: var(--up); font-weight: 700; }
	.xno { color: var(--red); font-weight: 700; }
	.card-q { border-top: 1px solid var(--border); margin-top: 8px; padding-bottom: 24px; }
	.card-q .t { align-items: center; }
	.cond { display: flex; justify-content: space-between; gap: 12px; padding: 8px 0; border-bottom: 1px solid var(--border); font-size: 13px; }
	.okv { color: var(--up); font-weight: 600; white-space: nowrap; }
	.nov { color: var(--red); font-weight: 600; white-space: nowrap; }
</style>
