/** Grava, antes do electron-builder, a pasta do projeto que o app instalado vai usar. */
const fs = require('fs');
const path = require('path');
const { HOME_FILE } = require('./home.cjs');

const root = path.resolve(__dirname, '../..');
fs.mkdirSync(path.join(__dirname, '../build'), { recursive: true });
fs.writeFileSync(path.join(__dirname, '../build', HOME_FILE), JSON.stringify({ root }, null, 2));
console.log(`[instalador] núcleo em ${root}`);
