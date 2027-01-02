import * as real from "react/jsx-dev-runtime";
import { spoken } from "./jsx-runtime";

export type { JSX } from "react";
type Make = (type: unknown, props: Record<string, unknown>, ...rest: unknown[]) => unknown;
const made = real as unknown as { Fragment: unknown; jsxDEV: Make };
/** Used only while developing. The built app uses jsx-runtime. */
export const Fragment = made.Fragment;
export const jsxDEV: Make = (type, props, ...rest) => made.jsxDEV(type, spoken(type, props), ...rest);
