const sources = document.querySelectorAll("pre.language-mermaid > code, pre > code.language-mermaid");
if (sources.length) {
  const loaded = await new Promise((resolve) => {
    const script = document.createElement("script");
    script.src = new URL("mermaid.min.js", import.meta.url);
    script.onload = () => resolve(true);
    script.onerror = () => resolve(false);
    document.head.append(script);
  });
  if (loaded) await renderDiagrams(globalThis.mermaid);
}

async function renderDiagrams(mermaid) {
  mermaid.initialize({ startOnLoad: false, securityLevel: "strict" });
  for (const source of sources) {
    const diagram = document.createElement("div");
    const original = source.parentElement;
    original.after(diagram);
    diagram.textContent = source.textContent;
    try {
      await mermaid.run({ nodes: [diagram] });
      original.remove();
    } catch (error) {
      diagram.remove();
      console.warn("Could not render Mermaid diagram", error);
    }
  }
}
