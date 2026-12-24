import { describe, expect, it } from 'vitest';
import { splitLinks } from './links';

describe('splitLinks', () => {
  it('separa os links do texto, sem levar a pontuação do fim da frase', () => {
    expect(splitLinks('Veja https://open-meteo.com/docs. E também (https://g1.globo.com/a?b=1)!')).toEqual([
      { text: 'Veja ' },
      { text: 'https://open-meteo.com/docs', url: 'https://open-meteo.com/docs' },
      { text: '. E também (' },
      { text: 'https://g1.globo.com/a?b=1', url: 'https://g1.globo.com/a?b=1' },
      { text: ')!' },
    ]);
  });

  it('www. vira https e outros esquemas ficam como texto', () => {
    expect(splitLinks('em www.python.org')).toEqual([
      { text: 'em ' },
      { text: 'www.python.org', url: 'https://www.python.org' },
    ]);
    expect(splitLinks('file:///C:/Windows e javascript:alert(1)')).toEqual([{ text: 'file:///C:/Windows e javascript:alert(1)' }]);
  });
});
