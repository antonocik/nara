// Fuzz the markdown renderer: user/model text must never become live HTML.
import fs from "node:fs";

const src = fs.readFileSync(new URL("../../app/static/app.js", import.meta.url), "utf8");
const body = src.slice(src.indexOf("const esc = "), src.lastIndexOf("async function boot"));
const { md } = new Function(body + "\nreturn { md };")();

const ALLOWED = new Set([
  "p", "strong", "em", "del", "code", "pre", "a", "ul", "ol", "li",
  "h1", "h2", "h3", "h4", "hr", "br", "table", "thead", "tbody", "tr", "th", "td", "blockquote",
]);

const cases = [
  '<img src=x onerror="alert(1)">',
  "<script>alert(1)</script>",
  "[klik](javascript:alert(1))",
  '[klik](https://contoh.com/"onmouseover="alert(1))',
  "`<b>kode</b>`",
  "```html\n<script>alert(1)</script>\n```",
  "| a | b |\n|---|---|\n| <img src=x onerror=alert(1)> | 2 |",
  "**<svg onload=alert(1)>**",
  "# <iframe src=//evil>",
  '<a href="https://evil">x</a>',
  '![img](https://x/y.png" onerror="alert(1))',
];

let bad = 0;
for (const input of cases) {
  const html = md(input);
  const unexpected = [...html.matchAll(/<\/?([a-zA-Z][\w-]*)/g)]
    .map((m) => m[1].toLowerCase())
    .filter((tag) => !ALLOWED.has(tag));
  const handlers = [...html.matchAll(/<[^>]*\son\w+\s*=/gi)].length;
  const unsafeHref = [...html.matchAll(/<a[^>]+href="(?!https?:)[^"]*"/gi)].length;
  if (unexpected.length || handlers || unsafeHref) {
    bad++;
    console.log(`LEAK ${JSON.stringify(input)} -> ${html}`);
  }
}
console.log(bad === 0 ? "ok: semua output ter-escape" : `${bad} kebocoran`);
process.exit(bad === 0 ? 0 : 1);
