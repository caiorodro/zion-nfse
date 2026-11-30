from dataclasses import dataclass
from typing import Optional

# tb_nfse.STATUS
RASCUNHO, AUTORIZADA, REJEITADA, CANCELADA = 0, 1, 2, 3
STATUS_TEXTO = {
    RASCUNHO: "Rascunho",
    AUTORIZADA: "Autorizada",
    REJEITADA: "Rejeitada",
    CANCELADA: "Cancelada",
}


@dataclass
class NotaServico:
    ID_NFSE: int = 0
    ID_EMITENTE: int = 0
    ID_CLIENTE: int = 0
    ID_RECEBIMENTO: Optional[int] = None
    DATA_COMPETENCIA: str = ""        # AAAA-MM-DD
    VALOR_SERVICO: float = 0.0
    ALIQUOTA_ISS: float = 0.0
    COD_TRIB_NACIONAL: Optional[str] = None
    COD_TRIB_MUNICIPAL: Optional[str] = None
    COD_NBS: Optional[str] = None
    DESCRICAO_SERVICO: str = ""
    # Confirmações exigidas nas notas geradas pelo sistema (CONFIRMAR_DADOS)
    EMITENTE_CONFIRMADO: bool = False
    DESCRICAO_CONFIRMADA: bool = False


@dataclass
class ConfirmacaoNfse:
    """Emitente e descrição confirmados pelo usuário (emissão em lote a
    partir dos recebimentos)."""
    ID_EMITENTE: int = 0
    DESCRICAO_SERVICO: str = ""


@dataclass
class CancelamentoNfse:
    MOTIVO: str = ""
    # 1 erro na emissão, 2 serviço não prestado, 9 outros
    COD_MOTIVO: int = 1
