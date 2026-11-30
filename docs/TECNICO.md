# Zion NFS-e

Emissão de NFS-e (padrão nacional) para um ou mais emitentes, com os
recebimentos bancários (Cora e InfinitePay) servindo de base para o
faturamento, e contas a receber/pagar ligadas às notas.

- **backend/**: API FastAPI (Python 3.10), com a mesma engenharia do Zion Adm:
  `routes/` finas → `views/` de negócio → `infra/repositories/` (SQL
  parametrizado) → `infra/db.py` (pool mysql-connector). Integrações externas
  ficam em `integracoes/`:
  - `cora.py`: Cora (Integração Direta mTLS ou Parceria OAuth). Baixa as entradas
    (CREDIT, viram recebimentos) e as saídas (DEBIT, viram contas a pagar) do extrato.
  - `infinitepay.py`: Checkout Integrado da InfinitePay. Cria links de cobrança e confere
    pagamentos (`/payment_check`). A API não tem extrato; o pagamento volta por webhook.
  - `nfseNacional.py`: monta a DPS (leiaute 1.01), assina (XMLDSig RSA-SHA256),
    valida no XSD oficial (`schemas/nfse_1.01`) e transmite à Sefin Nacional.
    Também faz o cancelamento (evento 101101).
  - `danfse.py`: gera o PDF localmente. A API nacional de DANFSe foi suspensa pela NT 008/2026.
  - `certificado.py`: certificado A1 por emitente: o `.pfx` enviado pela tela
    (`certs/emitente_<id>.pfx`) ou, sem ele, o do `.env` (repositório do Windows no dev,
    `.pfx` no Linux). A raiz do CNPJ do certificado precisa bater com a do emitente.
  - `consultaPublica.py`: ViaCEP (CEP + código IBGE) e BrasilAPI (CNPJ).
- **frontend/**: UI em Flet servida no navegador, com tema claro ou escuro
  (botão sol/lua na barra superior, guardado por navegador). Os tokens de cor
  de `theme.py` são nomes de papéis do tema do Flet, então a troca vale só
  para a sessão de quem clicou. Telas: Recebimentos, Notas de serviço, Contas
  a receber e pagar (uma tela, com a combo Crédito/Débito), Clientes, Grupos
  de contas, Emitentes, Usuários e Integrações.
  Armadilhas do Flet 0.26 já vistas aqui: `Row(wrap=True)` com filho
  `expand` vira uma caixa cinza no navegador; `Dropdown` não seleciona opção
  de chave `""` (use uma chave como `"todas"`).

Banco: MySQL, schema `zion_nfse`. As tabelas, o usuário `admin` e o primeiro
emitente são criados sozinhos na primeira subida (`infra/schema.py`).

## Fluxo

1. Em **Recebimentos**, clique em *Baixar do Cora*. O sistema traz as entradas do período
   e, com *Lançar no contas a receber/pagar* marcado:
   - cada entrada dá baixa na conta a receber aberta do mesmo cliente e valor (ou vira
     uma conta já paga);
   - cada saída do Cora dá baixa na conta a pagar aberta de mesmo valor e vencimento
     próximo (±10 dias), ou vira uma conta já paga.
2. Cada pagador com CPF/CNPJ vira cliente (CNPJ: dados da Receita; sem endereço, o
   do emitente padrão). Sem documento no extrato, use *Salvar cliente* no recebimento.
3. Transferências de qualquer emitente cadastrado entram já como *ignoradas*.
4. *Gerar nota de serviço* cria o rascunho com cliente, valor, competência e o emitente
   padrão. Nota gerada pelo sistema (de recebimento ou de conta a receber) só é emitida
   depois de marcar *Confirmo o emitente* e *Confirmo a descrição dos serviços*.
5. Em **Notas de serviço**, escolha o emitente, confira e clique em *Salvar e emitir*.
   Para várias notas, marque os rascunhos na lista e use *Emitir selecionadas*: elas são
   transmitidas uma por uma, com o resultado de cada uma.
6. NFS-e autorizada gera (ou vincula) a conta a receber; NFS-e cancelada cancela a conta
   aberta.
   Cada conta tem um **grupo de contas** (obrigatório) e, se quiser, um **subgrupo**,
   cadastrados em *Grupos de contas*. O grupo vale para crédito, débito ou os dois. Os
   lançamentos automáticos usam os grupos SERVIÇOS PRESTADOS, RECEBIMENTOS BANCÁRIOS e
   PAGAMENTOS BANCÁRIOS, criados sozinhos na primeira vez.
   Para baixar várias de uma vez, marque as contas abertas na lista (a caixa do cabeçalho
   marca todas) e use *Baixar selecionadas*: cada uma é baixada pelo próprio valor, na data
   informada. A busca livre acha pedaços de palavra em qualquer ordem ("mens nov" acha
   "Mensalidade novembro"), sem diferenciar maiúsculas e acentos.
7. Em **Contas a receber**, *Cobrar via InfinitePay* gera um link de pagamento (o sistema
   oferece a cobrança logo depois de salvar um crédito em aberto com cliente). Quando o
   cliente paga, o webhook confere o pagamento, cria o recebimento (origem InfinitePay) e
   baixa a conta pelo valor pago.
   Com **Emitir a NFS-e ao receber** marcado, o emitente e a descrição dos serviços são
   confirmados ao gerar a cobrança (e o sistema confere antes certificado, código de
   tributação e CNPJ/CPF do cliente). No pagamento, a nota é emitida sozinha em segundo
   plano, no valor pago e com competência na data do pagamento. Se a Sefin recusar ou
   estiver fora, a conta fica paga, a nota fica como rascunho já confirmado e a linha da
   conta mostra o erro; é só abrir a nota e emitir. O cliente da conta é chave estrangeira
   (opcional) para `tb_cliente`: cliente com contas não é excluído.

## Rodar (dev, Windows)

```
cd backend
py -3.10 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env    REM preencha DB_PASSWORD, SECRET_KEY, CERT_SERIAL, CORA_*
python main.py            REM http://127.0.0.1:8020  (/docs = Swagger)

cd ..\frontend
py -3.10 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
python main.py            REM http://127.0.0.1:8565
```

Login inicial: `admin`, com a senha de `ADMIN_SENHA_INICIAL` (padrão `zion`). Troque a senha.

## Configuração

### Certificado (e-CNPJ A1)
- **Dev (Windows):** `CERT_MODO=windows` e `CERT_SERIAL=<número de série>`.
- **Servidor (Linux):** gere o `.pfx` com
  `scripts\exportar_certificado.ps1 -Serial <serial>`, copie-o para `backend/certs/` e use
  `CERT_MODO=arquivo`, `CERT_PFX_PATH=certs/emitente.pfx`, `CERT_PFX_SENHA=...`.

### Cora (Integração Direta)
No app Cora, em *Conta > Integrações via APIs*, gere a credencial. Ela tem três partes:
- `client_id`
- certificado
- chave privada

Coloque o certificado e a chave em `backend/certs/` e preencha `CORA_CLIENT_ID`,
`CORA_CERT_PATH` e `CORA_KEY_PATH`. `CORA_AMBIENTE` aceita `stage` ou `producao`.

### InfinitePay
Em **Integrações**, informe a InfiniteTag (e, se quiser, a chave de API `inchk_...` do
Checkout). Para o pagamento voltar sozinho, o `.env` precisa de
`API_PUBLIC_URL=https://SEU-DOMINIO/api`. O webhook fica em
`/infinitepay/webhook/<token>`; a InfinitePay não assina o webhook, então o token secreto
vai na URL e cada pagamento é conferido em `/payment_check` antes de ser aceito.

### Emitentes / NFS-e
Pode haver vários emitentes; um deles é o **padrão** (abre selecionado nas notas e
empresta o endereço aos clientes sem endereço). Emitente com notas não é excluído, só
inativado. *Enviar certificado* abre uma página do servidor para subir o `.pfx` daquele
emitente. Na tela **Emitentes**, por emitente, ficam:
- regime do Simples
- ambiente (comece em *Produção restrita*)
- série e numeração da DPS
- código de tributação nacional (6 dígitos)
- alíquota e descrição padrão

## Publicação (Ubuntu)

Nada no backend depende do Windows, exceto `CERT_MODO=windows`. Em produção:
- `uvicorn main:app` atrás de um proxy (nginx), com a API publicada em `/api`
- `.env` com credenciais reais e `SECRET_KEY` aleatória
- `CORS_ORIGINS` restrito ao domínio
- no front, `ZION_NFSE_API` e `ZION_NFSE_BROWSER_API=https://SEU-DOMINIO/api`
