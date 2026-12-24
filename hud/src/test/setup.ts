import { cleanup } from '@testing-library/react';
import { afterEach } from 'vitest';

// Cada teste começa com a tela vazia
afterEach(cleanup);

// O jsdom não implementa os diálogos modais nativos
HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
  this.open = true;
};
HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) {
  this.open = false;
};
