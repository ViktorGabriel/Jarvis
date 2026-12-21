/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    colors: {
      transparent: 'transparent',
      hull: '#16222c', // fundo
      plate: '#1f2f3b', // superfície elevada
      seam: '#324756', // divisórias e realce
      edge: '#6b8595', // contorno de campos e botões (3:1)
      ink: '#dcebf2',
      muted: '#9cb1be',
      light: '#bfe9f7', // luz do reator
      gold: '#e9b44c', // trabalho em andamento e ação principal
      red: '#cf3b2a', // só para o que exige autorização
      coral: '#ff9a87', // vermelho legível como texto
      leaf: '#8fd3a8', // linhas adicionadas
    },
    extend: {
      fontFamily: {
        sans: ['"Instrument Sans Variable"', 'Segoe UI', 'sans-serif'],
        display: ['"Saira Variable"', 'Segoe UI', 'sans-serif'],
        code: ['Cascadia Mono', 'Consolas', 'monospace'],
      },
    },
  },
  plugins: [],
}
