'use client';

import { useEffect, useRef } from 'react';
import {
  CandlestickSeries,
  ColorType,
  HistogramSeries,
  LineSeries,
  LineStyle,
  createChart,
  createSeriesMarkers,
  type Time,
} from 'lightweight-charts';
import type { TwCandle, TwLinePoint, TwMarker, TwPriceLine } from '@/lib/tw-quant';

type Props = {
  candles: TwCandle[];
  markers?: TwMarker[];
  stopLine?: TwLinePoint[];
  priceLines?: TwPriceLine[];
  height?: number;
};

export default function TwCandlestickChart({ candles, markers = [], stopLine = [], priceLines = [], height = 480 }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || candles.length === 0) return;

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
        timeVisible: true,
      },
    });

    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor: '#ef5350',
      downColor: '#26a69a',
      borderVisible: false,
      wickUpColor: '#ef5350',
      wickDownColor: '#26a69a',
    });

    candleSeries.setData(
      candles.map((c) => ({
        time: c.time as Time,
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close,
      })),
    );

    if (stopLine.length > 0) {
      const stopSeries = chart.addSeries(LineSeries, {
        color: '#f59e0b',
        lineWidth: 2,
        lineStyle: LineStyle.Dashed,
        priceLineVisible: false,
        lastValueVisible: true,
      });
      stopSeries.setData(
        stopLine.map((p) => ({
          time: p.time as Time,
          value: p.value,
        })),
      );
    }

    const volSeries = chart.addSeries(HistogramSeries, {
      priceFormat: { type: 'volume' },
      priceScaleId: '',
    });
    volSeries.priceScale().applyOptions({
      scaleMargins: { top: 0.82, bottom: 0 },
    });
    volSeries.setData(
      candles.map((c) => ({
        time: c.time as Time,
        value: c.volume,
        color: c.close >= c.open ? 'rgba(239, 83, 80, 0.32)' : 'rgba(38, 166, 154, 0.32)',
      })),
    );

    if (markers.length > 0) {
      createSeriesMarkers(
        candleSeries,
        markers.map((m) => ({
          time: m.time as Time,
          position: m.position,
          color: m.color,
          shape: m.shape,
          text: m.text,
        })),
      );
    }

    for (const pl of priceLines) {
      if (!Number.isFinite(pl.price) || pl.price <= 0) continue;
      const style =
        pl.lineStyle === 'solid'
          ? LineStyle.Solid
          : pl.lineStyle === 'dotted'
            ? LineStyle.Dotted
            : LineStyle.Dashed;
      candleSeries.createPriceLine({
        price: pl.price,
        color: pl.color,
        lineWidth: pl.lineWidth ?? 2,
        lineStyle: style,
        axisLabelVisible: true,
        title: pl.title,
      });
    }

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
  }, [candles, markers, stopLine, priceLines, height]);

  return <div ref={containerRef} className="w-full overflow-hidden rounded-[12px]" style={{ height }} />;
}
