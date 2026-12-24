import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { WeatherPanel } from './WeatherPanel';

const contagem = {
  city: 'Contagem (MG)', temperature: 24, feels_like: 27, condition: 'céu limpo', low: 17, high: 28, rain: 10,
};

describe('WeatherPanel', () => {
  it('some sem cidade configurada ou sem previsão', () => {
    const { container } = render(<WeatherPanel weather={null} />);
    expect(container.innerHTML).toBe('');
  });

  it('mostra a temperatura, a condição e o dia com unidades legíveis', () => {
    render(<WeatherPanel weather={contagem} />);
    const panel = screen.getByRole('region', { name: 'Clima em Contagem (MG)' });
    expect(panel.textContent).toContain('24°');
    expect(panel.textContent).toContain('Céu limpo, sensação de 27°');
    expect(screen.getByText('17° a 28°')).toBeTruthy();
    expect(screen.getByText('10% de chuva')).toBeTruthy();
  });

  it('não repete a sensação quando ela é igual à temperatura', () => {
    render(<WeatherPanel weather={{ ...contagem, feels_like: 24 }} />);
    expect(screen.getByText('Céu limpo')).toBeTruthy();
  });
});
