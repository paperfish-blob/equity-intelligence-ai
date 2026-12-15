<script lang="ts">
	import type { Backtest } from '../types.ts';

	let { data }: { data: Backtest } = $props();
	let canvas = $state<HTMLCanvasElement>();

	$effect(() => {
		const node = canvas;
		const bt = data;
		if (!node) return;
		let chart: { destroy(): void } | null = null;
		let cancelled = false;
		import('chart.js').then(({ Chart, BarController, BarElement, CategoryScale, LinearScale, Tooltip, Legend }) => {
			if (cancelled) return;
			Chart.register(BarController, BarElement, CategoryScale, LinearScale, Tooltip, Legend);
			const hs = bt.horizons.map(String);
			const val = (s: Backtest['tagged'], h: string) => s[h]?.mean ?? null;
			chart = new Chart(node, {
				type: 'bar',
				data: {
					labels: hs.map((h) => `+${h} sessions`),
					datasets: [
						{ label: 'Theme-tagged', data: hs.map((h) => val(bt.tagged, h)), backgroundColor: '#5b6cff', borderRadius: 4 },
						{ label: 'Equal-weight (all candidates)', data: hs.map((h) => val(bt.equal_weight, h)), backgroundColor: 'rgba(12,13,16,0.22)', borderRadius: 4 }
					]
				},
				options: {
					responsive: true,
					maintainAspectRatio: false,
					plugins: {
						legend: { position: 'bottom', labels: { boxWidth: 10, font: { size: 12 } } },
						tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${c.parsed.y === null ? '—' : c.parsed.y.toFixed(2) + '%'}` } }
					},
					scales: {
						y: { ticks: { callback: (v) => `${v}%` }, grid: { color: 'rgba(12,13,16,0.06)' } },
						x: { grid: { display: false } }
					}
				}
			});
		});
		return () => { cancelled = true; chart?.destroy(); };
	});
</script>

<div class="wrap"><canvas bind:this={canvas} aria-label="Average forward return: theme-tagged vs equal-weight"></canvas></div>

<style>
	.wrap { position: relative; height: 240px; padding: 12px 18px; }
</style>
