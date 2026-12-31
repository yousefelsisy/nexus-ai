/**
 * Avatar initials for a display name.
 *
 * Takes the first letter/number grapheme of each of the first two
 * words, skipping leading emoji and punctuation: "🚀 Rocket Person"
 * gives "RP" (not a lone surrogate half of the rocket, which the old
 * slice(0, 1) rendered as a broken glyph), "(Paren) Person" gives
 * "PP", and an Arabic two-word name gives two letters instead of a
 * single initial, which at avatar size reads like a Latin "i".
 * Arabic-script initials are separated with a zero-width non-joiner
 * so they do not ligature into a word fragment.
 * Falls back to the first grapheme (e.g. an emoji-only name) or "?".
 */
const LETTER_OR_NUMBER = /[\p{L}\p{N}]/u
const ARABIC_SCRIPT = /[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]/

function graphemes(word: string): string[] {
  const Segmenter = (Intl as unknown as {
    Segmenter?: new (locale: undefined, options: { granularity: string }) => {
      segment: (input: string) => Iterable<{ segment: string }>
    }
  }).Segmenter
  if (Segmenter) {
    return Array.from(new Segmenter(undefined, { granularity: 'grapheme' }).segment(word), s => s.segment)
  }
  return [...word]
}

export function avatarInitials(name: string): string {
  const words = (name || '').trim().split(/\s+/).filter(Boolean)
  const initials: string[] = []
  for (const word of words) {
    if (initials.length >= 2) break
    const first = graphemes(word).find(g => LETTER_OR_NUMBER.test(g))
    if (first) initials.push(first.toUpperCase())
  }
  if (initials.length === 0) {
    const first = words.length ? graphemes(words[0])[0] : undefined
    return first || '?'
  }
  const separator = initials.length > 1 && initials.every(i => ARABIC_SCRIPT.test(i)) ? '\u200C' : ''
  return initials.join(separator)
}
