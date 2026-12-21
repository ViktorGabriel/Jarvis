import { AlertTriangle, ChevronUp } from 'lucide-react';
import { useState, type KeyboardEvent } from 'react';
import type { HardwareMetrics, TelemetryAlert } from '../types';

const decimal = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 1 });
const whole = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 0 });

interface MeterProps {
  label: string;
  percent: number;
  detail: string;
  alert: TelemetryAlert | null;
}

function Meter({ label, percent, detail, alert }: MeterProps) {
  return (
    <div className="flex items-center gap-2.5" title={alert?.message}>
      <span className="text-muted">{label}</span>
      <span
        role="meter"
        aria-label={label}
        aria-valuenow={Math.round(percent)}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuetext={detail}
        className="h-1.5 w-16 overflow-hidden rounded-full bg-seam"
      >
        <span
          className={`block h-full rounded-full transition-[width] duration-500 ${alert ? 'bg-gold' : 'bg-light'}`}
          style={{ width: `${Math.min(100, percent)}%` }}
        />
      </span>
      <span className="whitespace-nowrap tabular-nums">{detail}</span>
      {alert && <AlertTriangle size={14} className="shrink-0 text-gold" aria-label="Acima do limite" />}
    </div>
  );
}

export function TelemetryBar({ hardware }: { hardware: HardwareMetrics | null }) {
  const [showProcesses, setShowProcesses] = useState(false);

  if (!hardware) {
    return (
      <footer className="flex min-h-10 items-center border-t border-seam px-5 text-[13px] text-muted">
        Sem dados do computador
      </footer>
    );
  }

  // Quem decide o que é alerta é o servidor: disco em 88% com 25 GB livres não é um problema
  const alertFor = (type: TelemetryAlert['type']) => (hardware.alert?.type === type ? hardware.alert : null);
  const closeOnEscape = (event: KeyboardEvent) => {
    if (event.key === 'Escape' && showProcesses) {
      event.preventDefault();
      setShowProcesses(false);
    }
  };

  return (
    <footer
      aria-label="Computador"
      onKeyDown={closeOnEscape}
      className="relative flex min-h-10 flex-wrap items-center gap-x-8 gap-y-1 border-t border-seam px-5 py-1 text-[13px]"
    >
      <Meter
        label="CPU"
        percent={hardware.cpu_percent}
        detail={`${whole.format(hardware.cpu_percent)}%`}
        alert={alertFor('cpu')}
      />
      <Meter
        label="Memória"
        percent={hardware.ram_percent}
        detail={`${decimal.format(hardware.ram_used_gb)} de ${decimal.format(hardware.ram_total_gb)} GB`}
        alert={alertFor('memory')}
      />
      <Meter
        label="Disco"
        percent={hardware.disk_percent}
        detail={`${whole.format(hardware.disk_free_gb)} GB livres`}
        alert={alertFor('disk')}
      />

      <button
        type="button"
        aria-expanded={showProcesses}
        aria-controls="process-list"
        onClick={() => setShowProcesses(!showProcesses)}
        className="ml-auto flex min-h-7 items-center gap-1.5 rounded px-2 text-muted transition-colors hover:bg-seam hover:text-ink"
      >
        Processos mais pesados
        <ChevronUp size={14} className={`transition-transform ${showProcesses ? 'rotate-180' : ''}`} />
      </button>

      {showProcesses && (
        <div
          id="process-list"
          className="absolute bottom-full right-4 z-10 mb-2 w-[22rem] rounded-lg border border-edge bg-hull p-4 shadow-xl"
        >
          <table className="w-full text-left tabular-nums">
            <thead className="text-muted">
              <tr>
                <th className="pb-1 font-medium">Processo</th>
                <th className="pb-1 text-right font-medium">Memória</th>
                <th className="pb-1 text-right font-medium">CPU</th>
              </tr>
            </thead>
            <tbody>
              {hardware.top_processes.map((process) => (
                <tr key={process.pid}>
                  <td className="max-w-40 truncate py-0.5" title={`${process.name} (PID ${process.pid})`}>
                    {process.name}
                  </td>
                  <td className="py-0.5 text-right">{whole.format(process.memory_mb)} MB</td>
                  <td className="py-0.5 text-right">{whole.format(process.cpu_percent)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </footer>
  );
}
