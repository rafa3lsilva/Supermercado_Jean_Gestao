import copy
import sqlite3
import json
import re
import io
from datetime import datetime, timedelta, timezone
import pandas as pd
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
import streamlit as st
import data_manager

DB_FILE = "database.db"
BRT = timezone(timedelta(hours=-3))


def agora_br() -> datetime:
    """Retorna data/hora atual no fuso de Brasília (UTC-3), independente do servidor Cloud."""
    return datetime.now(BRT)


def get_connection():
    return data_manager.get_connection()


def parse_pesagens(texto) -> tuple[float, int, list[float], str]:
    """
    Converte uma string de pesagens (ex: '=12.67+6.305+10,95' ou '12,67 6,305 10,95')
    em: (soma_total, qtd_pesagens, lista_de_pesos, string_normalizada).
    """
    if texto is None:
        return 0.0, 0, [], ""
    if isinstance(texto, (int, float)):
        val = float(texto)
        if val == 0:
            return 0.0, 0, [], ""
        return round(val, 3), 1, [round(val, 3)], f"{val:.3f}".rstrip("0").rstrip(".")

    s = str(texto).strip()
    if not s:
        return 0.0, 0, [], ""

    if s.startswith("="):
        s = s[1:].strip()

    # Substitui vírgula decimal por ponto quando estiver entre dígitos (ex: 12,67 -> 12.67)
    s_clean = re.sub(r"(\d),(\d)", r"\1.\2", s)
    # Suporta digitação rápida de decimais sem o zero à esquerda (ex: ,874 ou .874 -> 0.874)
    s_clean = re.sub(r"(?<!\d)[,.](\d)", r"0.\1", s_clean)
    # Divide por +, espaço, ponto-e-vírgula, barra ou quebra de linha
    tokens = re.split(r"[+\s;/\n\r\t]+", s_clean)
    pesos = []
    for tok in tokens:
        tok = tok.strip()
        if not tok:
            continue
        try:
            v = float(tok)
            if v > 0:
                pesos.append(round(v, 3))
        except ValueError:
            pass

    total = round(sum(pesos), 3)
    norm_str = " + ".join(f"{p:g}" for p in pesos)
    return total, len(pesos), pesos, norm_str


def tem_token_invalido_pesagem(texto) -> bool:
    """Retorna True se o usuário digitou algo no campo de peso que não é um número válido (> 0)."""
    if texto is None:
        return False
    s = str(texto).strip()
    if not s:
        return False
    if s.startswith("="):
        s = s[1:].strip()
    s_clean = re.sub(r"(\d),(\d)", r"\1.\2", s)
    s_clean = re.sub(r"(?<!\d)[,.](\d)", r"0.\1", s_clean)
    tokens = [t.strip() for t in re.split(r"[+\s;/\n\r\t]+", s_clean) if t.strip()]
    if not tokens:
        return True
    for tok in tokens:
        try:
            v = float(tok)
            if v <= 0:
                return True
        except ValueError:
            return True
    return False


def append_pesagem(texto_atual: str, novo_peso) -> str:
    """Adiciona uma ou mais novas pesagens (float ou string) à string existente."""
    _, _, pesos_atuais, _ = parse_pesagens(texto_atual)
    _, _, novos_pesos, _ = parse_pesagens(novo_peso)
    pesos_atuais.extend(novos_pesos)
    return " + ".join(f"{p:g}" for p in pesos_atuais)


def remover_ultima_pesagem(texto_atual: str, qtd_tokens: int = 1) -> tuple[str, list[float]]:
    """Remove os últimos `qtd_tokens` pesos registrados em uma string de pesagens."""
    if qtd_tokens <= 0:
        _, _, pesos, norm = parse_pesagens(texto_atual)
        return norm, []
    _, _, pesos, _ = parse_pesagens(texto_atual)
    if not pesos:
        return "", []
    removidos = pesos[-qtd_tokens:]
    restantes = pesos[:-qtd_tokens] if qtd_tokens < len(pesos) else []
    nova_str = " + ".join(f"{p:g}" for p in restantes)
    return nova_str, removidos


def zerar_todos_os_pesos(state: dict) -> dict:
    """
    Zera todas as pesagens, pesos de entrada e perdas de todas as abas para iniciar
    um novo fechamento do zero, preservando os cortes cadastrados e os Preços de Venda (R$ VENDA).
    """
    for chave_p, peca in state.get("desossas", {}).items():
        peca["peso_peca_str"] = ""
        peca["perda_apontada_str"] = ""
        peca["notas"] = ""
        if chave_p in PA_CHAVES or "nfs_ciclo" in peca:
            peca["nfs_ciclo"] = []
            peca["saldo_camara_intacto_kg"] = 0.0
            peca["lote_status"] = "fechado"
        for c in peca.get("cortes", []):
            c["pesagens"] = ""

    for _, ext in state.get("bovino_extras_traseiro", {}).items():
        ext["pesagens"] = ""
        ext["peso"] = 0.0

    for _, rec in state.get("receitas", {}).items():
        rec["rendimento_str"] = ""
        for ing in rec.get("ingredientes", []):
            ing["pesagens"] = ""

    cx = state.get("caixaria", {})
    for p in cx.get("perdas_custos", []):
        p["pesagens_perda"] = ""
    for s in cx.get("saidas", []):
        s["pesagens_saida"] = ""
    for e in cx.get("entradas", []):
        e["pesagens_entrada"] = ""

    for a in state.get("anotacoes", []):
        a["pesagens"] = ""

    save_state(state)
    return state


# ==============================================================================
# ESTADO INICIAL EXTRAÍDO FIELMENTE DE RENDIMENTO_ATUAL.xlsm
# ==============================================================================

PA_CHAVES = ("PONTA_AGULHA", "PA_MASTERBOI")

DEFAULT_PRE_RENDIMENTO_PADRAO = {
    "PONTA_AGULHA": {
        "modo_calibragem": "auto",
        "janela_historico": 5,
        "indices_pct": {
            "3366": 0.852836,
            "6030": 0.047164,
            "6032": 0.000000,
            "perda_apontada": 0.074687,
            "perda_verificada": 0.025313,
            "quebra_total": 0.100000,
        },
    },
    "PA_MASTERBOI": {
        "modo_calibragem": "auto",
        "janela_historico": 5,
        "indices_pct": {
            "3366": 0.794950,
            "6030": 0.087794,
            "6032": 0.007668,
            "perda_apontada": 0.081479,
            "perda_verificada": 0.028108,
            "quebra_total": 0.109588,
        },
    },
}


def normalizar_indices_pre_rendimento(indices: dict | None, fallback_chave: str = "PA_MASTERBOI") -> dict[str, float]:
    """
    Garante que os 5 percentuais (3366, 6030, 6032, perda_apontada e perda_verificada)
    sejam >= 0 e somem 1.0, mantendo quebra_total = perda_apontada + perda_verificada.
    Retrocompatível com dicionários legados que informam apenas quebra_total.
    """
    base = DEFAULT_PRE_RENDIMENTO_PADRAO.get(fallback_chave, DEFAULT_PRE_RENDIMENTO_PADRAO["PA_MASTERBOI"])["indices_pct"]
    src = indices if isinstance(indices, dict) else base

    p_3366 = max(0.0, float(src.get("3366", 0.0) or 0.0))
    p_6030 = max(0.0, float(src.get("6030", 0.0) or 0.0))
    p_6032 = max(0.0, float(src.get("6032", 0.0) or 0.0))

    tem_split = ("perda_apontada" in src) or ("perda_verificada" in src)
    if tem_split:
        p_ap = max(0.0, float(src.get("perda_apontada", 0.0) or 0.0))
        p_ver = max(0.0, float(src.get("perda_verificada", 0.0) or 0.0))
    else:
        q_leg = max(0.0, float(src.get("quebra_total", 0.0) or 0.0))
        q_base = float(base["perda_apontada"]) + float(base["perda_verificada"])
        ratio_ap = (float(base["perda_apontada"]) / q_base) if q_base > 0 else 0.74
        p_ap = q_leg * ratio_ap
        p_ver = max(0.0, q_leg - p_ap)

    bruto = {
        "3366": p_3366,
        "6030": p_6030,
        "6032": p_6032,
        "perda_apontada": p_ap,
        "perda_verificada": p_ver,
    }
    soma = sum(bruto.values())
    if soma <= 0:
        return dict(base)
    norm = {k: round(v / soma, 6) for k, v in bruto.items()}
    norm["quebra_total"] = round(norm["perda_apontada"] + norm["perda_verificada"], 6)
    return norm


def _garantir_perdas_separadas_snapshot(snap: dict, indices_ref: dict) -> None:
    """Migra snapshots legados que só possuem quebra_est_kg para separar Perda Apontada e Verificada."""
    if not isinstance(snap, dict):
        return
    if "perda_apontada_est_kg" in snap and "perda_verificada_est_kg" in snap:
        return
    peso_bruto = float(snap.get("peso_bruto_kg", 0.0) or 0.0)
    quebra_tot = float(snap.get("quebra_est_kg", 0.0) or 0.0)
    q_idx = float(indices_ref.get("perda_apontada", 0.0)) + float(indices_ref.get("perda_verificada", 0.0))
    ratio_ap = (float(indices_ref.get("perda_apontada", 0.0)) / q_idx) if q_idx > 0 else 0.74
    p_ap = round(quebra_tot * ratio_ap, 3)
    p_ver = round(max(0.0, quebra_tot - p_ap), 3)
    snap["perda_apontada_est_kg"] = p_ap
    snap["perda_apontada_est_pct"] = (p_ap / peso_bruto) if peso_bruto > 0 else 0.0
    snap["perda_verificada_est_kg"] = p_ver
    snap["perda_verificada_est_pct"] = (p_ver / peso_bruto) if peso_bruto > 0 else 0.0


def ensure_pre_rendimento_schema(state: dict) -> dict:
    """Garante de forma retrocompatível a estrutura de Pré-Rendimento e Ciclo de NFs da Ponta de Agulha."""
    padroes = state.setdefault("pre_rendimento_padrao", {})
    for chave_pa in PA_CHAVES:
        cfg_def = DEFAULT_PRE_RENDIMENTO_PADRAO[chave_pa]
        cfg = padroes.setdefault(chave_pa, copy.deepcopy(cfg_def))
        if cfg.get("modo_calibragem") not in ("auto", "manual"):
            cfg["modo_calibragem"] = "auto"
        try:
            jan = int(cfg.get("janela_historico", 5))
        except Exception:
            jan = 5
        cfg["janela_historico"] = max(1, min(20, jan))
        cfg["indices_pct"] = normalizar_indices_pre_rendimento(cfg.get("indices_pct"), fallback_chave=chave_pa)

    desossas = state.get("desossas", {})
    for chave_pa in PA_CHAVES:
        peca = desossas.get(chave_pa)
        if not isinstance(peca, dict):
            continue
        nfs = peca.setdefault("nfs_ciclo", [])
        if not isinstance(nfs, list):
            peca["nfs_ciclo"] = []
        idx_ref = padroes[chave_pa]["indices_pct"]
        for nf in peca["nfs_ciclo"]:
            if isinstance(nf, dict) and isinstance(nf.get("snapshot_pre_rendimento"), dict):
                _garantir_perdas_separadas_snapshot(nf["snapshot_pre_rendimento"], idx_ref)
        if peca.get("lote_status") not in ("em_andamento", "fechado"):
            peca["lote_status"] = "em_andamento" if peca["nfs_ciclo"] else "fechado"
        try:
            peca["saldo_camara_intacto_kg"] = max(0.0, float(peca.get("saldo_camara_intacto_kg", 0.0) or 0.0))
        except Exception:
            peca["saldo_camara_intacto_kg"] = 0.0
    return state


def get_default_state() -> dict:
    return ensure_pre_rendimento_schema({
        "desossas": {
            "DIANTEIRO": {
                "titulo": "DIANTEIRO (Boi Casado)",
                "peca_nome": "DIANTEIRO",
                "codigo_peca": 4326,
                "peso_peca_str": "211.1",
                "custo_kg": 24.12,
                "notas": "16774",
                "perda_apontada_str": "6.455 + 9.045 + 0.646 + 12.8",
                "cortes": [
                    {"codigo": 6025, "corte": "PEITO BOVINO", "pesagens": "9.785 + 11.435", "preco_venda": 35.90},
                    {"codigo": 6022, "corte": "LOMBO BOVINO", "pesagens": "8.92 + 17.8", "preco_venda": 35.80},
                    {"codigo": 6029, "corte": "CARRE PAULISTA", "pesagens": "8.175 + 7.275 + 7.294", "preco_venda": 33.90},
                    {"codigo": 3375, "corte": "CUPIM", "pesagens": "2.786", "preco_venda": 48.50},
                    {"codigo": 34654, "corte": "MIOLO ACEM S/OSSO", "pesagens": "2.878 + 6.72", "preco_venda": 38.90},
                    {"codigo": 34656, "corte": "PONTA DO PEITO S/OSSO", "pesagens": "3.54", "preco_venda": 38.90},
                    {"codigo": 6032, "corte": "PICADINHO", "pesagens": "9.05 + 2.362 + 4.84 + 4.412", "preco_venda": 44.50},
                    {"codigo": 6030, "corte": "CARNE MOIDA", "pesagens": "6.16 + 1.3 + 6.82", "preco_venda": 31.50},
                    {"codigo": 6028, "corte": "MAO DE VACA", "pesagens": "6.905 + 13.375", "preco_venda": 33.90},
                    {"codigo": 5670, "corte": "BIFE DE 1", "pesagens": "7.05 + 5.388 + 1.648 + 5.688", "preco_venda": 45.50},
                    {"codigo": 6051, "corte": "OSSADA", "pesagens": "2.982 + 3.792 + 7.53", "preco_venda": 11.80},
                ],
            },
            "TRASEIRO": {
                "titulo": "TRASEIRO (Boi Casado)",
                "peca_nome": "TRASEIRO",
                "codigo_peca": 4327,
                "peso_peca_str": "304.6",
                "custo_kg": 26.43,
                "notas": "16774",
                "perda_apontada_str": "8.595 + 25.36 + 27.62",
                "cortes": [
                    {"codigo": 6032, "corte": "PICADINHO", "pesagens": "5.04 + 6.385", "preco_venda": 44.50},
                    {"codigo": 6030, "corte": "CARNE MOIDA", "pesagens": "6.39 + 3.676 + 10.38", "preco_venda": 31.50},
                    {"codigo": 6028, "corte": "MAO DE VACA", "pesagens": "4.492 + 8.915", "preco_venda": 33.90},
                    {"codigo": 5670, "corte": "BIFE DE 1", "pesagens": "1.982", "preco_venda": 45.50},
                    {"codigo": 6051, "corte": "OSSADA", "pesagens": "10.725 + 9.815", "preco_venda": 11.80},
                    {"codigo": 3376, "corte": "COXAO DURO", "pesagens": "7.756 + 3.09 + 10.11 + 6.875", "preco_venda": 45.50},
                    {"codigo": 4416, "corte": "ALCATRA", "pesagens": "5.08 + 9.89", "preco_venda": 55.50},
                    {"codigo": 3379, "corte": "CONTRA FILE", "pesagens": "3.926 + 6.25 + 11.315 + 5.942", "preco_venda": 56.90},
                    {"codigo": 3381, "corte": "FILE MIGNON", "pesagens": "2.704 + 5.23", "preco_venda": 64.90},
                    {"codigo": 4624, "corte": "PICANHA", "pesagens": "2.688 + 4.674", "preco_venda": 75.90},
                    {"codigo": 3378, "corte": "MAMINHA", "pesagens": "2.19 + 3.75", "preco_venda": 59.90},
                    {"codigo": 2699, "corte": "COXAO MOLE", "pesagens": "13.405 + 12.22", "preco_venda": 49.50},
                    {"codigo": 3373, "corte": "PATINHO", "pesagens": "7.295 + 7.465 + 5.814", "preco_venda": 49.50},
                    {"codigo": 3329, "corte": "LAGARTO", "pesagens": "3.565 + 5.508", "preco_venda": 46.50},
                    {"codigo": 3361, "corte": "FRALDINHA", "pesagens": "3.16 + 5.958", "preco_venda": 47.50},
                    {"codigo": 3944, "corte": "RABADA", "pesagens": "0.97 + 1.866", "preco_venda": 31.90},
                ],
            },
            "PONTA_AGULHA": {
                "titulo": "PONTA DE AGULHA (Boi Casado)",
                "peca_nome": "PA",
                "codigo_peca": 3366,
                "peso_peca_str": "67",
                "custo_kg": 20.98,
                "notas": "16774",
                "perda_apontada_str": "1.15 + 1.482 + 2.372",
                "cortes": [
                    {"codigo": 6032, "corte": "PICADINHO", "pesagens": "", "preco_venda": 44.50},
                    {"codigo": 6030, "corte": "CARNE MOIDA", "pesagens": "0.96 + 1.038 + 1.162", "preco_venda": 31.50},
                    {"codigo": 3366, "corte": "PONTA DE AGULHA", "pesagens": "18.3 + 18.28 + 20.56", "preco_venda": 28.60},
                ],
            },
            "DIANTEIRO_MASTERBOI": {
                "titulo": "DIANTEIRO MASTERBOI",
                "peca_nome": "DIANTEIRO MASTERBOI",
                "codigo_peca": 4326,
                "peso_peca_str": "527.4 + 478",
                "custo_kg": 24.12,
                "notas": "137073, 137766",
                "perda_apontada_str": "13.64 + 2.592 + 7.49 + 11.135 + 8.82 + 5.438 + 4.73 + 3.916 + 9.09 + 11.6 + 0.068 + 9.605 + 5.332 + 3.02 + 5.412 + 0.612 + 6.12 + 2.024 + 1.948 + 0.684",
                "cortes": [
                    {"codigo": 6025, "corte": "PEITO BOVINO", "pesagens": "15.64 + 17.69 + 14.97 + 16.65 + 15.02 + 6.785 + 7.1 + 18.43", "preco_venda": 35.90},
                    {"codigo": 6022, "corte": "LOMBO BOVINO", "pesagens": "15.28 + 16.98 + 19.05 + 15.78 + 15.25 + 9.215 + 14.545 + 13.295 + 15.84", "preco_venda": 35.80},
                    {"codigo": 6029, "corte": "CARRE PAULISTA", "pesagens": "9.965 + 4.698 + 10.015 + 10.53 + 6.505 + 15.97 + 4.426 + 4.828 + 3.93 + 11.62", "preco_venda": 33.90},
                    {"codigo": 3375, "corte": "CUPIM", "pesagens": "5.096 + 6.37 + 6.705 + 10.07 + 9.775 + 10.45", "preco_venda": 48.50},
                    {"codigo": 34654, "corte": "MIOLO ACEM S/OSSO", "pesagens": "4.244", "preco_venda": 38.90},
                    {"codigo": 34656, "corte": "PONTA DO PEITO S/OSSO", "pesagens": "", "preco_venda": 38.90},
                    {"codigo": 6032, "corte": "PICADINHO", "pesagens": "12.67 + 6.305 + 10.95 + 13.75 + 1.142 + 1.426 + 17.41 + 5.444 + 3.434 + 3.692 + 12.415 + 4.322 + 3.878 + 2.856 + 1.034 + 6.445 + 9.19 + 1.762 + 12.125 + 4.244 + 1.362", "preco_venda": 44.50},
                    {"codigo": 6030, "corte": "CARNE MOIDA", "pesagens": "6.47 + 6.41 + 9.055 + 6.05 + 1.53 + 0.57 + 6.995 + 5.446 + 3.384 + 1.822 + 1.314 + 6.605 + 1.984 + 10.815 + 7.065 + 3.78 + 2.852 + 3.154 + 6.825 + 1.83 + 7.635 + 1.26 + 1.06 + 5.246 + 0.86 + 0.882 + 5.978 + 1.684", "preco_venda": 31.50},
                    {"codigo": 6028, "corte": "MAO DE VACA", "pesagens": "11.105 + 11.375 + 24.17 + 10.925 + 5.904 + 4.908 + 5.044 + 5.25 + 11.895", "preco_venda": 33.90},
                    {"codigo": 5670, "corte": "BIFE DE 1", "pesagens": "11.63 + 4.764 + 12.195 + 9.965 + 11.755 + 2.356 + 15.21 + 1.382 + 6.24 + 5.308 + 9.595 + 9.94", "preco_venda": 45.50},
                    {"codigo": 6051, "corte": "OSSADA", "pesagens": "12.215 + 2.396 + 5.922 + 3.302", "preco_venda": 11.80},
                ],
            },
            "PA_MASTERBOI": {
                "titulo": "P. A. MASTERBOI",
                "peca_nome": "PA MASTERBOI",
                "codigo_peca": 3366,
                "peso_peca_str": "211.02 + 231.397 + 348.158 + 406.86",
                "custo_kg": 20.98,
                "notas": "135572, 135879, 137073, 137766",
                "perda_apontada_str": "1.018 + 1.875 + 3.694 + 4.04 + 2.695 + 3.292 + 2.976 + 5.606 + 2.23 + 6.565 + 20.3 + 1.704 + 0.998 + 2.79 + 1.53 + 2.482 + 2.576 + 6.405 + 3.258 + 1.504 + 1.892 + 2.114 + 1.166 + 1.3 + 1.632 + 4.594 + 3.924 + 3.406",
                "cortes": [
                    {"codigo": 6032, "corte": "PICADINHO", "pesagens": "2.63 + 1.21 + 2.298 + 3.044", "preco_venda": 44.50},
                    {"codigo": 6030, "corte": "CARNE MOIDA", "pesagens": "2.584 + 3.18 + 2.082 + 3.098 + 4.164 + 4.356 + 4.284 + 2.236 + 6.66 + 2.092 + 5.238 + 2.902 + 5.026 + 3.426 + 1.34 + 0.824 + 3.686 + 5.746 + 4.596 + 7.425 + 4.09 + 3.538 + 2.778 + 2.164 + 0.712 + 5.3 + 4.376 + 7.225", "preco_venda": 31.50},
                    {"codigo": 3366, "corte": "PONTA DE AGULHA", "pesagens": "22.18 + 11.16 + 14.48 + 24.98 + 20.97 + 12.83 + 22.36 + 11.44 + 10.86 + 17.82 + 21.24 + 11.625 + 24.48 + 10.775 + 25.38 + 20.53 + 1.666 + 11.405 + 19.95 + 19.86 + 20.68 + 9.055 + 21.2 + 24.14 + 10.825 + 27.82 + 20.11 + 13 + 23.48 + 22.72 + 25.02 + 11.33 + 23.55 + 24.33 + 9.9 + 17.2 + 16.1 + 10.06 + 21.87 + 21.01 + 22.91 + 25.6 + 23.61 + 24.12 + 12.265 + 27.21 + 20.53 + 20.34 + 8.685 + 23.25 + 22.27 + 11.72", "preco_venda": 28.60},
                ],
            },
            "SUINO": {
                "titulo": "SUÍNO (Carcaça)",
                "peca_nome": "PORCO",
                "codigo_peca": 5963,
                "peso_peca_str": "1457 + 951.55 + 806.8 + 1475.7",
                "custo_kg": 12.78,
                "notas": "12052, 765879, 766498, 308688",
                "perda_apontada_str": "41.108 + 12.428 + 5.016 + 1.076",
                "cortes": [
                    {"codigo": 5963, "corte": "PERNIL SUINO", "pesagens": "312.405 + 243.69 + 204 + 349.84", "preco_venda": 21.90},
                    {"codigo": 10543, "corte": "BISTECA SUINA", "pesagens": "24.738 + 64.7", "preco_venda": 19.90},
                    {"codigo": 3959, "corte": "PALETA SUINA", "pesagens": "188.235 + 121.36 + 100.9 + 180.219", "preco_venda": 16.90},
                    {"codigo": 3369, "corte": "COSTELA SUINA", "pesagens": "136.936 + 92.45 + 85.185 + 162.112", "preco_venda": 22.90},
                    {"codigo": 3453, "corte": "TOUCINHO", "pesagens": "198.416 + 117.523 + 130.727 + 190.237", "preco_venda": 9.50},
                    {"codigo": 3960, "corte": "COPA LOMBO", "pesagens": "196.878 + 119.892 + 117.238 + 186.414", "preco_venda": 21.90},
                    {"codigo": 6243, "corte": "REJEITO", "pesagens": "75.555 + 47.106 + 38.45 + 81.063", "preco_venda": 12.50},
                    {"codigo": 3504, "corte": "PANCETA", "pesagens": "122.116 + 84.828 + 77.711 + 117.876", "preco_venda": 16.90},
                    {"codigo": 4448, "corte": "COSTELA SALG", "pesagens": "78.285 + 54.1 + 44.95 + 83.507", "preco_venda": 10.90},
                    {"codigo": 29183, "corte": "COSTELA C/TOUCINHO", "pesagens": "", "preco_venda": 18.60},
                    {"codigo": 31611, "corte": "PALETA SUINA PURURUCA", "pesagens": "", "preco_venda": 13.90},
                    {"codigo": 29184, "corte": "PERNIL C/TOUCINHO", "pesagens": "56.605 + 29.464", "preco_venda": 16.50},
                ],
            },
            "CARNEIRO": {
                "titulo": "CARNEIRO",
                "peca_nome": "CARNEIRO",
                "codigo_peca": 6505,
                "peso_peca_str": "25.06",
                "custo_kg": 26.50,
                "notas": "16904",
                "perda_apontada_str": "",
                "cortes": [
                    {"codigo": 6505, "corte": "DIANTEIRO CARNEIRO", "pesagens": "4.306 + 9.44", "preco_venda": 36.00},
                    {"codigo": 6506, "corte": "TRASEIRO CARNEIRO", "pesagens": "3.276 + 7.16", "preco_venda": 38.00},
                ],
            },
        },
        # Pesos e custos extras de cortes traseiros na aba BOVINO (Colunas O e P linhas 18 a 28)
        "bovino_extras_traseiro": {
            "3376": {"pesagens": "615.841", "peso": 615.841, "custo": 35.52},
            "4416": {"pesagens": "470.392", "peso": 470.392, "custo": 45.15},
            "3379": {"pesagens": "170.37", "peso": 170.370, "custo": 46.83},
            "3381": {"pesagens": "", "peso": 0.0, "custo": 0.0},
            "4624": {"pesagens": "63.973", "peso": 63.973, "custo": 63.13},
            "3378": {"pesagens": "85.738", "peso": 85.738, "custo": 47.44},
            "2699": {"pesagens": "438.521", "peso": 438.521, "custo": 38.90},
            "3373": {"pesagens": "359.124", "peso": 359.124, "custo": 38.56},
            "3329": {"pesagens": "654.077", "peso": 654.077, "custo": 36.48},
            "3361": {"pesagens": "75.351", "peso": 75.351, "custo": 39.90},
            "3944": {"pesagens": "10.341", "peso": 10.341, "custo": 25.40},
        },
        # Receitas / Produção Própria
        "receitas": {
            "KIT_FEIJOADA": {
                "codigo": 4457,
                "produto": "KIT FEIJOADA SJ KG",
                "rendimento_str": "18.4 + 12.055",
                "preco_venda": 15.60,
                "ingredientes": [
                    {"codigo": 3686, "ingrediente": "LINGUICA SEARA CALABRESA KG", "pesagens": "", "custo_kg": 0.0},
                    {"codigo": 4448, "ingrediente": "COSTELA SUINA SALGADA KG", "pesagens": "", "custo_kg": 8.10},
                    {"codigo": 6243, "ingrediente": "REJEITO SUINO KG", "pesagens": "", "custo_kg": 9.28},
                    {"codigo": 3453, "ingrediente": "TOUCINHO KG", "pesagens": "8.44", "custo_kg": 6.61},
                    {"codigo": 3504, "ingrediente": "PANCETA KG", "pesagens": "", "custo_kg": 12.55},
                    {"codigo": 3959, "ingrediente": "PALETA SUINA KG", "pesagens": "", "custo_kg": 12.55},
                    {"codigo": 31611, "ingrediente": "PALETA SUINA PURURUCA CONG KG", "pesagens": "", "custo_kg": 10.32},
                    {"codigo": 3366, "ingrediente": "COSTELA PONTA DE AGULHA KG", "pesagens": "", "custo_kg": 23.19},
                    {"codigo": 219, "ingrediente": "PE SUINO KG", "pesagens": "", "custo_kg": 0.0},
                    {"codigo": 5963, "ingrediente": "PERNIL SUINO KG", "pesagens": "21.27", "custo_kg": 15.23},
                    {"codigo": 3944, "ingrediente": "RABADA KG", "pesagens": "", "custo_kg": 25.41},
                    {"codigo": 21191, "ingrediente": "LINGUICA SADIA RETA CALABRESA KG", "pesagens": "", "custo_kg": 0.0},
                    {"codigo": 3982, "ingrediente": "LINGUICA SADIA CALABRESA KG", "pesagens": "0.842 + 0.248", "custo_kg": 17.37},
                    {"codigo": 6025, "ingrediente": "PEITO BOVINO C/OSSO KG", "pesagens": "", "custo_kg": 27.51},
                ],
            },
            "CARNE_SOL_BOVINA": {
                "codigo": 3311,
                "produto": "CARNE DE SOL KG",
                "rendimento_str": "15.88 + 5.052 + 1.002 + 14.63 + 8.77 + 18.02 + 24.37 + 10.735 + 0.624 + 1.078 + 5 + 0.538 + 2.738 + 13.315",
                "preco_venda": 50.90,
                "ingredientes": [
                    {"codigo": 3329, "ingrediente": "LAGARTO KG", "pesagens": "21.84", "custo_kg": 34.81},
                    {"codigo": 3376, "ingrediente": "COXAO DURO KG", "pesagens": "15.73", "custo_kg": 32.89},
                    {"codigo": 2699, "ingrediente": "COXAO MOLE KG", "pesagens": "3.938", "custo_kg": 37.52},
                    {"codigo": 3361, "ingrediente": "FRALDINHA KG", "pesagens": "", "custo_kg": 39.68},
                    {"codigo": 3379, "ingrediente": "CONTRA FILE KG", "pesagens": "7.82 + 16.04 + 15.42 + 12.87", "custo_kg": 42.89},
                    {"codigo": 6025, "ingrediente": "PEITO BOVINO C/OSSO KG", "pesagens": "", "custo_kg": 27.51},
                    {"codigo": 6022, "ingrediente": "LOMBO BOVINO C/OSSO KG", "pesagens": "22.75 + 8.625", "custo_kg": 24.93},
                    {"codigo": 3373, "ingrediente": "PATINHO KG", "pesagens": "", "custo_kg": 38.61},
                    {"codigo": 4416, "ingrediente": "ALCATRA KG", "pesagens": "", "custo_kg": 45.12},
                    {"codigo": 3497, "ingrediente": "BIFE AMACIADO KG", "pesagens": "", "custo_kg": 36.68},
                    {"codigo": 4624, "ingrediente": "PICANHA BOVINA KG", "pesagens": "", "custo_kg": 62.86},
                    {"codigo": 31888, "ingrediente": "PICANHA PUL SELECAO KG", "pesagens": "", "custo_kg": 0.0},
                    {"codigo": 9960, "ingrediente": "CONTRA FILE BIFE DE CHORIZO KG", "pesagens": "", "custo_kg": 0.0},
                ],
            },
            "CARNE_SOL_SUINA": {
                "codigo": 30515,
                "produto": "CARNE DE SOL SUINA KG",
                "rendimento_str": "",
                "preco_venda": 0.0,
                "ingredientes": [
                    {"codigo": 5963, "ingrediente": "PERNIL SUINO KG", "pesagens": "", "custo_kg": 16.27},
                ],
            },
            "PANELADA": {
                "codigo": 6456,
                "produto": "PANELADA KG",
                "rendimento_str": "27.29 + 27 + 5.438 + 24.61 + 1.242 + 1.624 + 15 + 20.9 + 2.042 + 96",
                "preco_venda": 16.90,
                "meta_simulacao_kg": 96.0,
                "ingredientes": [
                    {"codigo": 5710, "ingrediente": "TRIPA FINA KG", "pesagens": "22.11 + 12.36 + 0.44 + 0.682 + 9.99 + 4.082 + 0.856 + 32.378", "custo_kg": 17.50, "prop_padrao": 44.0},
                    {"codigo": 5709, "ingrediente": "BUCHO BOVINO KG", "pesagens": "23.33 + 8.025 + 0.438 + 0.472 + 9.47 + 3.39 + 0.762 + 27.708", "custo_kg": 15.35, "prop_padrao": 40.0},
                    {"codigo": 4342, "ingrediente": "MOCOTO BOVINO KG", "pesagens": "12.5 + 4.226 + 0.374 + 0.5 + 0.436 + 12.258", "custo_kg": 11.12, "prop_padrao": 16.0},
                ],
            },
        },
        # Caixaria (Perdas, Saídas e Entradas)
        "caixaria": {
            "perdas_custos": [
                {"codigo": 4416, "corte": "ALCATRA", "pesagens_perda": "0.694 + 0.94 + 0.558", "custo_kg": 45.12},
                {"codigo": 3377, "corte": "ARANHA", "pesagens_perda": "", "custo_kg": 31.63},
                {"codigo": 5670, "corte": "BIFE DE 1", "pesagens_perda": "", "custo_kg": 34.90},
                {"codigo": 3497, "corte": "BIFE AMACIADO KG", "pesagens_perda": "", "custo_kg": 36.68},
                {"codigo": 10543, "corte": "BISTECA SUINA KG", "pesagens_perda": "", "custo_kg": 14.78},
                {"codigo": 6030, "corte": "CARNE MOIDA", "pesagens_perda": "", "custo_kg": 24.77},
                {"codigo": 6029, "corte": "CARRE P BOVINO KG", "pesagens_perda": "", "custo_kg": 26.05},
                {"codigo": 3379, "corte": "CONTRA FILE", "pesagens_perda": "0.16 + 0.132 + 0.04 + 0.218 + 0.054 + 0.064 + 0.094 + 0.168 + 0.092 + 0.156 + 0.352 + 0.16 + 0.08 + 0.126", "custo_kg": 46.62},
                {"codigo": 3960, "corte": "COPA LOMBO SUINO", "pesagens_perda": "", "custo_kg": 16.27},
                {"codigo": 3376, "corte": "COXAO DURO", "pesagens_perda": "1.208", "custo_kg": 35.55},
                {"codigo": 2699, "corte": "COXAO MOLE", "pesagens_perda": "", "custo_kg": 38.93},
                {"codigo": 3375, "corte": "CUPIM KG", "pesagens_perda": "", "custo_kg": 36.99},
                {"codigo": 3381, "corte": "FILE MIGNON", "pesagens_perda": "", "custo_kg": 51.72},
                {"codigo": 3503, "corte": "FILE DE PERNIL", "pesagens_perda": "", "custo_kg": 17.90},
                {"codigo": 3361, "corte": "FRALDINHA KG", "pesagens_perda": "", "custo_kg": 39.68},
                {"codigo": 3329, "corte": "LAGARTO", "pesagens_perda": "0.82", "custo_kg": 36.49},
                {"codigo": 6022, "corte": "LOMB BOV C/OSSO", "pesagens_perda": "", "custo_kg": 27.45},
                {"codigo": 5716, "corte": "MAMINHA MASTER KG", "pesagens_perda": "", "custo_kg": 41.89},
                {"codigo": 6028, "corte": "MAO DE VACA", "pesagens_perda": "", "custo_kg": 26.12},
                {"codigo": 3373, "corte": "PATINHO", "pesagens_perda": "0.496 + 0.676 + 0.384 + 0.136 + 1.076 + 1.042 + 0.842 + 1.436 + 0.604", "custo_kg": 38.61},
                {"codigo": 6025, "corte": "PEITO BOVINO C/OSSO", "pesagens_perda": "", "custo_kg": 27.51},
                {"codigo": 5963, "corte": "PERNIL SUINO", "pesagens_perda": "", "custo_kg": 16.27},
                {"codigo": 6032, "corte": "PICADINHO", "pesagens_perda": "", "custo_kg": 34.26},
                {"codigo": 3366, "corte": "PONTA DE AGULHA KG", "pesagens_perda": "", "custo_kg": 23.19},
                {"codigo": 6051, "corte": "OSSADA", "pesagens_perda": "", "custo_kg": 9.23},
            ],
            "saidas": [
                {"codigo": 4416, "corte": "ALCATRA", "pesagens_saida": "1.496 + 2.29 + 1.026"},
                {"codigo": 3377, "corte": "ARANHA", "pesagens_saida": ""},
                {"codigo": 5670, "corte": "BIFE DE 1", "pesagens_saida": ""},
                {"codigo": 3497, "corte": "BIFE AMACIADO KG", "pesagens_saida": ""},
                {"codigo": 10543, "corte": "BISTECA SUINA KG", "pesagens_saida": ""},
                {"codigo": 6029, "corte": "CARRE P BOVINO KG", "pesagens_saida": ""},
                {"codigo": 3379, "corte": "CONTRA FILE", "pesagens_saida": ""},
                {"codigo": 3960, "corte": "COPA LOMBO SUINO", "pesagens_saida": "15.48"},
                {"codigo": 3376, "corte": "COXAO DURO", "pesagens_saida": "14.57 + 8.185 + 1.955"},
                {"codigo": 2699, "corte": "COXAO MOLE", "pesagens_saida": "1.948"},
                {"codigo": 3375, "corte": "CUPIM KG", "pesagens_saida": ""},
                {"codigo": 3381, "corte": "FILE MIGNON", "pesagens_saida": ""},
                {"codigo": 3503, "corte": "FILE DE PERNIL", "pesagens_saida": ""},
                {"codigo": 3361, "corte": "FRALDINHA KG", "pesagens_saida": ""},
                {"codigo": 3329, "corte": "LAGARTO", "pesagens_saida": "8.63"},
                {"codigo": 6022, "corte": "LOMBO BOV C/OSSO", "pesagens_saida": ""},
                {"codigo": 5716, "corte": "MAMINHA MASTER KG", "pesagens_saida": ""},
                {"codigo": 6028, "corte": "MAO DE VACA", "pesagens_saida": ""},
                {"codigo": 3373, "corte": "PATINHO", "pesagens_saida": "0.34 + 0.632 + 0.542 + 0.902"},
                {"codigo": 6025, "corte": "PEITO BOVINO C/OSSO", "pesagens_saida": ""},
                {"codigo": 5963, "corte": "PERNIL SUINO", "pesagens_saida": ""},
                {"codigo": 6032, "corte": "PICADINHO", "pesagens_saida": ""},
                {"codigo": 3366, "corte": "PONTA DE AGULHA KG", "pesagens_saida": ""},
            ],
            "entradas": [
                {"codigo": 4416, "corte": "ALCATRA", "pesagens_entrada": ""},
                {"codigo": 5670, "corte": "BIFE DE 1", "pesagens_entrada": "14.57 + 8.63"},
                {"codigo": 3497, "corte": "BIFE AMACIADO KG", "pesagens_entrada": "1.948 + 0.542 + 8.185"},
                {"codigo": 6030, "corte": "CARNE MOIDA", "pesagens_entrada": "1.496 + 2.29 + 0.34 + 0.632 + 0.902 + 1.026 + 1.955"},
                {"codigo": 6029, "corte": "CARRE P BOVINO KG", "pesagens_entrada": ""},
                {"codigo": 3379, "corte": "CONTRA FILE", "pesagens_entrada": ""},
                {"codigo": 3960, "corte": "COPA LOMBO SUINO", "pesagens_entrada": ""},
                {"codigo": 3369, "corte": "COSTELA SUINA", "pesagens_entrada": ""},
                {"codigo": 4448, "corte": "COST SUINA SALG", "pesagens_entrada": ""},
                {"codigo": 3376, "corte": "COXAO DURO", "pesagens_entrada": ""},
                {"codigo": 2699, "corte": "COXAO MOLE", "pesagens_entrada": ""},
                {"codigo": 3503, "corte": "FILE DE PERNIL", "pesagens_entrada": "15.48"},
                {"codigo": 3329, "corte": "LAGARTO", "pesagens_entrada": ""},
                {"codigo": 6022, "corte": "LOMBO BOV C/OSSO", "pesagens_entrada": ""},
                {"codigo": 6051, "corte": "OSSADA", "pesagens_entrada": ""},
                {"codigo": 3373, "corte": "PATINHO", "pesagens_entrada": ""},
                {"codigo": 6032, "corte": "PICADINHO", "pesagens_entrada": ""},
                {"codigo": 3366, "corte": "PONTA DE AGULHA KG", "pesagens_entrada": ""},
                {"codigo": 6243, "corte": "REJEITO SUINO", "pesagens_entrada": ""},
            ],
        },
        # Tópico Unificado de Anotações (Miúdos, Subprodutos e Pesagens Extras)
        "anotacoes": [
            {
                "codigo": 2669,
                "item": "FIGADO BOVINO KG",
                "origem": "Bovino / Miúdos",
                "pesagens": "13.72 + 17.43 + 9.76 + 5.56 + 5.326 + 10.8 + 6.39 + 14.975 + 20.38 + 23.5 + 1.804 + 11.865 + 4.152 + 10.31 + 3.086",
                "observacao": "",
            },
            {
                "codigo": 3941,
                "item": "CORAÇÃO BOVINO KG",
                "origem": "Bovino / Miúdos",
                "pesagens": "2.356 + 7.795 + 6.065 + 6.51 + 4.7 + 1.594 + 5.898 + 5.428 + 6.41 + 2.424 + 1.944",
                "observacao": "",
            },
            {
                "codigo": 6456,
                "item": "PANELADA KG",
                "origem": "Bovino / Produção",
                "pesagens": "23.4 + 18.22 + 26.9 + 12.765 + 5 + 2.084 + 13.28 + 20.18 + 2.37 + 19.41 + 23.56 + 3.04 + 27.7 + 9.54 + 11.845 + 13.585 + 13.79 + 20.49 + 18.79 + 9.34 + 1.284 + 2.2 + 2.072 + 13.45 + 11.245 + 19.15 + 23.49 + 22.15",
                "observacao": "",
            },
            {
                "codigo": 6032,
                "item": "PICADINHO",
                "origem": "Bovino / Extra",
                "pesagens": "",
                "observacao": "",
            },
            {
                "codigo": 6030,
                "item": "CARNE MOIDA",
                "origem": "Bovino / Extra",
                "pesagens": "3.194 + 1.262 + 1.61 + 2.718 + 2.304 + 2.458 + 2.75 + 1.16",
                "observacao": "",
            },
            {
                "codigo": 3497,
                "item": "BIFE AMACIADO KG",
                "origem": "Bovino / Extra",
                "pesagens": "4.66 + 6.81",
                "observacao": "",
            },
            {
                "codigo": 7222,
                "item": "SARRABULHO",
                "origem": "Suíno",
                "pesagens": "4.814 + 5.126 + 6.705 + 1.454 + 27.7 + 1.04",
                "observacao": "",
            },
            {
                "codigo": 219,
                "item": "PE SUINO",
                "origem": "Suíno",
                "pesagens": "16.37 + 1.07 + 1.128 + 2.378 + 4.15 + 3.97",
                "observacao": "",
            },
            {
                "codigo": 19978,
                "item": "ORELHA SUINA",
                "origem": "Suíno",
                "pesagens": "",
                "observacao": "Ref: 3750",
            },
            {
                "codigo": 14338,
                "item": "BUCHADA",
                "origem": "Carneiro",
                "pesagens": "5.072 + 5.488 + 5.202 + 5.878 + 5.606 + 5.248 + 5.178 + 5.188 + 5.628 + 5.054 + 4.968 + 5.624 + 5.69 + 6.135 + 5.01 + 5.2 + 4.95 + 4.134 + 5.268 + 4.716",
                "observacao": "",
            },
            {
                "codigo": 27025,
                "item": "FRISSURA",
                "origem": "Carneiro",
                "pesagens": "6.235 + 6.5 + 1.116 + 7.86 + 5.288 + 5.322 + 3.632 + 6.525 + 7.315 + 5.74 + 5.756 + 7.345 + 5.984 + 4.924 + 6.715 + 5.1 + 4.458 + 4.9",
                "observacao": "",
            },
        ],
    })


# ==============================================================================
# PERSISTÊNCIA NO BANCO DE DADOS (TABLE EDITOR DO SUPABASE OU SQLITE LOCAL)
# ==============================================================================

def ensure_state_meta(state: dict) -> dict:
    """Garante presença de metadados de concorrência (_meta) e schema de Pré-Rendimento no estado operacional."""
    meta = state.setdefault("_meta", {})
    meta.setdefault("versao", 1)
    meta.setdefault("atualizado_por", "")
    meta.setdefault("atualizado_em", "")
    ensure_pre_rendimento_schema(state)
    return state


def init_rendimento_tables():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS rendimento_estado (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            dados_json TEXT NOT NULL,
            versao INTEGER NOT NULL DEFAULT 1,
            atualizado_por TEXT NOT NULL DEFAULT '',
            atualizado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    for ddl in (
        "ALTER TABLE rendimento_estado ADD COLUMN versao INTEGER NOT NULL DEFAULT 1",
        "ALTER TABLE rendimento_estado ADD COLUMN atualizado_por TEXT NOT NULL DEFAULT ''",
    ):
        try:
            cursor.execute(ddl)
        except Exception:
            pass

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS rendimento_historico (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            titulo_fechamento TEXT NOT NULL,
            notas_fiscais TEXT,
            resumo_json TEXT NOT NULL,
            dados_json TEXT NOT NULL,
            operador TEXT NOT NULL DEFAULT '',
            data_registro TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    try:
        cursor.execute("ALTER TABLE rendimento_historico ADD COLUMN operador TEXT NOT NULL DEFAULT ''")
    except Exception:
        pass
    conn.commit()

    cursor.execute("SELECT COUNT(*) AS total FROM rendimento_estado WHERE id = 1")
    row = cursor.fetchone()
    count_est = row["total"] if isinstance(row, dict) else row[0]
    if count_est == 0:
        default_json = json.dumps(ensure_state_meta(get_default_state()), ensure_ascii=False)
        cursor.execute(
            "INSERT INTO rendimento_estado (id, dados_json, versao, atualizado_por) VALUES (1, ?, 1, 'Sistema')",
            (default_json,),
        )
        conn.commit()
    conn.close()


@st.cache_data(ttl="10s", max_entries=4)
def _fetch_rend_state_cached(db_key: str, use_supa: bool) -> dict:
    if use_supa:
        url, _ = data_manager.get_supabase_credentials()
        try:
            r = data_manager.get_http_session().get(
                f"{url}/rest/v1/rendimento_estado",
                params={"id": "eq.1", "select": "dados_json"},
                headers=data_manager._rest_headers(),
                timeout=8,
            )
            if r.status_code == 200:
                data_manager._set_sync_status("online")
                rows = r.json()
                if rows and rows[0].get("dados_json"):
                    val = rows[0]["dados_json"]
                    parsed = json.loads(val) if isinstance(val, str) else val
                    return ensure_state_meta(parsed)
            else:
                data_manager._set_sync_status("offline_fallback", f"HTTP {r.status_code}")
        except Exception as e:
            print(f"Aviso Supabase load_state: {e}")
            data_manager._set_sync_status("offline_fallback", "Falha de conexão com Supabase")

    init_rendimento_tables()
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT dados_json FROM rendimento_estado WHERE id = 1")
    row = cursor.fetchone()
    conn.close()
    if row:
        try:
            val = row["dados_json"] if isinstance(row, dict) else row[0]
            return ensure_state_meta(json.loads(val))
        except Exception:
            pass
    return ensure_state_meta(get_default_state())


def clear_state_cache() -> None:
    """Invalida o cache compartilhado do estado operacional."""
    _fetch_rend_state_cached.clear()


def load_state() -> dict:
    return copy.deepcopy(_fetch_rend_state_cached(data_manager.DB_FILE, data_manager.is_supabase_rest()))


def save_state(state: dict, operador: str = "") -> tuple[bool, str]:
    ensure_state_meta(state)
    versao_nova = int(state["_meta"].get("versao", 0) or 0) + 1
    state["_meta"]["versao"] = versao_nova
    state["_meta"]["atualizado_por"] = operador.strip() or state["_meta"].get("atualizado_por", "")
    state["_meta"]["atualizado_em"] = agora_br().strftime("%d/%m/%Y %H:%M:%S")

    dados_json = json.dumps(state, ensure_ascii=False)
    supa_ok = False
    supa_msg = "Estado salvo localmente."

    if data_manager.is_supabase_rest():
        url, _ = data_manager.get_supabase_credentials()
        try:
            session = data_manager.get_http_session()
            r = session.post(
                f"{url}/rest/v1/rendimento_estado",
                params={"on_conflict": "id"},
                headers=data_manager._rest_headers("resolution=merge-duplicates"),
                json={
                    "id": 1,
                    "dados_json": dados_json,
                    "versao": versao_nova,
                    "atualizado_por": state["_meta"]["atualizado_por"],
                },
                timeout=8,
            )
            if r.status_code not in (200, 201, 204):
                # Fallback caso as colunas versao/atualizado_por ainda não existam no Supabase
                r2 = session.post(
                    f"{url}/rest/v1/rendimento_estado",
                    params={"on_conflict": "id"},
                    headers=data_manager._rest_headers("resolution=merge-duplicates"),
                    json={"id": 1, "dados_json": dados_json},
                    timeout=8,
                )
                if r2.status_code not in (200, 201, 204):
                    supa_ok = False
                    supa_msg = "Aviso: falha ao sincronizar estado com o Supabase."
                    data_manager._set_sync_status("offline_fallback", f"HTTP {r2.status_code}")
                else:
                    supa_ok = True
                    data_manager._set_sync_status("online")
                    supa_msg = "Estado sincronizado com o Supabase."
            else:
                supa_ok = True
                data_manager._set_sync_status("online")
                supa_msg = "Estado sincronizado com o Supabase."
        except Exception as e:
            print(f"Aviso Supabase save_state: {e}")
            supa_ok = False
            supa_msg = "Aviso: sem conexão com o Supabase; dados salvos em contingência local."
            data_manager._set_sync_status("offline_fallback", "Falha de conexão com Supabase")

        if supa_ok:
            clear_state_cache()
            return True, supa_msg

    init_rendimento_tables()
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO rendimento_estado (id, dados_json, versao, atualizado_por, atualizado_em)
        VALUES (1, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(id) DO UPDATE SET
            dados_json = excluded.dados_json,
            versao = excluded.versao,
            atualizado_por = excluded.atualizado_por,
            atualizado_em = CURRENT_TIMESTAMP
    """, (dados_json, versao_nova, state["_meta"]["atualizado_por"]))
    conn.commit()
    conn.close()
    clear_state_cache()
    return (not data_manager.is_supabase_rest()), supa_msg


def update_state_atomic(mutator_fn, operador: str = "") -> tuple[dict, bool, str]:
    """
    Carrega a versão mais recente do banco, aplica a mutação cirúrgica `mutator_fn(fresh_state)`
    e persiste incrementando a versão — prevenindo sobrescrita entre Admin e Operador.
    """
    fresh_state = load_state()
    mutator_fn(fresh_state)
    ok, msg = save_state(fresh_state, operador=operador)
    return fresh_state, ok, msg


def reset_to_excel_defaults() -> dict:
    state = ensure_state_meta(get_default_state())
    save_state(state, operador="Sistema")
    return state


def gerar_resumo_consolidado(state: dict) -> dict:
    """Extrai métricas resumidas de Bovino, Suíno, Carneiro e Caixaria para histórico e gráficos."""
    bov = calcular_consolidado_bovino(state)
    suino = calcular_desossa(state["desossas"]["SUINO"], part_base="rendimento")
    carneiro = calcular_desossa(state["desossas"]["CARNEIRO"], part_base="peca")
    cx = calcular_caixaria(state["caixaria"])
    return {
        "bovino_peso_entrada": round(bov["peso_boi_casado"], 3),
        "bovino_rendimento_kg": round(bov["rendimento_total"], 3),
        "bovino_rendimento_pct": round(bov["rendimento_pct"] * 100.0, 2),
        "bovino_custo_kg": round(bov["custo_kg_boi_casado"], 2),
        "bovino_custo_total": round(bov["custo_total_boi_casado"], 2),
        "bovino_venda_total": round(bov["venda_total"], 2),
        "bovino_mkp_pct": round(bov["mkp_pct"] * 100.0, 2),
        "bovino_mkd_pct": round(bov["mkd_pct"] * 100.0, 2),
        "suino_rendimento_pct": round(suino["rendimento_pct"] * 100.0, 2),
        "carneiro_rendimento_pct": round(carneiro["rendimento_pct"] * 100.0, 2),
        "caixaria_perda_rs": round(cx["total_valor_perda"], 2),
        "caixaria_perda_kg": round(cx["total_peso_perda"], 3),
    }


def salvar_historico_fechamento(
    titulo: str,
    notas: str,
    resumo: dict,
    state: dict,
    operador: str = "",
) -> tuple[bool, str]:
    payload = {
        "titulo_fechamento": titulo.strip() or f"Fechamento {agora_br().strftime('%d/%m/%Y %H:%M')}",
        "notas_fiscais": notas.strip(),
        "resumo_json": json.dumps(resumo, ensure_ascii=False),
        "dados_json": json.dumps(state, ensure_ascii=False),
        "operador": operador.strip() or "Admin",
    }
    if data_manager.is_supabase_rest():
        url, _ = data_manager.get_supabase_credentials()
        try:
            session = data_manager.get_http_session()
            r = session.post(
                f"{url}/rest/v1/rendimento_historico",
                headers=data_manager._rest_headers(),
                json=payload,
                timeout=8,
            )
            if r.status_code not in (200, 201):
                # Fallback se coluna operador ainda não existir no Supabase
                payload_compat = {k: v for k, v in payload.items() if k != "operador"}
                r = session.post(
                    f"{url}/rest/v1/rendimento_historico",
                    headers=data_manager._rest_headers(),
                    json=payload_compat,
                    timeout=8,
                )
            if r.status_code in (200, 201):
                data_manager._set_sync_status("online")
                return True, "Fechamento arquivado no histórico do Supabase com sucesso!"
            return False, "Não foi possível salvar o fechamento no Supabase."
        except Exception as e:
            print(f"Erro Supabase salvar_historico_fechamento: {e}")
            return False, "Falha de comunicação com o Supabase ao salvar histórico."

    init_rendimento_tables()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            INSERT INTO rendimento_historico (titulo_fechamento, notas_fiscais, resumo_json, dados_json, operador)
            VALUES (?, ?, ?, ?, ?)
        """, (
            payload["titulo_fechamento"],
            payload["notas_fiscais"],
            payload["resumo_json"],
            payload["dados_json"],
            payload["operador"],
        ))
        conn.commit()
        return True, "Fechamento arquivado no histórico com sucesso!"
    except Exception as e:
        print(f"Erro SQLite salvar_historico_fechamento: {e}")
        return False, "Erro ao salvar fechamento no histórico local."
    finally:
        conn.close()


def listar_historico() -> pd.DataFrame:
    cols = ["id", "titulo_fechamento", "notas_fiscais", "resumo_json", "dados_json", "operador", "data_registro"]
    if data_manager.is_supabase_rest():
        url, _ = data_manager.get_supabase_credentials()
        try:
            r = data_manager.get_http_session().get(
                f"{url}/rest/v1/rendimento_historico",
                params={"select": ",".join(cols), "order": "id.desc"},
                headers=data_manager._rest_headers(),
                timeout=8,
            )
            if r.status_code != 200:
                cols_legacy = ["id", "titulo_fechamento", "notas_fiscais", "resumo_json", "dados_json", "data_registro"]
                r = data_manager.get_http_session().get(
                    f"{url}/rest/v1/rendimento_historico",
                    params={"select": ",".join(cols_legacy), "order": "id.desc"},
                    headers=data_manager._rest_headers(),
                    timeout=8,
                )
            if r.status_code == 200:
                data_manager._set_sync_status("online")
                rows = r.json()
                if rows:
                    df = pd.DataFrame(rows)
                    if "operador" not in df.columns:
                        df["operador"] = ""
                    return df[cols]
                return pd.DataFrame(columns=cols)
        except Exception as e:
            print(f"Aviso Supabase listar_historico: {e}")

    init_rendimento_tables()
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, titulo_fechamento, notas_fiscais, resumo_json, dados_json, COALESCE(operador, '') AS operador, data_registro
        FROM rendimento_historico
        ORDER BY id DESC
    """)
    rows = cursor.fetchall()
    conn.close()
    if not rows:
        return pd.DataFrame(columns=cols)
    return pd.DataFrame([dict(r) for r in rows])


def obter_historico_por_id(id_hist: int) -> dict | None:
    df = listar_historico()
    if df.empty:
        return None
    sub = df[df["id"] == int(id_hist)]
    if sub.empty:
        return None
    return sub.iloc[0].to_dict()


def delete_historico(id_hist: int) -> tuple[bool, str]:
    if data_manager.is_supabase_rest():
        url, _ = data_manager.get_supabase_credentials()
        try:
            r = data_manager.get_http_session().delete(
                f"{url}/rest/v1/rendimento_historico",
                params={"id": f"eq.{int(id_hist)}"},
                headers=data_manager._rest_headers(),
                timeout=8,
            )
            if r.status_code in (200, 204):
                return True, "Registro histórico excluído com sucesso!"
            return False, "Não foi possível excluir o registro no Supabase."
        except Exception as e:
            print(f"Erro delete_historico Supabase: {e}")
            return False, "Falha de comunicação com o Supabase."

    init_rendimento_tables()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM rendimento_historico WHERE id = ?", (int(id_hist),))
        conn.commit()
        return True, "Registro histórico excluído com sucesso!"
    except Exception as e:
        print(f"Erro delete_historico SQLite: {e}")
        return False, "Erro ao excluir registro histórico."
    finally:
        conn.close()


# ==============================================================================
# MOTORES DE CÁLCULO (100% FIÉIS ÀS FÓRMULAS DE RENDIMENTO_ATUAL.xlsm)
# ==============================================================================

def calcular_desossa(dados_peca: dict, part_base: str = "rendimento") -> dict:
    """
    Calcula todos os indicadores de uma guia de desossa:
    - DIANTEIRO e DIANTEIRO_MASTERBOI e CARNEIRO dividem % PART KG por G3 (peso_peca),
      enquanto TRASEIRO, PONTA_AGULHA, PA_MASTERBOI, SUINO e BOVINO dividem por Rendimento Total.
      (Ambos estão disponíveis nos resultados de cada linha).
    """
    peso_peca, qtd_lotes_peca, _, _ = parse_pesagens(dados_peca.get("peso_peca_str", ""))
    custo_kg_entrada = float(dados_peca.get("custo_kg", 0.0))
    custo_total_entrada = peso_peca * custo_kg_entrada

    perda_apontada, qtd_pesagens_perda, _, _ = parse_pesagens(dados_peca.get("perda_apontada_str", ""))

    linhas = []
    rendimento_total = 0.0
    venda_total = 0.0

    for item in dados_peca.get("cortes", []):
        peso_corte, n_pesos, _, norm_pesos = parse_pesagens(item.get("pesagens", ""))
        preco_venda = float(item.get("preco_venda", 0.0))
        venda_item = peso_corte * preco_venda
        rendimento_total += peso_corte
        venda_total += venda_item
        linhas.append({
            "codigo": int(item["codigo"]),
            "corte": item["corte"],
            "pesagens": item.get("pesagens", ""),
            "pesagens_norm": norm_pesos,
            "qtd_pesagens": n_pesos,
            "peso_kg": peso_corte,
            "preco_venda": preco_venda,
            "venda_total": venda_item,
        })

    perda_verificada = peso_peca - rendimento_total - perda_apontada

    rendimento_pct = (rendimento_total / peso_peca) if peso_peca > 0 else 0.0
    perda_apontada_pct = (perda_apontada / peso_peca) if peso_peca > 0 else 0.0
    perda_verificada_pct = (perda_verificada / peso_peca) if peso_peca > 0 else 0.0

    mkp_pct = ((venda_total - custo_total_entrada) / custo_total_entrada) if custo_total_entrada > 0 else 0.0
    mkd_pct = ((venda_total - custo_total_entrada) / venda_total) if venda_total > 0 else 0.0

    base_part = peso_peca if part_base == "peca" else rendimento_total

    for l in linhas:
        l["part_pct"] = (l["peso_kg"] / base_part) if base_part > 0 else 0.0
        # Fórmula exata da planilha: K = L - (L * MKD)
        l["custo_kg"] = l["preco_venda"] - (l["preco_venda"] * mkd_pct)

    return {
        "peso_peca": peso_peca,
        "qtd_lotes_peca": qtd_lotes_peca,
        "custo_kg_entrada": custo_kg_entrada,
        "custo_total_entrada": custo_total_entrada,
        "rendimento_total": rendimento_total,
        "rendimento_pct": rendimento_pct,
        "perda_apontada": perda_apontada,
        "qtd_pesagens_perda": qtd_pesagens_perda,
        "perda_apontada_pct": perda_apontada_pct,
        "perda_verificada": perda_verificada,
        "perda_verificada_pct": perda_verificada_pct,
        "venda_total": venda_total,
        "mkp_pct": mkp_pct,
        "mkd_pct": mkd_pct,
        "linhas": linhas,
    }


def sincronizar_cabecalho_pa_com_nfs(peca: dict) -> None:
    """Mantém peso_peca_str, custo_kg (média ponderada) e notas alinhados com nfs_ciclo."""
    nfs = peca.get("nfs_ciclo", [])
    if not nfs:
        return
    pesos = [round(float(nf.get("peso_bruto_kg", 0.0) or 0.0), 3) for nf in nfs if float(nf.get("peso_bruto_kg", 0.0) or 0.0) > 0]
    peca["peso_peca_str"] = " + ".join(f"{p:g}" for p in pesos)
    peso_tot = sum(float(nf.get("peso_bruto_kg", 0.0) or 0.0) for nf in nfs)
    custo_tot = sum(float(nf.get("custo_total_nf", 0.0) or 0.0) for nf in nfs)
    if peso_tot > 0:
        peca["custo_kg"] = round(custo_tot / peso_tot, 4)
    notas = [str(nf.get("numero_nf", "")).strip() for nf in nfs if str(nf.get("numero_nf", "")).strip()]
    peca["notas"] = ", ".join(notas)


def calcular_pre_rendimento_nf(
    peso_bruto_kg: float,
    custo_kg_nf: float,
    cortes_peca: list[dict],
    indices_pct: dict[str, float],
) -> dict:
    """
    Calcula o Pré-Rendimento imediato de uma NF de Ponta de Agulha na chegada:
    - Aplica os percentuais históricos sobre o peso bruto da NF.
    - Calcula o custo unitário real de cada corte (K = L - L * MKD).
    - Ajusta eventual resíduo de centavos no corte principal (3366) para que
      Soma(Nota de Entrada Estimada) == Valor Total da Nota de Saída Bruta.
    """
    peso_bruto = round(max(0.0, float(peso_bruto_kg)), 3)
    custo_kg = max(0.0, float(custo_kg_nf))
    custo_total_nf = round(peso_bruto * custo_kg, 2)
    idx_norm = normalizar_indices_pre_rendimento(indices_pct)

    linhas = []
    rendimento_est_kg = 0.0
    venda_total_est = 0.0

    for item in cortes_peca:
        cod = int(item["codigo"])
        pct = float(idx_norm.get(str(cod), 0.0))
        peso_est = round(peso_bruto * pct, 3)
        preco_venda = float(item.get("preco_venda", 0.0) or 0.0)
        venda_est = peso_est * preco_venda
        rendimento_est_kg += peso_est
        venda_total_est += venda_est
        linhas.append({
            "codigo": cod,
            "corte": item["corte"],
            "pct_peca": pct,
            "peso_est_kg": peso_est,
            "preco_venda": preco_venda,
            "venda_est_total": round(venda_est, 2),
        })

    rendimento_est_kg = round(rendimento_est_kg, 3)
    quebra_est_kg = round(max(0.0, peso_bruto - rendimento_est_kg), 3)
    perda_apontada_est_kg = round(min(quebra_est_kg, peso_bruto * float(idx_norm["perda_apontada"])), 3)
    perda_verificada_est_kg = round(max(0.0, quebra_est_kg - perda_apontada_est_kg), 3)
    mkp_est_pct = ((venda_total_est - custo_total_nf) / custo_total_nf) if custo_total_nf > 0 else 0.0
    mkd_est_pct = ((venda_total_est - custo_total_nf) / venda_total_est) if venda_total_est > 0 else 0.0

    for l in linhas:
        custo_unit_exato = l["preco_venda"] - (l["preco_venda"] * mkd_est_pct) if venda_total_est > 0 else 0.0
        l["custo_est_kg_erp"] = round(custo_unit_exato, 4)
        l["custo_est_kg"] = round(custo_unit_exato, 2)
        l["custo_est_total"] = round(l["peso_est_kg"] * custo_unit_exato, 2) if l["peso_est_kg"] > 0 else 0.0

    # Ajuste de centavos para fechar 100% com o custo total da Nota de Saída Bruta
    soma_custos = round(sum(l["custo_est_total"] for l in linhas), 2)
    diff_centavos = round(custo_total_nf - soma_custos, 2)
    if abs(diff_centavos) > 0 and custo_total_nf > 0:
        alvo = next((l for l in linhas if l["codigo"] == 3366 and l["peso_est_kg"] > 0), None)
        if alvo is None:
            positivos = [l for l in linhas if l["peso_est_kg"] > 0]
            alvo = max(positivos, key=lambda x: x["peso_est_kg"]) if positivos else None
        if alvo is not None:
            alvo["custo_est_total"] = round(alvo["custo_est_total"] + diff_centavos, 2)
            alvo["custo_est_kg_erp"] = round(alvo["custo_est_total"] / alvo["peso_est_kg"], 4)
            alvo["custo_est_kg"] = round(alvo["custo_est_kg_erp"], 2)

    return {
        "peso_bruto_kg": peso_bruto,
        "custo_kg_nf": custo_kg,
        "custo_total_nf": custo_total_nf,
        "rendimento_est_kg": rendimento_est_kg,
        "rendimento_est_pct": (rendimento_est_kg / peso_bruto) if peso_bruto > 0 else 0.0,
        "perda_apontada_est_kg": perda_apontada_est_kg,
        "perda_apontada_est_pct": (perda_apontada_est_kg / peso_bruto) if peso_bruto > 0 else 0.0,
        "perda_verificada_est_kg": perda_verificada_est_kg,
        "perda_verificada_est_pct": (perda_verificada_est_kg / peso_bruto) if peso_bruto > 0 else 0.0,
        "quebra_est_kg": quebra_est_kg,
        "quebra_est_pct": (quebra_est_kg / peso_bruto) if peso_bruto > 0 else 0.0,
        "venda_total_est": round(venda_total_est, 2),
        "mkp_est_pct": mkp_est_pct,
        "mkd_est_pct": mkd_est_pct,
        "cortes": linhas,
    }


def limpar_pesagens_banca_pa(state: dict, chave_pa: str) -> None:
    """Zera apenas as pesagens da banca (cortes e perda apontada) mantendo intactas as NFs do ciclo."""
    ensure_pre_rendimento_schema(state)
    peca = state["desossas"][chave_pa]
    for c in peca.get("cortes", []):
        c["pesagens"] = ""
    peca["perda_apontada_str"] = ""
    if peca.get("nfs_ciclo"):
        peca["lote_status"] = "em_andamento"


def adicionar_nf_ciclo_pa(
    state: dict,
    chave_pa: str,
    numero_nf: str,
    peso_bruto_kg: float,
    custo_kg_nf: float,
    limpar_banca_se_primeira_nf: bool = False,
) -> dict:
    """Registra uma nova NF no ciclo aberto de Ponta de Agulha e congela seu espelho de Pré-Rendimento."""
    ensure_pre_rendimento_schema(state)
    if chave_pa not in PA_CHAVES:
        raise ValueError(f"Guia '{chave_pa}' não suporta ciclo de Pré-Rendimento de Ponta de Agulha.")
    peso_val = round(float(peso_bruto_kg), 3)
    custo_val = float(custo_kg_nf)
    if peso_val <= 0 or custo_val <= 0:
        raise ValueError("Peso bruto e custo unitário da NF devem ser maiores que zero.")

    peca = state["desossas"][chave_pa]
    if limpar_banca_se_primeira_nf and len(peca.get("nfs_ciclo", [])) == 0:
        limpar_pesagens_banca_pa(state, chave_pa)

    indices = state["pre_rendimento_padrao"][chave_pa]["indices_pct"]
    snap = calcular_pre_rendimento_nf(peso_val, custo_val, peca["cortes"], indices)

    uid = f"nf_{int(agora_br().timestamp() * 1000)}_{len(peca['nfs_ciclo']) + 1}"
    registro = {
        "uid": uid,
        "numero_nf": str(numero_nf or "").strip() or f"NF-{len(peca['nfs_ciclo']) + 1}",
        "data_entrada": agora_br().strftime("%d/%m/%Y %H:%M"),
        "peso_bruto_kg": peso_val,
        "custo_kg_nf": round(custo_val, 4),
        "custo_total_nf": snap["custo_total_nf"],
        "origem_tipo": "nf_fornecedor",
        "ja_pre_lancado_erp": True,
        "snapshot_pre_rendimento": snap,
    }
    peca["nfs_ciclo"].append(registro)
    peca["lote_status"] = "em_andamento"
    sincronizar_cabecalho_pa_com_nfs(peca)
    return registro


def remover_nf_ciclo_pa(state: dict, chave_pa: str, uid_nf: str) -> bool:
    """Remove uma NF específica do ciclo aberto e ressincroniza o cabeçalho da peça."""
    ensure_pre_rendimento_schema(state)
    peca = state["desossas"][chave_pa]
    antes = len(peca["nfs_ciclo"])
    peca["nfs_ciclo"] = [nf for nf in peca["nfs_ciclo"] if nf.get("uid") != uid_nf]
    if len(peca["nfs_ciclo"]) == antes:
        return False
    if not peca["nfs_ciclo"]:
        peca["peso_peca_str"] = ""
        peca["notas"] = ""
        peca["saldo_camara_intacto_kg"] = 0.0
        peca["lote_status"] = "fechado"
    else:
        sincronizar_cabecalho_pa_com_nfs(peca)
    return True


def importar_lote_legado_para_nfs_pa(state: dict, chave_pa: str) -> int:
    """Converte pesos/notas do formato legado (peso_peca_str) em registros individuais de nfs_ciclo."""
    ensure_pre_rendimento_schema(state)
    peca = state["desossas"][chave_pa]
    if peca.get("nfs_ciclo"):
        return 0
    _, _, pesos, _ = parse_pesagens(peca.get("peso_peca_str", ""))
    custo_kg = float(peca.get("custo_kg", 0.0) or 0.0)
    if not pesos or custo_kg <= 0:
        return 0
    notas_tokens = [n.strip() for n in str(peca.get("notas", "")).split(",") if n.strip()]
    adicionadas = 0
    for idx, p in enumerate(pesos):
        num_nf = notas_tokens[idx] if idx < len(notas_tokens) else f"LOTE-{idx + 1}"
        adicionar_nf_ciclo_pa(state, chave_pa, num_nf, p, custo_kg)
        adicionadas += 1
    return adicionadas


def _escalar_snapshot_pre_rendimento(snap_acum: dict, fator: float) -> dict:
    """Escala proporcionalmente pesos e custos de um snapshot acumulado (ex: saldo de câmara)."""
    f = max(0.0, min(1.0, float(fator)))
    peso_bruto = round(snap_acum["peso_bruto_kg"] * f, 3)
    custo_total_nf = round(snap_acum["custo_total_nf"] * f, 2)
    cortes_esc = []
    rend_est = 0.0
    venda_est = 0.0
    for c in snap_acum["cortes"]:
        p_esc = round(c["peso_est_kg"] * f, 3)
        c_tot = round(c["custo_est_total"] * f, 2)
        v_tot = round(p_esc * c["preco_venda"], 2)
        rend_est += p_esc
        venda_est += v_tot
        c_unit_erp = round(c_tot / p_esc, 4) if p_esc > 0 else c["custo_est_kg_erp"]
        cortes_esc.append({
            "codigo": c["codigo"],
            "corte": c["corte"],
            "pct_peca": c["pct_peca"],
            "peso_est_kg": p_esc,
            "preco_venda": c["preco_venda"],
            "venda_est_total": v_tot,
            "custo_est_kg_erp": c_unit_erp,
            "custo_est_kg": round(c_unit_erp, 2),
            "custo_est_total": c_tot,
        })
    soma_c = round(sum(c["custo_est_total"] for c in cortes_esc), 2)
    diff_c = round(custo_total_nf - soma_c, 2)
    if abs(diff_c) > 0 and custo_total_nf > 0:
        alvo = next((c for c in cortes_esc if c["codigo"] == 3366 and c["peso_est_kg"] > 0), None)
        if alvo is not None:
            alvo["custo_est_total"] = round(alvo["custo_est_total"] + diff_c, 2)
            alvo["custo_est_kg_erp"] = round(alvo["custo_est_total"] / alvo["peso_est_kg"], 4)
            alvo["custo_est_kg"] = round(alvo["custo_est_kg_erp"], 2)
    rend_est = round(rend_est, 3)
    quebra_est = round(max(0.0, peso_bruto - rend_est), 3)
    p_ap_orig = float(snap_acum.get("perda_apontada_est_kg", 0.0) or 0.0)
    q_orig = float(snap_acum.get("quebra_est_kg", 0.0) or 0.0)
    ratio_ap = (p_ap_orig / q_orig) if q_orig > 0 else 0.74
    p_ap_esc = round(min(quebra_est, quebra_est * ratio_ap), 3)
    p_ver_esc = round(max(0.0, quebra_est - p_ap_esc), 3)
    mkp = ((venda_est - custo_total_nf) / custo_total_nf) if custo_total_nf > 0 else 0.0
    mkd = ((venda_est - custo_total_nf) / venda_est) if venda_est > 0 else 0.0
    return {
        "peso_bruto_kg": peso_bruto,
        "custo_kg_nf": round(custo_total_nf / peso_bruto, 4) if peso_bruto > 0 else 0.0,
        "custo_total_nf": custo_total_nf,
        "rendimento_est_kg": rend_est,
        "rendimento_est_pct": (rend_est / peso_bruto) if peso_bruto > 0 else 0.0,
        "perda_apontada_est_kg": p_ap_esc,
        "perda_apontada_est_pct": (p_ap_esc / peso_bruto) if peso_bruto > 0 else 0.0,
        "perda_verificada_est_kg": p_ver_esc,
        "perda_verificada_est_pct": (p_ver_esc / peso_bruto) if peso_bruto > 0 else 0.0,
        "quebra_est_kg": quebra_est,
        "quebra_est_pct": (quebra_est / peso_bruto) if peso_bruto > 0 else 0.0,
        "venda_total_est": round(venda_est, 2),
        "mkp_est_pct": mkp,
        "mkd_est_pct": mkd,
        "cortes": cortes_esc,
    }


def agregar_pre_rendimento_ciclo(state: dict, chave_pa: str) -> dict:
    """Consolida a soma de todos os snapshots de Pré-Rendimento registrados em nfs_ciclo."""
    ensure_pre_rendimento_schema(state)
    peca = state["desossas"][chave_pa]
    nfs = peca.get("nfs_ciclo", [])
    if not nfs:
        peso_leg, _, _, _ = parse_pesagens(peca.get("peso_peca_str", ""))
        custo_leg = float(peca.get("custo_kg", 0.0) or 0.0)
        indices = state["pre_rendimento_padrao"][chave_pa]["indices_pct"]
        snap_teorico = calcular_pre_rendimento_nf(peso_leg, custo_leg, peca["cortes"], indices)
        snap_teorico["tem_nfs_ciclo"] = False
        snap_teorico["qtd_nfs"] = 0
        return snap_teorico

    peso_bruto_tot = round(sum(float(nf.get("peso_bruto_kg", 0.0)) for nf in nfs), 3)
    custo_tot_nf = round(sum(float(nf.get("custo_total_nf", 0.0)) for nf in nfs), 2)
    acum_cortes: dict[int, dict] = {}
    for item in peca.get("cortes", []):
        cod = int(item["codigo"])
        acum_cortes[cod] = {
            "codigo": cod,
            "corte": item["corte"],
            "peso_est_kg": 0.0,
            "custo_est_total": 0.0,
            "venda_est_total": 0.0,
            "preco_venda": float(item.get("preco_venda", 0.0) or 0.0),
        }

    for nf in nfs:
        snap = nf.get("snapshot_pre_rendimento", {})
        for c in snap.get("cortes", []):
            cod = int(c["codigo"])
            if cod not in acum_cortes:
                acum_cortes[cod] = {
                    "codigo": cod,
                    "corte": c["corte"],
                    "peso_est_kg": 0.0,
                    "custo_est_total": 0.0,
                    "venda_est_total": 0.0,
                    "preco_venda": float(c.get("preco_venda", 0.0) or 0.0),
                }
            acum_cortes[cod]["peso_est_kg"] += float(c.get("peso_est_kg", 0.0))
            acum_cortes[cod]["custo_est_total"] += float(c.get("custo_est_total", 0.0))
            acum_cortes[cod]["venda_est_total"] += float(c.get("venda_est_total", 0.0))

    linhas = []
    rend_est_tot = 0.0
    venda_tot_est = 0.0
    for item in peca.get("cortes", []):
        cod = int(item["codigo"])
        a = acum_cortes[cod]
        p_kg = round(a["peso_est_kg"], 3)
        c_tot = round(a["custo_est_total"], 2)
        v_tot = round(a["venda_est_total"], 2)
        c_unit_erp = round(c_tot / p_kg, 4) if p_kg > 0 else 0.0
        rend_est_tot += p_kg
        venda_tot_est += v_tot
        linhas.append({
            "codigo": cod,
            "corte": a["corte"],
            "pct_peca": (p_kg / peso_bruto_tot) if peso_bruto_tot > 0 else 0.0,
            "peso_est_kg": p_kg,
            "preco_venda": a["preco_venda"],
            "venda_est_total": v_tot,
            "custo_est_kg_erp": c_unit_erp,
            "custo_est_kg": round(c_unit_erp, 2),
            "custo_est_total": c_tot,
        })

    rend_est_tot = round(rend_est_tot, 3)
    quebra_est_tot = round(max(0.0, peso_bruto_tot - rend_est_tot), 3)
    perda_ap_tot = round(
        min(
            quebra_est_tot,
            sum(float(nf.get("snapshot_pre_rendimento", {}).get("perda_apontada_est_kg", 0.0) or 0.0) for nf in nfs),
        ),
        3,
    )
    perda_ver_tot = round(max(0.0, quebra_est_tot - perda_ap_tot), 3)
    mkp = ((venda_tot_est - custo_tot_nf) / custo_tot_nf) if custo_tot_nf > 0 else 0.0
    mkd = ((venda_tot_est - custo_tot_nf) / venda_tot_est) if venda_tot_est > 0 else 0.0

    return {
        "tem_nfs_ciclo": True,
        "qtd_nfs": len(nfs),
        "peso_bruto_kg": peso_bruto_tot,
        "custo_kg_nf": round(custo_tot_nf / peso_bruto_tot, 4) if peso_bruto_tot > 0 else 0.0,
        "custo_total_nf": custo_tot_nf,
        "rendimento_est_kg": rend_est_tot,
        "rendimento_est_pct": (rend_est_tot / peso_bruto_tot) if peso_bruto_tot > 0 else 0.0,
        "perda_apontada_est_kg": perda_ap_tot,
        "perda_apontada_est_pct": (perda_ap_tot / peso_bruto_tot) if peso_bruto_tot > 0 else 0.0,
        "perda_verificada_est_kg": perda_ver_tot,
        "perda_verificada_est_pct": (perda_ver_tot / peso_bruto_tot) if peso_bruto_tot > 0 else 0.0,
        "quebra_est_kg": quebra_est_tot,
        "quebra_est_pct": (quebra_est_tot / peso_bruto_tot) if peso_bruto_tot > 0 else 0.0,
        "venda_total_est": round(venda_tot_est, 2),
        "mkp_est_pct": mkp,
        "mkd_est_pct": mkd,
        "cortes": linhas,
    }


def calcular_reconciliacao_pa(state: dict, chave_pa: str) -> dict:
    """
    Compara o Pré-Rendimento proporcionalmente consumido (descontando caixas intactas na câmara)
    contra as pesagens reais da banca, decompondo ajustes residuais p/ ERP, Notas de Perda e Caixaria.
    """
    ensure_pre_rendimento_schema(state)
    peca = state["desossas"][chave_pa]
    pre_acum = agregar_pre_rendimento_ciclo(state, chave_pa)

    peso_bruto_total = pre_acum["peso_bruto_kg"]
    custo_medio_bruto = pre_acum["custo_kg_nf"]
    saldo_camara = round(min(max(0.0, float(peca.get("saldo_camara_intacto_kg", 0.0) or 0.0)), peso_bruto_total), 3)
    peso_processado_kg = round(max(0.0, peso_bruto_total - saldo_camara), 3)
    fator_processado = (peso_processado_kg / peso_bruto_total) if peso_bruto_total > 0 else 0.0
    fator_camara = max(0.0, 1.0 - fator_processado)

    pre_consumido = _escalar_snapshot_pre_rendimento(pre_acum, fator_processado)
    pre_camara = _escalar_snapshot_pre_rendimento(pre_acum, fator_camara)

    # Apuração real da banca sobre o peso efetivamente processado
    peca_proc = copy.deepcopy(peca)
    peca_proc["peso_peca_str"] = f"{peso_processado_kg:g}" if peso_processado_kg > 0 else ""
    peca_proc["custo_kg"] = custo_medio_bruto
    calc_real = calcular_desossa(peca_proc, part_base="rendimento")

    map_pre = {int(c["codigo"]): c for c in pre_consumido["cortes"]}
    map_real = {int(l["codigo"]): l for l in calc_real["linhas"]}

    linhas_comparativo = []
    espelho_ajuste_erp = []

    for item in peca.get("cortes", []):
        cod = int(item["codigo"])
        c_pre = map_pre.get(cod, {})
        c_real = map_real.get(cod, {})
        p_pre = round(float(c_pre.get("peso_est_kg", 0.0)), 3)
        p_real = round(float(c_real.get("peso_kg", 0.0)), 3)
        delta_kg = round(p_real - p_pre, 3)
        custo_pre_kg = round(float(c_pre.get("custo_est_kg", 0.0)), 2)
        custo_real_kg = round(float(c_real.get("custo_kg", 0.0)), 2)
        custo_ref = custo_real_kg if (delta_kg > 0 and custo_real_kg > 0) else custo_pre_kg
        delta_valor = round(delta_kg * custo_ref, 2)

        if delta_kg > 0.005:
            acao_erp = "ENTRADA COMPLEMENTAR"
        elif delta_kg < -0.005:
            acao_erp = "SAÍDA RESIDUAL"
        else:
            acao_erp = "CONFERIDO (OK)"

        linhas_comparativo.append({
            "codigo": cod,
            "corte": item["corte"],
            "peso_pre_kg": p_pre,
            "peso_real_kg": p_real,
            "delta_kg": delta_kg,
            "custo_pre_kg": custo_pre_kg,
            "custo_real_kg": custo_real_kg,
            "delta_valor_rs": delta_valor,
            "acao_erp": acao_erp,
        })

        if abs(delta_kg) > 0.005:
            espelho_ajuste_erp.append({
                "codigo": cod,
                "corte": item["corte"],
                "tipo_movimento": "ENTRADA" if delta_kg > 0 else "SAÍDA",
                "quantidade_kg": round(abs(delta_kg), 3),
                "custo_unitario_rs": custo_ref,
                "valor_total_rs": round(abs(delta_kg) * custo_ref, 2),
            })

    perda_apontada_pre_kg = round(float(pre_consumido.get("perda_apontada_est_kg", 0.0)), 3)
    perda_apontada_real_kg = round(float(calc_real["perda_apontada"]), 3)
    delta_perda_apontada_kg = round(perda_apontada_real_kg - perda_apontada_pre_kg, 3)

    perda_verificada_pre_kg = round(float(pre_consumido.get("perda_verificada_est_kg", 0.0)), 3)
    perda_verificada_real_kg = round(float(calc_real["perda_verificada"]), 3)
    delta_perda_verificada_kg = round(perda_verificada_real_kg - perda_verificada_pre_kg, 3)

    quebra_pre_kg = pre_consumido["quebra_est_kg"]
    quebra_real_kg = round(max(0.0, peso_processado_kg - calc_real["rendimento_total"]), 3)
    quebra_extra_kg = round(max(0.0, quebra_real_kg - quebra_pre_kg), 3)
    ganho_rendimento_kg = round(max(0.0, quebra_pre_kg - quebra_real_kg), 3)
    tem_conflito_pesagens_antigas = bool(peca.get("nfs_ciclo") and calc_real["perda_verificada"] < -0.05)

    custo_pre_3366 = round(float(map_pre.get(3366, {}).get("custo_est_kg", 0.0)), 2)
    quebra_extra_rs = round(quebra_extra_kg * custo_pre_3366, 2)

    # Decomposição de conversões entre cortes (3366 -> 6030 / 6032) para 1-clique na Caixaria
    conversoes_caixaria = []
    comp_map = {r["codigo"]: r for r in linhas_comparativo}
    delta_3366 = comp_map.get(3366, {}).get("delta_kg", 0.0)
    if delta_3366 < -0.005:
        saldo_saida_3366 = abs(delta_3366)
        for cod_sub in (6030, 6032):
            d_sub = comp_map.get(cod_sub, {}).get("delta_kg", 0.0)
            if d_sub > 0.005 and saldo_saida_3366 > 0.005:
                kg_conv = round(min(d_sub, saldo_saida_3366), 3)
                conversoes_caixaria.append({
                    "codigo_saida": 3366,
                    "corte_saida": "PONTA DE AGULHA KG",
                    "codigo_entrada": cod_sub,
                    "corte_entrada": comp_map[cod_sub]["corte"],
                    "peso_kg": kg_conv,
                    "custo_saida_kg": custo_pre_3366,
                })
                saldo_saida_3366 = round(saldo_saida_3366 - kg_conv, 3)

    apontado_total_banca = round(calc_real["rendimento_total"] + calc_real["perda_apontada"], 3)
    progresso_banca_pct = (apontado_total_banca / peso_processado_kg) if peso_processado_kg > 0 else 0.0
    amostra_valida = (
        peso_processado_kg > 0
        and calc_real["rendimento_total"] > 0
        and calc_real["perda_verificada"] >= -0.05
        and (calc_real["rendimento_total"] / peso_processado_kg) >= 0.50
    )

    return {
        "chave_pa": chave_pa,
        "tem_nfs_ciclo": pre_acum["tem_nfs_ciclo"],
        "qtd_nfs": pre_acum["qtd_nfs"],
        "lote_status": peca.get("lote_status", "fechado"),
        "peso_bruto_total_kg": peso_bruto_total,
        "custo_medio_bruto_kg": custo_medio_bruto,
        "custo_total_ciclo_rs": pre_acum["custo_total_nf"],
        "saldo_camara_kg": saldo_camara,
        "peso_processado_kg": peso_processado_kg,
        "fator_processado": fator_processado,
        "fator_camara": fator_camara,
        "pre_acumulado": pre_acum,
        "pre_consumido": pre_consumido,
        "pre_camara": pre_camara,
        "calc_real": calc_real,
        "linhas_comparativo": linhas_comparativo,
        "espelho_ajuste_erp": espelho_ajuste_erp,
        "perda_apontada_pre_kg": perda_apontada_pre_kg,
        "perda_apontada_real_kg": perda_apontada_real_kg,
        "delta_perda_apontada_kg": delta_perda_apontada_kg,
        "perda_verificada_pre_kg": perda_verificada_pre_kg,
        "perda_verificada_real_kg": perda_verificada_real_kg,
        "delta_perda_verificada_kg": delta_perda_verificada_kg,
        "quebra_pre_kg": quebra_pre_kg,
        "quebra_real_kg": quebra_real_kg,
        "quebra_extra_kg": quebra_extra_kg,
        "quebra_extra_rs": quebra_extra_rs,
        "custo_pre_3366": custo_pre_3366,
        "ganho_rendimento_kg": ganho_rendimento_kg,
        "conversoes_caixaria": conversoes_caixaria,
        "apontado_total_banca_kg": apontado_total_banca,
        "progresso_banca_pct": progresso_banca_pct,
        "amostra_valida_calibragem": amostra_valida,
        "tem_conflito_pesagens_antigas": tem_conflito_pesagens_antigas,
    }


def _extrair_amostra_pa_de_peca(peca_dict: dict, peso_override: float | None = None) -> dict | None:
    """Extrai amostra válida {peso_base, pesos_cortes} de uma guia PA para média móvel."""
    if not isinstance(peca_dict, dict):
        return None
    if peso_override is not None:
        peso_base = float(peso_override)
        peca_eval = copy.deepcopy(peca_dict)
        peca_eval["peso_peca_str"] = f"{peso_base:g}"
        calc = calcular_desossa(peca_eval, part_base="rendimento")
    else:
        calc = calcular_desossa(peca_dict, part_base="rendimento")
        peso_base = calc["peso_peca"]

    if peso_base <= 0 or calc["rendimento_total"] <= 0:
        return None
    if calc["perda_verificada"] < -0.05:
        return None
    if (calc["rendimento_total"] / peso_base) < 0.50:
        return None

    pesos_cortes = {str(l["codigo"]): float(l["peso_kg"]) for l in calc["linhas"]}
    p_ap = max(0.0, float(calc["perda_apontada"]))
    p_ver = max(0.0, float(calc["perda_verificada"]))
    quebra_tot = max(0.0, peso_base - calc["rendimento_total"])
    return {
        "peso_base": peso_base,
        "3366": pesos_cortes.get("3366", 0.0),
        "6030": pesos_cortes.get("6030", 0.0),
        "6032": pesos_cortes.get("6032", 0.0),
        "perda_apontada": p_ap,
        "perda_verificada": p_ver,
        "quebra_total": quebra_tot,
    }


def recalibrar_indice_historico_pa(
    state: dict,
    chave_pa: str,
    amostra_atual: dict | None = None,
    forcar_atualizacao: bool = False,
) -> dict[str, float]:
    """
    Calcula a média móvel ponderada pelo peso processado dos últimos `janela_historico`
    fechamentos válidos da guia `chave_pa` e atualiza `indices_pct` quando em modo `auto`.
    """
    ensure_pre_rendimento_schema(state)
    cfg = state["pre_rendimento_padrao"][chave_pa]
    janela = int(cfg.get("janela_historico", 5))

    amostras: list[dict] = []
    if amostra_atual and float(amostra_atual.get("peso_base", 0.0)) > 0:
        amostras.append(amostra_atual)

    df_hist = listar_historico()
    if not df_hist.empty:
        for _, row in df_hist.iterrows():
            if len(amostras) >= janela:
                break
            try:
                resumo = json.loads(row["resumo_json"]) if isinstance(row["resumo_json"], str) else (row["resumo_json"] or {})
            except Exception:
                resumo = {}
            pa_meta = resumo.get("pa_amostras_reais", {}).get(chave_pa) if isinstance(resumo, dict) else None
            if isinstance(pa_meta, dict) and float(pa_meta.get("peso_base", 0.0)) > 0:
                amostras.append(pa_meta)
                continue

            try:
                dados_h = json.loads(row["dados_json"]) if isinstance(row["dados_json"], str) else (row["dados_json"] or {})
            except Exception:
                dados_h = {}
            peca_h = dados_h.get("desossas", {}).get(chave_pa) if isinstance(dados_h, dict) else None
            am = _extrair_amostra_pa_de_peca(peca_h)
            if am:
                amostras.append(am)

    amostras = amostras[:janela]
    if not amostras:
        return dict(cfg["indices_pct"])

    soma_base = sum(float(a["peso_base"]) for a in amostras)
    base_def = DEFAULT_PRE_RENDIMENTO_PADRAO.get(chave_pa, DEFAULT_PRE_RENDIMENTO_PADRAO["PA_MASTERBOI"])["indices_pct"]
    q_def = float(base_def["perda_apontada"]) + float(base_def["perda_verificada"])
    ratio_ap_def = (float(base_def["perda_apontada"]) / q_def) if q_def > 0 else 0.74

    soma_ap = 0.0
    soma_ver = 0.0
    for a in amostras:
        if "perda_apontada" in a or "perda_verificada" in a:
            soma_ap += max(0.0, float(a.get("perda_apontada", 0.0)))
            soma_ver += max(0.0, float(a.get("perda_verificada", 0.0)))
        else:
            q_a = max(0.0, float(a.get("quebra_total", 0.0)))
            soma_ap += q_a * ratio_ap_def
            soma_ver += q_a * (1.0 - ratio_ap_def)

    novos = normalizar_indices_pre_rendimento(
        {
            "3366": sum(float(a.get("3366", 0.0)) for a in amostras) / soma_base,
            "6030": sum(float(a.get("6030", 0.0)) for a in amostras) / soma_base,
            "6032": sum(float(a.get("6032", 0.0)) for a in amostras) / soma_base,
            "perda_apontada": soma_ap / soma_base,
            "perda_verificada": soma_ver / soma_base,
        },
        fallback_chave=chave_pa,
    )
    if cfg.get("modo_calibragem") == "auto" or forcar_atualizacao:
        cfg["indices_pct"] = novos
    return novos


def fechar_ciclo_pa_e_virar_camara(
    state: dict,
    chave_pa: str,
    titulo_fechamento: str = "",
    operador: str = "",
) -> tuple[bool, str, dict]:
    """
    Arquiva o ciclo atual de Ponta de Agulha no histórico, recalibra a média móvel da guia
    (se em modo automático), limpa as pesagens da banca e transporta eventual saldo de caixas
    intactas na câmara para o próximo ciclo marcado como já pré-lançado no ERP.
    """
    ensure_pre_rendimento_schema(state)
    peca = state["desossas"][chave_pa]
    rec = calcular_reconciliacao_pa(state, chave_pa)

    # Prepara snapshot arquivado refletindo o peso efetivamente processado na banca
    state_arq = copy.deepcopy(state)
    peca_arq = state_arq["desossas"][chave_pa]
    peca_arq["peso_peca_str"] = f"{rec['peso_processado_kg']:g}" if rec["peso_processado_kg"] > 0 else peca_arq.get("peso_peca_str", "")
    peca_arq["custo_kg"] = rec["custo_medio_bruto_kg"] or float(peca_arq.get("custo_kg", 0.0))
    peca_arq["lote_status"] = "fechado"

    resumo = gerar_resumo_consolidado(state_arq)
    amostra_atual = _extrair_amostra_pa_de_peca(peca, peso_override=rec["peso_processado_kg"]) if rec["amostra_valida_calibragem"] else None
    if amostra_atual:
        resumo.setdefault("pa_amostras_reais", {})[chave_pa] = amostra_atual

    titulo_final = titulo_fechamento.strip() or f"Ciclo {peca['titulo']} ({agora_br().strftime('%d/%m/%Y')})"
    notas_ant = str(peca.get("notas", "")).strip()
    ok_hist, msg_hist = salvar_historico_fechamento(titulo_final, notas_ant, resumo, state_arq, operador=operador)
    if not ok_hist:
        return False, msg_hist, rec

    # Recalibra média móvel se modo automático e amostra válida
    cfg = state["pre_rendimento_padrao"][chave_pa]
    if cfg.get("modo_calibragem") == "auto" and amostra_atual:
        recalibrar_indice_historico_pa(state, chave_pa, amostra_atual=None)

    # Zera pesagens da banca
    for c in peca.get("cortes", []):
        c["pesagens"] = ""
    peca["perda_apontada_str"] = ""

    # Virada de saldo intacto na câmara (sem duplicar lançamento no ERP)
    saldo_camara = rec["saldo_camara_kg"]
    if saldo_camara > 0.005:
        uid_saldo = f"saldo_{int(agora_br().timestamp() * 1000)}"
        ref_notas = (notas_ant[:32] + "...") if len(notas_ant) > 35 else (notas_ant or "Ciclo Anterior")
        peca["nfs_ciclo"] = [
            {
                "uid": uid_saldo,
                "numero_nf": f"SALDO CÂMARA ({ref_notas})",
                "data_entrada": agora_br().strftime("%d/%m/%Y %H:%M"),
                "peso_bruto_kg": saldo_camara,
                "custo_kg_nf": rec["custo_medio_bruto_kg"],
                "custo_total_nf": rec["pre_camara"]["custo_total_nf"],
                "origem_tipo": "saldo_camara_anterior",
                "ja_pre_lancado_erp": True,
                "snapshot_pre_rendimento": rec["pre_camara"],
            }
        ]
        peca["saldo_camara_intacto_kg"] = 0.0
        peca["lote_status"] = "em_andamento"
        sincronizar_cabecalho_pa_com_nfs(peca)
    else:
        peca["nfs_ciclo"] = []
        peca["peso_peca_str"] = ""
        peca["notas"] = ""
        peca["saldo_camara_intacto_kg"] = 0.0
        peca["lote_status"] = "fechado"

    ok_save, msg_save = save_state(state, operador=operador)
    if not ok_save:
        return True, f"Ciclo arquivado! {msg_save}", rec
    return True, "Ciclo fechado, arquivado no histórico e saldo atualizado com sucesso!", rec


def _calcular_desossa_pa_consolidada(state: dict, chave_pa: str) -> dict:
    """
    Para PONTA_AGULHA e PA_MASTERBOI:
    - Se há NFs no ciclo e lote_status == 'em_andamento', retorna os pesos e custos do Pré-Rendimento
      ativo (evitando distorção na Visão Consolidada enquanto a banca pesa parcialmente).
    - Caso contrário, retorna o cálculo real da banca via calcular_desossa.
    """
    ensure_pre_rendimento_schema(state)
    peca = state["desossas"][chave_pa]
    if peca.get("nfs_ciclo") and peca.get("lote_status") == "em_andamento":
        pre = agregar_pre_rendimento_ciclo(state, chave_pa)
        rend_tot = pre["rendimento_est_kg"]
        linhas = []
        for c in pre["cortes"]:
            linhas.append({
                "codigo": int(c["codigo"]),
                "corte": c["corte"],
                "pesagens": f"{c['peso_est_kg']:g}" if c["peso_est_kg"] > 0 else "",
                "pesagens_norm": f"{c['peso_est_kg']:g}" if c["peso_est_kg"] > 0 else "",
                "qtd_pesagens": 1 if c["peso_est_kg"] > 0 else 0,
                "peso_kg": c["peso_est_kg"],
                "preco_venda": c["preco_venda"],
                "venda_total": c["venda_est_total"],
                "part_pct": (c["peso_est_kg"] / rend_tot) if rend_tot > 0 else 0.0,
                "custo_kg": c["custo_est_kg_erp"],
            })
        return {
            "peso_peca": pre["peso_bruto_kg"],
            "qtd_lotes_peca": pre["qtd_nfs"],
            "custo_kg_entrada": pre["custo_kg_nf"],
            "custo_total_entrada": pre["custo_total_nf"],
            "rendimento_total": rend_tot,
            "rendimento_pct": pre["rendimento_est_pct"],
            "perda_apontada": pre["perda_apontada_est_kg"],
            "qtd_pesagens_perda": 0,
            "perda_apontada_pct": pre["perda_apontada_est_pct"],
            "perda_verificada": pre["perda_verificada_est_kg"],
            "perda_verificada_pct": pre["perda_verificada_est_pct"],
            "venda_total": pre["venda_total_est"],
            "mkp_pct": pre["mkp_est_pct"],
            "mkd_pct": pre["mkd_est_pct"],
            "linhas": linhas,
            "usando_pre_rendimento": True,
        }

    res_real = calcular_desossa(peca, part_base="rendimento")
    res_real["usando_pre_rendimento"] = False
    return res_real


def calcular_consolidado_bovino(state: dict) -> dict:
    """
    Reproduz fielmente a Guia BOVINO:
    1ª Parte: Soma automática de DIANTEIRO + TRASEIRO + PONTA_AGULHA (Boi Casado).
    2ª Parte: Preço Médio Ponderado somando o BOVINO (1ª parte) com DIANTEIRO MASTERBOI e P. A. MASTERBOI
              (e lotes extras de traseiro se informados).
    Quando PONTA_AGULHA ou PA_MASTERBOI está com lote em andamento e NFs pré-lançadas,
    usa automaticamente o Pré-Rendimento ativo para não distorcer o custo consolidado.
    """
    ensure_pre_rendimento_schema(state)
    des = state["desossas"]
    res_diant = calcular_desossa(des["DIANTEIRO"], part_base="peca")
    res_tras = calcular_desossa(des["TRASEIRO"], part_base="rendimento")
    res_pa = _calcular_desossa_pa_consolidada(state, "PONTA_AGULHA")
    res_dm = calcular_desossa(des["DIANTEIRO_MASTERBOI"], part_base="peca")
    res_pam = _calcular_desossa_pa_consolidada(state, "PA_MASTERBOI")

    # Mapas por código de cada desossa
    map_diant = {r["codigo"]: r for r in res_diant["linhas"]}
    map_tras = {r["codigo"]: r for r in res_tras["linhas"]}
    map_pa = {r["codigo"]: r for r in res_pa["linhas"]}
    map_dm = {r["codigo"]: r for r in res_dm["linhas"]}
    map_pam = {r["codigo"]: r for r in res_pam["linhas"]}

    # Totais de Entrada do Boi Casado (T3:V6 na planilha BOVINO)
    peso_boi_casado = res_diant["peso_peca"] + res_tras["peso_peca"] + res_pa["peso_peca"]
    custo_total_boi_casado = (
        res_diant["custo_total_entrada"]
        + res_tras["custo_total_entrada"]
        + res_pa["custo_total_entrada"]
    )
    custo_kg_boi_casado = (custo_total_boi_casado / peso_boi_casado) if peso_boi_casado > 0 else 0.0

    # Ordem exata dos 23 cortes na guia BOVINO (B6:C28)
    ordem_cortes_bovino = [
        (6025, "PEITO BOVINO"),
        (6022, "LOMBO BOVINO"),
        (6029, "CARRE PAULISTA"),
        (3375, "CUPIM"),
        (34654, "MIOLO ACEM S/OSSO"),
        (34656, "PONTA DO PEITO S/OSSO"),
        (6032, "PICADINHO"),
        (6030, "CARNE MOIDA"),
        (6028, "MAO DE VACA"),
        (5670, "BIFE DE 1"),
        (6051, "OSSADA"),
        (3366, "PONTA DE AGULHA"),
        (3376, "COXAO DURO"),
        (4416, "ALCATRA"),
        (3379, "CONTRA FILE"),
        (3381, "FILE MIGNON"),
        (4624, "PICANHA"),
        (3378, "MAMINHA"),
        (2699, "COXAO MOLE"),
        (3373, "PATINHO"),
        (3329, "LAGARTO"),
        (3361, "FRALDINHA"),
        (3944, "RABADA"),
    ]

    linhas_bovino = []
    rendimento_total = 0.0
    venda_total = 0.0

    for cod, nome in ordem_cortes_bovino:
        p_d = map_diant.get(cod, {}).get("peso_kg", 0.0)
        p_t = map_tras.get(cod, {}).get("peso_kg", 0.0)
        p_pa = map_pa.get(cod, {}).get("peso_kg", 0.0)
        peso_bovino = p_d + p_t + p_pa

        # Preço de venda vem da peça correspondente
        preco_venda = (
            map_diant.get(cod, {}).get("preco_venda")
            or map_tras.get(cod, {}).get("preco_venda")
            or map_pa.get(cod, {}).get("preco_venda")
            or 0.0
        )

        venda_item = peso_bovino * preco_venda
        rendimento_total += peso_bovino
        venda_total += venda_item

        linhas_bovino.append({
            "codigo": cod,
            "corte": nome,
            "peso_dianteiro": p_d,
            "peso_traseiro": p_t,
            "peso_pa": p_pa,
            "peso_bovino": peso_bovino,
            "preco_venda": preco_venda,
            "venda_total": venda_item,
        })

    perda_apontada = res_diant["perda_apontada"] + res_tras["perda_apontada"] + res_pa["perda_apontada"]
    perda_verificada = peso_boi_casado - rendimento_total - perda_apontada

    rendimento_pct = (rendimento_total / peso_boi_casado) if peso_boi_casado > 0 else 0.0
    perda_apontada_pct = (perda_apontada / peso_boi_casado) if peso_boi_casado > 0 else 0.0
    perda_verificada_pct = (perda_verificada / peso_boi_casado) if peso_boi_casado > 0 else 0.0

    mkp_pct = ((venda_total - custo_total_boi_casado) / custo_total_boi_casado) if custo_total_boi_casado > 0 else 0.0
    mkd_pct = ((venda_total - custo_total_boi_casado) / venda_total) if venda_total > 0 else 0.0

    extras_tras = state.get("bovino_extras_traseiro", {})

    # 2ª Parte: Custo Bovino (Coluna K) e Preço Médio Ponderado com Masterboi / Extras (Colunas O, P e N)
    for l in linhas_bovino:
        cod = l["codigo"]
        l["part_pct"] = (l["peso_bovino"] / rendimento_total) if rendimento_total > 0 else 0.0
        l["custo_bovino"] = l["preco_venda"] - (l["preco_venda"] * mkd_pct)

        # Determina Peso Masterboi/Extra (Coluna O) e Custo Masterboi/Extra (Coluna P)
        if cod in (6032, 6030):
            # Picadinho e Carne Moída somam Dianteiro Masterboi + PA Masterboi
            p_dm = map_dm.get(cod, {}).get("peso_kg", 0.0)
            c_dm = map_dm.get(cod, {}).get("custo_kg", 0.0)
            p_pam = map_pam.get(cod, {}).get("peso_kg", 0.0)
            c_pam = map_pam.get(cod, {}).get("custo_kg", 0.0)
            peso_mb = p_dm + p_pam
            custo_mb = ((p_dm * c_dm) + (p_pam * c_pam)) / peso_mb if peso_mb > 0 else 0.0
            pesagens_o_str = f"{peso_mb:g}" if peso_mb > 0 else ""
            origem_mb = (
                "Desossa Masterboi (Diant. + Pré-Rend. PA)"
                if res_pam.get("usando_pre_rendimento")
                else "Desossa Masterboi (Diant. + PA)"
            )
            editavel_op = False
        elif cod == 3366:
            # Ponta de Agulha vem de P. A. Masterboi
            peso_mb = map_pam.get(cod, {}).get("peso_kg", 0.0)
            custo_mb = map_pam.get(cod, {}).get("custo_kg", 0.0)
            pesagens_o_str = f"{peso_mb:g}" if peso_mb > 0 else ""
            origem_mb = (
                "Pré-Rendimento PA Masterboi (Lote Aberto)"
                if res_pam.get("usando_pre_rendimento")
                else "Desossa PA Masterboi"
            )
            editavel_op = False
        elif cod in map_dm:
            # Demais cortes do Dianteiro vêm de Dianteiro Masterboi
            peso_mb = map_dm.get(cod, {}).get("peso_kg", 0.0)
            custo_mb = map_dm.get(cod, {}).get("custo_kg", 0.0)
            pesagens_o_str = f"{peso_mb:g}" if peso_mb > 0 else ""
            origem_mb = "Desossa Dianteiro Masterboi"
            editavel_op = False
        else:
            # Cortes exclusivos de Traseiro (linhas 18 a 28: digitados manualmente em O e P, aceitando soma ex: '200+150')
            ext = extras_tras.get(str(cod), {"pesagens": "", "peso": 0.0, "custo": 0.0})
            raw_str = ext.get("pesagens")
            if raw_str is None:
                p_val = float(ext.get("peso", 0.0))
                raw_str = f"{p_val:g}" if p_val > 0 else ""
            peso_mb, _, _, _ = parse_pesagens(raw_str)
            custo_mb = float(ext.get("custo", 0.0))
            pesagens_o_str = str(raw_str)
            origem_mb = "Compra Adicional / Caixa"
            editavel_op = True

        l["pesagens_col_o"] = pesagens_o_str
        l["peso_masterboi"] = peso_mb
        l["custo_masterboi"] = custo_mb
        l["origem_masterboi"] = origem_mb
        l["editavel_op"] = editavel_op
        l["peso_total_geral"] = l["peso_bovino"] + peso_mb

        # Preço Médio Ponderado (Coluna N = ((P*O)+(H*K))/(O+H)) em todas as linhas (incluindo L17 Ponta de Agulha)
        if (l["peso_bovino"] + peso_mb) > 0:
            l["preco_medio_final"] = (
                (l["peso_bovino"] * l["custo_bovino"]) + (peso_mb * custo_mb)
            ) / (l["peso_bovino"] + peso_mb)
        else:
            l["preco_medio_final"] = l["custo_bovino"]

    return {
        "res_dianteiro": res_diant,
        "res_traseiro": res_tras,
        "res_pa": res_pa,
        "res_dm": res_dm,
        "res_pam": res_pam,
        "peso_boi_casado": peso_boi_casado,
        "custo_kg_boi_casado": custo_kg_boi_casado,
        "custo_total_boi_casado": custo_total_boi_casado,
        "rendimento_total": rendimento_total,
        "rendimento_pct": rendimento_pct,
        "perda_apontada": perda_apontada,
        "perda_apontada_pct": perda_apontada_pct,
        "perda_verificada": perda_verificada,
        "perda_verificada_pct": perda_verificada_pct,
        "venda_total": venda_total,
        "mkp_pct": mkp_pct,
        "mkd_pct": mkd_pct,
        "pa_boi_em_pre_rendimento": bool(res_pa.get("usando_pre_rendimento", False)),
        "pa_mb_em_pre_rendimento": bool(res_pam.get("usando_pre_rendimento", False)),
        "linhas": linhas_bovino,
    }


def obter_mapa_custos_atualizados(state: dict) -> dict[int, float]:
    """
    Retorna um dicionário {codigo_corte: preco_medio_final} consolidando:
    - Cortes Bovinos (Preço Médio Final de BOVINO + MASTERBOI)
    - Cortes Suínos (Custo/KG apurado na guia SUINO)
    - Cortes Carneiro (Custo/KG apurado na guia CARNEIRO)
    """
    mapa = {}
    bov = calcular_consolidado_bovino(state)
    for l in bov["linhas"]:
        mapa[int(l["codigo"])] = round(float(l["preco_medio_final"]), 2)

    suino = calcular_desossa(state["desossas"]["SUINO"], part_base="rendimento")
    for l in suino["linhas"]:
        mapa[int(l["codigo"])] = round(float(l["custo_kg"]), 2)

    carneiro = calcular_desossa(state["desossas"]["CARNEIRO"], part_base="peca")
    for l in carneiro["linhas"]:
        mapa[int(l["codigo"])] = round(float(l["custo_kg"]), 2)

    return mapa


def calcular_receita(dados_rec: dict) -> dict:
    """
    Calcula os indicadores de uma Receita / Produção Própria
    (KIT FEIJOADA, CARNE DE SOL BOVINA/SUINA, PANELADA).
    """
    rendimento_final, qtd_pesos_rend, _, _ = parse_pesagens(dados_rec.get("rendimento_str", ""))
    preco_venda = float(dados_rec.get("preco_venda", 0.0))

    linhas = []
    peso_total_insumos = 0.0
    custo_total_insumos = 0.0

    for ing in dados_rec.get("ingredientes", []):
        peso_ing, n_pesos, _, norm_pesos = parse_pesagens(ing.get("pesagens", ""))
        custo_kg = float(ing.get("custo_kg", 0.0))
        custo_tot = peso_ing * custo_kg
        peso_total_insumos += peso_ing
        custo_total_insumos += custo_tot
        linhas.append({
            "codigo": int(ing["codigo"]),
            "ingrediente": ing["ingrediente"],
            "pesagens": ing.get("pesagens", ""),
            "pesagens_norm": norm_pesos,
            "qtd_pesagens": n_pesos,
            "peso_kg": peso_ing,
            "custo_kg": custo_kg,
            "custo_total": custo_tot,
            "prop_padrao": float(ing.get("prop_padrao", 0.0)),
        })

    for l in linhas:
        l["part_pct"] = (l["peso_kg"] / peso_total_insumos) if peso_total_insumos > 0 else 0.0

    custo_un_produzido = (custo_total_insumos / rendimento_final) if rendimento_final > 0 else 0.0
    quebra_kg = peso_total_insumos - rendimento_final
    quebra_pct = (quebra_kg / peso_total_insumos) if peso_total_insumos > 0 else 0.0

    mkp_pct = ((preco_venda - custo_un_produzido) / custo_un_produzido) if custo_un_produzido > 0 else 0.0
    mkd_pct = ((preco_venda - custo_un_produzido) / preco_venda) if preco_venda > 0 else 0.0
    venda_total_estimada = rendimento_final * preco_venda

    return {
        "codigo": dados_rec.get("codigo"),
        "produto": dados_rec.get("produto"),
        "rendimento_final": rendimento_final,
        "qtd_pesos_rend": qtd_pesos_rend,
        "preco_venda": preco_venda,
        "peso_total_insumos": peso_total_insumos,
        "custo_total_insumos": custo_total_insumos,
        "custo_un_produzido": custo_un_produzido,
        "quebra_kg": quebra_kg,
        "quebra_pct": quebra_pct,
        "mkp_pct": mkp_pct,
        "mkd_pct": mkd_pct,
        "venda_total_estimada": venda_total_estimada,
        "linhas": linhas,
    }


def calcular_caixaria(dados_cx: dict) -> dict:
    """
    Calcula as 3 tabelas da guia CAIXARIA:
    1. PERDAS: Peso * Custo -> Total da Perca (=SOMA(F4:F28))
    2. SAÍDAS: Peso (=SOMA(K4:K26)) e Total em R$ (=SOMA(M4:M26))
    3. ENTRADAS: Peso Total Entrada (=SOMA(R4:R22)), Custo Médio Saída (M27/L27) e Total Nota (R * S23).
    """
    mapa_custo_cx = {}
    linhas_perdas = []
    total_peso_perda = 0.0
    total_valor_perda = 0.0

    for item in dados_cx.get("perdas_custos", []):
        cod = int(item["codigo"])
        custo = float(item.get("custo_kg", 0.0))
        mapa_custo_cx[cod] = custo
        peso, n_pesos, _, norm_p = parse_pesagens(item.get("pesagens_perda", ""))
        tot = peso * custo
        total_peso_perda += peso
        total_valor_perda += tot
        linhas_perdas.append({
            "codigo": cod,
            "corte": item["corte"],
            "pesagens_perda": item.get("pesagens_perda", ""),
            "qtd_pesagens": n_pesos,
            "peso_kg": peso,
            "custo_kg": custo,
            "total_rs": tot,
        })

    linhas_saidas = []
    total_peso_saida = 0.0   # =SOMA(K4:K26)
    total_valor_saida = 0.0  # =SOMA(M4:M26)

    for item in dados_cx.get("saidas", []):
        cod = int(item["codigo"])
        peso, n_pesos, _, _ = parse_pesagens(item.get("pesagens_saida", ""))
        custo = mapa_custo_cx.get(cod, 0.0)
        tot = peso * custo
        total_peso_saida += peso
        total_valor_saida += tot
        linhas_saidas.append({
            "codigo": cod,
            "corte": item["corte"],
            "pesagens_saida": item.get("pesagens_saida", ""),
            "qtd_pesagens": n_pesos,
            "peso_kg": peso,
            "custo_kg": custo,
            "total_rs": tot,
        })

    # S23 = IFERROR(M27 / L27, 0)
    custo_medio_saida = (total_valor_saida / total_peso_saida) if total_peso_saida > 0 else 0.0

    linhas_entradas = []
    total_peso_entrada = 0.0  # =SOMA(R4:R22)
    total_nota_entrada = 0.0  # =SOMA(S4:S22)

    for item in dados_cx.get("entradas", []):
        cod = int(item["codigo"])
        peso, n_pesos, _, _ = parse_pesagens(item.get("pesagens_entrada", ""))
        t_nota = peso * custo_medio_saida
        custo_ref = mapa_custo_cx.get(cod, 0.0) if peso > 0 else 0.0
        total_peso_entrada += peso
        total_nota_entrada += t_nota
        linhas_entradas.append({
            "codigo": cod,
            "corte": item["corte"],
            "pesagens_entrada": item.get("pesagens_entrada", ""),
            "qtd_pesagens": n_pesos,
            "peso_kg": peso,
            "t_nota_rs": t_nota,
            "custo_medio_rateado": custo_medio_saida if peso > 0 else 0.0,
            "custo_tabela_ref": custo_ref,
        })

    return {
        "linhas_perdas": linhas_perdas,
        "total_peso_perda": total_peso_perda,
        "total_valor_perda": total_valor_perda,
        "linhas_saidas": linhas_saidas,
        "total_peso_saida": total_peso_saida,
        "total_valor_saida": total_valor_saida,
        "custo_medio_saida": custo_medio_saida,
        "linhas_entradas": linhas_entradas,
        "total_peso_entrada": total_peso_entrada,
        "total_nota_entrada": total_nota_entrada,
        "diferenca_peso": total_peso_entrada - total_peso_saida,
    }


def calcular_anotacoes(lista_anot: list) -> tuple[list[dict], float, int]:
    """Calcula a soma de pesagens de todos os itens do Tópico Unificado de Anotações."""
    linhas = []
    soma_geral_kg = 0.0
    total_tickets = 0
    for item in lista_anot:
        peso, n_pesos, _, norm_str = parse_pesagens(item.get("pesagens", ""))
        soma_geral_kg += peso
        total_tickets += n_pesos
        linhas.append({
            "codigo": int(item.get("codigo", 0)),
            "item": item.get("item", ""),
            "origem": item.get("origem", "Geral"),
            "pesagens": item.get("pesagens", ""),
            "pesagens_norm": norm_str,
            "qtd_pesagens": n_pesos,
            "peso_total_kg": peso,
            "observacao": item.get("observacao", ""),
        })
    return linhas, soma_geral_kg, total_tickets


# ==============================================================================
# EXPORTAÇÃO PROFISSIONAL MULTI-ABAS EM EXCEL (.XLSX)
# ==============================================================================

def exportar_relatorio_rendimento_excel(state: dict) -> bytes:
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        # 1. Aba BOVINO CONSOLIDADO (+ Preço Médio com Masterboi)
        bov = calcular_consolidado_bovino(state)
        df_bov = pd.DataFrame([
            {
                "Código": l["codigo"],
                "Corte": l["corte"],
                "Peso Diant. (KG)": round(l["peso_dianteiro"], 3),
                "Peso Tras. (KG)": round(l["peso_traseiro"], 3),
                "Peso PA (KG)": round(l["peso_pa"], 3),
                "Peso Boi Casado (KG)": round(l["peso_bovino"], 3),
                "(%) Part. KG": round(l["part_pct"] * 100, 2),
                "R$ Custo Bovino": round(l["custo_bovino"], 2),
                "R$ Venda": round(l["preco_venda"], 2),
                "Venda Total (R$)": round(l["venda_total"], 2),
                "Peso Masterboi/Extra (KG)": round(l["peso_masterboi"], 3),
                "Custo Masterboi/Extra (R$)": round(l["custo_masterboi"], 2),
                "PREÇO MÉDIO FINAL (R$)": round(l["preco_medio_final"], 2),
            }
            for l in bov["linhas"]
        ])
        df_bov.to_excel(writer, sheet_name="BOVINO_CONSOLIDADO", index=False)

        # 2. Abas de Desossa Individuais
        for chave, nome_aba in [
            ("DIANTEIRO", "DIANTEIRO"),
            ("TRASEIRO", "TRASEIRO"),
            ("PONTA_AGULHA", "PONTA_AGULHA"),
            ("DIANTEIRO_MASTERBOI", "DIANT_MASTERBOI"),
            ("PA_MASTERBOI", "PA_MASTERBOI"),
            ("SUINO", "SUINO"),
            ("CARNEIRO", "CARNEIRO"),
        ]:
            part_base = "peca" if chave in ("DIANTEIRO", "DIANTEIRO_MASTERBOI", "CARNEIRO") else "rendimento"
            res = calcular_desossa(state["desossas"][chave], part_base=part_base)
            df_des = pd.DataFrame([
                {
                    "Código": l["codigo"],
                    "Corte": l["corte"],
                    "Pesagens": l["pesagens"],
                    "Qtd Pesagens": l["qtd_pesagens"],
                    "Peso Total (KG)": round(l["peso_kg"], 3),
                    "(%) Part. KG": round(l["part_pct"] * 100, 2),
                    "R$ Custo": round(l["custo_kg"], 2),
                    "R$ Venda": round(l["preco_venda"], 2),
                    "Venda Total (R$)": round(l["venda_total"], 2),
                }
                for l in res["linhas"]
            ])
            df_des.to_excel(writer, sheet_name=nome_aba, index=False)

        # 3. Abas de Receitas
        for chave_rec, nome_aba in [
            ("KIT_FEIJOADA", "KIT_FEIJOADA"),
            ("CARNE_SOL_BOVINA", "CARNE_DE_SOL"),
            ("CARNE_SOL_SUINA", "CARNE_SOL_SUINA"),
            ("PANELADA", "PANELADA"),
        ]:
            res_r = calcular_receita(state["receitas"][chave_rec])
            df_r = pd.DataFrame([
                {
                    "Código": l["codigo"],
                    "Ingrediente": l["ingrediente"],
                    "Pesagens": l["pesagens"],
                    "Peso (KG)": round(l["peso_kg"], 3),
                    "R$ Custo/KG": round(l["custo_kg"], 2),
                    "R$ Custo Total": round(l["custo_total"], 2),
                    "(%) Participação": round(l["part_pct"] * 100, 2),
                }
                for l in res_r["linhas"]
            ])
            df_r.to_excel(writer, sheet_name=nome_aba, index=False)

        # 4. Aba CAIXARIA
        res_cx = calcular_caixaria(state["caixaria"])
        df_cx_perdas = pd.DataFrame(res_cx["linhas_perdas"])
        df_cx_saidas = pd.DataFrame(res_cx["linhas_saidas"])
        df_cx_entradas = pd.DataFrame(res_cx["linhas_entradas"])
        df_cx_perdas.to_excel(writer, sheet_name="CAIXARIA_PERDAS", index=False)
        df_cx_saidas.to_excel(writer, sheet_name="CAIXARIA_SAIDAS", index=False)
        df_cx_entradas.to_excel(writer, sheet_name="CAIXARIA_ENTRADAS", index=False)

        # 5. Aba ANOTAÇÕES (Miúdos & Extras)
        linhas_anot, _, _ = calcular_anotacoes(state.get("anotacoes", []))
        df_anot = pd.DataFrame([
            {
                "Código": l["codigo"],
                "Item / Corte": l["item"],
                "Grupo": l["origem"],
                "Pesagens": l["pesagens"],
                "Qtd Pesagens": l["qtd_pesagens"],
                "Peso Total (KG)": round(l["peso_total_kg"], 3),
                "Observação": l["observacao"],
            }
            for l in linhas_anot
        ])
        df_anot.to_excel(writer, sheet_name="ANOTACOES_MIUDOS", index=False)

        # 6. Aba PA_PRE_RENDIMENTO_RECONC (NFs e Reconciliação de Ponta de Agulha)
        linhas_pa_rec = []
        for chave_pa in PA_CHAVES:
            rec_pa = calcular_reconciliacao_pa(state, chave_pa)
            titulo_pa = state["desossas"][chave_pa]["titulo"]
            for l_rec in rec_pa["linhas_comparativo"]:
                linhas_pa_rec.append(
                    {
                        "Guia PA": titulo_pa,
                        "Status Lote": rec_pa["lote_status"],
                        "Peso Bruto Ciclo (KG)": rec_pa["peso_bruto_total_kg"],
                        "Saldo Câmara (KG)": rec_pa["saldo_camara_kg"],
                        "Peso Processado (KG)": rec_pa["peso_processado_kg"],
                        "Código": l_rec["codigo"],
                        "Corte": l_rec["corte"],
                        "Pré-Lançado (KG)": l_rec["peso_pre_kg"],
                        "Real Banca (KG)": l_rec["peso_real_kg"],
                        "Diferença (KG)": l_rec["delta_kg"],
                        "Custo Pré (R$/KG)": l_rec["custo_pre_kg"],
                        "Custo Real (R$/KG)": l_rec["custo_real_kg"],
                        "Ação ERP": l_rec["acao_erp"],
                    }
                )
        pd.DataFrame(linhas_pa_rec).to_excel(writer, sheet_name="PA_PRE_RENDIMENTO_RECONC", index=False)

    return output.getvalue()

