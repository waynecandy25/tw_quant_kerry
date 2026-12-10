'use client';

import { useEffect, useRef } from 'react';
import { AreaSeries, ColorType, createChart, type Time } from 'lightweight-charts';

type Point = {
  time: string;
  equity: number;
};

export default function TwEquityChart({ data, height = 340 }: { data: Point[]; height?: number }) {
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || data.length === 0) return;

    const chart = createChart(el, {
      width: el.clientWidth,
      height,
      layout: {
        background: { type: ColorType.Solid, color: '#1b1b1e' },
        textColor: '#b5b4ae',
      },
      grid: {
        vertLines: { color: 'rgba(255, 255, 255, 0.05)' },
        horzLines: { color: 'rgba(255, 255, 255, 0.05)' },
      },
      rightPriceScale: {
        borderColor: 'rgba(255, 255, 255, 0.12)',
      },
      timeScale: {
        borderColor: 'rgba(255, 255, 255, 0.12)',
      },
    });

    const areaSeries = chart.addSeries(AreaSeries, {
      lineColor: '#3dd6c6',
      topColor: 'rgba(61, 214, 198, 0.35)',
      bottomColor: 'rgba(61, 214, 198, 0.02)',
      lineWidth: 2,
    });

    areaSeries.setData(
      data.map((p) => ({
        time: p.time as Time,
        value: p.equity,
      })),
    );
    chart.timeScale().fitContent();

    const ro = new ResizeObserver(() => {
      if (el.clientWidth > 0) {
        chart.applyOptions({ width: el.clientWidth });
      }
    });
    ro.observe(el);

    return () => {
      ro.disconnect();
      chart.remove();
    };
  }, [data, height]);

  return <div ref={containerRef} className="w-full overflow-hidden rounded-[12px]" style={{ height }} />;
}
