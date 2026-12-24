export interface TextPart {
  text: string;
  /** Presente quando o trecho é um link http(s) */
  url?: string;
}

const LINK = /\b(?:https?:\/\/|www\.)[^\s<>"']+/gi;
const TRAILING = /[.,;:!?)\]}>»"']+$/;

/** Divide o texto em trechos, marcando só links http(s): nada de file:, javascript: etc. */
export function splitLinks(text: string): TextPart[] {
  const parts: TextPart[] = [];
  let last = 0;
  for (const match of text.matchAll(LINK)) {
    let link = match[0];
    const trailing = link.match(TRAILING)?.[0] ?? '';
    // Parênteses que fazem parte do link (Wikipédia) ficam; os da frase, não
    const keep = trailing.startsWith(')') && (link.match(/\(/g)?.length ?? 0) > 0 ? 1 : 0;
    link = link.slice(0, link.length - trailing.length + keep);
    const start = match.index!;
    if (start > last) parts.push({ text: text.slice(last, start) });
    parts.push({ text: link, url: link.toLowerCase().startsWith('www.') ? `https://${link}` : link });
    last = start + link.length;
  }
  if (last < text.length) parts.push({ text: text.slice(last) });
  return parts.length ? parts : [{ text }];
}
