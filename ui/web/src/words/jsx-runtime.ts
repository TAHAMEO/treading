/**
 * React's own element maker, with one step in front: text on the page goes through the word book first.
 * Screens are written once, in English. In English this step does nothing at all.
 */
import { Fragment as ReactFragment } from "react";
import * as real from "react/jsx-runtime";
import { language, sayAll, t } from "./say";

export type { JSX } from "react";
export const Fragment = ReactFragment;

const SPOKEN = ["aria-label", "title", "placeholder", "alt"] as const;
type Props = Record<string, unknown>;

export function spoken(type: unknown, props: Props): Props {
  if (language() === "en" || (typeof type !== "string" && type !== ReactFragment) || type === "pre" || type === "textarea" || props["translate"] === "no") return props;
  const out = { ...props };
  for (const k of SPOKEN) if (typeof out[k] === "string") out[k] = t(out[k]);
  if (typeof out["children"] === "string") out["children"] = t(out["children"]);
  else if (Array.isArray(out["children"])) out["children"] = sayAll(out["children"]);
  return out;
}

type Make = typeof real.jsx;
export const jsx: Make = (type, props, key) => real.jsx(type, spoken(type, props as Props), key);
export const jsxs: Make = (type, props, key) => real.jsxs(type, spoken(type, props as Props), key);
