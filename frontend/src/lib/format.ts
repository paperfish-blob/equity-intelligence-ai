import type { Brief, Provider, Section } from './types.ts';

export const SECTIONS: { key: Section; label: string }[] = [
	{ key: 'move', label: 'Move' },
	{ key: 'catalyst', label: 'Catalysts' },
	{ key: 'fundamentals', label: 'Fundamentals' },
	{ key: 'theme', label: 'Theme' },
	{ key: 'risk', label: 'Open risks' }
];

const PRESETS: Record<string, string> = { new_highs: 'New high', top_gainers: 'Top gainer', manual: 'Manual' };
export const presetLabel = (p: string) => PRESETS[p] ?? p;

export function pct(v: number | null | undefined, digits = 1): string {
	if (v === null || v === undefined || Number.isNaN(v)) return '—';
	return `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(digits)}%`;
}

export const ratio = (v: number | null | undefined, digits = 0) =>
	v === null || v === undefined ? '—' : `${(v * 100).toFixed(digits)}%`;

export const signClass = (v: number | null | undefined) => (v === null || v === undefined ? '' : v > 0 ? 'up' : v < 0 ? 'down' : '');

/** "2026-12-11" -> "Fri 11 Dec 2026" (a session date, so no time-zone shift). */
export function sessionDate(iso: string): string {
	const [y, m, d] = iso.slice(0, 10).split('-').map(Number);
	return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString('en-GB', {
		weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC'
	});
}

/** A timestamp shown in New York time, which is what the market runs on. */
export function etTime(iso: string | null | undefined, withDate = false): string {
	if (!iso) return '—';
	const d = new Date(iso);
	const t = d.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'America/New_York' });
	if (!withDate) return `${t} ET`;
	const day = d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'America/New_York' });
	return `${day}, ${t} ET`;
}

export function ago(iso: string | null | undefined, now = Date.now()): string {
	if (!iso) return '';
	const mins = Math.round((now - new Date(iso).getTime()) / 60000);
	if (mins < 60) return `${Math.max(mins, 0)} min ago`;
	const h = Math.round(mins / 60);
	if (h < 48) return `${h} hr ago`;
	return `${Math.round(h / 24)} days ago`;
}

export function clock(seconds: number): string {
	const m = Math.floor(seconds / 60);
	const s = seconds % 60;
	return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

/** "2026-09-30" -> "Sep 2026" */
export function quarterLabel(iso: string): string {
	const [y, m] = iso.split('-').map(Number);
	return new Date(Date.UTC(y, m - 1, 1)).toLocaleDateString('en-US', { month: 'short', year: 'numeric', timeZone: 'UTC' });
}

export function statusChip(b: Pick<Brief, 'status' | 'mode' | 'missing_sources' | 'claims'>): { cls: string; label: string } {
	if (b.status === 'approved') return { cls: 'approved', label: b.mode === 'data_card' ? 'Card approved' : 'Approved' };
	if (b.status === 'edited') return { cls: 'edited', label: 'Edited' };
	if (b.status === 'rejected') return { cls: 'rejected', label: 'Rejected' };
	if (b.missing_sources.length) {
		const what = b.missing_sources[0].split(' unavailable')[0];
		if (what === 'latest close') return { cls: 'missing', label: 'Waiting for close' };
		return { cls: 'missing', label: `${what[0].toUpperCase()}${what.slice(1)} missing` };
	}
	if (b.mode === 'data_card') {
		const n = b.claims.filter((c) => c.section === 'catalyst' && c.status === 'unverified').length;
		return { cls: 'fallback', label: n ? `Data card · ${n} reason${n > 1 ? 's' : ''} blocked` : 'Data card' };
	}
	return { cls: 'pending', label: 'Pending review' };
}

export function claimCounts(b: Brief): { ok: number; total: number } {
	return { ok: b.claims.filter((c) => c.status === 'verified').length, total: b.claims.length };
}

/** Focus is in a text field: keyboard shortcuts must not fire. */
export function typing(e: KeyboardEvent): boolean {
	const t = e.target as HTMLElement | null;
	return !!t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable);
}

export const providerName = (p: Provider) => (p === 'groq' ? 'Groq' : 'Claude');
