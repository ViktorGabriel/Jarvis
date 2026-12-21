import { useEffect, useRef, type ReactNode } from 'react';

interface ModalProps {
  labelledBy: string;
  onDismiss: () => void;
  className: string;
  children: ReactNode;
}

/**
 * Diálogo nativo: prende o foco e bloqueia o que está atrás. O foco inicial fica no próprio
 * diálogo, não num botão: quem estava digitando não aprova nem recusa nada sem querer com Enter.
 */
export function Modal({ labelledBy, onDismiss, className, children }: ModalProps) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    dialog.focus();
    return () => dialog.close();
  }, []);

  return (
    <dialog
      ref={ref}
      tabIndex={-1}
      aria-labelledby={labelledBy}
      onCancel={(event) => {
        event.preventDefault();
        onDismiss();
      }}
      className={`m-auto rounded-lg bg-plate p-0 text-ink shadow-2xl focus-visible:outline-none ${className}`}
    >
      {children}
    </dialog>
  );
}
