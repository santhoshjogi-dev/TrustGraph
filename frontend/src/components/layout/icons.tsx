/**
 * Inline SVG icon set (Lucide-style geometry) — small, consistent, no icon
 * runtime dependency. Includes the TrustGraph brand mark (connected network
 * graph) and every icon used across the shell and modules.
 */

import type { JSX } from "react";

interface IconProps {
  size?: number;
}

function base(size: number | undefined) {
  return {
    width: size ?? 16,
    height: size ?? 16,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 1.8,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
    "aria-hidden": true,
  };
}

/* ------------------------------ brand ------------------------------- */

export function BrandLogo({ size }: IconProps): JSX.Element {
  return (
    <svg width={size ?? 22} height={size ?? 22} viewBox="0 0 24 24" fill="none" aria-hidden>
      <circle cx="6" cy="6.2" r="2.1" fill="#fff" opacity="0.95" />
      <circle cx="18" cy="6.2" r="2.1" fill="#fff" opacity="0.75" />
      <circle cx="12" cy="12" r="2.6" fill="#fff" />
      <circle cx="6" cy="17.8" r="2.1" fill="#fff" opacity="0.75" />
      <circle cx="18" cy="17.8" r="2.1" fill="#fff" opacity="0.95" />
      <path
        d="M7.6 7.7 10.4 10.3M16.4 7.7 13.6 10.3M7.6 16.3 10.4 13.7M16.4 16.3 13.6 13.7M8.1 6.2h7.8M8.1 17.8h7.8"
        stroke="#fff"
        strokeWidth="1.1"
        strokeLinecap="round"
        opacity="0.8"
      />
    </svg>
  );
}

/* --------------------------- navigation ----------------------------- */

export function IconDashboard({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <rect x="3" y="3" width="7" height="9" rx="1.5" />
      <rect x="14" y="3" width="7" height="5" rx="1.5" />
      <rect x="14" y="12" width="7" height="9" rx="1.5" />
      <rect x="3" y="16" width="7" height="5" rx="1.5" />
    </svg>
  );
}

export function IconUpload({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <path d="M12 16V4" />
      <path d="m7 9 5-5 5 5" />
      <path d="M4 16v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3" />
    </svg>
  );
}

export function IconMatch({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <circle cx="6.5" cy="6.5" r="3.5" />
      <circle cx="17.5" cy="17.5" r="3.5" />
      <path d="M10 14 4 20" />
      <path d="m14 10 6-6" />
    </svg>
  );
}

export function IconReview({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <path d="M9 11.5 11 13.5 15.5 9" />
      <rect x="3" y="4" width="18" height="16" rx="2.5" />
    </svg>
  );
}

export function IconProfile({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <circle cx="9" cy="8" r="3.5" />
      <path d="M3.5 20c.8-3.4 3-5 5.5-5s4.7 1.6 5.5 5" />
      <path d="M16.5 4.5a3.5 3.5 0 0 1 0 7" />
      <path d="M17.5 15.2c1.8.6 3 2 3.5 4.3" />
    </svg>
  );
}

export function IconGraph({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <circle cx="5" cy="5" r="2.5" />
      <circle cx="19" cy="5" r="2.5" />
      <circle cx="12" cy="12" r="2.5" />
      <circle cx="5" cy="19" r="2.5" />
      <circle cx="19" cy="19" r="2.5" />
      <path d="M7 6.5 10 10M17 6.5 14 10M7 17.5 10 14M17 17.5 14 14" />
    </svg>
  );
}

export function IconAudit({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <path d="M5 4h11l3 3v13a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1Z" />
      <path d="M8.5 10h7M8.5 13.5h7M8.5 17h4.5" />
    </svg>
  );
}

export function IconSettings({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <circle cx="12" cy="12" r="3" />
      <path d="M12 2.8v2.4M12 18.8v2.4M4.9 4.9l1.7 1.7M17.4 17.4l1.7 1.7M2.8 12h2.4M18.8 12h2.4M4.9 19.1l1.7-1.7M17.4 6.6l1.7-1.7" />
    </svg>
  );
}

export function IconChevron({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <path d="m9 6 6 6-6 6" />
    </svg>
  );
}

export function IconChevronDown({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <path d="m6 9 6 6 6-6" />
    </svg>
  );
}

export function IconChevronLeft({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <path d="m15 6-6 6 6 6" />
    </svg>
  );
}

export function IconMenu({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <path d="M4 6h16M4 12h16M4 18h16" />
    </svg>
  );
}

export function IconPanelLeft({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <rect x="3" y="4" width="18" height="16" rx="2.5" />
      <path d="M9.5 4v16" />
    </svg>
  );
}

/* ----------------------------- actions ------------------------------ */

export function IconSearch({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <circle cx="11" cy="11" r="7" />
      <path d="m20.5 20.5-4.6-4.6" />
    </svg>
  );
}

export function IconX({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <path d="M18 6 6 18M6 6l12 12" />
    </svg>
  );
}

export function IconArrowRight({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <path d="M5 12h14" />
      <path d="m13 6 6 6-6 6" />
    </svg>
  );
}

export function IconExternal({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <path d="M15 3h6v6" />
      <path d="M10 14 21 3" />
      <path d="M21 14v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5" />
    </svg>
  );
}

export function IconPlay({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <path d="M7 4.5v15l13-7.5Z" />
    </svg>
  );
}

export function IconRotate({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <path d="M3 12a9 9 0 1 0 3-6.7" />
      <path d="M3 4v5h5" />
    </svg>
  );
}

export function IconCheck({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <path d="m5 12.5 4.5 4.5L19 7" />
    </svg>
  );
}

export function IconSort({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <path d="m8 9 4-4 4 4" />
      <path d="m8 15 4 4 4-4" />
    </svg>
  );
}

/* ----------------------------- theme -------------------------------- */

export function IconSun({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2.5v2M12 19.5v2M4.3 4.3l1.4 1.4M18.3 18.3l1.4 1.4M2.5 12h2M19.5 12h2M4.3 19.7l1.4-1.4M18.3 5.7l1.4-1.4" />
    </svg>
  );
}

export function IconMoon({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <path d="M20 13.5A8.5 8.5 0 0 1 10.5 4 8.5 8.5 0 1 0 20 13.5Z" />
    </svg>
  );
}

export function IconMonitor({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <rect x="3" y="4" width="18" height="12" rx="2" />
      <path d="M9 20h6M12 16v4" />
    </svg>
  );
}

/* --------------------------- status/objects ------------------------- */

export function IconCheckCircle({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <circle cx="12" cy="12" r="9" />
      <path d="m8.5 12.5 2.5 2.5 4.8-5.5" />
    </svg>
  );
}

export function IconXCircle({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <circle cx="12" cy="12" r="9" />
      <path d="m9 9 6 6M15 9l-6 6" />
    </svg>
  );
}

export function IconAlertTriangle({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <path d="M10.3 3.9 1.9 18a2 2 0 0 0 1.7 3h16.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z" />
      <path d="M12 9v4.5M12 17h.01" />
    </svg>
  );
}

export function IconInfo({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 11v5M12 8h.01" />
    </svg>
  );
}

export function IconClock({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7v5l3.2 2" />
    </svg>
  );
}

export function IconDatabase({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <ellipse cx="12" cy="5.5" rx="8" ry="3" />
      <path d="M4 5.5V12c0 1.7 3.6 3 8 3s8-1.3 8-3V5.5" />
      <path d="M4 12v6.5c0 1.7 3.6 3 8 3s8-1.3 8-3V12" />
    </svg>
  );
}

export function IconLayers({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <path d="m12 3 9 5-9 5-9-5Z" />
      <path d="m3 13 9 5 9-5" />
    </svg>
  );
}

export function IconActivity({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <path d="M3 12h4l2.5-7 4 14L16 12h5" />
    </svg>
  );
}

export function IconGlobe({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <circle cx="12" cy="12" r="9" />
      <path d="M3 12h18" />
      <path d="M12 3a13.5 13.5 0 0 1 0 18a13.5 13.5 0 0 1 0-18Z" />
    </svg>
  );
}

export function IconFile({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <path d="M14 3H6.5A1.5 1.5 0 0 0 5 4.5v15A1.5 1.5 0 0 0 6.5 21h11a1.5 1.5 0 0 0 1.5-1.5V8Z" />
      <path d="M14 3v5h5" />
    </svg>
  );
}

export function IconInbox({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <path d="M22 12h-6l-2 3h-4l-2-3H2" />
      <path d="M5.5 5h13L22 12v6a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-6Z" />
    </svg>
  );
}

export function IconMerge({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <circle cx="6" cy="18" r="3" />
      <circle cx="18" cy="18" r="3" />
      <circle cx="12" cy="6" r="3" />
      <path d="M12 9v2a4 4 0 0 1-4 4H9" />
      <path d="M12 9v2a4 4 0 0 0 4 4" />
    </svg>
  );
}

export function IconSplit({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <circle cx="6" cy="6" r="3" />
      <circle cx="18" cy="6" r="3" />
      <circle cx="12" cy="18" r="3" />
      <path d="M12 15v-2a4 4 0 0 0-4-4H9" />
      <path d="M12 15v-2a4 4 0 0 1 4-4" />
    </svg>
  );
}

export function IconShield({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <path d="M12 3 5 5.8v5.4c0 4.5 3 7.9 7 9.8 4-1.9 7-5.3 7-9.8V5.8Z" />
      <path d="m9.2 11.8 2 2 3.6-4" />
    </svg>
  );
}

export function IconUser({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <circle cx="12" cy="8" r="4" />
      <path d="M4.5 21c1-4 4-6 7.5-6s6.5 2 7.5 6" />
    </svg>
  );
}

export function IconSparkles({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <path d="M12 3.5 13.8 9l5.7 1.8-5.7 1.8L12 18.2l-1.8-5.6L4.5 10.8 10.2 9Z" />
      <path d="M19 3v3M20.5 4.5h-3M5 17v3M6.5 18.5h-3" />
    </svg>
  );
}

export function IconCommand({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <path d="M9 6a3 3 0 1 0-3 3h12a3 3 0 1 0-3-3v12a3 3 0 1 0 3-3H6a3 3 0 1 0 3 3Z" />
    </svg>
  );
}

export function IconBuilding({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <rect x="4" y="3" width="16" height="18" rx="1.5" />
      <path d="M9 7h2M13 7h2M9 11h2M13 11h2M9 15h6" />
    </svg>
  );
}

export function IconTrendUp({ size }: IconProps): JSX.Element {
  return (
    <svg {...base(size)}>
      <path d="m3 16 5.5-5.5 4 4L21 6" />
      <path d="M15 6h6v6" />
    </svg>
  );
}
