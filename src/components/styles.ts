import type { CSSProperties } from "react";

import type { PcState } from "../backend";

export const colors = {
  online: "#59bf40",
  waking: "#e5a00d",
  inactive: "#67707b",
  error: "#ff6961",
  hint: "#b8bcbf",
} as const;

export const stateColors: Record<PcState, string> = {
  online: colors.online,
  waking: colors.waking,
  offline: colors.inactive,
  away: colors.inactive,
  no_network: colors.inactive,
  unknown: colors.inactive,
};

export const hintStyle: CSSProperties = {
  fontSize: "13px",
  lineHeight: 1.4,
  color: colors.hint,
};

export const errorStyle: CSSProperties = {
  color: colors.error,
};

export const buttonRowStyle: CSSProperties = {
  display: "flex",
  gap: "8px",
};
