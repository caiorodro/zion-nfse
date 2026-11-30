from dataclasses import dataclass, field
from typing import List, Optional

RECEBER, PAGAR = "R", "P"                 # na tela: Crédito / Débito
TIPOS = {RECEBER: "Crédito", PAGAR: "Débito"}

# Grupos usados nos lançamentos automáticos (criados se não existirem)
GRUPO_NFSE = "SERVIÇOS PRESTADOS"
GRUPO_ENTRADA_BANCO = "RECEBIMENTOS BANCÁRIOS"
GRUPO_SAIDA_BANCO = "PAGAMENTOS BANCÁRIOS"

# tb_conta.STATUS
ABERTA, PAGA, CANCELADA = 0, 1, 2
STATUS_TEXTO = {ABERTA: "Aberta", PAGA: "Paga", CANCELADA: "Cancelada"}

# tb_conta.EMITIR_AO_RECEBER (cobrança que emite a NFS-e quando é paga)
EMISSAO_NAO, EMISSAO_AGUARDANDO, EMISSAO_EMITINDO, EMISSAO_FEITA, EMISSAO_FALHOU = 0, 1, 2, 3, 4

# Origens que vêm do banco (lançadas pela sincronização, não pelo usuário)
ORIGENS_BANCO = ("CORA", "INFINITEPAY")


@dataclass
class Conta:
    ID_CONTA: int = 0
    TIPO: str = RECEBER
    ID_EMITENTE: Optional[int] = None
    ID_CLIENTE: Optional[int] = None
    NOME_PESSOA: Optional[str] = None     # fornecedor (a pagar) ou pagador sem cadastro
    DOC_PESSOA: Optional[str] = None
    DESCRICAO: str = ""
    ID_GRUPO: Optional[int] = None        # grupo de contas (obrigatório)
    ID_SUBGRUPO: Optional[int] = None     # subgrupo (opcional, do mesmo grupo)
    DATA_VENCIMENTO: str = ""             # AAAA-MM-DD
    VALOR: float = 0.0
    OBSERVACAO: Optional[str] = None


@dataclass
class Cobranca:
    """Opções da cobrança (InfinitePay ou Cora). Com EMITIR_NFSE, a nota sai
    sozinha no pagamento — exige o emitente e a descrição confirmados aqui."""
    EMITIR_NFSE: bool = False
    ID_EMITENTE: Optional[int] = None
    DESCRICAO_SERVICO: str = ""
    EMITENTE_CONFIRMADO: bool = False
    DESCRICAO_CONFIRMADA: bool = False


@dataclass
class EnvioWhatsapp:
    """Envio da cobrança por WhatsApp. Vazios = telefone do cliente e
    mensagem padrão."""
    TELEFONE: str = ""
    MENSAGEM: str = ""


@dataclass
class Baixa:
    DATA_PAGAMENTO: str = ""              # AAAA-MM-DD
    VALOR_PAGO: Optional[float] = None    # vazio = valor da conta


@dataclass
class BaixaLote:
    """Baixa de várias contas abertas na mesma data, cada uma pelo seu valor."""
    IDS: List[int] = field(default_factory=list)
    DATA_PAGAMENTO: str = ""              # AAAA-MM-DD
