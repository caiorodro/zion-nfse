"""Validação de CPF/CNPJ (dígitos verificadores)."""


def so_digitos(valor) -> str:
    return "".join(c for c in str(valor or "") if c.isdigit())


def cnpj_valido(cnpj: str) -> bool:
    cnpj = so_digitos(cnpj)
    if len(cnpj) != 14 or cnpj == cnpj[0] * 14:
        return False

    def dv(base: str, pesos: list) -> str:
        resto = sum(int(d) * p for d, p in zip(base, pesos)) % 11
        return "0" if resto < 2 else str(11 - resto)

    p1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    d1 = dv(cnpj[:12], p1)
    d2 = dv(cnpj[:12] + d1, [6] + p1)
    return cnpj[12:] == d1 + d2


def cpf_valido(cpf: str) -> bool:
    cpf = so_digitos(cpf)
    if len(cpf) != 11 or cpf == cpf[0] * 11:
        return False

    for tamanho in (9, 10):
        soma = sum(int(cpf[i]) * (tamanho + 1 - i) for i in range(tamanho))
        d = (soma * 10) % 11 % 10
        if d != int(cpf[tamanho]):
            return False
    return True


def documento_valido(doc: str) -> bool:
    doc = so_digitos(doc)
    if len(doc) == 14:
        return cnpj_valido(doc)
    if len(doc) == 11:
        return cpf_valido(doc)
    return False


def formatar_documento(doc: str) -> str:
    d = so_digitos(doc)
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    if len(d) == 11:
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    return d
