// Shared by the sources card and its "Collected but not used" details: how facts are named and grouped by page.
import type { Evidence } from './types.ts';

function host(url: string | null): string {
	if (!url) return '';
	try { return new URL(url).hostname.replace(/^www\./, ''); } catch { return ''; }
}

/** The website's everyday name: the stored source name says which page or library, not the site. */
export function site(url: string | null, sourceName: string): string {
	const h = host(url);
	if (h.endsWith('yahoo.com')) return 'Yahoo Finance';
	if (h.endsWith('finviz.com')) return 'Finviz';
	if (h === 'news.google.com') return 'Google News';
	return sourceName.split(' (')[0] || h;
}

/** The news outlet, without the " via Finviz news" part. */
export const outlet = (e: Evidence) => e.source_name.split(' via ')[0];

export function listing(items: string[]): string {
	return items.length < 2 ? items.join('') : `${items.slice(0, -1).join(', ')} and ${items.at(-1)}`;
}

/** One group per web page: a ticker's quote page holds both its quote and its statements. */
export function groupKey(e: Evidence): string {
	if (e.kind === 'news') return `news:${e.source_id}`;
	if (e.kind === 'market') return 'market';
	return `${e.kind === 'theme' ? 'theme' : 'page'}:${e.url ?? e.source_name}`;
}

/** "Yahoo Finance · PANW prices" or "Finviz · PANW quote page", for a ticker's own page. */
export function pageLabel(rows: Evidence[], ticker: string): string {
	const e = rows[0];
	return `${site(e.url, e.source_name)} · ${ticker} ${rows.every((r) => r.kind === 'price') ? 'prices' : 'quote page'}`;
}

/** The theme's ETFs from a source name such as "yfinance (IGV, WCLD)". */
export const etfs = (e: Evidence) => e.source_name.match(/\(([^)]+)\)/)?.[1].split(/,\s*/) ?? [];

/** "Software & cloud" from "Software & cloud proxy ETFs, 5-day change" or "… rank by 5-day change". */
export const themeName = (e: Evidence) => e.field.split(' proxy ETFs')[0].split(' rank by')[0];

export const sentence = (s: string) => (s ? s[0].toUpperCase() + s.slice(1) : s);
