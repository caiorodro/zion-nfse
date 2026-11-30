"""Regras comuns às cobranças (InfinitePay e Cora).

"Emitir a NFS-e ao receber" é opcional por cobrança e só é aceito com o
emitente e a descrição dos serviços confirmados explicitamente pelo usuário.
"""

from fastapi import HTTPException, status

from infra.repositories.clienteRepository import ClienteRepository
from infra.repositories.emitenteRepository import EmitenteRepository
from models.conta import EMISSAO_AGUARDANDO, EMISSAO_NAO, Cobranca
from models.nfse import AUTORIZADA


def _erro(msg: str, codigo=status.HTTP_400_BAD_REQUEST):
    raise HTTPException(status_code=codigo, detail=msg)


def opcoes_emissao(k, op: Cobranca) -> dict:
    """Campos de tb_conta para "Emitir a NFS-e ao receber", conferindo antes
    (sem falar com a Sefin) que a nota vai poder ser emitida."""
    if not op.EMITIR_NFSE:
        return {"EMITIR_AO_RECEBER": EMISSAO_NAO, "NFSE_AUTO_MSG": None}
    if k.ID_NFSE and k.STATUS_NFSE == AUTORIZADA:
        _erro("Esta conta já tem NFS-e autorizada.", status.HTTP_409_CONFLICT)
    if not (op.EMITENTE_CONFIRMADO and op.DESCRICAO_CONFIRMADA):
        _erro("Para emitir a nota no pagamento, confirme o emitente e a descrição dos serviços.")
    if not k.ID_CLIENTE:
        _erro("Para emitir a nota no pagamento, a conta precisa de um cliente cadastrado.")
    descricao = (op.DESCRICAO_SERVICO or "").strip()
    if not descricao:
        _erro("Informe a descrição dos serviços da nota.")
    emit = EmitenteRepository().buscar(op.ID_EMITENTE) if op.ID_EMITENTE else None
    if emit is None:
        _erro("Selecione o emitente da nota.")
    from integracoes import nfseNacional

    faltam = nfseNacional.pendencias_emissao(emit, ClienteRepository().buscar(k.ID_CLIENTE))
    if faltam:
        _erro("A nota não poderia ser emitida no pagamento. Ajuste antes: " +
              "; ".join(faltam) + ".")
    return {"EMITIR_AO_RECEBER": EMISSAO_AGUARDANDO, "ID_EMITENTE": emit.ID_EMITENTE,
            "DESCRICAO_NFSE": descricao[:2000], "NFSE_AUTO_MSG": None}


def ligar_recebimento_a_nota(id_conta: int) -> None:
    """Conta com recebimento e NFS-e: o recebimento passa a apontar a nota (e
    vice-versa), para não aparecer "a faturar". Só preenche o que está vazio."""
    from infra import db

    db.execute(
        "UPDATE tb_recebimento r JOIN tb_conta k ON k.ID_RECEBIMENTO = r.ID_RECEBIMENTO "
        "SET r.ID_NFSE = k.ID_NFSE WHERE k.ID_CONTA = %s AND k.ID_NFSE IS NOT NULL "
        "AND r.ID_NFSE IS NULL",
        (id_conta,),
    )
    db.execute(
        "UPDATE tb_nfse n JOIN tb_conta k ON k.ID_NFSE = n.ID_NFSE "
        "SET n.ID_RECEBIMENTO = k.ID_RECEBIMENTO WHERE k.ID_CONTA = %s "
        "AND k.ID_RECEBIMENTO IS NOT NULL AND n.ID_RECEBIMENTO IS NULL",
        (id_conta,),
    )
