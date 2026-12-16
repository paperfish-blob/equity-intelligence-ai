<script lang="ts">
	import '../app.css';
	import favicon from '#lib/assets/favicon.svg';
	import { page } from '$app/state';
	import { api } from '#lib/api.ts';
	import { providerName } from '#lib/format.ts';
	import type { Provider } from '#lib/types.ts';
	import type { LayoutProps } from './$types';

	let { children }: LayoutProps = $props();

	const nav = [
		{ href: '/', label: 'Tonight', match: (p: string) => p === '/' || p.startsWith('/brief') },
		{ href: '/history', label: 'History', match: (p: string) => p.startsWith('/history') },
		{ href: '/eval', label: 'Eval', match: (p: string) => p.startsWith('/eval') }
	];

	let health = $state<{ ok: boolean; llm: boolean; provider: Provider } | null>(null);
	$effect(() => {
		api.health().then((h) => (health = { ok: h.status === 'ok', llm: h.llm, provider: h.provider })).catch(() => (health = { ok: false, llm: false, provider: 'claude' }));
	});
</script>

<svelte:head>
	<link rel="icon" href={favicon} />
</svelte:head>

<header class="topbar">
	<a class="brand" href="/"><span class="mark"></span>Leader Analyst</a>
	<nav class="nav">
		{#each nav as n (n.href)}
			<a href={n.href} class:on={n.match(page.url.pathname)}>{n.label}</a>
		{/each}
	</nav>
	<div class="right">
		{#if health}
			<span class="dot" class:bad={!health.ok}>{health.ok ? 'API connected' : 'API offline'}</span>
			{#if health.ok}
				<span class="dot" class:warn={!health.llm} title={health.llm ? '' : health.provider === 'groq' ? 'Set GROQ_API_KEY' : 'Run `ant auth login` or set ANTHROPIC_API_KEY'}>
					{providerName(health.provider)} {health.llm ? 'ready' : 'not configured'}
				</span>
			{/if}
		{/if}
	</div>
</header>

{@render children()}

<style>
	.topbar {
		display: flex; align-items: center; gap: 28px; height: 56px; padding: 0 32px;
		background: var(--surface); border-bottom: 1px solid var(--border); position: sticky; top: 0; z-index: 10;
	}
	.brand { display: flex; align-items: center; gap: 9px; font-weight: 700; letter-spacing: -0.01em; text-decoration: none; }
	.mark { width: 18px; height: 18px; border-radius: 5px; background: linear-gradient(135deg, var(--accent), #a3acff); }
	.nav { display: flex; gap: 4px; }
	.nav a { padding: 6px 12px; border-radius: 8px; color: var(--muted); text-decoration: none; font-weight: 520; }
	.nav a:hover { color: var(--ink); }
	.nav a.on { background: var(--surface-alt); color: var(--ink); }
	.right { margin-left: auto; display: flex; align-items: center; gap: 16px; font-size: 12px; color: var(--muted); }
	.dot { display: inline-flex; align-items: center; gap: 6px; }
	.dot::before { content: ''; width: 7px; height: 7px; border-radius: 50%; background: var(--up); }
	.dot.warn::before { background: var(--amber); }
	.dot.bad::before { background: var(--red); }
</style>
