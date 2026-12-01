"use strict";

// Esteira da abertura: um pagamento chega no extrato e vira uma NFS-e
// autorizada (número, chave de acesso e carimbo). Dados ilustrativos.
// Com "reduzir movimento", mostra o estado final parado.

(() => {
  const PAGAMENTOS = [
    { quem: "Mercado do Bairro Ltda", como: "Pix · link InfinitePay", valor: 320, servico: "Licença mensal do sistema" },
    { quem: "Ateliê Ponto Firme", como: "Pix · boleto Cora", valor: 180, servico: "Manutenção de site" },
    { quem: "Estúdio Lumen", como: "Cartão · link InfinitePay", valor: 450, servico: "Consultoria em marketing" },
    { quem: "Clínica Sorriso Leve", como: "Pix recebido · Cora", valor: 260, servico: "Suporte técnico mensal" },
    { quem: "Escola de Idiomas Vértice", como: "Pix · PicPay", valor: 380, servico: "Hospedagem e suporte" },
    { quem: "Padaria Trigo Bom", como: "Pix · boleto Cora", valor: 95, servico: "Instalação de PDV" },
    { quem: "Oficina Duas Rodas", como: "Pix · link InfinitePay", valor: 210, servico: "Treinamento de equipe" },
  ];
  const MAX_LINHAS = 4;
  const CICLO = 3600;

  const moeda = (v) => "R$ " + v.toFixed(2).replace(".", ",").replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  const hoje = new Date();
  const dataBr = `${String(hoje.getDate()).padStart(2, "0")}/${String(hoje.getMonth() + 1).padStart(2, "0")}/${hoje.getFullYear()}`;

  function chave(numero) {
    // 50 dígitos no formato da chave da NFS-e nacional (município, ambiente,
    // CNPJ, número...). Fictícia.
    const base = "3550308" + "2" + "12345678000195" + "00000000" + String(numero).padStart(13, "0");
    let resto = "";
    let x = numero * 7919;
    while ((base + resto).length < 50) { x = (x * 31 + 17) % 1000003; resto += String(x % 10); }
    return (base + resto).slice(0, 50);
  }

  function iniciar() {
    const esteira = document.querySelector(".esteira");
    const lista = document.getElementById("extrato-linhas");
    const nfse = document.getElementById("nfse");
    if (!esteira || !lista || !nfse) return;
    const campo = (id) => document.getElementById(id);
    const reduzir = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    let indice = 0;
    let numero = 131;
    let temporizador = null;
    let digitando = null;

    function linha(p, nova) {
      const li = document.createElement("li");
      if (nova) li.className = "nova";
      li.innerHTML = '<span class="quem"></span><span class="como"></span><span class="quanto"></span>';
      li.querySelector(".quem").textContent = p.quem;
      li.querySelector(".como").textContent = p.como;
      li.querySelector(".quanto").textContent = "+ " + moeda(p.valor).replace("R$ ", "");
      return li;
    }

    function preencherNota(p, n, animarChave) {
      campo("nfse-numero").textContent = n;
      campo("nfse-tomador").textContent = p.quem;
      campo("nfse-servico").textContent = p.servico;
      campo("nfse-data").textContent = dataBr;
      campo("nfse-valor").textContent = moeda(p.valor);
      const alvo = chave(n);
      const el = campo("nfse-chave");
      clearInterval(digitando);
      if (!animarChave) { el.textContent = alvo; return; }
      let i = 0;
      el.textContent = "";
      digitando = setInterval(() => {
        i += 3;
        el.textContent = alvo.slice(0, i);
        if (i >= alvo.length) clearInterval(digitando);
      }, 18);
    }

    if (reduzir) {
      PAGAMENTOS.slice(0, MAX_LINHAS).forEach((p, i) => {
        const li = linha(p, false);
        if (i === 0) li.classList.add("ativa"); else li.classList.add("antiga");
        lista.appendChild(li);
      });
      preencherNota(PAGAMENTOS[0], numero, false);
      return;
    }

    function passo() {
      const p = PAGAMENTOS[indice % PAGAMENTOS.length];
      indice += 1;
      numero += 1;
      lista.querySelectorAll("li").forEach((li) => { li.classList.remove("ativa", "nova"); li.classList.add("antiga"); });
      const nova = linha(p, true);
      nova.classList.add("ativa");
      lista.prepend(nova);
      while (lista.children.length > MAX_LINHAS) lista.lastElementChild.remove();

      esteira.classList.remove("fluindo");
      void esteira.offsetWidth;            // reinicia a animação do conduto
      esteira.classList.add("fluindo");
      nfse.classList.remove("carimbando");
      nfse.classList.add("trocando");
      setTimeout(() => {
        preencherNota(p, numero, true);
        nfse.classList.remove("trocando");
        setTimeout(() => nfse.classList.add("carimbando"), 520);
      }, 700);
    }

    // Começa com duas linhas já processadas, para a cena não abrir vazia.
    PAGAMENTOS.slice(-2).forEach((p) => lista.appendChild(Object.assign(linha(p, false), { className: "antiga" })));
    preencherNota(PAGAMENTOS[PAGAMENTOS.length - 1], numero, false);

    function ligar() { if (!temporizador) { passo(); temporizador = setInterval(passo, CICLO); } }
    function desligar() { clearInterval(temporizador); temporizador = null; }

    // Só anima com a abertura visível e a aba em primeiro plano.
    let visivel = true;
    if ("IntersectionObserver" in window) {
      new IntersectionObserver((ents) => {
        visivel = ents[0].isIntersecting;
        if (visivel && !document.hidden) ligar(); else desligar();
      }, { threshold: 0.2 }).observe(esteira);
    } else {
      ligar();
    }
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) desligar(); else if (visivel) ligar();
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    iniciar();
    document.querySelectorAll("[data-ano]").forEach((el) => { el.textContent = new Date().getFullYear(); });
  });
})();
