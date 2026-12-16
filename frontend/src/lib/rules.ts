import type { BlockedClaim, CheckKey } from './types.ts';

/** The checks every AI-written sentence goes through, in the order the backend runs them. */
export const RULES: {
	key: CheckKey; label: string; about: (freshDays: number) => string; examples?: { ok: boolean; text: string }[];
}[] = [
	{ key: 'source', label: 'Has a source', about: () => 'It must point to data or a headline the app collected.' },
	{
		key: 'number', label: 'Numbers match',
		about: () => 'Every dollar amount, percentage and decimal must match the price or financial data it cites. A reason for the move may also repeat a number from its headline.',
		examples: [{ ok: false, text: '“Sales grew 45%” when the source says 32%' }]
	},
	{ key: 'date', label: 'Dates match', about: () => 'Any date must appear in the cited source.' },
	{
		key: 'news', label: 'Reason backed by recent news',
		about: (d) => `A reason for the move must cite a headline from the last ${d} trading days. A second AI confirms the headline really says it.`
	},
	{ key: 'theme', label: 'Theme has evidence', about: () => "The theme sentence must cite the stock's industry or how the theme's ETFs are doing." },
	{
		key: 'advice', label: 'No advice',
		about: () => 'A word filter, then an AI check, blocks anything that sounds like a tip: buy, sell, price target, entry point, undervalued. News about other people buying, selling or rating the stock is allowed.',
		examples: [
			{ ok: false, text: '“The pullback could offer a good entry”' },
			{ ok: true, text: '“An officer filed to sell 10,034 shares”' }
		]
	}
];

export const ruleLabel = (k: CheckKey) => RULES.find((r) => r.key === k)?.label ?? k;

/** "Reason 2" for catalysts (numbered as drafted), otherwise the section the sentence belongs to. */
export function sentenceLabel(id: string, section: BlockedClaim['section'], catalystIds: string[]): string {
	if (section === 'catalyst') return `Reason ${catalystIds.indexOf(id) + 1}`;
	return { move: 'Price move', fundamentals: 'Fundamentals', theme: 'Theme', risk: 'Risk' }[section];
}

/** Split text so the words that triggered a block can be highlighted. */
export function highlight(text: string, triggers: string[]): { text: string; hit: boolean }[] {
	const words = [...new Set(triggers.filter(Boolean))].sort((a, b) => b.length - a.length);
	if (!words.length) return [{ text, hit: false }];
	const re = new RegExp(`(${words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})`, 'gi');
	return text.split(re).map((t, i) => ({ text: t, hit: i % 2 === 1 })).filter((p) => p.text);
}
