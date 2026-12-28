import type { Transition } from "motion/react";

/** One place for every movement. Only transform and opacity are ever animated. */
export const spring = {
  gentle: { type: "spring", stiffness: 260, damping: 30, mass: 1 },
  snappy: { type: "spring", stiffness: 420, damping: 34, mass: 0.8 },
} as const satisfies Record<string, Transition>;

const ease = [0.2, 0, 0, 1] as const;
const easeExit = [0.4, 0, 1, 1] as const;
export const time = {
  quick: { duration: 0.18, ease },
  standard: { duration: 0.26, ease },
  exit: { duration: 0.18, ease: easeExit },
} as const satisfies Record<string, Transition>;

export const SLIDE = 12;
export const EVIDENCE_STAGGER = 0.015;
