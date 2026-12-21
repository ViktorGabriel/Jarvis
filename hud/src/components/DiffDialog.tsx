import { useMemo } from 'react';
import type { DiffPreview } from '../types';
import { Modal } from './Modal';

interface DiffLine {
  kind: 'add' | 'remove' | 'context' | 'gap';
  number: number | null;
  text: string;
}

function parseDiff(diffText: string): DiffLine[] {
  const lines: DiffLine[] = [];
  let oldLine = 0;
  let newLine = 0;
  let insideHunk = false;

  for (const line of diffText.replace(/\n$/, '').split('\n')) {
    const hunk = /^@@ -(\d+)(?:,\d+)? \+(\d+)/.exec(line);
    if (hunk) {
      if (insideHunk) lines.push({ kind: 'gap', number: null, text: '' });
      [oldLine, newLine] = [Number(hunk[1]), Number(hunk[2])];
      insideHunk = true;
    } else if (!insideHunk || line.startsWith('\\')) {
      continue; // cabeçalho do arquivo ou "\ No newline at end of file"
    } else if (line[0] === '+') {
      lines.push({ kind: 'add', number: newLine++, text: line.slice(1) });
    } else if (line[0] === '-') {
      lines.push({ kind: 'remove', number: oldLine++, text: line.slice(1) });
    } else {
      oldLine++;
      lines.push({ kind: 'context', number: newLine++, text: line.slice(1) });
    }
  }
  return lines;
}

const STYLES = {
  add: { row: 'bg-leaf/[.13]', sign: '+', signColor: 'text-leaf', spoken: 'adicionada' },
  remove: { row: 'bg-coral/[.13]', sign: '−', signColor: 'text-coral', spoken: 'removida' },
  context: { row: '', sign: '', signColor: '', spoken: '' },
  gap: { row: 'border-y border-seam', sign: '', signColor: '', spoken: '' },
};

const count = (lines: number, what: string) => `${lines} ${lines === 1 ? `linha ${what}` : `linhas ${what}s`}`;

interface DiffDialogProps {
  diff: DiffPreview;
  onDecide: (diffId: string, approved: boolean) => void;
}

export function DiffDialog({ diff, onDecide }: DiffDialogProps) {
  const lines = useMemo(() => parseDiff(diff.diff_text), [diff.diff_text]);
  const decide = (approved: boolean) => onDecide(diff.diff_id, approved);

  return (
    <Modal
      labelledBy="diff-title"
      onDismiss={() => decide(false)}
      className="w-[min(62rem,calc(100vw-3rem))] overflow-hidden"
    >
      <div className="flex max-h-[min(44rem,calc(100vh-5rem))] flex-col">
        <header className="flex flex-wrap items-baseline gap-x-4 px-7 pb-4 pt-5">
          <h2 id="diff-title" className="font-display text-2xl font-semibold leading-tight">
            {diff.is_new_file ? 'Criar' : 'Alterar'} {diff.file_name}?
          </h2>
          <p className="text-sm text-muted">{diff.file_path}</p>
          <p className="ml-auto text-sm tabular-nums">
            <span className="text-leaf">{count(diff.additions, 'adicionada')}</span>,{' '}
            <span className="text-coral">{count(diff.deletions, 'removida')}</span>
          </p>
        </header>

        <div
          tabIndex={0}
          role="region"
          aria-label="Linhas alteradas"
          className="min-h-0 flex-1 select-text overflow-auto bg-hull py-3 font-code text-[13px] leading-6 -outline-offset-2"
        >
          <table className="w-full border-collapse">
            <tbody>
              {lines.map((line, index) => {
                const { row, sign, signColor, spoken } = STYLES[line.kind];
                return (
                  <tr key={index} className={row}>
                    <td className="w-14 select-none pr-3 text-right align-top text-muted">{line.number}</td>
                    <td className={`w-5 select-none align-top ${signColor}`}>
                      <span aria-hidden="true">{sign}</span>
                      <span className="sr-only">{spoken}</span>
                    </td>
                    <td className="whitespace-pre-wrap pr-6 [overflow-wrap:anywhere]">{line.text || ' '}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        <footer className="flex items-center justify-end gap-3 px-7 py-4">
          <p className="mr-auto text-sm text-muted">Nada é gravado até você confirmar.</p>
          <button type="button" className="btn h-10 px-5" onClick={() => decide(false)}>
            Descartar
          </button>
          <button type="button" className="btn btn-gold h-10 px-5" onClick={() => decide(true)}>
            Gravar arquivo
          </button>
        </footer>
      </div>
    </Modal>
  );
}
