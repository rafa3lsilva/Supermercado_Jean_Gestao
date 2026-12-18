"""Motor unificado e puro para Notas de Perda, Conversão 2 Colunas e Unificação de Contagens."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_DOWN
import io
import re
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

import pandas as pd

import rendimento_engine as reng

MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB
UNIDADES_PESO = ("KG", "KILO", "PESO", "G", "GR")


def ler_planilha_flexivel(
    file_bytes: bytes,
    filename: str = "planilha.xlsx",
    header: int | None = 0,
) -> pd.DataFrame:
    """Lê arquivos .xlsx (openpyxl) ou .xls (xlrd) com validação de tamanho."""
    if not file_bytes:
        raise ValueError("O arquivo enviado está vazio.")
    if len(file_bytes) > MAX_UPLOAD_BYTES:
        raise ValueError("O arquivo excede o limite máximo de 25 MB.")

    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else "xlsx"
    engine = "xlrd" if ext == "xls" else "openpyxl"
    try:
        return pd.read_excel(io.BytesIO(file_bytes), dtype=object, header=header, engine=engine)
    except Exception as exc:
        raise ValueError(f"Não foi possível ler '{filename}': {exc}") from exc


def localizar_coluna(colunas: list[Any], termos: list[str], padrao: int = 0) -> int:
    """Localiza o índice da primeira coluna cujo nome contenha um dos termos."""
    if not colunas:
        return 0
    nomes = [str(c).strip().lower() for c in colunas]
    for termo in termos:
        for idx, nome in enumerate(nomes):
            if termo in nome:
                return idx
    return min(padrao, len(colunas) - 1)


def parse_codigo_seguro(valor: Any) -> str | None:
    """
    Converte códigos numéricos ou EANs longos para string inteira sem passar por float64.
    Preserva zeros à esquerda quando fornecido como string puramente numérica.
    """
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return None
    if isinstance(valor, bool):
        return None
    if isinstance(valor, int):
        return str(valor)

    texto = str(valor).strip()
    if not texto or texto.lower() in ("nan", "none", "null"):
        return None

    # Preserva zeros à esquerda para strings puras de dígitos (ex: EAN '0789123...')
    if re.fullmatch(r"\d+", texto):
        return texto

    # Trata números vindos do Excel como '12345.0'
    texto_norm = texto.replace(",", ".")
    try:
        dec = Decimal(texto_norm)
    except InvalidOperation:
        return None

    if not dec.is_finite():
        return None
    if dec != dec.to_integral_value():
        return None
    if dec <= 0:
        return None
    return str(int(dec))


def parse_decimal_br(valor: Any) -> Decimal | None:
    """Converte strings numéricas nos formatos BR ('1.234,56', 'R$ 3,60') ou US ('1234.56') para Decimal."""
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return None
    if isinstance(valor, bool):
        return None
    if isinstance(valor, Decimal):
        return valor if valor.is_finite() else None
    if isinstance(valor, int):
        return Decimal(valor)
    if isinstance(valor, float):
        dec = Decimal(str(valor))
        return dec if dec.is_finite() else None

    texto = str(valor).strip()
    if not texto or texto.lower() in ("nan", "none", "null"):
        return None

    texto = texto.replace("R$", "").replace(" ", "").strip()
    if "," in texto and "." in texto:
        # Decide qual é o separador decimal pelo último símbolo presente
        if texto.rfind(",") > texto.rfind("."):
            texto = texto.replace(".", "").replace(",", ".")
        else:
            texto = texto.replace(",", "")
    elif "," in texto:
        texto = texto.replace(",", ".")

    try:
        dec = Decimal(texto)
    except InvalidOperation:
        return None
    return dec if dec.is_finite() else None


def formatar_quantidade_decimal(valor: Decimal | float | int) -> str:
    """Remove '.0' de inteiros e mantém até 3 casas decimais sem zeros supérfluos."""
    dec = valor if isinstance(valor, Decimal) else Decimal(str(valor))
    if dec == dec.to_integral_value():
        return str(int(dec))
    q = dec.quantize(Decimal("0.001"), rounding=ROUND_DOWN)
    s = format(q, "f").rstrip("0").rstrip(".")
    return s or "0"


def eh_unidade_peso(unidade: str) -> bool:
    un = (unidade or "").strip().upper()
    return any(termo in un for termo in UNIDADES_PESO)


def preparar_dados_perda(
    df: pd.DataFrame,
    col_codigo: str,
    col_qtd: str,
    col_custo: str,
    col_unidade: str,
    col_desc: str | None = None,
    aceitar_negativos: bool = False,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Normaliza a planilha bruta preservando códigos longos e números decimais precisos."""
    registros: list[dict[str, Any]] = []
    ignorados = 0
    negativos_detectados = 0
    negativos_convertidos = 0

    for _, row in df.iterrows():
        cod = parse_codigo_seguro(row.get(col_codigo))
        qtd = parse_decimal_br(row.get(col_qtd))
        custo = parse_decimal_br(row.get(col_custo))
        raw_unid = row.get(col_unidade)
        unid = str(raw_unid).strip().upper() if raw_unid is not None and not pd.isna(raw_unid) else "UN"
        desc = ""
        if col_desc and col_desc in df.columns:
            raw_d = row.get(col_desc)
            desc = str(raw_d).strip() if raw_d is not None and not pd.isna(raw_d) else ""

        if cod is None or qtd is None or custo is None or custo <= 0:
            ignorados += 1
            continue

        if qtd < 0:
            negativos_detectados += 1
            if aceitar_negativos:
                qtd = abs(qtd)
                negativos_convertidos += 1
            else:
                ignorados += 1
                continue
        elif qtd == 0:
            ignorados += 1
            continue

        valor_disp = (qtd * custo).quantize(Decimal("0.01"))
        registros.append(
            {
                "codigo": cod,
                "descricao": desc,
                "unidade": unid or "UN",
                "quantidade_disponivel": qtd,
                "custo": custo,
                "valor_disponivel": valor_disp,
            }
        )

    out_cols = [
        "codigo",
        "descricao",
        "unidade",
        "quantidade_disponivel",
        "custo",
        "valor_disponivel",
    ]
    out_df = pd.DataFrame(registros, columns=out_cols)
    valor_total = sum((r["valor_disponivel"] for r in registros), Decimal("0.00"))
    stats = {
        "total_linhas": int(len(df)),
        "validos": int(len(registros)),
        "ignorados": int(ignorados),
        "negativos_detectados": int(negativos_detectados),
        "negativos_convertidos": int(negativos_convertidos),
        "valor_total_disponivel": float(valor_total),
    }
    return out_df, stats


def preparar_dados_da_caixaria(rend_state: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Converte as perdas registradas na Caixaria (peso > 0) para o formato do Fracionador."""
    cx = rend_state.get("caixaria", {})
    perdas = cx.get("perdas_custos", [])
    registros: list[dict[str, Any]] = []
    sem_custo = 0

    for item in perdas:
        peso, _, _, _ = reng.parse_pesagens(item.get("pesagens_perda", ""))
        custo = float(item.get("custo_kg", 0.0) or 0.0)
        if peso <= 0:
            continue
        if custo <= 0:
            sem_custo += 1
            continue

        qtd_dec = Decimal(str(round(peso, 3)))
        custo_dec = Decimal(str(round(custo, 2)))
        registros.append(
            {
                "codigo": str(int(item["codigo"])),
                "descricao": str(item.get("corte", "")).strip(),
                "unidade": "KG",
                "quantidade_disponivel": qtd_dec,
                "custo": custo_dec,
                "valor_disponivel": (qtd_dec * custo_dec).quantize(Decimal("0.01")),
            }
        )

    out_cols = [
        "codigo",
        "descricao",
        "unidade",
        "quantidade_disponivel",
        "custo",
        "valor_disponivel",
    ]
    out_df = pd.DataFrame(registros, columns=out_cols)
    valor_total = sum((r["valor_disponivel"] for r in registros), Decimal("0.00"))
    stats = {
        "total_linhas": len(perdas),
        "validos": len(registros),
        "ignorados_sem_custo": sem_custo,
        "valor_total_disponivel": float(valor_total),
    }
    return out_df, stats


def preparar_dados_reconciliacao_pa(itens_payload: list[dict[str, Any]] | None) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Converte itens de quebra residual vindos da Reconciliação de Ponta de Agulha para o Fracionador."""
    registros: list[dict[str, Any]] = []
    lista = itens_payload if isinstance(itens_payload, list) else []
    for item in lista:
        cod = parse_codigo_seguro(item.get("codigo"))
        qtd = parse_decimal_br(item.get("quantidade"))
        custo = parse_decimal_br(item.get("custo"))
        if cod is None or qtd is None or custo is None or qtd <= 0 or custo <= 0:
            continue
        unid = str(item.get("unidade", "KG") or "KG").strip().upper()
        desc = str(item.get("descricao", "") or "").strip()
        qtd_dec = qtd.quantize(Decimal("0.001")) if eh_unidade_peso(unid) else qtd
        custo_dec = custo.quantize(Decimal("0.01"))
        registros.append(
            {
                "codigo": cod,
                "descricao": desc,
                "unidade": unid,
                "quantidade_disponivel": qtd_dec,
                "custo": custo_dec,
                "valor_disponivel": (qtd_dec * custo_dec).quantize(Decimal("0.01")),
            }
        )

    out_cols = [
        "codigo",
        "descricao",
        "unidade",
        "quantidade_disponivel",
        "custo",
        "valor_disponivel",
    ]
    out_df = pd.DataFrame(registros, columns=out_cols)
    valor_total = sum((r["valor_disponivel"] for r in registros), Decimal("0.00"))
    stats = {
        "total_linhas": len(lista),
        "validos": len(registros),
        "valor_total_disponivel": float(valor_total),
    }
    return out_df, stats


def fracionar_notas_perda(
    dados: pd.DataFrame,
    valor_nota: float | Decimal,
    max_itens_por_nota: int | None = None,
) -> list[pd.DataFrame]:
    """
    Fraciona itens em notas com valor próximo a `valor_nota` usando aritmética exata Decimal (ROUND_DOWN),
    sem estourar o teto alvo por arredondamento e respeitando limite opcional de itens por nota.
    """
    alvo = valor_nota if isinstance(valor_nota, Decimal) else Decimal(str(valor_nota))
    if alvo <= 0:
        raise ValueError("O valor alvo da nota deve ser maior que zero.")
    if dados.empty:
        raise ValueError("Não há itens válidos para fracionar.")

    limite_itens = int(max_itens_por_nota) if max_itens_por_nota and int(max_itens_por_nota) > 0 else None

    notas: list[pd.DataFrame] = []
    itens_atuais: list[dict[str, Any]] = []
    total_atual = Decimal("0.00")

    def _fechar_nota() -> None:
        nonlocal itens_atuais, total_atual
        if itens_atuais:
            notas.append(pd.DataFrame(itens_atuais))
            itens_atuais = []
            total_atual = Decimal("0.00")

    for row in dados.itertuples(index=False):
        custo = row.custo if isinstance(row.custo, Decimal) else Decimal(str(row.custo))
        restante = (
            row.quantidade_disponivel
            if isinstance(row.quantidade_disponivel, Decimal)
            else Decimal(str(row.quantidade_disponivel))
        )
        eh_peso = eh_unidade_peso(row.unidade)
        passo_min = Decimal("0.001") if eh_peso else Decimal("1")

        while restante >= passo_min:
            if limite_itens is not None and len(itens_atuais) >= limite_itens:
                _fechar_nota()

            espaco = alvo - total_atual
            if espaco <= Decimal("0.00"):
                _fechar_nota()
                continue

            if eh_peso:
                qtd_caber = (espaco / custo).quantize(Decimal("0.001"), rounding=ROUND_DOWN)
                quantidade = min(restante, qtd_caber)
            else:
                qtd_int = int(espaco // custo)
                quantidade = min(restante, Decimal(qtd_int))

            if quantidade <= 0:
                if itens_atuais:
                    _fechar_nota()
                    continue
                # Item unitário mais caro que o próprio valor alvo vai sozinho em uma nota mínima
                quantidade = min(restante, passo_min)

            total_item = (quantidade * custo).quantize(Decimal("0.01"))
            itens_atuais.append(
                {
                    "codigo": str(row.codigo),
                    "descricao": getattr(row, "descricao", ""),
                    "unidade": str(row.unidade),
                    "quantidade": quantidade,
                    "custo": custo,
                    "total": total_item,
                }
            )
            restante = restante - quantidade
            if eh_peso:
                restante = restante.quantize(Decimal("0.001"))
            total_atual += total_item

            if total_atual >= alvo - Decimal("0.01") or (
                limite_itens is not None and len(itens_atuais) >= limite_itens
            ):
                _fechar_nota()

    _fechar_nota()
    return notas


def gerar_nota_unica(dados: pd.DataFrame) -> list[pd.DataFrame]:
    """Empacota todos os itens válidos em uma única nota."""
    if dados.empty:
        raise ValueError("Não há itens válidos para gerar a nota.")
    nota = pd.DataFrame(
        [
            {
                "codigo": str(r.codigo),
                "descricao": getattr(r, "descricao", ""),
                "unidade": str(r.unidade),
                "quantidade": r.quantidade_disponivel,
                "custo": r.custo,
                "total": r.valor_disponivel,
            }
            for r in dados.itertuples(index=False)
        ]
    )
    return [nota]


def gerar_txt_nota(nota_df: pd.DataFrame) -> bytes:
    """Gera o conteúdo .txt padronizado para ERP (CODIGO;QUANTIDADE)."""
    linhas = [
        f"{row.codigo};{formatar_quantidade_decimal(row.quantidade)}"
        for row in nota_df.itertuples(index=False)
    ]
    return ("\n".join(linhas) + "\n").encode("utf-8")


def gerar_resumo_notas(
    notas: list[pd.DataFrame],
    valor_nota: float,
    tolerancia_pct: float,
    status_map: dict[str, dict[str, Any]] | None = None,
) -> pd.DataFrame:
    """Gera tabela de conferência e checklist (Feito / Pendente) para cada nota gerada."""
    alvo = max(float(valor_nota), 0.01)
    tol = float(tolerancia_pct) / 100.0 if tolerancia_pct > 1 else float(tolerancia_pct)
    s_map = status_map if isinstance(status_map, dict) else {}
    linhas = []
    for idx, nota in enumerate(notas, start=1):
        nome = f"Nota_Perca_{idx:03d}.txt"
        st_info = s_map.get(nome, {}) if isinstance(s_map.get(nome), dict) else {}
        total = float(sum(float(x) for x in nota["total"]))
        dif = abs(total - alvo) / alvo
        linhas.append(
            {
                "Feito": bool(st_info.get("feito", False)),
                "Arquivo": nome,
                "Itens": int(len(nota)),
                "Valor": round(total, 2),
                "Diferença (%)": round(dif * 100.0, 2),
                "Dentro da tolerância": dif <= tol,
                "Concluído em": str(st_info.get("concluido_em", "") or ""),
                "Observação": str(st_info.get("obs", "") or ""),
            }
        )
    return pd.DataFrame(linhas)


def extrair_status_notas_do_historico(
    payload: dict[str, Any] | None = None,
    resumo_list: list[dict[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Reconstrói o mapa de status {Arquivo: {feito, concluido_em, obs}} de forma retrocompatível."""
    resultado: dict[str, dict[str, Any]] = {}
    if isinstance(resumo_list, list):
        for r in resumo_list:
            if not isinstance(r, dict):
                continue
            arq = str(r.get("Arquivo", "") or "").strip()
            if not arq:
                continue
            resultado[arq] = {
                "feito": bool(r.get("Feito", False)),
                "concluido_em": str(r.get("Concluído em", "") or ""),
                "obs": str(r.get("Observação", "") or ""),
            }

    if isinstance(payload, dict) and isinstance(payload.get("status_notas"), dict):
        for arq, info in payload["status_notas"].items():
            if not isinstance(info, dict):
                continue
            resultado[str(arq)] = {
                "feito": bool(info.get("feito", False)),
                "concluido_em": str(info.get("concluido_em", "") or ""),
                "obs": str(info.get("obs", "") or ""),
            }
    return resultado


def calcular_progresso_lote_perda(
    resumo_ou_df: list[dict[str, Any]] | pd.DataFrame,
    status_map: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Calcula métricas de andamento (qtd feitas/pendentes e R$ lançado/pendente) de um lote."""
    registros = (
        resumo_ou_df.to_dict(orient="records")
        if isinstance(resumo_ou_df, pd.DataFrame)
        else (resumo_ou_df if isinstance(resumo_ou_df, list) else [])
    )
    s_map = status_map if isinstance(status_map, dict) else {}

    total_arqs = len(registros)
    feitos_qtd = 0
    valor_total = 0.0
    valor_feito = 0.0

    for idx, r in enumerate(registros, start=1):
        if not isinstance(r, dict):
            continue
        arq = str(r.get("Arquivo", f"Nota_Perca_{idx:03d}.txt") or f"Nota_Perca_{idx:03d}.txt")
        val = float(r.get("Valor", 0.0) or 0.0)
        if arq in s_map and isinstance(s_map[arq], dict):
            feito = bool(s_map[arq].get("feito", False))
        else:
            feito = bool(r.get("Feito", False))
        valor_total += val
        if feito:
            feitos_qtd += 1
            valor_feito += val

    pendentes_qtd = max(0, total_arqs - feitos_qtd)
    valor_total = round(valor_total, 2)
    valor_feito = round(valor_feito, 2)
    valor_pendente = round(max(0.0, valor_total - valor_feito), 2)
    progresso_pct = (feitos_qtd / total_arqs) if total_arqs > 0 else 0.0

    return {
        "total_arquivos": total_arqs,
        "feitos_qtd": feitos_qtd,
        "pendentes_qtd": pendentes_qtd,
        "progresso_pct": progresso_pct,
        "valor_total": valor_total,
        "valor_feito": valor_feito,
        "valor_pendente": valor_pendente,
        "concluido_total": (total_arqs > 0 and pendentes_qtd == 0),
    }


def gerar_zip_notas_perda(
    notas: list[pd.DataFrame],
    valor_nota: float,
    tolerancia_pct: float,
    incluir_conferencia_xlsx: bool = True,
    status_map: dict[str, dict[str, Any]] | None = None,
    somente_pendentes: bool = False,
) -> bytes:
    """
    Empacota os arquivos .txt, Resumo.csv e Conferencia_Detalhada.xlsx em um .zip.
    Quando `somente_pendentes=True`, inclui apenas notas ainda não marcadas como feitas,
    preservando rigorosamente a numeração original `Nota_Perca_XXX.txt`.
    """
    memoria = io.BytesIO()
    s_map = status_map if isinstance(status_map, dict) else {}
    resumo_full_df = gerar_resumo_notas(notas, valor_nota, tolerancia_pct, status_map=s_map)

    if somente_pendentes:
        resumo_df = resumo_full_df[~resumo_full_df["Feito"]].copy()
        if resumo_df.empty:
            raise ValueError("Todas as notas deste lote já estão marcadas como concluídas.")
    else:
        resumo_df = resumo_full_df

    resumo_linhas = ["arquivo;status;quantidade_itens;valor_total;diferenca_percentual;dentro_tolerancia;concluido_em;observacao"]
    for _, row in resumo_df.iterrows():
        dentro = "SIM" if row["Dentro da tolerância"] else "NAO"
        status_txt = "FEITO" if row["Feito"] else "PENDENTE"
        obs_limpa = str(row.get("Observação", "") or "").replace(";", ",").replace("\n", " ")
        conc_txt = str(row.get("Concluído em", "") or "").replace(";", ",")
        resumo_linhas.append(
            f"{row['Arquivo']};{status_txt};{row['Itens']};{row['Valor']:.2f};{row['Diferença (%)']:.2f}%;{dentro};{conc_txt};{obs_limpa}"
        )

    detalhes_rows: list[dict[str, Any]] = []
    with ZipFile(memoria, "w", ZIP_DEFLATED) as pacote:
        for idx, nota in enumerate(notas, start=1):
            nome = f"Nota_Perca_{idx:03d}.txt"
            st_info = s_map.get(nome, {}) if isinstance(s_map.get(nome), dict) else {}
            esta_feito = bool(st_info.get("feito", False))
            if somente_pendentes and esta_feito:
                continue
            pacote.writestr(nome, gerar_txt_nota(nota))
            if incluir_conferencia_xlsx:
                for item in nota.itertuples(index=False):
                    detalhes_rows.append(
                        {
                            "Arquivo": nome,
                            "Status": "FEITO" if esta_feito else "PENDENTE",
                            "Código": str(item.codigo),
                            "Descrição": getattr(item, "descricao", ""),
                            "Unidade": str(item.unidade),
                            "Quantidade": float(item.quantidade),
                            "Custo Unit. (R$)": float(item.custo),
                            "Total (R$)": float(item.total),
                        }
                    )

        pacote.writestr("Resumo.csv", ("\n".join(resumo_linhas) + "\n").encode("utf-8"))

        if incluir_conferencia_xlsx and detalhes_rows:
            buf_xlsx = io.BytesIO()
            with pd.ExcelWriter(buf_xlsx, engine="openpyxl") as writer:
                resumo_df.to_excel(writer, sheet_name="Resumo", index=False)
                pd.DataFrame(detalhes_rows).to_excel(writer, sheet_name="Itens_Detalhados", index=False)
            pacote.writestr("Conferencia_Detalhada.xlsx", buf_xlsx.getvalue())

    memoria.seek(0)
    return memoria.getvalue()


def extrair_filtro_checklist_do_historico(payload: dict[str, Any] | None = None) -> str:
    """Retorna o filtro de checklist salvo ('todas', 'pendentes' ou 'concluidas'), com fallback seguro."""
    if isinstance(payload, dict):
        val = str(payload.get("filtro_checklist", "") or "").strip().lower()
        if val in ("todas", "pendentes", "concluidas"):
            return val
    return "todas"


def serializar_notas_para_historico(
    notas: list[pd.DataFrame],
    status_map: dict[str, dict[str, Any]] | None = None,
    filtro_checklist: str = "todas",
) -> dict[str, Any]:
    """Serializa lista de notas, checklist (status_notas) e filtro ativo para armazenamento em JSON no banco."""
    filtro_norm = filtro_checklist if filtro_checklist in ("todas", "pendentes", "concluidas") else "todas"
    return {
        "notas": [
            [
                {
                    "codigo": str(r.codigo),
                    "descricao": str(getattr(r, "descricao", "")),
                    "unidade": str(r.unidade),
                    "quantidade": str(r.quantidade),
                    "custo": str(r.custo),
                    "total": str(r.total),
                }
                for r in nota.itertuples(index=False)
            ]
            for nota in notas
        ],
        "status_notas": status_map if isinstance(status_map, dict) else {},
        "filtro_checklist": filtro_norm,
    }


def reconstruir_notas_do_historico(payload: dict[str, Any]) -> list[pd.DataFrame]:
    """Reconstrói a lista de DataFrames a partir de um payload salvo em histórico."""
    notas: list[pd.DataFrame] = []
    for bloco in payload.get("notas", []):
        rows = []
        for item in bloco:
            rows.append(
                {
                    "codigo": str(item["codigo"]),
                    "descricao": str(item.get("descricao", "")),
                    "unidade": str(item.get("unidade", "UN")),
                    "quantidade": Decimal(str(item["quantidade"])),
                    "custo": Decimal(str(item["custo"])),
                    "total": Decimal(str(item["total"])),
                }
            )
        if rows:
            notas.append(pd.DataFrame(rows))
    return notas


def converter_planilha_duas_colunas(file_bytes: bytes, filename: str = "Nota_Perca.xlsx") -> tuple[bytes, pd.DataFrame]:
    """
    Evolução do conversor rápido 2 colunas (nota_perca.py):
    Lê planilha sem cabeçalho (Código, Quantidade), valida via Decimal e gera .txt.
    """
    df = ler_planilha_flexivel(file_bytes, filename=filename, header=None)
    if df.empty or df.shape[1] != 2:
        raise ValueError(
            f"A planilha deve ter exatamente 2 colunas (Código e Quantidade); encontradas {df.shape[1]}."
        )

    linhas_txt: list[str] = []
    preview_rows: list[dict[str, str]] = []
    for indice, (raw_cod, raw_qtd) in enumerate(df.itertuples(index=False), start=1):
        cod = parse_codigo_seguro(raw_cod)
        if cod is None:
            raise ValueError(f"Erro na linha {indice}: código inválido ou vazio ({raw_cod!r}).")
        qtd = parse_decimal_br(raw_qtd)
        if qtd is None or qtd <= 0:
            raise ValueError(f"Erro na linha {indice}: quantidade inválida ({raw_qtd!r}).")
        qtd_str = formatar_quantidade_decimal(qtd)
        linhas_txt.append(f"{cod};{qtd_str}")
        preview_rows.append({"Linha": str(indice), "Código": cod, "Quantidade": qtd_str, "Saída (.txt)": f"{cod};{qtd_str}"})

    txt_bytes = ("\n".join(linhas_txt) + "\n").encode("utf-8")
    return txt_bytes, pd.DataFrame(preview_rows)


def unificar_planilhas_contagem(
    arquivos: list[tuple[str, bytes]],
    incluir_origem: bool = True,
) -> tuple[pd.DataFrame, list[dict[str, Any]], bytes]:
    """
    Evolução do unificador de inventário (main.py):
    Lê múltiplos arquivos .xls / .xlsx, concatena em um DataFrame único e gera .xlsx.
    """
    if not arquivos:
        raise ValueError("Envie ao menos uma planilha (.xls ou .xlsx) para unificar.")

    dfs: list[pd.DataFrame] = []
    relatorio: list[dict[str, Any]] = []

    for nome, conteudo in arquivos:
        try:
            df = ler_planilha_flexivel(conteudo, filename=nome, header=0)
            if df.empty:
                relatorio.append({"Arquivo": nome, "Status": "Vazio", "Linhas": 0})
                continue
            if incluir_origem:
                df = df.copy()
                df["Arquivo_Origem"] = nome
            dfs.append(df)
            relatorio.append({"Arquivo": nome, "Status": "OK", "Linhas": int(len(df))})
        except Exception as exc:
            relatorio.append({"Arquivo": nome, "Status": f"Erro: {exc}", "Linhas": 0})

    if not dfs:
        raise ValueError("Nenhuma planilha válida pôde ser lida para unificação.")

    df_final = pd.concat(dfs, ignore_index=True)
    out = io.BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        df_final.to_excel(writer, sheet_name="Contagem_Unificada", index=False)
    return df_final, relatorio, out.getvalue()
