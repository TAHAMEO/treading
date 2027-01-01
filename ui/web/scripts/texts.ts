/** Finds every sentence a screen can show, in the form the word book uses: {} stands for what is filled in. */
import { readdirSync, readFileSync } from "node:fs";
import ts from "typescript";

const ROOT = `${import.meta.dirname}/../src`;
const SKIP_ATTR = new Set(["className", "key", "id", "href", "d", "viewBox", "stroke", "fill", "type", "name", "value", "pattern", "inputMode", "scope", "tone", "help", "role", "autoComplete", "accept", "rel", "target", "src", "layoutId", "strokeDasharray", "strokeLinecap", "strokeLinejoin", "data-testid", "aria-live", "layout", "mode", "placement"]);
const SPOKEN = new Set(["aria-label", "title", "placeholder", "alt", "label", "hint", "text"]);
const WORDY = /[A-Za-z]{2}/;

function jsxText(raw: string): string {
  const lines = raw.split(/\r?\n/).map((l, i, all) => { let x = l.replace(/\t/g, " "); if (i > 0) x = x.replace(/^ +/, ""); if (i < all.length - 1) x = x.replace(/ +$/, ""); return x; }).filter(Boolean);
  return lines.join(" ").replace(/&quot;/g, '"').replace(/&amp;/g, "&");
}
const human = (s: string) => WORDY.test(s.replaceAll("{}", "")) && (/^[A-Z"{]/.test(s) || / /.test(s)) && !/^(var\(|\d+px|M\d|#|[a-z-]+: |inset|calc|rgb|minmax|\w+\/)/.test(s);

export function texts(): Map<string, string> {
  const found = new Map<string, string>();
  const files = [`${ROOT}/App.tsx`, `${ROOT}/lib/help.ts`, `${ROOT}/lib/times.ts`, `${ROOT}/lib/api.ts`, `${ROOT}/lib/store.ts`, `${ROOT}/design/components.tsx`, ...["screens", "charts"].flatMap((d) => readdirSync(`${ROOT}/${d}`).filter((f) => /\.tsx?$/.test(f) && !/test|Gallery/.test(f)).map((f) => `${ROOT}/${d}/${f}`))];
  for (const file of files) {
    const tree = ts.createSourceFile(file, readFileSync(file, "utf8"), ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
    const add = (s: string) => { const x = s.trim(); if (human(x) && x.replaceAll("{}", "").trim().length > 1) found.set(x, file.split("/").at(-1)!); };
    const template = (n: ts.TemplateExpression) => n.head.text + n.templateSpans.map((s) => `{}${s.literal.text}`).join("");
    const walk = (n: ts.Node): void => {
      if (ts.isImportDeclaration(n) || ts.isTypeNode(n) || ts.isInterfaceDeclaration(n) || ts.isTypeAliasDeclaration(n)) return;
      if (ts.isJsxAttribute(n)) {
        const name = n.name.getText();
        if (SKIP_ATTR.has(name)) { if (n.initializer && name === "value") return; return; }
        if (n.initializer && ts.isStringLiteral(n.initializer) && SPOKEN.has(name)) { add(n.initializer.text); return; }
      }
      if (ts.isJsxElement(n) || ts.isJsxFragment(n)) {
        const parts = n.children.map((c) => (ts.isJsxText(c) ? jsxText(c.text) : ts.isJsxExpression(c) ? (!c.expression ? "" : ts.isStringLiteral(c.expression) ? c.expression.text : "{}") : "{}"));
        if (parts.some((p) => WORDY.test(p.replaceAll("{}", "")))) { const x = parts.join("").trim(); if (x.replaceAll("{}", "").trim().length > 1) found.set(x, file.split("/").at(-1)!); }
      }
      if (ts.isTemplateExpression(n)) add(template(n));
      else if (ts.isStringLiteral(n) || ts.isNoSubstitutionTemplateLiteral(n)) { const p = n.parent; if (!(ts.isPropertyAssignment(p) && p.name === n) && !ts.isElementAccessExpression(p) && !(ts.isBinaryExpression(p) && /===|!==/.test(p.operatorToken.getText())) && !ts.isCaseClause(p)) add(n.text); }
      n.forEachChild(walk);
    };
    walk(tree);
  }
  return found;
}
