import { cp, mkdir, readFile, stat } from "node:fs/promises";
import { resolve } from "node:path";

const source = resolve("web");
const output = resolve("dist/web");
const html = await readFile(resolve(source, "index.html"), "utf8");
for (const [, path] of html.matchAll(/(?:href|src)="(\/assets\/[^"?#]+)/g)) {
  if (!(await stat(resolve(source, "." + path))).isFile()) {
    throw new Error("Missing frontend asset " + path);
  }
}
const tools = JSON.parse(await readFile(resolve(source, "catalog.json"), "utf8"));
if (tools.length !== 44) throw new Error("Expected 44 catalog entries");
await mkdir(output, { recursive: true });
await cp(source, output, { recursive: true });
console.log("Packaged static production assets in dist/web");
