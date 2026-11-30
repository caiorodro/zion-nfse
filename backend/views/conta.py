"""Contas a receber e a pagar.

Lançamento manual pela tela e lançamento automático:
- NFS-e autorizada -> conta a receber ligada à nota (já paga se a nota veio de
  um recebimento bancário); NFS-e cancelada -> a conta aberta é cancelada.
- Entrada no banco (Cora/InfinitePay) -> dá baixa na conta a receber aberta do
  mesmo cliente e valor; sem conta compatível, lança uma conta já paga.
- Saída no banco (débito do Cora) -> dá baixa na conta a pagar aberta de mesmo
  valor e vencimento próximo; sem conta compatível, lança uma conta já paga.
"""

from datetime import date

from fastapi import HTTPException, status

from base.documento import documento_valido, so_digitos
from base.qBase import qBase
from infra.repositories.clienteRepository import ClienteRepository
from infra.repositories.contaRepository import ContaRepository
from infra.repositories.emitenteRepository import EmitenteRepository
from infra.repositories.grupoContaRepository import GrupoContaRepository
from infra.schema import agora
from models.conta import (
    ABERTA, CANCELADA, EMISSAO_FALHOU, EMISSAO_FEITA, GRUPO_ENTRADA_BANCO, GRUPO_NFSE, GRUPO_SAIDA_BANCO, ORIGENS_BANCO, PAGA,
    PAGAR, RECEBER, STATUS_TEXTO, TIPOS, Baixa, BaixaLote, Conta,
)

_SITUACOES = {"", "aberta", "vencida", "paga", "cancelada"}
# Lançamentos feitos por alguém (tela ou API aberta), não pelo sistema
ORIGENS_LANCAMENTO = ("MANUAL", "API")


def _erro(msg: str, codigo=status.HTTP_400_BAD_REQUEST):
    raise HTTPException(status_code=codigo, detail=msg)


def _data(texto: str, campo: str) -> date:
    try:
        return date.fromisoformat(texto)
    except (TypeError, ValueError):
        _erro(f"Data {campo} inválida (use AAAA-MM-DD).")


class ContaView:
    def __init__(self):
        self.qBase = qBase()
        self._repo = ContaRepository()
        self._clientes = ClienteRepository()
        self._emitentes = EmitenteRepository()
        self._grupos = GrupoContaRepository()

    def _grupo_auto(self, nome: str, tipo: str) -> int:
        return self._grupos.obter_ou_criar(nome, tipo)

    # ---------------------------------------------------------------- leitura
    def _para_dict(self, k) -> dict:
        hoje = date.today()
        vencida = k.STATUS == ABERTA and k.DATA_VENCIMENTO < hoje
        return {
            "ID_CONTA": k.ID_CONTA,
            "TIPO": k.TIPO,
            "ID_EMITENTE": k.ID_EMITENTE,
            "EMITENTE": k.EMITENTE_FANTASIA or k.EMITENTE_RAZAO,
            "ID_CLIENTE": k.ID_CLIENTE,
            "PESSOA": k.RAZAO_SOCIAL or k.NOME_PESSOA,
            "NOME_PESSOA": k.NOME_PESSOA,
            "DOC_PESSOA": k.CNPJ or k.DOC_PESSOA,
            "DESCRICAO": k.DESCRICAO,
            "ID_GRUPO": k.ID_GRUPO,
            "GRUPO": k.GRUPO,
            "ID_SUBGRUPO": k.ID_SUBGRUPO,
            "SUBGRUPO": k.SUBGRUPO,
            "DATA_LANCAMENTO": k.DATA_LANCAMENTO.isoformat(),
            "DATA_VENCIMENTO": k.DATA_VENCIMENTO.isoformat(),
            "VALOR": self.qBase.toFloat(k.VALOR),
            "DATA_PAGAMENTO": k.DATA_PAGAMENTO.isoformat() if k.DATA_PAGAMENTO else None,
            "VALOR_PAGO": self.qBase.toFloat(k.VALOR_PAGO) if k.VALOR_PAGO is not None else None,
            "STATUS": k.STATUS,
            "STATUS_TEXTO": "Vencida" if vencida else STATUS_TEXTO.get(k.STATUS, "?"),
            "VENCIDA": vencida,
            "ORIGEM": k.ORIGEM,
            "ID_NFSE": k.ID_NFSE,
            "NUMERO_NFSE": k.NUMERO_NFSE,
            "STATUS_NFSE": k.STATUS_NFSE,
            "ID_RECEBIMENTO": k.ID_RECEBIMENTO,
            "LINK_PAGAMENTO": k.LINK_PAGAMENTO,
            # INFINITEPAY | CORA (contas antigas com link e sem origem: InfinitePay)
            "COBRANCA_ORIGEM": k.COBRANCA_ORIGEM or ("INFINITEPAY" if k.COBRANCA_ID else None),
            "BOLETO_URL": k.BOLETO_URL,
            "LINHA_DIGITAVEL": k.LINHA_DIGITAVEL,
            "COBRANCA_VENCIMENTO": k.COBRANCA_VENCIMENTO.isoformat() if k.COBRANCA_VENCIMENTO else None,
            "TELEFONE_CLIENTE": k.TELEFONE_CLIENTE,
            "WHATSAPP_ENVIADO_EM": (k.WHATSAPP_ENVIADO_EM.strftime("%d/%m/%Y %H:%M")
                                    if k.WHATSAPP_ENVIADO_EM else None),
            "OBSERVACAO": k.OBSERVACAO,
            # Cobrança que emite a NFS-e no pagamento (0 não ... 4 falhou)
            "EMITIR_AO_RECEBER": k.EMITIR_AO_RECEBER or 0,
            "DESCRICAO_NFSE": k.DESCRICAO_NFSE,
            "NFSE_AUTO_MSG": k.NFSE_AUTO_MSG,
        }

    def listar(self, tipo: str, inicio: str, fim: str, situacao: str = "", texto: str = "",
               id_emitente: int = 0, id_grupo: int = 0) -> dict:
        if tipo not in TIPOS:
            _erro("Tipo inválido (R crédito ou P débito).")
        if situacao not in _SITUACOES:
            _erro("Situação inválida.")
        d_ini, d_fim = _data(inicio, "inicial"), _data(fim, "final")
        rows = self._repo.listar(tipo, d_ini, d_fim, situacao, texto.strip(), date.today(),
                                 id_emitente or None, id_grupo or None)
        itens = [self._para_dict(k) for k in rows]
        abertas = [i for i in itens if i["STATUS"] == ABERTA]
        return {
            "itens": itens,
            "quantidade": len(itens),
            "total_aberto": round(sum(i["VALOR"] for i in abertas), 2),
            "total_vencido": round(sum(i["VALOR"] for i in abertas if i["VENCIDA"]), 2),
            "total_pago": round(sum(i["VALOR_PAGO"] or i["VALOR"]
                                    for i in itens if i["STATUS"] == PAGA), 2),
        }

    def _exige(self, id_conta: int):
        k = self._repo.buscar(id_conta)
        if k is None:
            _erro("Conta não encontrada.", status.HTTP_404_NOT_FOUND)
        return k

    def buscar(self, id_conta: int) -> dict:
        return self._para_dict(self._exige(id_conta))

    def _validar_grupo(self, c: Conta, atual=None) -> tuple:
        """(id_grupo, id_subgrupo) conferidos. Grupo/subgrupo inativo só é
        aceito se a conta já estava nele."""
        if not c.ID_GRUPO:
            _erro("Selecione o grupo de contas.")
        g = self._grupos.buscar(c.ID_GRUPO)
        if g is None:
            _erro("Grupo de contas não encontrado.")
        if g.TIPO not in (c.TIPO, "A"):
            _erro(f"O grupo {g.NOME} não vale para {TIPOS[c.TIPO].lower()}.")
        if not g.ATIVO and not (atual and atual.ID_GRUPO == g.ID_GRUPO):
            _erro(f"O grupo {g.NOME} está inativo.")
        id_sub = c.ID_SUBGRUPO or None
        if id_sub:
            s = self._grupos.buscar_subgrupo(id_sub)
            if s is None or s.ID_GRUPO != g.ID_GRUPO:
                _erro("Subgrupo não pertence ao grupo escolhido.")
            if not s.ATIVO and not (atual and atual.ID_SUBGRUPO == s.ID_SUBGRUPO):
                _erro(f"O subgrupo {s.NOME} está inativo.")
        return g.ID_GRUPO, id_sub

    # ----------------------------------------------------------- manutenção
    def salvar(self, c: Conta, origem: str = "MANUAL") -> dict:
        """origem: MANUAL (tela) ou API (API aberta) — só vale na inclusão."""
        if c.TIPO not in TIPOS:
            _erro("Tipo inválido (R crédito ou P débito).")
        descricao = (c.DESCRICAO or "").strip()
        if not descricao:
            _erro("Informe a descrição.")
        valor = round(self.qBase.toFloat(c.VALOR), 2)
        if valor <= 0:
            _erro("Informe o valor.")
        venc = _data(c.DATA_VENCIMENTO, "de vencimento")
        if c.ID_CLIENTE and self._clientes.buscar(c.ID_CLIENTE) is None:
            _erro("Cliente não encontrado.")
        if c.ID_EMITENTE and self._emitentes.buscar(c.ID_EMITENTE) is None:
            _erro("Emitente não encontrado.")
        doc = so_digitos(c.DOC_PESSOA)
        if doc and not documento_valido(doc):
            _erro("CNPJ/CPF inválido.")
        if c.TIPO == RECEBER and not c.ID_CLIENTE and not (c.NOME_PESSOA or "").strip():
            _erro("Selecione o cliente.")
        if c.TIPO == PAGAR and not (c.NOME_PESSOA or "").strip():
            _erro("Informe o fornecedor.")
        atual = self._exige(c.ID_CONTA) if c.ID_CONTA else None
        id_grupo, id_subgrupo = self._validar_grupo(c, atual)

        dados = {
            "ID_EMITENTE": c.ID_EMITENTE or None,
            "ID_CLIENTE": c.ID_CLIENTE or None,
            "NOME_PESSOA": ((c.NOME_PESSOA or "").strip().upper()[:150]) or None,
            "DOC_PESSOA": doc or None,
            "DESCRICAO": descricao[:255],
            "ID_GRUPO": id_grupo,
            "ID_SUBGRUPO": id_subgrupo,
            "DATA_VENCIMENTO": venc,
            "VALOR": valor,
            "OBSERVACAO": ((c.OBSERVACAO or "").strip()[:1000]) or None,
        }

        if atual is not None:
            if atual.TIPO != c.TIPO:
                _erro("O tipo da conta não pode mudar.")
            if atual.STATUS != ABERTA:
                _erro("Só contas abertas podem ser alteradas. Estorne a baixa antes.",
                      status.HTTP_409_CONFLICT)
            if atual.ID_NFSE and round(self.qBase.toFloat(atual.VALOR), 2) != valor:
                _erro("O valor de uma conta ligada a NFS-e acompanha a nota.",
                      status.HTTP_409_CONFLICT)
            if atual.COBRANCA_ID and round(self.qBase.toFloat(atual.VALOR), 2) != valor:
                _erro("Já existe um link de cobrança com o valor antigo. Cancele esta conta e "
                      "lance outra com o valor novo.", status.HTTP_409_CONFLICT)
            if atual.COBRANCA_ID and (atual.ID_CLIENTE or None) != (c.ID_CLIENTE or None):
                _erro("A cobrança já foi gerada para este cliente: ele não pode mudar.",
                      status.HTTP_409_CONFLICT)
            self._repo.gravar_campos(c.ID_CONTA, dados, agora())
            return self.buscar(c.ID_CONTA)

        momento = agora()
        id_conta = self._repo.inserir({
            **dados, "TIPO": c.TIPO, "DATA_LANCAMENTO": momento.date(), "STATUS": ABERTA,
            "ORIGEM": origem if origem in ORIGENS_LANCAMENTO else "MANUAL",
            "CRIADO_EM": momento, "ATUALIZADO_EM": momento,
        })
        return self.buscar(id_conta)

    def baixar(self, id_conta: int, b: Baixa) -> dict:
        k = self._exige(id_conta)
        if k.STATUS != ABERTA:
            _erro("Esta conta não está aberta.", status.HTTP_409_CONFLICT)
        data_pg = _data(b.DATA_PAGAMENTO, "de pagamento")
        valor_pg = round(self.qBase.toFloat(b.VALOR_PAGO), 2) if b.VALOR_PAGO else \
            self.qBase.toFloat(k.VALOR)
        if valor_pg <= 0:
            _erro("Valor pago inválido.")
        self._repo.gravar_campos(id_conta, {
            "STATUS": PAGA, "DATA_PAGAMENTO": data_pg, "VALOR_PAGO": valor_pg,
        }, agora())
        return self.buscar(id_conta)

    def baixar_lote(self, b: BaixaLote) -> dict:
        """Baixa várias contas abertas na mesma data, cada uma pelo valor dela.
        Conta que não puder ser baixada não impede as outras: volta em "erros"."""
        ids = list(dict.fromkeys(b.IDS or []))
        if not ids:
            _erro("Selecione ao menos uma conta.")
        data_pg = _data(b.DATA_PAGAMENTO, "de pagamento")
        baixadas, total, erros = 0, 0.0, []
        for id_conta in ids:
            k = self._repo.buscar(id_conta)
            if not k:
                erros.append({"ID_CONTA": id_conta, "MOTIVO": "Conta não encontrada."})
                continue
            if k.STATUS != ABERTA:
                erros.append({"ID_CONTA": id_conta, "DESCRICAO": k.DESCRICAO,
                              "MOTIVO": "Não está mais aberta."})
                continue
            valor = round(self.qBase.toFloat(k.VALOR), 2)
            self._repo.gravar_campos(id_conta, {
                "STATUS": PAGA, "DATA_PAGAMENTO": data_pg, "VALOR_PAGO": valor,
            }, agora())
            baixadas += 1
            total += valor
        return {"baixadas": baixadas, "total": round(total, 2), "erros": erros}

    def estornar(self, id_conta: int) -> dict:
        k = self._exige(id_conta)
        if k.STATUS != PAGA:
            _erro("Só contas pagas podem ser estornadas.", status.HTTP_409_CONFLICT)
        if k.ORIGEM in ORIGENS_BANCO:
            _erro("Esta conta foi lançada pelo extrato do banco. Ignore o recebimento ou "
                  "cancele a conta.", status.HTTP_409_CONFLICT)
        self._repo.gravar_campos(id_conta, {
            "STATUS": ABERTA, "DATA_PAGAMENTO": None, "VALOR_PAGO": None, "ID_RECEBIMENTO": None,
        }, agora())
        return self.buscar(id_conta)

    def cancelar(self, id_conta: int) -> dict:
        k = self._exige(id_conta)
        if k.STATUS == CANCELADA:
            return self.buscar(id_conta)
        if k.ID_NFSE and k.STATUS_NFSE == 1:
            _erro("A conta acompanha uma NFS-e autorizada. Cancele a nota para cancelar a conta.",
                  status.HTTP_409_CONFLICT)
        if k.STATUS == ABERTA and k.COBRANCA_ID and k.COBRANCA_ORIGEM == "CORA":
            # Boleto em aberto no Cora: cancela lá antes (o cliente não paga mais).
            from views.coraCobranca import CoraCobrancaView

            CoraCobrancaView().cancelar_boleto_da_conta(k)
        self._repo.gravar_campos(id_conta, {"STATUS": CANCELADA}, agora())
        return self.buscar(id_conta)

    def excluir(self, id_conta: int) -> None:
        k = self._exige(id_conta)
        if k.ORIGEM not in ORIGENS_LANCAMENTO or k.ID_NFSE or k.ID_RECEBIMENTO or k.STATUS == PAGA:
            _erro("Só contas lançadas à mão (ou pela API), sem baixa e sem NFS-e podem ser excluídas. "
                  "Use o cancelamento.", status.HTTP_409_CONFLICT)
        self._repo.deletar(id_conta)

    def definir_cobranca(self, id_conta: int, cobranca_id: str, link: str) -> None:
        self._repo.gravar_campos(id_conta, {"COBRANCA_ID": cobranca_id, "LINK_PAGAMENTO": link},
                                 agora())

    def vincular_nfse(self, id_conta: int, id_nfse: int) -> None:
        self._repo.gravar_campos(id_conta, {"ID_NFSE": id_nfse}, agora())

    # ------------------------------------------------- automáticos: NFS-e
    def ao_autorizar_nfse(self, nota) -> None:
        """Garante a conta a receber da nota autorizada.

        `nota` é a linha do NfseRepository (ID_NFSE, ID_RECEBIMENTO, ...).
        Falhas aqui não podem desfazer a emissão: quem chama ignora exceções.
        """
        ligada = self._repo.por_nfse(nota.ID_NFSE)
        if ligada is not None:
            if ligada.EMITIR_AO_RECEBER == EMISSAO_FALHOU:
                # A emissão automática tinha falhado e a nota saiu à mão depois.
                self._repo.gravar_campos(ligada.ID_CONTA, {
                    "EMITIR_AO_RECEBER": EMISSAO_FEITA, "NFSE_AUTO_MSG": None,
                }, agora())
            return
        numero = f"NFS-e nº {nota.NUMERO_NFSE}" if nota.NUMERO_NFSE else f"NFS-e #{nota.ID_NFSE}"

        # Nota de um recebimento bancário: a conta do recebimento passa a apontar a nota.
        if nota.ID_RECEBIMENTO:
            existente = self._repo.por_recebimento(nota.ID_RECEBIMENTO)
            if existente is not None and not existente.ID_NFSE:
                self._repo.gravar_campos(existente.ID_CONTA, {
                    "ID_NFSE": nota.ID_NFSE, "ID_EMITENTE": nota.ID_EMITENTE,
                    "ID_CLIENTE": existente.ID_CLIENTE or nota.ID_CLIENTE,
                    "DESCRICAO": f"{numero} · {existente.DESCRICAO}"[:255],
                }, agora())
                return

        # Conta a receber aberta do mesmo cliente e valor, sem nota: é ela.
        valor = round(self.qBase.toFloat(nota.VALOR_SERVICO), 2)
        aberta = self._repo.receber_aberta_do_cliente(nota.ID_CLIENTE, valor)
        if aberta is not None and not aberta.ID_NFSE:
            self._repo.gravar_campos(aberta.ID_CONTA, {
                "ID_NFSE": nota.ID_NFSE, "ID_EMITENTE": nota.ID_EMITENTE,
            }, agora())
            return

        momento = agora()
        paga = bool(nota.ID_RECEBIMENTO)
        data_pg = None
        if paga:
            from infra.repositories.recebimentoRepository import RecebimentoRepository
            rec = RecebimentoRepository().buscar(nota.ID_RECEBIMENTO)
            data_pg = rec.DATA_RECEBIMENTO.date() if rec else momento.date()
        self._repo.inserir({
            "TIPO": RECEBER,
            "ID_EMITENTE": nota.ID_EMITENTE,
            "ID_CLIENTE": nota.ID_CLIENTE,
            "DESCRICAO": f"{numero} · {nota.RAZAO_SOCIAL}"[:255],
            "ID_GRUPO": self._grupo_auto(GRUPO_NFSE, RECEBER),
            "DATA_LANCAMENTO": momento.date(),
            "DATA_VENCIMENTO": data_pg or nota.DATA_COMPETENCIA,
            "VALOR": valor,
            "DATA_PAGAMENTO": data_pg,
            "VALOR_PAGO": valor if paga else None,
            "STATUS": PAGA if paga else ABERTA,
            "ORIGEM": "NFSE",
            "ID_NFSE": nota.ID_NFSE,
            "ID_RECEBIMENTO": nota.ID_RECEBIMENTO or None,
            "CRIADO_EM": momento,
            "ATUALIZADO_EM": momento,
        })

    def ao_cancelar_nfse(self, id_nfse: int) -> None:
        k = self._repo.por_nfse(id_nfse)
        if k is None:
            return
        if k.STATUS == ABERTA:
            self._repo.gravar_campos(k.ID_CONTA, {"STATUS": CANCELADA}, agora())
        else:
            # Paga: o dinheiro entrou; só desfaz o vínculo com a nota cancelada.
            self._repo.gravar_campos(k.ID_CONTA, {
                "ID_NFSE": None,
                "OBSERVACAO": ((k.OBSERVACAO or "") + " NFS-e vinculada foi cancelada.").strip()[:1000],
            }, agora())

    # -------------------------------------------------- automáticos: banco
    def conciliar_credito(self, rec) -> str:
        """Entrada no banco (linha do RecebimentoRepository). Devolve
        'baixada' (conta aberta encontrada), 'lancada' (conta nova paga) ou ''."""
        if rec.IGNORADO or self._repo.por_recebimento(rec.ID_RECEBIMENTO) is not None:
            return ""
        valor = round(self.qBase.toFloat(rec.VALOR), 2)
        dia = rec.DATA_RECEBIMENTO.date()
        if rec.ID_CLIENTE:
            aberta = self._repo.receber_aberta_do_cliente(rec.ID_CLIENTE, valor)
            if aberta is not None:
                self._repo.gravar_campos(aberta.ID_CONTA, {
                    "STATUS": PAGA, "DATA_PAGAMENTO": dia, "VALOR_PAGO": valor,
                    "ID_RECEBIMENTO": rec.ID_RECEBIMENTO,
                }, agora())
                return "baixada"
            # Boleto/Pix do Cora já baixado pelo webhook: o crédito do extrato
            # é o mesmo pagamento — liga o recebimento, não lança outra conta.
            if (getattr(rec, "ORIGEM", None) or "CORA") == "CORA":
                paga = self._repo.receber_cobranca_paga_sem_recebimento(rec.ID_CLIENTE, valor, "CORA")
                if paga is not None:
                    from views.cobranca import ligar_recebimento_a_nota

                    self._repo.gravar_campos(paga.ID_CONTA, {"ID_RECEBIMENTO": rec.ID_RECEBIMENTO},
                                             agora())
                    ligar_recebimento_a_nota(paga.ID_CONTA)
                    return "baixada"
        momento = agora()
        origem = (getattr(rec, "ORIGEM", None) or "CORA")[:20]
        self._repo.inserir({
            "TIPO": RECEBER,
            "ID_CLIENTE": rec.ID_CLIENTE,
            "NOME_PESSOA": (rec.NOME_PAGADOR or "")[:150] or None,
            "DOC_PESSOA": rec.DOC_PAGADOR,
            "DESCRICAO": (rec.DESCRICAO or f"Recebimento {origem.title()}")[:255],
            "ID_GRUPO": self._grupo_auto(GRUPO_ENTRADA_BANCO, RECEBER),
            "DATA_LANCAMENTO": momento.date(),
            "DATA_VENCIMENTO": dia,
            "VALOR": valor,
            "DATA_PAGAMENTO": dia,
            "VALOR_PAGO": valor,
            "STATUS": PAGA,
            "ORIGEM": origem,
            "ID_RECEBIMENTO": rec.ID_RECEBIMENTO,
            "CRIADO_EM": momento,
            "ATUALIZADO_EM": momento,
        })
        return "lancada"

    def ao_ignorar_recebimento(self, id_recebimento: int, ignorar: bool) -> None:
        k = self._repo.por_recebimento(id_recebimento)
        if k is None:
            return
        if k.ORIGEM in ORIGENS_BANCO:
            self._repo.gravar_campos(k.ID_CONTA, {"STATUS": CANCELADA if ignorar else PAGA},
                                     agora())
        elif ignorar:
            # Conta lançada à mão que tinha sido baixada por este recebimento: volta a aberta.
            self._repo.gravar_campos(k.ID_CONTA, {
                "STATUS": ABERTA, "DATA_PAGAMENTO": None, "VALOR_PAGO": None,
                "ID_RECEBIMENTO": None,
            }, agora())

    def ao_vincular_cliente(self, id_recebimento: int, id_cliente: int) -> None:
        k = self._repo.por_recebimento(id_recebimento)
        if k is not None and not k.ID_CLIENTE:
            self._repo.gravar_campos(k.ID_CONTA, {"ID_CLIENTE": id_cliente}, agora())

    def lancar_debito(self, id_externo: str, dia: date, valor: float, nome: str, doc: str,
                      descricao: str, origem: str = "CORA") -> str:
        """Saída no banco. Devolve 'baixada', 'lancada' ou '' (já existia)."""
        if self._repo.existe_externo(id_externo):
            return ""
        valor = round(valor, 2)
        aberta = self._repo.pagar_aberta_compativel(valor, dia, doc)
        if aberta is not None:
            self._repo.gravar_campos(aberta.ID_CONTA, {
                "STATUS": PAGA, "DATA_PAGAMENTO": dia, "VALOR_PAGO": valor,
                "ID_EXTERNO": id_externo,
            }, agora())
            return "baixada"
        momento = agora()
        self._repo.inserir({
            "TIPO": PAGAR,
            "NOME_PESSOA": (nome or "")[:150] or None,
            "DOC_PESSOA": doc or None,
            "DESCRICAO": (descricao or nome or f"Pagamento {origem.title()}")[:255],
            "ID_GRUPO": self._grupo_auto(GRUPO_SAIDA_BANCO, PAGAR),
            "DATA_LANCAMENTO": momento.date(),
            "DATA_VENCIMENTO": dia,
            "VALOR": valor,
            "DATA_PAGAMENTO": dia,
            "VALOR_PAGO": valor,
            "STATUS": PAGA,
            "ORIGEM": origem,
            "ID_EXTERNO": id_externo,
            "CRIADO_EM": momento,
            "ATUALIZADO_EM": momento,
        })
        return "lancada"
