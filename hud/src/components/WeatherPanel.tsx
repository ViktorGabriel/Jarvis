import { CloudSun } from 'lucide-react';
import type { WeatherSnapshot } from '../types';

const capitalize = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/** Clima da cidade padrão (HOME_CITY), renovado pelo núcleo a cada 10 minutos. */
export function WeatherPanel({ weather }: { weather: WeatherSnapshot | null }) {
  if (!weather) return null;
  const { city, temperature, feels_like, condition, low, high, rain } = weather;
  const summary =
    feels_like === temperature ? capitalize(condition) : `${capitalize(condition)}, sensação de ${feels_like}°`;

  return (
    <section aria-label={`Clima em ${city}`} className="max-md:order-2 max-md:px-5">
      <h2 className="heading flex items-center gap-2">
        <CloudSun size={16} className="text-light" aria-hidden="true" />
        <span className="truncate">{city}</span>
      </h2>
      <div className="mt-1 flex items-baseline gap-3">
        <p className="font-display text-4xl font-semibold tabular-nums leading-none [font-stretch:112%]">
          {temperature}°
        </p>
        <p className="text-sm leading-snug text-muted">{summary}</p>
      </div>
      <p className="mt-2 flex gap-4 text-[13px] tabular-nums text-muted">
        <span>{`${low}° a ${high}°`}</span>
        <span>{`${rain}% de chuva`}</span>
      </p>
    </section>
  );
}
