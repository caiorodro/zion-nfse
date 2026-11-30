"""Modelos (pydantic) de entrada e saída da API aberta — são eles que geram
a documentação OpenAPI (/v1/docs). Campos em MAIÚSCULAS, como no sistema."""

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

_ENTRADA = ConfigDict(extra="forbid")
_SAIDA = ConfigDict(extra="allow")


# ============================================================ autenticação
class TokenEntrada(BaseModel):
    model_config = _ENTRADA
    grant_type: Literal["client_credentials"] = Field("client_credentials", description="Sempre `client_credentials`.")
    client_id: str = Field(..., description="Identificador público da credencial (`zn_…`).", examples=["zn_3f9a1c2b7d4e5f60a1b2"])
    client_secret: str = Field(..., description="Segredo da credencial (`zns_…`). Mostrado uma única vez no sistema.", examples=["zns_…"])
    scope: Optional[str] = Field(None, description="Opcional: escopos desejados separados por espaço (subconjunto dos liberados). Vazio = todos os liberados.", examples=["clientes:ler nfse:emitir"])


class TokenSaida(BaseModel):
    access_token: str = Field(..., description="Token JWT a enviar em `Authorization: Bearer …`.")
    token_type: Literal["Bearer"] = "Bearer"
    expires_in: int = Field(..., description="Validade em segundos (3600).", examples=[3600])
    scope: str = Field(..., description="Escopos concedidos, separados por espaço.")


# ================================================================== comuns
class Paginacao(BaseModel):
    total: int = Field(..., description="Total de registros encontrados.")
    pagina: int = Field(..., description="Página atual (começa em 1).")
    por_pagina: int = Field(..., description="Itens por página.")
    paginas: int = Field(..., description="Total de páginas.")


class ErroDetalhe(BaseModel):
    status: int = Field(..., examples=[404])
    codigo: str = Field(..., description="Código estável para tratar no seu sistema.", examples=["nao_encontrado"])
    mensagem: str = Field(..., description="Mensagem em português, pronta para mostrar ao usuário.", examples=["Cliente não encontrado."])
    id_requisicao: Optional[str] = Field(None, description="Identificador da requisição (informe ao suporte).")
    campos: Optional[List[Dict[str, str]]] = Field(None, description="Só em erros de validação: campo e motivo.")


class Erro(BaseModel):
    erro: ErroDetalhe


# ========================================================= grupos de contas
class SubgrupoSaida(BaseModel):
    model_config = _SAIDA
    ID_SUBGRUPO: int
    NOME: str
    ATIVO: int = Field(..., description="1 ativo, 0 inativo.")


class GrupoSaida(BaseModel):
    model_config = _SAIDA
    ID_GRUPO: int
    NOME: str
    TIPO: Literal["R", "P", "A"] = Field(..., description="R crédito (a receber), P débito (a pagar), A ambos.")
    TIPO_TEXTO: str
    ATIVO: int
    SUBGRUPOS: List[SubgrupoSaida]


class GrupoEntrada(BaseModel):
    model_config = _ENTRADA
    NOME: str = Field(..., max_length=60, description="Nome do grupo (gravado em maiúsculas).", examples=["SERVIÇOS PRESTADOS"])
    TIPO: Literal["R", "P", "A"] = Field("A", description="R crédito, P débito, A ambos.")
    ATIVO: bool = True


class GrupoAlteracao(BaseModel):
    model_config = _ENTRADA
    NOME: Optional[str] = Field(None, max_length=60)
    TIPO: Optional[Literal["R", "P", "A"]] = None
    ATIVO: Optional[bool] = None


class SubgrupoEntrada(BaseModel):
    model_config = _ENTRADA
    NOME: str = Field(..., max_length=60, examples=["MENSALIDADES"])
    ATIVO: bool = True


class SubgrupoAlteracao(BaseModel):
    model_config = _ENTRADA
    NOME: Optional[str] = Field(None, max_length=60)
    ATIVO: Optional[bool] = None


# ================================================================= clientes
class _ClienteCampos(BaseModel):
    model_config = _ENTRADA
    NOME_FANTASIA: Optional[str] = Field(None, max_length=150)
    CNPJ: Optional[str] = Field(None, description="CNPJ (14) ou CPF (11). Pontuação é ignorada. Único no cadastro.", examples=["12345678000195"])
    ENDERECO: Optional[str] = Field(None, max_length=200, examples=["RUA DAS FLORES"])
    NUMERO_ENDERECO: Optional[str] = Field(None, max_length=12, examples=["100"])
    COMPLEMENTO: Optional[str] = Field(None, max_length=60)
    BAIRRO: Optional[str] = Field(None, max_length=100, examples=["CENTRO"])
    CEP: Optional[str] = Field(None, description="8 dígitos.", examples=["01001000"])
    MUNICIPIO: Optional[str] = Field(None, max_length=80, examples=["SAO PAULO"])
    COD_MUNICIPIO: Optional[str] = Field(None, description="Código IBGE do município (7 dígitos). Necessário para emitir NFS-e.", examples=["3550308"])
    UF: Optional[str] = Field(None, max_length=2, examples=["SP"])
    EMAIL: Optional[str] = Field(None, max_length=120, examples=["financeiro@cliente.com.br"])
    TELEFONE: Optional[str] = Field(None, description="Só dígitos com DDD (usado no WhatsApp de cobrança).", examples=["11987654321"])


class ClienteEntrada(_ClienteCampos):
    RAZAO_SOCIAL: str = Field(..., max_length=150, description="Razão social ou nome (gravado em maiúsculas).", examples=["MERCADO EXEMPLO LTDA"])


class ClienteAlteracao(_ClienteCampos):
    RAZAO_SOCIAL: Optional[str] = Field(None, max_length=150)


class ClienteSaida(BaseModel):
    model_config = _SAIDA
    ID_CLIENTE: int
    RAZAO_SOCIAL: str
    NOME_FANTASIA: Optional[str] = None
    CNPJ: Optional[str] = None
    ENDERECO: Optional[str] = None
    NUMERO_ENDERECO: Optional[str] = None
    COMPLEMENTO: Optional[str] = None
    BAIRRO: Optional[str] = None
    CEP: Optional[str] = None
    MUNICIPIO: Optional[str] = None
    COD_MUNICIPIO: Optional[str] = None
    UF: Optional[str] = None
    EMAIL: Optional[str] = None
    TELEFONE: Optional[str] = None
    ORIGEM: str = Field(..., description="MANUAL, CORA ou API.")


class ClienteResumo(BaseModel):
    model_config = _SAIDA
    ID_CLIENTE: int
    RAZAO_SOCIAL: str
    NOME_FANTASIA: Optional[str] = None
    CNPJ: Optional[str] = None
    MUNICIPIO: Optional[str] = None
    UF: Optional[str] = None
    ORIGEM: str


class ListaClientes(Paginacao):
    itens: List[ClienteResumo]


# ================================================================ emitentes
class _EmitenteCampos(BaseModel):
    model_config = _ENTRADA
    NOME_FANTASIA: Optional[str] = Field(None, max_length=150)
    INSCRICAO_MUNICIPAL: Optional[str] = None
    ENDERECO: Optional[str] = Field(None, max_length=200)
    NUMERO_ENDERECO: Optional[str] = Field(None, max_length=12)
    COMPLEMENTO: Optional[str] = Field(None, max_length=60)
    BAIRRO: Optional[str] = Field(None, max_length=100)
    CEP: Optional[str] = None
    MUNICIPIO: Optional[str] = Field(None, max_length=80)
    COD_MUNICIPIO: Optional[str] = Field(None, description="Código IBGE (7 dígitos).")
    UF: Optional[str] = Field(None, max_length=2)
    EMAIL: Optional[str] = None
    TELEFONE: Optional[str] = None
    REGIME_ESPECIAL: Optional[int] = Field(None, description="Regime especial de tributação (regEspTrib): 0 nenhum.")
    SERIE_DPS: Optional[str] = Field(None, description="Série da DPS (padrão 1).")
    COD_TRIB_NACIONAL: Optional[str] = Field(None, description="Código de tributação nacional padrão (6 dígitos).", examples=["010301"])
    COD_TRIB_MUNICIPAL: Optional[str] = Field(None, description="Código de tributação municipal padrão (3 dígitos).")
    COD_NBS: Optional[str] = Field(None, description="Código NBS padrão.", examples=["115090000"])
    ALIQUOTA_ISS: Optional[float] = Field(None, ge=0, le=5, description="Alíquota de ISS padrão (%), de 0 a 5.")
    PERC_TRIB_SN: Optional[float] = Field(None, ge=0, le=99.99, description="% aproximado total dos tributos do Simples (pTotTribSN).")
    DESCRICAO_SERVICO: Optional[str] = Field(None, max_length=2000, description="Descrição padrão dos serviços.")
    ATIVO: Optional[bool] = None


class EmitenteEntrada(_EmitenteCampos):
    CNPJ: str = Field(..., description="CNPJ do prestador (14 dígitos).", examples=["12345678000195"])
    RAZAO_SOCIAL: str = Field(..., max_length=150)
    OPCAO_SIMPLES: Literal[1, 2, 3] = Field(1, description="Situação no Simples Nacional: 1 não optante, 2 MEI, 3 ME/EPP.")
    AMBIENTE_NFSE: Literal[1, 2] = Field(2, description="1 produção, 2 produção restrita (homologação — notas sem valor fiscal).")
    ULTIMO_NUMERO_DPS: int = Field(0, ge=0, description="Último número de DPS já usado nesta série (para continuar a numeração de outro emissor).")


class EmitenteAlteracao(_EmitenteCampos):
    RAZAO_SOCIAL: Optional[str] = Field(None, max_length=150)
    OPCAO_SIMPLES: Optional[Literal[1, 2, 3]] = None
    AMBIENTE_NFSE: Optional[Literal[1, 2]] = None
    ULTIMO_NUMERO_DPS: Optional[int] = Field(None, ge=0, description="Só pode aumentar (nunca reutilizar números).")


class EmitenteSaida(BaseModel):
    model_config = _SAIDA
    ID_EMITENTE: int
    CNPJ: str
    RAZAO_SOCIAL: str
    NOME_FANTASIA: Optional[str] = None
    OPCAO_SIMPLES: int
    AMBIENTE_NFSE: int
    SERIE_DPS: str
    ULTIMO_NUMERO_DPS: int
    ATIVO: int
    PADRAO: int = Field(..., description="1 = emitente usado quando a nota não informa outro.")
    CERT_PROPRIO: bool = Field(..., description="Tem certificado A1 próprio enviado ao sistema.")


class EmitenteResumo(BaseModel):
    model_config = _SAIDA
    ID_EMITENTE: int
    CNPJ: str
    RAZAO_SOCIAL: str
    NOME_FANTASIA: Optional[str] = None
    ATIVO: int
    PADRAO: int
    AMBIENTE_NFSE: int
    CERT_PROPRIO: bool


class CertificadoEntrada(BaseModel):
    model_config = _ENTRADA
    ARQUIVO_B64: str = Field(..., description="Conteúdo do arquivo .pfx/.p12 (e-CNPJ A1) em base64.")
    SENHA: str = Field("", description="Senha do certificado.")


# =================================================================== contas
class _ContaCampos(BaseModel):
    model_config = _ENTRADA
    ID_EMITENTE: Optional[int] = Field(None, description="Empresa (emitente) a que a conta pertence.")
    ID_CLIENTE: Optional[int] = Field(None, description="Cliente cadastrado (contas a receber).")
    NOME_PESSOA: Optional[str] = Field(None, max_length=150, description="Fornecedor (a pagar) ou pagador sem cadastro.")
    DOC_PESSOA: Optional[str] = Field(None, description="CNPJ/CPF do fornecedor/pagador.")
    ID_SUBGRUPO: Optional[int] = Field(None, description="Subgrupo (opcional, do mesmo grupo).")
    OBSERVACAO: Optional[str] = Field(None, max_length=1000)


class ContaEntrada(_ContaCampos):
    TIPO: Literal["R", "P"] = Field(..., description="R a receber (crédito), P a pagar (débito).")
    DESCRICAO: str = Field(..., max_length=255, examples=["Mensalidade dezembro"])
    ID_GRUPO: int = Field(..., description="Grupo de contas (GET /v1/grupos). Deve valer para o TIPO.")
    DATA_VENCIMENTO: str = Field(..., description="AAAA-MM-DD.", examples=["2026-12-10"])
    VALOR: float = Field(..., gt=0, examples=[320.0])


class ContaAlteracao(_ContaCampos):
    DESCRICAO: Optional[str] = Field(None, max_length=255)
    ID_GRUPO: Optional[int] = None
    DATA_VENCIMENTO: Optional[str] = Field(None, description="AAAA-MM-DD.")
    VALOR: Optional[float] = Field(None, gt=0)


class BaixaEntrada(BaseModel):
    model_config = _ENTRADA
    DATA_PAGAMENTO: str = Field(..., description="AAAA-MM-DD.", examples=["2026-12-08"])
    VALOR_PAGO: Optional[float] = Field(None, gt=0, description="Vazio = valor da conta.")


class ContaSaida(BaseModel):
    model_config = _SAIDA
    ID_CONTA: int
    TIPO: Literal["R", "P"]
    ID_EMITENTE: Optional[int] = None
    ID_CLIENTE: Optional[int] = None
    PESSOA: Optional[str] = Field(None, description="Nome do cliente ou fornecedor.")
    DESCRICAO: str
    ID_GRUPO: Optional[int] = None
    GRUPO: Optional[str] = None
    ID_SUBGRUPO: Optional[int] = None
    SUBGRUPO: Optional[str] = None
    DATA_LANCAMENTO: str
    DATA_VENCIMENTO: str
    VALOR: float
    DATA_PAGAMENTO: Optional[str] = None
    VALOR_PAGO: Optional[float] = None
    STATUS: int = Field(..., description="0 aberta, 1 paga, 2 cancelada.")
    STATUS_TEXTO: str = Field(..., description="Aberta, Vencida, Paga ou Cancelada.")
    VENCIDA: bool
    ORIGEM: str = Field(..., description="MANUAL, NFSE, CORA, INFINITEPAY ou API.")
    ID_NFSE: Optional[int] = None
    LINK_PAGAMENTO: Optional[str] = None


class ListaContas(Paginacao):
    itens: List[ContaSaida]
    total_aberto: float
    total_vencido: float
    total_pago: float


# ==================================================================== NFS-e
class NfseEntrada(BaseModel):
    model_config = _ENTRADA
    ID_EMITENTE: Optional[int] = Field(None, description="Prestador. Vazio = emitente padrão (ou o da conta, se ID_CONTA).")
    ID_CLIENTE: Optional[int] = Field(None, description="Tomador. Obrigatório, exceto com ID_CONTA (usa o cliente da conta).")
    ID_CONTA: Optional[int] = Field(None, description="Conta a receber que esta nota fatura: preenche cliente, valor e descrição que faltarem e liga a nota à conta.")
    DATA_COMPETENCIA: Optional[str] = Field(None, description="AAAA-MM-DD. Vazio = hoje (ou a data de pagamento da conta).", examples=["2026-11-27"])
    VALOR_SERVICO: Optional[float] = Field(None, gt=0, description="Obrigatório, exceto com ID_CONTA.", examples=[320.0])
    DESCRICAO_SERVICO: Optional[str] = Field(None, max_length=2000, description="Vazio = descrição padrão do emitente (ou da conta).")
    ALIQUOTA_ISS: Optional[float] = Field(None, ge=0, le=5, description="Vazio = padrão do emitente.")
    COD_TRIB_NACIONAL: Optional[str] = Field(None, description="Vazio = padrão do emitente.")
    COD_TRIB_MUNICIPAL: Optional[str] = Field(None, description="Vazio = padrão do emitente.")
    COD_NBS: Optional[str] = Field(None, description="Vazio = padrão do emitente.")
    EMITIR: bool = Field(True, description="true = transmite para a Sefin Nacional agora; false = só grava o rascunho.")


class LoteEntrada(BaseModel):
    model_config = _ENTRADA
    NOTAS: List[NfseEntrada] = Field(..., min_length=1, max_length=100, description="De 1 a 100 notas. O campo EMITIR de cada item é ignorado (todas são emitidas).")


class CancelamentoEntrada(BaseModel):
    model_config = _ENTRADA
    MOTIVO: str = Field(..., min_length=15, max_length=255, description="Justificativa (mínimo 15 caracteres).", examples=["Nota emitida com valor incorreto"])
    COD_MOTIVO: Literal[1, 2, 9] = Field(1, description="1 erro na emissão, 2 serviço não prestado, 9 outros.")


class NfseSaida(BaseModel):
    model_config = _SAIDA
    ID_NFSE: int
    ID_EMITENTE: Optional[int] = None
    EMITENTE: Optional[str] = None
    EMITENTE_CNPJ: Optional[str] = None
    ID_CLIENTE: Optional[int] = None
    RAZAO_SOCIAL: Optional[str] = Field(None, description="Tomador.")
    CNPJ: Optional[str] = Field(None, description="CNPJ/CPF do tomador.")
    AMBIENTE: Optional[int] = Field(None, description="1 produção, 2 produção restrita.")
    SERIE_DPS: Optional[str] = None
    NUMERO_DPS: Optional[int] = None
    DATA_COMPETENCIA: str
    DATA_EMISSAO: Optional[str] = Field(None, description="dd/mm/aaaa hh:mm (autorização).")
    VALOR_SERVICO: float
    ALIQUOTA_ISS: float
    VALOR_ISS: float
    DESCRICAO_SERVICO: str
    STATUS: int = Field(..., description="0 rascunho, 1 autorizada, 2 rejeitada, 3 cancelada.")
    STATUS_TEXTO: str
    CHAVE_ACESSO: Optional[str] = Field(None, description="Chave de acesso da NFS-e (50 dígitos).")
    NUMERO_NFSE: Optional[str] = None
    MENSAGEM_RETORNO: Optional[str] = Field(None, description="Motivo da rejeição ou alertas da Sefin.")
    ERRO_EMISSAO: Optional[str] = Field(None, description="Só na emissão: falha antes da Sefin responder (dados faltando, sem conexão). A nota fica em rascunho.")


class ListaNfse(Paginacao):
    itens: List[NfseSaida]
    total_autorizado: float


class LoteItemResultado(BaseModel):
    model_config = _SAIDA
    INDICE: int = Field(..., description="Posição do item no lote (começa em 0).")
    SITUACAO: Literal["AUTORIZADA", "REJEITADA", "ERRO", "PENDENTE"]
    ID_NFSE: Optional[int] = None
    NUMERO_NFSE: Optional[str] = None
    CHAVE_ACESSO: Optional[str] = None
    MENSAGEM: Optional[str] = None


class LoteSaida(BaseModel):
    model_config = _SAIDA
    ID_LOTE: str
    STATUS: Literal["PENDENTE", "PROCESSANDO", "CONCLUIDO"]
    QUANTIDADE: int
    PROCESSADAS: int
    AUTORIZADAS: int
    FALHAS: int
    CRIADO_EM: str
    CONCLUIDO_EM: Optional[str] = None
    RESULTADOS: List[LoteItemResultado]


class Excluido(BaseModel):
    ok: bool = True
    mensagem: str = ""


def sem_nulos(modelo: BaseModel) -> Dict[str, Any]:
    """Campos realmente enviados no PATCH (exclude_unset)."""
    return modelo.model_dump(exclude_unset=True)
