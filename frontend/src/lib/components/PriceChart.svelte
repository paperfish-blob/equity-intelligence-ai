<script lang="ts">
	import { api } from '../api.ts';
	import type { PriceSeries } from '../types.ts';

	let { ticker, until }: { ticker: string; until: string } = $props();

	let el = $state<HTMLDivElement>();
	let error = $state<string | null>(null);
	let loading = $state(true);

	$effect(() => {
		const node = el;
		if (!node) return;
		let chart: { remove(): void } | null = null;
		let cancelled = false;
		loading = true;
		error = null;

		Promise.all([import('lightweight-charts'), api.prices(ticker, until)])
			.then(([lc, s]: [typeof import('lightweight-charts'), PriceSeries]) => {
				if (cancelled) return;
				const css = getComputedStyle(document.documentElement);
				const c = lc.createChart(node, {
					autoSize: true,
					layout: { background: { color: 'transparent' }, textColor: css.getPropertyValue('--muted'), fontSize: 11, attributionLogo: false },
					grid: { vertLines: { visible: false }, horzLines: { color: 'rgba(12,13,16,0.05)' } },
					rightPriceScale: { borderVisible: false },
					timeScale: { borderVisible: false },
					crosshair: { mode: lc.CrosshairMode.Magnet },
					handleScroll: false,
					handleScale: false
				});
				const line = (vals: (number | null)[]) =>
					s.dates.flatMap((t, i) => (vals[i] === null ? [] : [{ time: t, value: vals[i] as number }]));
				c.addLineSeries({ color: '#0c0d10', lineWidth: 2, priceLineVisible: false }).setData(line(s.close));
				c.addLineSeries({ color: '#5b6cff', lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false }).setData(line(s.sma50));
				c.addLineSeries({ color: '#b45309', lineWidth: 1, lineStyle: lc.LineStyle.Dashed, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false }).setData(line(s.sma200));
				const vol = c.addHistogramSeries({ color: 'rgba(12,13,16,0.16)', priceFormat: { type: 'volume' }, priceScaleId: '', lastValueVisible: false, priceLineVisible: false });
				vol.priceScale().applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
				vol.setData(s.dates.map((t, i) => (i === s.dates.length - 1 ? { time: t, value: s.volume[i], color: 'rgba(12,13,16,0.6)' } : { time: t, value: s.volume[i] })));
				c.timeScale().fitContent();
				chart = c;
			})
			.catch((e: Error) => { if (!cancelled) error = e.message; })
			.finally(() => { if (!cancelled) loading = false; });

		return () => { cancelled = true; chart?.remove(); };
	});
</script>

<div class="card">
	<div class="card-hd">
		<h2>Price · 6 months</h2>
		<div class="legend"><span><i style="background:#0c0d10"></i>Close</span><span><i style="background:#5b6cff"></i>50d</span><span><i style="background:#b45309"></i>200d</span></div>
	</div>
	<div class="wrap">
		<div class="chart" bind:this={el}></div>
		{#if loading}<div class="over skeleton"></div>{/if}
		{#if error}<div class="over msg">Price history unavailable: {error}</div>{/if}
	</div>
	<div class="attr">Daily closes from Yahoo Finance, cut at the brief's session · chart by <a href="https://www.tradingview.com/" target="_blank" rel="noopener noreferrer">TradingView Lightweight Charts</a></div>
</div>

<style>
	.wrap { position: relative; height: 300px; padding: 8px 6px 6px; }
	.chart { width: 100%; height: 100%; }
	.over { position: absolute; inset: 12px; }
	.attr { padding: 0 18px 12px; font-size: 11px; color: var(--faint); }
	.attr a { color: inherit; }
	.msg { display: grid; place-items: center; color: var(--muted); font-size: 13px; text-align: center; }
	.legend { display: flex; gap: 14px; font-size: 12px; color: var(--muted); }
	.legend i { display: inline-block; width: 14px; height: 2px; vertical-align: middle; margin-right: 5px; }
</style>
