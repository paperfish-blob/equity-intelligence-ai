import type { BlockedClaim, CheckKey } from './types.ts';

/**
 * The checks every AI-written sentence goes through, in the order the backend runs them.
 * The examples are made up to show each rule: the checks panel labels them so, apart from the brief's own results.
 */
export const RULES: {
	key: CheckKey; label: string; about: (freshDays: number) => string; examples: { ok: boolean; text: string }[];
}[] = [
	{
		key: 'source', label: 'Has a source',
		about: () => 'Every sentence must name at least one fact the app collected, and every name must be real.',
		examples: [
			{ ok: false, text: '“Revenue hit a record” with no source tag' },
			{ ok: false, text: 'Cites news:9 when the app collected only 8 headlines' }
		]
	},
	{
		key: 'number', label: 'Numbers match',
		about: () => 'Every dollar amount, percentage and decimal must match the price or financial data the sentence cites, at the same rounding. A reason for the move may also repeat a number from its headline. Plain counts like “50-day” aren’t checked.',
		examples: [
			{ ok: false, text: '“Sales grew 45%” when the source says 32%' },
			{ ok: true, text: 'A reason repeats “$250 million” from its own headline' }
		]
	},
	{
		key: 'date', label: 'Dates match',
		about: () => 'Any date a sentence writes must appear in a source it cites, or be the brief’s own date.',
		examples: [{ ok: false, text: '“Reported on 3 Dec” when the cited headline is from 10 Dec' }]
	},
	{
		key: 'news', label: 'Reason backed by recent news',
		about: (d) => `A reason for the move must cite a headline from the last ${d} trading days, and a second AI must find the claim in that headline. It reads headlines only, not full articles, so it can’t prove the news caused the move.`,
		examples: [
			{ ok: false, text: '“Up on FDA approval” when the headline only says the company applied' },
			{ ok: false, text: 'Cites a headline from three weeks ago' }
		]
	},
	{
		key: 'theme', label: 'Theme has evidence',
		about: () => 'The theme sentence must cite the stock’s industry or how the theme’s ETFs are doing. It doesn’t check that the AI picked the right theme: that’s up to you.',
		examples: [{ ok: false, text: '“Part of the AI boom” citing only the day’s price move' }]
	},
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
