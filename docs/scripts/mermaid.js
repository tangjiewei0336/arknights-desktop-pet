const sources = document.querySelectorAll("pre > code.language-mermaid");
if (sources.length) {
  const { default: mermaid } = await import("https://cdn.jsdelivr.net/npm/mermaid@12.4.1/dist/mermaid.esm.min.mjs");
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
