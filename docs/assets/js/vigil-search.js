"use strict";

const search = document.querySelector(".vigil-search");

if (search) {
  const input = search.querySelector("input");
  const results = document.getElementById(input.getAttribute("aria-controls"));
  const status = results.querySelector("[role=status]");
  const list = results.querySelector("ul");
  const clean = (text) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
  const prepare = (entry) => ({ ...entry, titleText: clean(entry.title), bodyText: clean(entry.text) });
  const score = (entry, words) => {
    let total = 0;
    for (const word of words) {
      if (entry.titleText.includes(word)) total += 3;
      else if (entry.bodyText.includes(word)) total += 1;
      else return 0;
    }
    return total;
  };
  let index;
  let revision = 0;

  async function find() {
    const currentRevision = ++revision;
    const words = clean(input.value.trim()).split(/\s+/).filter(Boolean);
    list.replaceChildren();
    status.textContent = "";
    results.hidden = words.length === 0;
    if (results.hidden) return;

    index ??= fetch(search.dataset.index)
      .then((response) => {
        if (!response.ok) throw new Error(response.status);
        return response.json();
      })
      .then((pages) => pages.map((page) => prepare({
        ...page,
        sections: page.sections.map(prepare),
      })))
      .catch((error) => {
        index = undefined;
        throw error;
      });

    try {
      const pages = await index;
      if (currentRevision !== revision) return;
      const matches = pages
        .map((page) => ({ page, rank: score(page, words) }))
        .filter(({ rank }) => rank > 0)
        .sort((a, b) => b.rank - a.rank)
        .slice(0, 12);
      if (!matches.length) status.textContent = search.dataset.empty;
      for (const { page } of matches) {
        const section = page.sections.reduce((best, candidate) =>
          score(candidate, words) > score(best, words) ? candidate : best, page);
        const item = document.createElement("li");
        const link = document.createElement("a");
        link.href = section.anchor ? page.url + "#" + encodeURIComponent(section.anchor) : page.url;
        link.textContent = section.anchor ? page.title + " · " + section.title : page.title;

        const snippet = document.createElement("small");
        const firstMatch = section.bodyText.indexOf(words[0]);
        const start = Math.max(0, firstMatch - 35);
        const end = start + 140;
        snippet.textContent = (start ? "…" : "") + section.text.slice(start, end).trim() +
          (end < section.text.length ? "…" : "");
        link.append(snippet);
        item.append(link);
        list.append(item);
      }
    } catch {
      if (currentRevision === revision) status.textContent = search.dataset.error;
    }
  }

  input.addEventListener("input", find);
  input.addEventListener("focus", find);
  search.addEventListener("focusout", (event) => {
    if (!search.contains(event.relatedTarget)) results.hidden = true;
  });
  search.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      input.focus();
      results.hidden = true;
    }
    if (event.key === "ArrowDown" && event.target === input && !results.hidden) {
      event.preventDefault();
      list.querySelector("a")?.focus();
    }
  });
}

// Just the Docs creates the code copy buttons at DOM ready.
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".copy-icon").forEach((icon) => {
    icon.closest("button").setAttribute("aria-label", document.body.dataset.copyLabel);
  });
  document.querySelector("#site-nav .nav-list-link.active")?.setAttribute("aria-current", "page");
});
