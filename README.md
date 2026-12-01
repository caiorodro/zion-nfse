# Zion NFS-e

Sistema web para **emissão de NFS-e no padrão nacional** (Sefin Nacional, leiaute 1.01), com vários emitentes, integrado aos **recebimentos bancários** (Banco Cora, InfinitePay e PicPay) e a um **contas a receber/pagar**. A ideia é que o dinheiro que entra na conta vire nota fiscal com poucos cliques, ou sozinho.

## O que ele faz

- **Baixa o extrato do Cora** (Integração Direta via mTLS ou Parceria OAuth). Entradas viram recebimentos e baixam contas a receber; saídas baixam contas a pagar.
- **Gera e emite NFS-e**: monta a DPS, assina com certificado A1 (XMLDSig RSA-SHA256), valida no XSD oficial e transmite. Também emite em lote e cancela (evento 101101).
- **DANFSe em PDF** gerado localmente.
- **Cobrança via InfinitePay**: cria o link de pagamento, recebe o webhook, confere o pagamento e pode **emitir a nota automaticamente** quando o cliente paga.
- **Cobrança via PicPay** (API Pix): gera o Pix com validade de 24 h numa página de pagamento própria, renova o QR Code se ele expirar, confirma pelo webhook (sempre conferindo o status na API) e também pode emitir a nota sozinha.
- **Cadastro de clientes enriquecido** pela BrasilAPI (CNPJ) e ViaCEP.
- **API pública v1** com autenticação, idempotência e documentação, para sistemas de terceiros emitirem notas.
- Relatórios em PDF, exportação de XML, dashboard, grupos de contas e usuários.

## Stack

| Camada | Tecnologias |
|---|---|
| Backend | Python 3.10, FastAPI, MySQL (mysql-connector), JWT, `cryptography` (assinatura XML e Fernet para segredos no banco), lxml, ReportLab |
| Frontend | Flet 0.26 servido no navegador, com tema claro/escuro |
| Site | HTML/CSS/JS estático (`site/`) |
| Deploy | Ubuntu, systemd, nginx e certbot (`deploy/instalar.sh`) |

Arquitetura do backend: `routes/` → `views/` → `infra/repositories/` → `infra/db.py`, com integrações isoladas em `integracoes/`. O schema do banco é criado e migrado sozinho na primeira subida (`infra/schema.py`).

## Como rodar

```bash
cd backend
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env      # preencha DB_PASSWORD, SECRET_KEY, certificado e Cora
python main.py              # http://127.0.0.1:8020  (/docs = Swagger)

cd ../frontend
pip install -r requirements.txt
python main.py              # http://127.0.0.1:8565
```

O login inicial é `admin`, com a senha definida em `ADMIN_SENHA_INICIAL`.

📖 Fluxo completo, configuração de certificado, Cora, InfinitePay e publicação: [docs/TECNICO.md](docs/TECNICO.md).

## Como foi construído

Projeto desenvolvido por um Forward Deployed Engineer: requisitos levantados direto na operação dos clientes e software entregue em produção. A engenharia usa IA de forma intensiva, com **Claude / Claude Code** como par de programação em arquitetura, implementação, revisão, migrações e scripts de deploy.

## Autor

**Caio Rodrigues**, Forward Deployed Engineer · Python · IA aplicada

Disponível para **projetos freelance**: sistemas sob medida, integrações fiscais (NFC-e/NFS-e), pagamentos e automação com IA.
[GitHub](https://github.com/caiorodro) · [LinkedIn](https://www.linkedin.com/in/caio-rodrigues-300a8414/)
