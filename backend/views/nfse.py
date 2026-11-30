"""Notas de serviço: rascunho, geração a partir de recebimento bancário ou de
conta a receber, transmissão para a API Nacional da NFS-e e cancelamento.

Notas geradas pelo sistema (botão "Gerar nota de serviço") ficam marcadas
com CONFIRMAR_DADOS: só podem ser emitidas depois que o usuário confirma o
emitente e a descrição dos serviços.
"""

import sys
from datetime import date

from fastapi import HTTPException, status

from base.documento import so_digitos
from base.qBase import qBase
from infra import db
from infra.repositories.clienteRepository import ClienteRepository
from infra.repositories.emitenteRepository import EmitenteRepository
from infra.repositories.nfseRepository import NfseRepository
from infra.repositories.recebimentoRepository import RecebimentoRepository
from infra.schema import agora
from models.nfse import AUTORIZADA, CANCELADA, RASCUNHO, REJEITADA, STATUS_TEXTO, NotaServico


def _erro(msg: str, codigo=status.HTTP_400_BAD_REQUEST):
    raise HTTPException(status_code=codigo, detail=msg)


def _data(texto: str, campo: str) -> date:
    try:
        return date.fromisoformat(texto)
    except (TypeError, ValueError):
        _erro(f"Data {campo} inválida (use AAAA-MM-DD).")


def _pendencias_confirmacao(r) -> list:
    if not r.CONFIRMAR_DADOS:
        return []
    faltam = []
    if not r.EMITENTE_CONFIRMADO:
        faltam.append("o emitente")
    if not r.DESCRICAO_CONFIRMADA:
        faltam.append("a descrição dos serviços")
    return faltam


class NfseView:
    def __init__(self):
        self.qBase = qBase()
        self._repo = NfseRepository()
        self._clientes = ClienteRepository()
        self._emitente = EmitenteRepository()
        self._recebimentos = RecebimentoRepository()

    # --------------------------------------------------------------- leitura
    def _para_dict(self, r) -> dict:
        pendencias = _pendencias_confirmacao(r)
        return {
            "ID_NFSE": r.ID_NFSE,
            "ID_EMITENTE": r.ID_EMITENTE,
            "EMITENTE": r.EMITENTE_FANTASIA or r.EMITENTE_RAZAO,
            "EMITENTE_CNPJ": r.EMITENTE_CNPJ,
            "ID_CLIENTE": r.ID_CLIENTE,
            "RAZAO_SOCIAL": r.RAZAO_SOCIAL,
            "CNPJ": r.CNPJ,
            "ID_RECEBIMENTO": r.ID_RECEBIMENTO,
            "AMBIENTE": r.AMBIENTE,
            "SERIE_DPS": r.SERIE_DPS,
            "NUMERO_DPS": r.NUMERO_DPS,
            "DATA_COMPETENCIA": r.DATA_COMPETENCIA.isoformat(),
            "DATA_EMISSAO": r.DATA_EMISSAO.strftime("%d/%m/%Y %H:%M") if r.DATA_EMISSAO else None,
            "VALOR_SERVICO": self.qBase.toFloat(r.VALOR_SERVICO),
            "ALIQUOTA_ISS": self.qBase.toFloat(r.ALIQUOTA_ISS),
            "VALOR_ISS": self.qBase.toFloat(r.VALOR_ISS),
            "COD_TRIB_NACIONAL": r.COD_TRIB_NACIONAL,
            "COD_TRIB_MUNICIPAL": r.COD_TRIB_MUNICIPAL,
            "COD_NBS": r.COD_NBS,
            "DESCRICAO_SERVICO": r.DESCRICAO_SERVICO,
            "STATUS": r.STATUS,
            "STATUS_TEXTO": STATUS_TEXTO.get(r.STATUS, "?"),
            "CHAVE_ACESSO": r.CHAVE_ACESSO,
            "NUMERO_NFSE": r.NUMERO_NFSE,
            "MENSAGEM_RETORNO": r.MENSAGEM_RETORNO,
            "CONFIRMAR_DADOS": bool(r.CONFIRMAR_DADOS),
            "EMITENTE_CONFIRMADO": bool(r.EMITENTE_CONFIRMADO),
            "DESCRICAO_CONFIRMADA": bool(r.DESCRICAO_CONFIRMADA),
            # Falta confirmar algo antes de emitir (lista para a tela)
            "PENDENCIAS": pendencias,
        }

    def listar(self, texto: str, inicio: str, fim: str, status_nf: int = -1,
               id_emitente: int = 0) -> dict:
        d_ini, d_fim = _data(inicio, "inicial"), _data(fim, "final")
        st = status_nf if status_nf in STATUS_TEXTO else None
        itens = [self._para_dict(r) for r in
                 self._repo.listar(texto.strip(), d_ini, d_fim, st, id_emitente or None)]
        autorizadas = [i for i in itens if i["STATUS"] == AUTORIZADA]
        return {
            "itens": itens,
            "quantidade": len(itens),
            "total_autorizado": round(sum(i["VALOR_SERVICO"] for i in autorizadas), 2),
        }

    def _exige(self, id_nfse: int):
        r = self._repo.buscar(id_nfse)
        if r is None:
            _erro("Nota não encontrada.", status.HTTP_404_NOT_FOUND)
        return r

    def buscar(self, id_nfse: int) -> dict:
        return self._para_dict(self._exige(id_nfse))

    # --------------------------------------------------------------- rascunho
    def _normalizar(self, n: NotaServico) -> dict:
        emit = self._emitente.buscar(n.ID_EMITENTE) if n.ID_EMITENTE else None
        if emit is None:
            _erro("Selecione o emitente da nota.")
        if not emit.ATIVO:
            _erro(f"O emitente {emit.RAZAO_SOCIAL} está inativo.")
        if not n.ID_CLIENTE or self._clientes.buscar(n.ID_CLIENTE) is None:
            _erro("Selecione o cliente (tomador).")
        valor = round(self.qBase.toFloat(n.VALOR_SERVICO), 2)
        if valor <= 0:
            _erro("Informe o valor do serviço.")
        aliq = round(self.qBase.toFloat(n.ALIQUOTA_ISS), 2)
        if aliq < 0 or aliq > 5:
            _erro("Alíquota de ISS deve ficar entre 0 e 5%.")
        descricao = (n.DESCRICAO_SERVICO or "").strip()
        if not descricao:
            _erro("Informe a descrição do serviço.")
        cod_trib = so_digitos(n.COD_TRIB_NACIONAL)
        if cod_trib and len(cod_trib) != 6:
            _erro("Código de tributação nacional deve ter 6 dígitos.")
        cod_mun = so_digitos(n.COD_TRIB_MUNICIPAL)
        if cod_mun and len(cod_mun) != 3:
            _erro("Código de tributação municipal deve ter 3 dígitos.")
        return {
            "ID_EMITENTE": emit.ID_EMITENTE,
            "AMBIENTE": int(emit.AMBIENTE_NFSE),
            "ID_CLIENTE": n.ID_CLIENTE,
            "ID_RECEBIMENTO": n.ID_RECEBIMENTO or None,
            "DATA_COMPETENCIA": _data(n.DATA_COMPETENCIA, "de competência"),
            "VALOR_SERVICO": valor,
            "ALIQUOTA_ISS": aliq,
            "VALOR_ISS": round(valor * aliq / 100, 2),
            "COD_TRIB_NACIONAL": cod_trib or None,
            "COD_TRIB_MUNICIPAL": cod_mun or None,
            "COD_NBS": so_digitos(n.COD_NBS) or None,
            "DESCRICAO_SERVICO": descricao[:2000],
            "EMITENTE_CONFIRMADO": 1 if n.EMITENTE_CONFIRMADO else 0,
            "DESCRICAO_CONFIRMADA": 1 if n.DESCRICAO_CONFIRMADA else 0,
        }

    def salvar(self, n: NotaServico, confirmar_dados: bool = False) -> dict:
        dados = self._normalizar(n)
        dados["CONFIRMAR_DADOS"] = 1 if confirmar_dados else 0

        with db.transaction() as conn:
            if n.ID_NFSE:
                atual = self._exige(n.ID_NFSE)
                if atual.STATUS not in (RASCUNHO, REJEITADA):
                    _erro("Só rascunhos ou notas rejeitadas podem ser alterados.", status.HTTP_409_CONFLICT)
                self._repo.atualizar_in(conn, n.ID_NFSE, dados, agora())
                id_nfse = n.ID_NFSE
                if atual.ID_EMITENTE != dados["ID_EMITENTE"] and atual.NUMERO_DPS:
                    # O número de DPS reservado era do outro emitente: libera.
                    self._repo.gravar_campos_in(conn, id_nfse, {
                        "NUMERO_DPS": None, "ID_DPS": None, "SERIE_DPS": None,
                    }, agora())
                if atual.ID_RECEBIMENTO and atual.ID_RECEBIMENTO != dados["ID_RECEBIMENTO"]:
                    self._recebimentos.vincular_nfse_in(conn, atual.ID_RECEBIMENTO, None)
            else:
                id_nfse = self._repo.inserir_in(conn, dados, agora())
            if dados["ID_RECEBIMENTO"]:
                self._recebimentos.vincular_nfse_in(conn, dados["ID_RECEBIMENTO"], id_nfse)
        return self.buscar(id_nfse)

    def _rascunho_gerado(self, emit, id_cliente: int, valor: float, competencia: date,
                         id_recebimento=None, descricao: str = "") -> dict:
        """Rascunho criado pelo sistema: exige confirmação antes de emitir."""
        if emit is None:
            _erro("Cadastre um emitente antes de gerar notas.")
        nota = NotaServico(
            ID_EMITENTE=emit.ID_EMITENTE,
            ID_CLIENTE=id_cliente,
            ID_RECEBIMENTO=id_recebimento,
            DATA_COMPETENCIA=competencia.isoformat(),
            VALOR_SERVICO=valor,
            ALIQUOTA_ISS=self.qBase.toFloat(emit.ALIQUOTA_ISS),
            COD_TRIB_NACIONAL=emit.COD_TRIB_NACIONAL,
            COD_TRIB_MUNICIPAL=emit.COD_TRIB_MUNICIPAL,
            COD_NBS=emit.COD_NBS,
            DESCRICAO_SERVICO=emit.DESCRICAO_SERVICO or descricao or "PRESTACAO DE SERVICOS",
        )
        return self.salvar(nota, confirmar_dados=True)

    def gerar_de_recebimento(self, id_recebimento: int) -> dict:
        """Cria (ou devolve) o rascunho de NFS-e de um recebimento bancário."""
        rec = self._recebimentos.buscar(id_recebimento)
        if rec is None:
            _erro("Recebimento não encontrado.", status.HTTP_404_NOT_FOUND)
        existente = self._repo.nfse_do_recebimento(id_recebimento)
        if existente:
            return self.buscar(existente["ID_NFSE"])
        if rec.IGNORADO:
            _erro("Recebimento ignorado. Volte-o para a lista antes de gerar a nota.")
        if not rec.ID_CLIENTE:
            _erro("Recebimento sem cliente. Clique em \"Salvar cliente\" primeiro.")
        return self._rascunho_gerado(
            self._emitente.buscar_padrao(), rec.ID_CLIENTE, self.qBase.toFloat(rec.VALOR),
            rec.DATA_RECEBIMENTO.date(), id_recebimento=id_recebimento,
        )

    def preparar_de_recebimento(self, id_recebimento: int, id_emitente: int,
                                descricao: str) -> dict:
        """Rascunho da nota de um recebimento com o emitente e a descrição já
        confirmados (emissão em lote). Reaproveita o rascunho/rejeitada que o
        recebimento tiver; nota já autorizada volta como está."""
        rec = self._recebimentos.buscar(id_recebimento)
        if rec is None:
            _erro("Recebimento não encontrado.", status.HTTP_404_NOT_FOUND)
        existente = self._repo.nfse_do_recebimento(id_recebimento)
        atual = self._repo.buscar(existente["ID_NFSE"]) if existente else None
        if atual is not None and atual.STATUS == AUTORIZADA:
            return self._para_dict(atual)
        if rec.IGNORADO:
            _erro("Recebimento ignorado.")
        if not rec.ID_CLIENTE:
            _erro("Recebimento sem cliente: use \"Salvar cliente\" primeiro.")
        emit = self._emitente.buscar(id_emitente) if id_emitente else None
        if emit is None:
            _erro("Selecione o emitente.")
        descricao = (descricao or "").strip().upper()
        if not descricao:
            _erro("Informe a descrição dos serviços.")
        nota = NotaServico(
            ID_NFSE=atual.ID_NFSE if atual is not None else 0,
            ID_EMITENTE=emit.ID_EMITENTE,
            ID_CLIENTE=rec.ID_CLIENTE,
            ID_RECEBIMENTO=id_recebimento,
            DATA_COMPETENCIA=rec.DATA_RECEBIMENTO.date().isoformat(),
            VALOR_SERVICO=self.qBase.toFloat(rec.VALOR),
            ALIQUOTA_ISS=self.qBase.toFloat(emit.ALIQUOTA_ISS),
            COD_TRIB_NACIONAL=emit.COD_TRIB_NACIONAL,
            COD_TRIB_MUNICIPAL=emit.COD_TRIB_MUNICIPAL,
            COD_NBS=emit.COD_NBS,
            DESCRICAO_SERVICO=descricao,
            EMITENTE_CONFIRMADO=True,
            DESCRICAO_CONFIRMADA=True,
        )
        return self.salvar(nota, confirmar_dados=True)

    def gerar_de_conta(self, id_conta: int) -> dict:
        """Rascunho de NFS-e a partir de uma conta a receber."""
        from views.conta import ContaView

        contas = ContaView()
        k = contas._exige(id_conta)
        if k.TIPO != "R":
            _erro("Só contas a receber geram nota de serviço.")
        if k.STATUS == 2:
            _erro("Conta cancelada.")
        if k.ID_NFSE and k.STATUS_NFSE != CANCELADA:
            return self.buscar(k.ID_NFSE)
        if not k.ID_CLIENTE:
            _erro("Selecione o cliente da conta antes de gerar a nota.")

        id_rec = k.ID_RECEBIMENTO
        if id_rec and self._repo.nfse_do_recebimento(id_rec):
            id_rec = None  # o recebimento já tem nota própria
        emit = self._emitente.buscar(k.ID_EMITENTE) if k.ID_EMITENTE else None
        if emit is None or not emit.ATIVO:
            emit = self._emitente.buscar_padrao()
        competencia = k.DATA_PAGAMENTO or min(k.DATA_VENCIMENTO, date.today())
        nota = self._rascunho_gerado(emit, k.ID_CLIENTE, self.qBase.toFloat(k.VALOR),
                                     competencia, id_recebimento=id_rec,
                                     descricao=(k.DESCRICAO or "").upper())
        contas.vincular_nfse(id_conta, nota["ID_NFSE"])
        return nota

    def preparar_automatica(self, id_conta: int) -> dict:
        """Nota de uma conta a receber paga por cobrança com "Emitir a NFS-e
        ao receber": valor pago, competência = data do pagamento, emitente e
        descrição confirmados na hora de gerar a cobrança. Reaproveita o
        rascunho que a conta já tiver; nota já autorizada volta como está."""
        from infra.repositories.contaRepository import ContaRepository
        from views.conta import ContaView

        k = ContaRepository().buscar(id_conta)
        if k is None:
            _erro("Conta não encontrada.", status.HTTP_404_NOT_FOUND)
        atual = self._repo.buscar(k.ID_NFSE) if k.ID_NFSE else None
        if atual is not None and atual.STATUS == AUTORIZADA:
            return self._para_dict(atual)
        emit = self._emitente.buscar(k.ID_EMITENTE) if k.ID_EMITENTE else None
        if emit is None:
            _erro("A cobrança não tem emitente.")
        if not k.ID_CLIENTE:
            _erro("A conta não tem cliente.")

        id_rec = k.ID_RECEBIMENTO
        outra = self._repo.nfse_do_recebimento(id_rec) if id_rec else None
        if outra and (atual is None or outra["ID_NFSE"] != atual.ID_NFSE):
            id_rec = None  # o recebimento já tem nota própria
        nota = NotaServico(
            ID_NFSE=atual.ID_NFSE if atual is not None and atual.STATUS in (RASCUNHO, REJEITADA) else 0,
            ID_EMITENTE=emit.ID_EMITENTE,
            ID_CLIENTE=k.ID_CLIENTE,
            ID_RECEBIMENTO=id_rec,
            DATA_COMPETENCIA=(k.DATA_PAGAMENTO or date.today()).isoformat(),
            VALOR_SERVICO=self.qBase.toFloat(k.VALOR_PAGO if k.VALOR_PAGO is not None else k.VALOR),
            ALIQUOTA_ISS=self.qBase.toFloat(emit.ALIQUOTA_ISS),
            COD_TRIB_NACIONAL=emit.COD_TRIB_NACIONAL,
            COD_TRIB_MUNICIPAL=emit.COD_TRIB_MUNICIPAL,
            COD_NBS=emit.COD_NBS,
            DESCRICAO_SERVICO=(k.DESCRICAO_NFSE or emit.DESCRICAO_SERVICO
                               or (k.DESCRICAO or "").upper() or "PRESTACAO DE SERVICOS"),
            EMITENTE_CONFIRMADO=True,
            DESCRICAO_CONFIRMADA=True,
        )
        salva = self.salvar(nota, confirmar_dados=True)
        if k.ID_NFSE != salva["ID_NFSE"]:
            ContaView().vincular_nfse(id_conta, salva["ID_NFSE"])
        return salva

    def excluir(self, id_nfse: int) -> None:
        atual = self._exige(id_nfse)
        if atual.STATUS not in (RASCUNHO, REJEITADA):
            _erro("Nota autorizada não pode ser excluída — use o cancelamento.", status.HTTP_409_CONFLICT)
        with db.transaction() as conn:
            if atual.ID_RECEBIMENTO:
                self._recebimentos.vincular_nfse_in(conn, atual.ID_RECEBIMENTO, None)
            db.execute_in(conn, "UPDATE tb_conta SET ID_NFSE = NULL WHERE ID_NFSE = %s", (id_nfse,))
            self._repo.deletar_in(conn, id_nfse)

    # ----------------------------------------------------- transmissão (API)
    def emitir(self, id_nfse: int) -> dict:
        from integracoes import nfseNacional

        atual = self._exige(id_nfse)
        if atual.STATUS not in (RASCUNHO, REJEITADA):
            _erro("Esta nota já foi transmitida.", status.HTTP_409_CONFLICT)
        faltam = _pendencias_confirmacao(atual)
        if faltam:
            _erro("Nota gerada pelo sistema: confirme " + " e ".join(faltam) +
                  " antes de emitir.", status.HTTP_409_CONFLICT)
        try:
            nfseNacional.emitir(id_nfse)
        except nfseNacional.NfseErro as ex:
            _erro(str(ex), status.HTTP_422_UNPROCESSABLE_ENTITY)

        nota = self._exige(id_nfse)
        if nota.STATUS == AUTORIZADA:
            self._financeiro("ao_autorizar_nfse", nota)
        return self._para_dict(nota)

    def cancelar(self, id_nfse: int, motivo: str, cod_motivo: int = 1) -> dict:
        from integracoes import nfseNacional

        atual = self._exige(id_nfse)
        if atual.STATUS != AUTORIZADA:
            _erro("Só notas autorizadas podem ser canceladas.", status.HTTP_409_CONFLICT)
        motivo = (motivo or "").strip()
        if len(motivo) < 15:
            _erro("Descreva o motivo do cancelamento (mínimo 15 caracteres).")
        if cod_motivo not in (1, 2, 9):
            _erro("Código de motivo inválido (1, 2 ou 9).")
        try:
            nfseNacional.cancelar(id_nfse, motivo[:255], cod_motivo)
        except nfseNacional.NfseErro as ex:
            _erro(str(ex), status.HTTP_422_UNPROCESSABLE_ENTITY)
        self._financeiro("ao_cancelar_nfse", id_nfse)
        return self.buscar(id_nfse)

    @staticmethod
    def _financeiro(acao: str, arg) -> None:
        """Atualiza o contas a receber. A nota já foi autorizada/cancelada na
        Sefin: uma falha aqui é registrada e não vira erro para o usuário."""
        from views.conta import ContaView

        try:
            getattr(ContaView(), acao)(arg)
        except Exception as ex:  # noqa: BLE001
            print(f"[financeiro] {acao} falhou: {ex}", file=sys.stderr)

    def xml(self, id_nfse: int) -> str:
        row = self._repo.buscar_xml(id_nfse)
        if row is None:
            _erro("Nota não encontrada.", status.HTTP_404_NOT_FOUND)
        return row["XML_NFSE"] or row["XML_DPS"] or ""

    def danfse(self, id_nfse: int) -> bytes:
        from integracoes import nfseNacional

        atual = self._exige(id_nfse)
        if atual.STATUS not in (AUTORIZADA, CANCELADA) or not atual.CHAVE_ACESSO:
            _erro("DANFSe disponível só para notas autorizadas.", status.HTTP_409_CONFLICT)
        try:
            return nfseNacional.baixar_danfse(id_nfse)
        except nfseNacional.NfseErro as ex:
            _erro(str(ex), status.HTTP_502_BAD_GATEWAY)
