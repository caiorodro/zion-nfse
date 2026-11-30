"use strict";

// Tema claro/escuro. Carregado no <head> sem defer: a página já nasce no tema
// certo, sem piscar. Sem escolha salva, segue o tema do sistema operacional.

(() => {
  const CHAVE = "zionnfse.site.tema";
  const COR_BARRA = { escuro: "#232838", claro: "#F1F2F7" };
  const SOL = '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>';
  const LUA = '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/></svg>';
  const raiz = document.documentElement;

  let tema = null;
  try { tema = localStorage.getItem(CHAVE); } catch { /* armazenamento bloqueado */ }
  if (tema !== "claro" && tema !== "escuro") {
    tema = window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches ? "claro" : "escuro";
  }

  function aplicar() {
    raiz.dataset.tema = tema;
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = COR_BARRA[tema];
  }
  aplicar();

  document.addEventListener("DOMContentLoaded", () => {
    const botoes = document.querySelectorAll("[data-tema-botao]");
    // O ícone mostra para onde o clique leva.
    function desenhar() {
      const claro = tema === "claro";
      const rotulo = claro ? "Usar tema escuro" : "Usar tema claro";
      botoes.forEach((b) => {
        b.innerHTML = claro ? LUA : SOL;
        b.setAttribute("aria-label", rotulo);
        b.title = rotulo;
      });
    }
    botoes.forEach((b) => b.addEventListener("click", () => {
      tema = tema === "claro" ? "escuro" : "claro";
      try { localStorage.setItem(CHAVE, tema); } catch { /* sem armazenamento */ }
      aplicar();
      desenhar();
    }));
    desenhar();
  });
})();
