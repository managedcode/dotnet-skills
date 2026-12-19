import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { runInNewContext } from "node:vm";

test("the skill modal keeps local navigation and clears invalid links between skills", () => {
  const page = {
    skills: [
      { name: "valid", sourceUrl: "https://github.com/owner/repo", detailUrl: "../skills/valid/",
        upstreamLinks: [{ label: "Docs", url: "https://example.org/docs" }] },
      { name: "invalid", sourceUrl: "data:,invalid", detailUrl: "https://other.example/",
        upstreamLinks: [{ label: "Invalid", url: "file:///example" }] },
    ],
  };
  const button = { dataset: {}, addEventListener(type, cb) { this[type] = cb; } };
  const elements = new Map();
  const element = () => ({
    addEventListener() {}, setAttribute() {}, focus() {}, querySelector: element,
    removeAttribute(key) { delete this[key]; },
    append(link) { this.links.push(link); },
    replaceChildren() { this.links = []; },
    get childElementCount() { return this.links.length; },
  });
  const document = {
    body: { style: {} },
    addEventListener(type, cb) { if (type === "DOMContentLoaded") cb(); },
    querySelectorAll: selector => selector === "[data-open-skill]" ? [button] : [],
    createElement: element,
    getElementById(id) {
      if (!id.startsWith("skill-modal") && id !== "page-data") return null;
      if (!elements.has(id)) elements.set(id, element());
      return elements.get(id);
    },
  };
  document.getElementById("page-data").textContent = JSON.stringify(page);
  const window = { location: new URL("https://example.org/catalog/") };
  const script = readFileSync(new URL("../../github-pages/assets/site.js", import.meta.url), "utf8");
  runInNewContext(script, { document, window, URL });
  const source = elements.get("skill-modal-source");
  const detail = elements.get("skill-modal-page");
  button.dataset.openSkill = "valid";
  button.click();
  assert.equal(source.href, page.skills[0].sourceUrl);
  assert.equal(detail.href, "https://example.org/skills/valid/");
  assert.equal(elements.get("skill-modal-upstream-links").childElementCount, 1);
  button.dataset.openSkill = "invalid";
  button.click();
  assert.equal(source.href, undefined);
  assert.equal(detail.href, undefined);
  assert.equal(elements.get("skill-modal-upstream").hidden, true);
});
