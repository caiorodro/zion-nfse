"""Helpers de apoio às views, portados do backend Zion PDV Nativo (base/qBase.py),
mantendo só o que é usado neste serviço.
"""

import datetime
from decimal import Decimal


class qBase:
    def toRoute(self, message, status: int):
        return {"message": message}, status

    def toFloat(self, valor, padrao: float = 0.0) -> float:
        if valor is None:
            return padrao
        if isinstance(valor, Decimal):
            return float(valor)
        try:
            return float(str(valor).replace(",", "."))
        except (TypeError, ValueError):
            return padrao

    def toInt(self, valor, padrao: int = 0) -> int:
        try:
            return int(valor)
        except (TypeError, ValueError):
            return padrao

    def onlyNumbers(self, _str) -> str:
        digitos = "0123456789"
        return "".join(c for c in str(_str or "") if c in digitos)

    def onlyNumbersDot(self, _str) -> str:
        permitidos = "0123456789,."
        return "".join(c for c in str(_str or "") if c in permitidos)

    def maxString(self, str1: str, tamanho: int) -> str:
        str1 = str1 or ""
        return str1[:tamanho] if len(str1) > tamanho else str1

    def upper(self, str1) -> str:
        return (str1 or "").strip().upper()

    def TrataDataHora(self, dt1=None) -> str:
        if dt1 is None:
            dt1 = datetime.datetime.now()
        return dt1.strftime("%d-%m-%Y %H:%M")

    def rowsToDict(self, lista) -> list:
        """Converte objetos com `__dict__` (dataclasses/map*) numa lista de dicts."""
        return [item.__dict__ if hasattr(item, "__dict__") else item for item in lista]
