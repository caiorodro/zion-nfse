"""Cadastro de emitentes (prestadores) e certificado digital de cada um.

Pode haver mais de um emitente; a nota escolhe qual emite. O emitente padrão
abre selecionado nas notas novas e empresta o endereço para clientes
cadastrados automaticamente sem endereço.

Certificado: cada emitente pode ter o seu .pfx (enviado pela página
/emitente-arquivo/{id}/certificado). Sem ele, vale o certificado do .env.
"""

import base64
import binascii
import os

from fastapi import HTTPException, status

from base.cripto import cifrar
from base.documento import cnpj_valido, so_digitos
from base.qBase import qBase
from infra.repositories.emitenteRepository import EmitenteRepository
from integracoes import certificado
from models.emitente import CertificadoUpload, Emitente

_PFX_MAX = 200 * 1024


def _texto(valor, tamanho: int, upper: bool = False):
    if valor is None:
        return None
    valor = str(valor).strip()
    if upper:
        valor = valor.upper()
    return valor[:tamanho] if valor else None


def _erro(msg: str, codigo=status.HTTP_400_BAD_REQUEST):
    raise HTTPException(status_code=codigo, detail=msg)


class EmitenteView:
    def __init__(self):
        self.qBase = qBase()
        self._repo = EmitenteRepository()

    def _exige(self, id_emitente: int):
        row = self._repo.buscar(id_emitente) if id_emitente else None
        if row is None:
            _erro("Emitente não encontrado.", status.HTTP_404_NOT_FOUND)
        return row

    def _para_dict(self, row) -> dict:
        dados = {k: getattr(row, k) for k in Emitente.__dataclass_fields__}
        dados["ALIQUOTA_ISS"] = self.qBase.toFloat(dados["ALIQUOTA_ISS"])
        dados["PERC_TRIB_SN"] = self.qBase.toFloat(dados["PERC_TRIB_SN"])
        dados["CERT_PROPRIO"] = certificado.proprio(row)
        return dados

    def listar(self, so_ativos: bool = False) -> list:
        return [
            {
                "ID_EMITENTE": r.ID_EMITENTE,
                "CNPJ": r.CNPJ,
                "RAZAO_SOCIAL": r.RAZAO_SOCIAL,
                "NOME_FANTASIA": r.NOME_FANTASIA,
                "MUNICIPIO": r.MUNICIPIO,
                "UF": r.UF,
                "ATIVO": int(r.ATIVO),
                "PADRAO": int(r.PADRAO),
                "AMBIENTE_NFSE": int(r.AMBIENTE_NFSE),
                "CERT_PROPRIO": certificado.proprio(r),
                "DESCRICAO_SERVICO": r.DESCRICAO_SERVICO,
            }
            for r in self._repo.listar(so_ativos)
        ]

    def buscar(self, id_emitente: int = 0) -> dict:
        """Sem id: o emitente padrão."""
        if not id_emitente:
            row = self._repo.buscar_padrao()
            if row is None:
                _erro("Nenhum emitente cadastrado.", status.HTTP_404_NOT_FOUND)
            return self._para_dict(row)
        return self._para_dict(self._exige(id_emitente))

    def salvar(self, e: Emitente) -> dict:
        atual = self._exige(e.ID_EMITENTE) if e.ID_EMITENTE else None
        cnpj = so_digitos(e.CNPJ)
        if not cnpj_valido(cnpj):
            _erro("CNPJ do emitente inválido.")
        if self._repo.cnpj_em_uso(cnpj, e.ID_EMITENTE or 0):
            _erro("Já existe um emitente com este CNPJ.", status.HTTP_409_CONFLICT)
        if not _texto(e.RAZAO_SOCIAL, 150):
            _erro("Informe a razão social.")
        if e.OPCAO_SIMPLES not in (1, 2, 3):
            _erro("Opção do Simples inválida.")
        if e.AMBIENTE_NFSE not in (1, 2):
            _erro("Ambiente inválido.")
        cod_trib = so_digitos(e.COD_TRIB_NACIONAL)
        if cod_trib and len(cod_trib) != 6:
            _erro("Código de tributação nacional deve ter 6 dígitos.")
        cod_trib_mun = so_digitos(e.COD_TRIB_MUNICIPAL)
        if cod_trib_mun and len(cod_trib_mun) != 3:
            _erro("Código de tributação municipal deve ter 3 dígitos.")
        cod_mun = so_digitos(e.COD_MUNICIPIO)
        if cod_mun and len(cod_mun) != 7:
            _erro("Código IBGE do município deve ter 7 dígitos.")
        aliq = self.qBase.toFloat(e.ALIQUOTA_ISS)
        if aliq < 0 or aliq > 5:
            _erro("Alíquota de ISS deve ficar entre 0 e 5% (teto legal). A alíquota "
                  "efetiva do Simples vai no campo '% tributos Simples Nacional'.")
        perc_sn = round(self.qBase.toFloat(e.PERC_TRIB_SN), 2)
        if perc_sn < 0 or perc_sn > 99.99:
            _erro("% de tributos do Simples inválido.")
        ativo = 1 if self.qBase.toInt(e.ATIVO, 1) else 0
        if atual is not None and not ativo and atual.PADRAO:
            _erro("Este é o emitente padrão. Defina outro como padrão antes de inativá-lo.",
                  status.HTTP_409_CONFLICT)

        dados = {
            "CNPJ": cnpj,
            "RAZAO_SOCIAL": _texto(e.RAZAO_SOCIAL, 150, True),
            "NOME_FANTASIA": _texto(e.NOME_FANTASIA, 150, True),
            "INSCRICAO_MUNICIPAL": so_digitos(e.INSCRICAO_MUNICIPAL) or None,
            "ENDERECO": _texto(e.ENDERECO, 200, True),
            "NUMERO_ENDERECO": _texto(e.NUMERO_ENDERECO, 12, True),
            "COMPLEMENTO": _texto(e.COMPLEMENTO, 60, True),
            "BAIRRO": _texto(e.BAIRRO, 100, True),
            "CEP": so_digitos(e.CEP)[:8] or None,
            "MUNICIPIO": _texto(e.MUNICIPIO, 80, True),
            "COD_MUNICIPIO": cod_mun or None,
            "UF": _texto(e.UF, 2, True),
            "EMAIL": (_texto(e.EMAIL, 120) or "").lower() or None,
            "TELEFONE": so_digitos(e.TELEFONE)[:20] or None,
            "OPCAO_SIMPLES": int(e.OPCAO_SIMPLES),
            "REGIME_ESPECIAL": self.qBase.toInt(e.REGIME_ESPECIAL),
            "AMBIENTE_NFSE": int(e.AMBIENTE_NFSE),
            "SERIE_DPS": (so_digitos(e.SERIE_DPS) or "1")[:5],
            "ULTIMO_NUMERO_DPS": max(0, self.qBase.toInt(e.ULTIMO_NUMERO_DPS)),
            "COD_TRIB_NACIONAL": cod_trib or None,
            "COD_TRIB_MUNICIPAL": cod_trib_mun or None,
            "COD_NBS": so_digitos(e.COD_NBS) or None,
            "ALIQUOTA_ISS": aliq,
            "PERC_TRIB_SN": perc_sn,
            "DESCRICAO_SERVICO": _texto(e.DESCRICAO_SERVICO, 2000),
            "ATIVO": ativo,
        }
        if atual is not None:
            self._repo.atualizar(atual.ID_EMITENTE, dados)
            return self.buscar(atual.ID_EMITENTE)

        dados["PADRAO"] = 0
        novo = self._repo.inserir(dados)
        if not any(r.PADRAO and r.ATIVO for r in self._repo.listar()):
            self._repo.definir_padrao(novo)
        return self.buscar(novo)

    def definir_padrao(self, id_emitente: int) -> dict:
        row = self._exige(id_emitente)
        if not row.ATIVO:
            _erro("Emitente inativo não pode ser o padrão.", status.HTTP_409_CONFLICT)
        self._repo.definir_padrao(id_emitente)
        return self.buscar(id_emitente)

    def excluir(self, id_emitente: int) -> None:
        row = self._exige(id_emitente)
        if self._repo.tem_nfse(id_emitente):
            _erro("Emitente com notas lançadas não pode ser excluído. Inative-o.",
                  status.HTTP_409_CONFLICT)
        if row.PADRAO:
            _erro("Defina outro emitente como padrão antes de excluir este.",
                  status.HTTP_409_CONFLICT)
        self._apagar_arquivo(row)
        self._repo.deletar(id_emitente)

    # ------------------------------------------------------------ certificado
    def certificado(self, id_emitente: int, recarregar: bool = False) -> dict:
        return certificado.status_certificado(self._exige(id_emitente), forcar=recarregar)

    def enviar_certificado(self, id_emitente: int, up: CertificadoUpload) -> dict:
        row = self._exige(id_emitente)
        try:
            conteudo = base64.b64decode((up.ARQUIVO_B64 or "").split(",")[-1], validate=True)
        except (binascii.Error, ValueError):
            _erro("Arquivo inválido.")
        if not conteudo:
            _erro("Selecione o arquivo .pfx.")
        if len(conteudo) > _PFX_MAX:
            _erro("Arquivo grande demais para um certificado A1.")
        try:
            c = certificado.ler_pfx(conteudo, up.SENHA or "")
            certificado.confere_cnpj(c, row.CNPJ)
        except certificado.CertificadoErro as ex:
            _erro(str(ex))
        if c.vencido:
            _erro(f"Este certificado venceu em {c.validade:%d/%m/%Y}.")

        certificado.PASTA_CERTS.mkdir(parents=True, exist_ok=True)
        nome = f"emitente_{id_emitente}.pfx"
        destino = certificado.PASTA_CERTS / nome
        temporario = destino.with_suffix(".tmp")
        temporario.write_bytes(conteudo)
        try:
            os.chmod(temporario, 0o600)
        except OSError:
            pass
        os.replace(temporario, destino)
        self._repo.definir_certificado(id_emitente, nome, cifrar(up.SENHA or ""))
        return self.certificado(id_emitente, recarregar=True)

    def remover_certificado(self, id_emitente: int) -> dict:
        row = self._exige(id_emitente)
        self._apagar_arquivo(row)
        self._repo.definir_certificado(id_emitente, None, None)
        return self.certificado(id_emitente, recarregar=True)

    @staticmethod
    def _apagar_arquivo(row) -> None:
        if certificado.proprio(row):
            try:
                (certificado.PASTA_CERTS / row.CERT_ARQUIVO).unlink()
            except OSError:
                pass
