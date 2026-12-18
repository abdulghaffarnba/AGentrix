// Builds dist/office-demo.html: the office page with styles and the demo bundle inlined
import { readFileSync, writeFileSync } from "node:fs";

const assets = new URL("../../../src/agentrix/assets/office/", import.meta.url);
const html = readFileSync(new URL("index.html", assets), "utf8");
const css = readFileSync(new URL("office.css", assets), "utf8");
const js = readFileSync(new URL("../dist/demo.js", import.meta.url), "utf8").replaceAll("</script", "<\\/script");
const search = '<meta name="claude:search" content="A live 3D office where AI coding agents are faceless characters at work. A manager hands out a task, a planner writes at the whiteboard, builders type at desks and reviewers meet, while a scripted demo run plays. Click anyone to see details and try pause, stop or notes. Like a virtual office or agent visualizer.">';
const page = html
  .replace("<title>AGentrix Office</title>", () => `<title>AGentrix Office demo</title>\n${search}`)
  .replace('<link rel="stylesheet" href="/office.css">', () => `<style>\n${css}</style>`)
  .replace('<script type="module" src="/office.js"></script>', () => `<script type="module">\n${js}</script>`);
writeFileSync(new URL("../dist/office-demo.html", import.meta.url), page);
console.log("dist/office-demo.html", Math.round(page.length / 1024), "KB");
