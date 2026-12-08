// The docs corpus is small. Literal matching also handles Chinese terms and bone names.
const inWorker = typeof importScripts === "function";
const indexUrl = inWorker ? new URL("search_index.json", self.location.href)
  : new URL("search/search_index.json", document.baseURI);
let documents = [];

function normalize(text) {
  return text.normalize("NFKC").toLowerCase();
}

async function init() {
  const response = await fetch(indexUrl);
  const index = await response.json();
  documents = index.docs.map(doc => ({
    ...doc,
    indexedTitle: normalize(doc.title),
    indexedText: normalize(doc.text),
  }));
  postMessage({ config: index.config });
  postMessage({ allowSearch: true });
}

function search(query) {
  const terms = normalize(query).trim().split(/\s+/).filter(Boolean);
  if (!terms.length) return [];
  return documents
    .map(doc => ({ doc, score: terms.reduce((score, term) => {
      if (doc.indexedTitle.includes(term)) return score + 3;
      return doc.indexedText.includes(term) ? score + 1 : -Infinity;
    }, 0) }))
    .filter(result => result.score > 0)
    .sort((a, b) => b.score - a.score)
    .slice(0, 20)
    .map(({ doc }) => {
      const at = Math.max(0, doc.indexedText.indexOf(terms[0]) - 32);
      return { title: doc.title, location: doc.location, summary: doc.text.slice(at, at + 200) };
    });
}

if (inWorker) self.onmessage = ({ data }) => {
  if (data.init) init();
  else if (typeof data.query === "string") postMessage({ results: search(data.query) });
};
