/**
 * Semicircular performance gauge (reference-style): gradient arc from deep
 * orange to golden yellow over a muted track, a needle pointing at the
 * current value and a large bold number underneath.
 * Pure SVG — no chart library needed for this shape.
 */

import { useChartTheme } from "../../hooks/theme";

const SIZE = 232;
const HEIGHT = 158;
const CX = SIZE / 2;
const CY = 120;
const RADIUS = 90;
const STROKE = 15;

function polar(angle: number, radius: number): [number, number] {
  // angle in radians: π = left end of the arc, 0 = right end
  return [CX + radius * Math.cos(angle), CY - radius * Math.sin(angle)];
}

function arcPath(fromAngle: number, toAngle: number): string {
  const [x1, y1] = polar(fromAngle, RADIUS);
  const [x2, y2] = polar(toAngle, RADIUS);
  return `M ${x1.toFixed(2)} ${y1.toFixed(2)} A ${RADIUS} ${RADIUS} 0 0 1 ${x2.toFixed(2)} ${y2.toFixed(2)}`;
}

export function SemiGauge({
  value,
  caption,
  idPrefix = "tg-gauge",
}: {
  value: number;
  caption?: string;
  idPrefix?: string;
}) {
  const palette = useChartTheme();
  const clamped = Math.min(Math.max(value, 0), 100);
  const needleAngle = Math.PI * (1 - clamped / 100);
  const needleLength = RADIUS - 26;
  const [tipX, tipY] = polar(needleAngle, needleLength);
  const gradientId = `${idPrefix}-fill`;

  return (
    <div className="gauge-block">
      <svg width={SIZE} height={HEIGHT} viewBox={`0 0 ${SIZE} ${HEIGHT}`} role="img" aria-label={`Progress ${clamped}%`}>
        <defs>
          <linearGradient id={gradientId} x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor="#ea580c" />
            <stop offset="55%" stopColor="#f59e0b" />
            <stop offset="100%" stopColor="#fbbf24" />
          </linearGradient>
        </defs>

        {/* full semicircular track */}
        <path
          d={arcPath(Math.PI, 0)}
          fill="none"
          stroke={palette.track}
          strokeWidth={STROKE}
          strokeLinecap="round"
        />

        {/* filled portion, from the left end to the needle */}
        {clamped > 0 ? (
          <path
            d={arcPath(Math.PI, needleAngle)}
            fill="none"
            stroke={`url(#${gradientId})`}
            strokeWidth={STROKE}
            strokeLinecap="round"
          />
        ) : null}

        {/* needle + hub */}
        <line x1={CX} y1={CY} x2={tipX} y2={tipY} stroke={palette.needle} strokeWidth={4} strokeLinecap="round" />
        <circle cx={CX} cy={CY} r={8.5} fill={palette.needle} />
        <circle cx={CX} cy={CY} r={3.2} fill={palette.track} />

        {/* value */}
        <text
          x={CX}
          y={CY + 30}
          textAnchor="middle"
          fill={palette.needle}
          fontSize={33}
          fontWeight={750}
          fontFamily="var(--font)"
          letterSpacing="-0.02em"
        >
          {Math.round(clamped)}%
        </text>
      </svg>
      {caption ? <div className="gauge-caption">{caption}</div> : null}
    </div>
  );
}
