API REST do **Zion NFS-e** para integrar outros sistemas (ERP, PDV, loja virtual, planilhas) com o cadastro de clientes e emitentes, o contas a receber e a pagar e a **emissão de NFS-e no padrão nacional**.

- **URL base:** `{URL_BASE}`
- **Formato:** JSON (UTF-8) na entrada e na saída
- **Autenticação:** OAuth2 *client credentials* (token Bearer de 1 hora)
- **Documentação interativa:** [Swagger]({URL_BASE}/docs) · [ReDoc]({URL_BASE}/redoc) · [OpenAPI (JSON)]({URL_BASE}/openapi.json)

---

## 1. Primeiros passos

1. Um administrador do Zion NFS-e cria uma **credencial** em *Configurações → API aberta*, marcando só as permissões (escopos) de que a integração precisa.
2. O sistema mostra o `client_id` (`zn_…`) e o `client_secret` (`zns_…`). **O secret aparece uma única vez.** Guarde-o em local seguro (cofre de segredos, variável de ambiente) e nunca o coloque em código de front-end, aplicativo ou repositório.
3. A integração troca o par por um **access token** e o envia em todas as chamadas.

### Gerar o token

```bash
curl -X POST "{URL_BASE}/auth/token" \
  -H "Content-Type: application/json" \
  -d '{"grant_type": "client_credentials", "client_id": "zn_…", "client_secret": "zns_…"}'
```

```json
{"access_token": "eyJhbGciOi…", "token_type": "Bearer", "expires_in": 3600,
 "scope": "clientes:ler clientes:escrever nfse:emitir nfse:ler"}
```

Também são aceitos o corpo `application/x-www-form-urlencoded` e as credenciais por **HTTP Basic** (`Authorization: Basic base64(client_id:client_secret)`) — o padrão das bibliotecas OAuth2.

### Usar o token

```bash
curl "{URL_BASE}/clientes?busca=mercado" -H "Authorization: Bearer eyJhbGciOi…"
```

**Reutilize o token** até perto de expirar (renove quando faltar ~5 minutos ou ao receber `401 token_expirado`). Não peça um token novo a cada requisição: o endpoint de token aceita no máximo 10 pedidos por minuto por IP.

Credencial **desativada**, **excluída** ou com o secret trocado perde o acesso na hora (tokens já emitidos por um secret antigo valem até expirar — no máximo 1 hora; para cortar na hora, desative a credencial). A credencial pode ainda ser restrita a uma lista de **IPs**.

---

## 2. Escopos (permissões)

| Escopo | Permite |
|---|---|
| `grupos:ler` | Listar e consultar grupos e subgrupos de contas |
| `grupos:escrever` | Criar, alterar e excluir grupos e subgrupos |
| `contas:ler` | Listar e consultar contas a receber e a pagar |
| `contas:escrever` | Criar, alterar, baixar, estornar, cancelar e excluir contas |
| `clientes:ler` | Listar e consultar clientes |
| `clientes:escrever` | Criar, alterar e excluir clientes |
| `emitentes:ler` | Listar e consultar emitentes e o certificado |
| `emitentes:escrever` | Criar e alterar emitentes e enviar o certificado A1 |
| `nfse:ler` | Listar e consultar NFS-e, baixar XML e DANFSe, exportar os XMLs do período (ZIP) |
| `nfse:emitir` | Emitir (individual e em lote), reenviar, excluir rascunho e cancelar NFS-e |

Chamada sem o escopo necessário recebe `403 escopo_insuficiente`. No pedido do token é possível pedir só parte dos escopos liberados (`"scope": "nfse:ler"`).

---

## 3. Convenções

- **Campos em MAIÚSCULAS** (`RAZAO_SOCIAL`, `VALOR_SERVICO`), iguais aos do sistema. Parâmetros de URL em minúsculas.
- **Datas:** `AAAA-MM-DD` (ex.: `2026-12-10`). Data e hora nas respostas: `dd/mm/aaaa hh:mm` (horário de Brasília) quando indicado.
- **Valores:** número com ponto decimal, em reais (`320.5`). Nada de string, nada de centavos.
- **CNPJ/CPF, CEP, telefone:** só dígitos (pontuação enviada é ignorada).
- **Textos** de cadastro são gravados em maiúsculas.
- **Alterações** usam `PATCH` com **só os campos que mudam**. Para apagar um campo opcional, envie `null`.
- **Criações** respondem `201 Created` com o registro completo; exclusões respondem `204 No Content`.
- Campo desconhecido no corpo é recusado (`400 validacao`) — isso evita erros de digitação silenciosos.

### Paginação

Listas grandes aceitam `pagina` (começa em 1) e `por_pagina` (padrão 50, máximo 200) e respondem:

```json
{"itens": [ … ], "total": 312, "pagina": 1, "por_pagina": 50, "paginas": 7}
```

---

## 4. Erros

Todo erro tem o mesmo formato:

```json
{"erro": {"status": 409, "codigo": "conflito",
          "mensagem": "Já existe um cliente com este CNPJ/CPF.",
          "id_requisicao": "9f2c4e1a7b3d5f60"}}
```

- `codigo` é estável: use-o na lógica do seu sistema. `mensagem` é em português e pode ser mostrada ao usuário.
- Erros de validação (`400 validacao`) trazem também `campos`: `[{"campo": "VALOR", "mensagem": "campo obrigatório"}]`.
- Toda resposta traz o cabeçalho `X-Request-Id` — informe-o ao suporte.

| HTTP | Códigos mais comuns | O que fazer |
|---|---|---|
| 400 | `validacao`, `requisicao_invalida` | Corrija os dados enviados |
| 401 | `nao_autenticado`, `token_expirado`, `token_invalido`, `credencial_invalida`, `credencial_inativa` | Gere um token novo / confira a credencial |
| 403 | `escopo_insuficiente`, `ip_nao_permitido` | Peça a permissão ao administrador |
| 404 | `nao_encontrado` | Confira o id |
| 409 | `conflito`, `conta_ja_faturada`, `em_processamento` | O estado atual não permite a operação |
| 422 | `rejeitada`, `idempotency_key_reutilizada` | Veja a mensagem |
| 429 | `limite_excedido` | Aguarde o tempo de `Retry-After` |
| 5xx | `erro_interno` | Tente de novo com espera progressiva |

---

## 5. Limites

- **120 requisições por minuto** por credencial. Cada resposta traz `X-RateLimit-Limit` e `X-RateLimit-Remaining`; ao estourar, `429` com `Retry-After` (segundos).
- **10 pedidos de token por minuto** por IP.
- Lote de NFS-e: **até 100 notas** por requisição.

---

## 6. Idempotência (reenvio seguro)

Nas criações (`POST /v1/nfse`, `POST /v1/nfse/lote`, `POST /v1/contas`) envie o cabeçalho **`Idempotency-Key`** com um valor único por operação — um UUID ou o identificador do pedido no seu sistema:

```
Idempotency-Key: pedido-48213
```

- Se a conexão cair ou der timeout, **reenvie a mesma requisição com a mesma chave**: a API devolve o resultado original (com o cabeçalho `Idempotent-Replayed: true`) em vez de criar ou emitir de novo.
- A mesma chave com outro corpo é recusada (`422 idempotency_key_reutilizada`).
- Enquanto a primeira requisição ainda estiver em execução, a repetição recebe `409 em_processamento`.
- As chaves valem por 30 dias.

**Para NFS-e isso é essencial**: sem a chave, um reenvio após timeout pode gerar uma segunda nota para o mesmo serviço.

---

## 7. NFS-e: como funciona a emissão

A nota é transmitida para a **Sefin Nacional** (padrão nacional da NFS-e) e assinada com o **certificado A1 do emitente**. Antes de emitir, confira:

- o **emitente** tem certificado A1 válido (`GET /v1/emitentes/{id}/certificado`) e o código de tributação e a descrição padrão preenchidos;
- o **cliente** (tomador) tem CNPJ/CPF e endereço com `COD_MUNICIPIO` (código IBGE de 7 dígitos);
- o ambiente do emitente: `AMBIENTE_NFSE = 2` é **produção restrita** (testes, sem valor fiscal); `1` é **produção**. Faça a homologação da integração em produção restrita.

### Situações (`STATUS`)

| STATUS | Texto | Significado |
|---|---|---|
| 0 | Rascunho | Gravada, ainda não transmitida (ou falhou antes da Sefin responder — veja `ERRO_EMISSAO`) |
| 1 | Autorizada | NFS-e gerada: `NUMERO_NFSE` e `CHAVE_ACESSO` preenchidos |
| 2 | Rejeitada | A Sefin recusou — motivo em `MENSAGEM_RETORNO` (ex.: `E0160 …`) |
| 3 | Cancelada | Evento de cancelamento registrado |

Uma nota rejeitada ou em rascunho pode ser **reenviada** com `POST /v1/nfse/{id}/emitir` depois de corrigir o cadastro; o número de DPS é reaproveitado.

### Emissão individual

```bash
curl -X POST "{URL_BASE}/nfse" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -H "Idempotency-Key: pedido-48213" \
  -d '{"ID_CLIENTE": 57, "VALOR_SERVICO": 320.00,
       "DESCRICAO_SERVICO": "Licença mensal do sistema - dezembro/2026"}'
```

A resposta (HTTP 201, de 2 a 10 segundos) é a nota com o `STATUS` final. Campos não enviados (emitente, alíquota, códigos de tributação, descrição, competência) usam os **padrões do emitente** e a data de hoje.

### Faturar uma conta a receber

Envie `ID_CONTA`: cliente, valor e descrição saem da conta (se não forem enviados) e a nota fica ligada a ela. Quando a nota é autorizada, a conta passa a acompanhá-la (se a nota for cancelada, a conta aberta é cancelada junto).

```json
{"ID_CONTA": 812}
```

### Emissão em lote

```bash
curl -X POST "{URL_BASE}/nfse/lote" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -H "Idempotency-Key: fechamento-2026-12" \
  -d '{"NOTAS": [{"ID_CONTA": 812}, {"ID_CONTA": 813},
                 {"ID_CLIENTE": 57, "VALOR_SERVICO": 150.0}]}'
```

Resposta imediata (`202 Accepted`) com o `ID_LOTE` e `STATUS = PENDENTE`. As notas são emitidas em segundo plano; consulte `GET /v1/nfse/lote/{ID_LOTE}` a cada 5–10 segundos até `STATUS = CONCLUIDO`:

```json
{"ID_LOTE": "lote_4e1a…", "STATUS": "CONCLUIDO", "QUANTIDADE": 3, "PROCESSADAS": 3,
 "AUTORIZADAS": 2, "FALHAS": 1,
 "RESULTADOS": [
   {"INDICE": 0, "SITUACAO": "AUTORIZADA", "ID_NFSE": 140, "NUMERO_NFSE": "131", "CHAVE_ACESSO": "3550308…"},
   {"INDICE": 1, "SITUACAO": "AUTORIZADA", "ID_NFSE": 141, "NUMERO_NFSE": "132", "CHAVE_ACESSO": "3550308…"},
   {"INDICE": 2, "SITUACAO": "REJEITADA", "ID_NFSE": 142, "MENSAGEM": "E0312 - …"}]}
```

Uma falha não interrompe as demais notas do lote.

### Documentos

- `GET /v1/nfse/{id}/xml` — XML da NFS-e autorizada.
- `GET /v1/nfse/{id}/danfse` — PDF (DANFSe).
- `GET /v1/nfse/xmls?inicio=2026-11-01&fim=2026-11-30` — **ZIP com os XMLs de todas as notas do período** (pastas `autorizadas/` e `canceladas/` + `resumo.csv`), pronto para enviar ao contador. Filtros: `base` (`competencia` ou `emissao`), `id_emitente`, `incluir_canceladas`, `ambiente`.

```bash
curl -o xmls_novembro.zip "{URL_BASE}/nfse/xmls?inicio=2026-11-01&fim=2026-11-30" \
  -H "Authorization: Bearer $TOKEN"
```

---

## 8. Fluxos comuns

**Cadastrar o cliente (se ainda não existir) e emitir a nota**

1. `GET /v1/clientes/documento/{cnpj}` → 404? então `POST /v1/clientes`.
2. `POST /v1/nfse` com `ID_CLIENTE`, `VALOR_SERVICO` e `Idempotency-Key`.
3. Guarde `ID_NFSE`, `NUMERO_NFSE` e `CHAVE_ACESSO`; baixe o PDF se precisar enviar ao cliente.

**Lançar a cobrança e faturar quando receber**

1. `GET /v1/grupos?tipo=R` para escolher o grupo.
2. `POST /v1/contas` com `TIPO: "R"`, cliente, valor e vencimento.
3. Ao receber: `POST /v1/contas/{id}/baixar`.
4. `POST /v1/nfse` com `{"ID_CONTA": id}`.

**Fechamento do mês**

1. `GET /v1/contas?tipo=R&situacao=paga&inicio=…&fim=…`.
2. `POST /v1/nfse/lote` com um item `{"ID_CONTA": …}` por conta ainda sem nota (`ID_NFSE` vazio).
3. Acompanhe o lote até `CONCLUIDO`.

---

## 9. Exemplos de cliente

**Python (requests)**

```python
import time, uuid, requests

BASE = "{URL_BASE}"
_token = {"valor": None, "expira": 0}

def token():
    if time.time() > _token["expira"] - 300:
        r = requests.post(f"{BASE}/auth/token", json={
            "grant_type": "client_credentials",
            "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET}, timeout=30)
        r.raise_for_status()
        d = r.json()
        _token.update(valor=d["access_token"], expira=time.time() + d["expires_in"])
    return _token["valor"]

def api(metodo, caminho, **kw):
    h = {"Authorization": f"Bearer {token()}", **kw.pop("headers", {})}
    r = requests.request(metodo, f"{BASE}{caminho}", headers=h, timeout=60, **kw)
    if r.status_code >= 400:
        raise RuntimeError(r.json()["erro"]["mensagem"])
    return r.json() if r.content else None

nota = api("POST", "/nfse", json={"ID_CLIENTE": 57, "VALOR_SERVICO": 320.0},
           headers={"Idempotency-Key": str(uuid.uuid4())})
print(nota["STATUS_TEXTO"], nota.get("NUMERO_NFSE"), nota.get("MENSAGEM_RETORNO"))
```

**JavaScript (Node 18+, fetch)**

```javascript
const BASE = "{URL_BASE}";
let tok = { valor: null, expira: 0 };

async function token() {
  if (Date.now() > tok.expira - 300_000) {
    const r = await fetch(`${BASE}/auth/token`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ grant_type: "client_credentials",
        client_id: process.env.ZN_CLIENT_ID, client_secret: process.env.ZN_CLIENT_SECRET }) });
    const d = await r.json();
    if (!r.ok) throw new Error(d.erro.mensagem);
    tok = { valor: d.access_token, expira: Date.now() + d.expires_in * 1000 };
  }
  return tok.valor;
}

async function api(metodo, caminho, corpo, extras = {}) {
  const r = await fetch(`${BASE}${caminho}`, { method: metodo,
    headers: { Authorization: `Bearer ${await token()}`, "Content-Type": "application/json", ...extras },
    body: corpo ? JSON.stringify(corpo) : undefined });
  const d = r.status === 204 ? null : await r.json();
  if (!r.ok) throw new Error(d.erro.mensagem);
  return d;
}

const nota = await api("POST", "/nfse", { ID_CONTA: 812 }, { "Idempotency-Key": crypto.randomUUID() });
```

---

## 10. Boas práticas e segurança

- Use **HTTPS** sempre (a API não responde em HTTP puro).
- Uma credencial **por integração**, com o **mínimo de escopos**. Restrinja por IP quando o servidor de origem tiver IP fixo.
- Troque o secret periodicamente e sempre que alguém que o conhecia sair da equipe (*Gerar novo secret* na tela do sistema).
- Trate `429` e `5xx` com nova tentativa e espera progressiva (1 s, 2 s, 4 s…), sempre com a mesma `Idempotency-Key`.
- Não consulte o lote em intervalos menores que 5 segundos.
- Guarde o `ID_NFSE` retornado: é por ele que se consulta, reenvia e cancela a nota.

## 11. Versionamento

Esta é a **v1**. Campos novos podem aparecer nas respostas a qualquer momento (ignore os que não conhece). Mudanças que quebrem a compatibilidade só sairão numa nova versão (`/v2`), com a v1 mantida por um período de transição.
