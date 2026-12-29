"""Camada de acesso a dados (Supabase PostgREST + SQLite local), cache, NF, Histórico de Perdas e Backup Integral."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import io
import json
import logging
import os
import sqlite3
from typing import Any, Callable

import openpyxl
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import streamlit as st

logger = logging.getLogger(__name__)
BRT = timezone(timedelta(hours=-3))

DB_FILE = "database.db"
EXCEL_ORIGINAL = "Preço_Médio.xlsm"
MAX_IMPORT_BYTES = 25 * 1024 * 1024  # 25 MB

FATORES_PADRAO_MAP = {
    "MARACUJA": 0.875,
    "MANGA": 0.875,
    "GOIABA": 2.5,
    "ABACAXI": 0.5,
    "MORANGO": 0.25,
    "CAFE": 5.0,
    "CAFÉ": 5.0,
    "ESCURETO": 20.0,
    "BIS": 16.0,
    "POLPA": 0.8,
    "PAO FORMA": 20.0,
    "PÃO FORMA": 20.0,
}

ITENS_ADICIONAIS = [
    (4416, "ALCATRA KG", "KG", 1.0),
    (3377, "ARANHA KG", "KG", 1.0),
    (5670, "BIFE DE 1", "KG", 1.0),
    (5709, "BUCHO BOVINO KG", "KG", 1.0),
    (6030, "CARNE MOIDA", "KG", 1.0),
    (9960, "CONTRA FILÉ BIFE DE CHORIZO KG", "KG", 1.0),
    (3379, "CONTRA FILE KG", "KG", 1.0),
    (3366, "COSTELA PONTA DE AGULHA KG", "KG", 1.0),
    (3376, "COXAO DURO KG", "KG", 1.0),
    (2699, "COXAO MOLE KG", "KG", 1.0),
    (4326, "DIANTEIRO", "KG", 1.0),
    (2669, "FIGADO BOVINO KG", "KG", 1.0),
    (3361, "FRALDINHA KG", "KG", 1.0),
    (3329, "LAGARTO KG", "KG", 1.0),
    (5716, "MAMINHA MASTERBOI KG", "KG", 1.0),
    (6028, "MAO DE VACA", "KG", 1.0),
    (4342, "MOCOTO BOVINO KG", "KG", 1.0),
    (6051, "OSSADA", "KG", 1.0),
    (3373, "PATINHO KG", "KG", 1.0),
    (6032, "PICADINHO KG", "KG", 1.0),
    (4624, "PICANHA BOVINA KG", "KG", 1.0),
    (4327, "TRASEIRO", "KG", 1.0),
]

_SYNC_STATUS: dict[str, str] = {"mode": "sqlite", "error": ""}


def _set_sync_status(mode: str, error: str = "") -> None:
    _SYNC_STATUS["mode"] = mode
    _SYNC_STATUS["error"] = error


def get_sync_status() -> dict[str, str]:
    """Retorna o estado real da última operação de banco ('online', 'sqlite', 'offline_fallback')."""
    if not is_supabase_rest():
        return {"mode": "sqlite", "error": ""}
    return dict(_SYNC_STATUS)


def get_supabase_credentials() -> tuple[str, str]:
    """Busca SUPABASE_URL e SUPABASE_KEY nas variáveis de ambiente ou no st.secrets."""
    url = os.environ.get("SUPABASE_URL", "").strip()
    key = os.environ.get("SUPABASE_KEY", "").strip()
    if url and key:
        return url.rstrip("/"), key
    try:
        url = str(st.secrets.get("SUPABASE_URL", "")).strip()
        key = str(st.secrets.get("SUPABASE_KEY", "")).strip()
        if url and key:
            return url.rstrip("/"), key
    except Exception:
        pass
    return "", ""


def is_supabase_rest() -> bool:
    """Retorna True se Supabase REST estiver configurado e não desabilitado para testes."""
    if os.environ.get("DISABLE_SUPABASE", "").strip() == "1":
        return False
    url, key = get_supabase_credentials()
    return bool(url and key)


def is_supabase_configured() -> bool:
    return is_supabase_rest()


def _rest_headers(prefer: str = "") -> dict[str, str]:
    _, key = get_supabase_credentials()
    h = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    if prefer:
        h["Prefer"] = prefer
    return h


@st.cache_resource
def get_http_session() -> requests.Session:
    """Mantém pool de conexões HTTP/TLS reutilizável para o Supabase PostgREST."""
    session = requests.Session()
    retry = Retry(
        total=2,
        backoff_factor=0.3,
        status_forcelist=[502, 503, 504],
        allowed_methods=["GET"],
    )
    adapter = HTTPAdapter(max_retries=retry, pool_connections=10, pool_maxsize=10)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def get_connection() -> sqlite3.Connection:
    """Retorna conexão com SQLite local."""
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Inicializa as tabelas locais do SQLite e executa migração inicial se vazia."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS produtos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            codigo INTEGER NOT NULL,
            descricao TEXT NOT NULL UNIQUE,
            unidade TEXT NOT NULL,
            fator_conversao REAL NOT NULL DEFAULT 1.0,
            custo_padrao REAL NOT NULL DEFAULT 0.0
        )
        """
    )
    try:
        cursor.execute("ALTER TABLE produtos ADD COLUMN custo_padrao REAL NOT NULL DEFAULT 0.0")
    except Exception:
        pass

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS nota_fiscal (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            codigo INTEGER,
            descricao TEXT NOT NULL,
            quantidade REAL NOT NULL,
            valor_unitario REAL NOT NULL,
            valor_total REAL NOT NULL,
            data_registro TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS notas_perda_historico (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            titulo TEXT NOT NULL,
            origem TEXT NOT NULL DEFAULT 'Planilha',
            operador TEXT NOT NULL DEFAULT '',
            qtd_arquivos INTEGER NOT NULL DEFAULT 1,
            qtd_itens INTEGER NOT NULL DEFAULT 0,
            valor_total REAL NOT NULL DEFAULT 0.0,
            valor_alvo REAL NOT NULL DEFAULT 0.0,
            tolerancia_pct REAL NOT NULL DEFAULT 20.0,
            resumo_json TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            data_registro TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS notas_perda_exclusoes_historico (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lote_id_original INTEGER,
            titulo TEXT NOT NULL,
            origem TEXT NOT NULL DEFAULT 'Planilha',
            operador TEXT NOT NULL DEFAULT '',
            motivo TEXT NOT NULL DEFAULT '',
            observacao TEXT NOT NULL DEFAULT '',
            qtd_arquivos INTEGER NOT NULL DEFAULT 0,
            qtd_itens INTEGER NOT NULL DEFAULT 0,
            valor_total REAL NOT NULL DEFAULT 0.0,
            notas_concluidas TEXT NOT NULL DEFAULT '0/0',
            valor_ja_lancado REAL NOT NULL DEFAULT 0.0,
            data_exclusao TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.commit()

    cursor.execute("SELECT COUNT(*) FROM produtos")
    count_prod = cursor.fetchone()[0]
    if count_prod == 0 and os.path.exists(EXCEL_ORIGINAL):
        migrar_dados_excel(conn)

    conn.close()


@st.cache_resource
def init_db_once(db_path: str) -> bool:
    """Inicializa tabelas locais uma única vez por arquivo de banco."""
    init_db()
    return True


def clear_caches() -> None:
    """Invalida os caches de leitura após qualquer alteração."""
    _fetch_produtos_cached.clear()
    _fetch_nota_fiscal_cached.clear()
    _fetch_hist_perda_cached.clear()
    _fetch_hist_exclusoes_perda_cached.clear()


def identificar_fator_padrao(descricao: str) -> float:
    desc_upper = descricao.upper()
    for chave, fator in FATORES_PADRAO_MAP.items():
        if chave in desc_upper:
            return float(fator)
    return 1.0


def migrar_dados_excel(conn: sqlite3.Connection) -> None:
    """Importa os produtos e itens da planilha original para a base local."""
    try:
        wb = openpyxl.load_workbook(EXCEL_ORIGINAL, data_only=True)
        cursor = conn.cursor()

        if "Produtos" in wb.sheetnames:
            ws_prod = wb["Produtos"]
            produtos_para_inserir = []
            for r in range(2, ws_prod.max_row + 1):
                desc = ws_prod.cell(r, 1).value
                emb = ws_prod.cell(r, 2).value
                cod = ws_prod.cell(r, 3).value
                if desc and cod is not None:
                    desc_str = str(desc).strip()
                    emb_str = str(emb).strip() if emb else "UN"
                    cod_int = int(cod)
                    fator = identificar_fator_padrao(desc_str)
                    produtos_para_inserir.append((cod_int, desc_str, emb_str, fator))

            todos_produtos = produtos_para_inserir + list(ITENS_ADICIONAIS)
            cursor.executemany(
                """
                INSERT OR IGNORE INTO produtos (codigo, descricao, unidade, fator_conversao)
                VALUES (?, ?, ?, ?)
                """,
                todos_produtos,
            )

        if "Calculadora" in wb.sheetnames:
            ws_calc = wb["Calculadora"]
            itens_nota = []
            for r in range(7, 45):
                cod = ws_calc.cell(r, 11).value
                desc = ws_calc.cell(r, 12).value
                qtd = ws_calc.cell(r, 13).value
                v_unid = ws_calc.cell(r, 14).value
                v_total = ws_calc.cell(r, 15).value
                if desc and str(desc).strip() != "":
                    try:
                        cod_val = int(cod) if cod is not None else None
                        qtd_val = float(qtd) if qtd is not None else 0.0
                        v_unid_val = float(v_unid) if v_unid is not None else 0.0
                        v_total_val = float(v_total) if v_total is not None else (qtd_val * v_unid_val)
                        itens_nota.append((cod_val, str(desc).strip(), qtd_val, v_unid_val, v_total_val))
                    except (ValueError, TypeError):
                        pass

            if itens_nota:
                cursor.executemany(
                    """
                    INSERT INTO nota_fiscal (codigo, descricao, quantidade, valor_unitario, valor_total)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    itens_nota,
                )

        conn.commit()
    except Exception as e:
        logger.warning("Erro ao migrar dados iniciais do Excel: %s", e)


# ==============================================================================
# OPERAÇÕES DE PRODUTOS (CATÁLOGO)
# ==============================================================================

@st.cache_data(ttl="60s", max_entries=8)
def _fetch_produtos_cached(db_key: str, use_supa: bool) -> pd.DataFrame:
    cols = ["id", "codigo", "descricao", "unidade", "fator_conversao", "custo_padrao"]
    if use_supa:
        url, _ = get_supabase_credentials()
        try:
            r = get_http_session().get(
                f"{url}/rest/v1/produtos",
                params={"select": ",".join(cols), "order": "descricao.asc"},
                headers=_rest_headers(),
                timeout=8,
            )
            if r.status_code == 200:
                _set_sync_status("online")
                rows = r.json()
                if rows:
                    df = pd.DataFrame(rows)
                    if "custo_padrao" not in df.columns:
                        df["custo_padrao"] = 0.0
                    return df[cols]
                return pd.DataFrame(columns=cols)
            logger.warning("Supabase get_produtos status %s", r.status_code)
            _set_sync_status("offline_fallback", f"HTTP {r.status_code}")
        except Exception as e:
            logger.warning("Supabase get_produtos falha: %s", e)
            _set_sync_status("offline_fallback", "Falha de conexão com Supabase")

    init_db_once(db_key)
    conn = get_connection()
    try:
        df = pd.read_sql_query(
            "SELECT id, codigo, descricao, unidade, fator_conversao, COALESCE(custo_padrao, 0.0) AS custo_padrao "
            "FROM produtos ORDER BY descricao ASC",
            conn,
        )
        return df
    finally:
        conn.close()


def get_produtos() -> pd.DataFrame:
    return _fetch_produtos_cached(DB_FILE, is_supabase_rest()).copy()


def add_produto(
    codigo: int,
    descricao: str,
    unidade: str,
    fator_conversao: float,
    custo_padrao: float = 0.0,
) -> tuple[bool, str]:
    payload = {
        "codigo": int(codigo),
        "descricao": descricao.strip(),
        "unidade": unidade.strip().upper(),
        "fator_conversao": float(fator_conversao),
        "custo_padrao": float(custo_padrao),
    }
    if not payload["descricao"]:
        return False, "A descrição do produto é obrigatória."

    if is_supabase_rest():
        url, _ = get_supabase_credentials()
        try:
            r = get_http_session().post(
                f"{url}/rest/v1/produtos",
                headers=_rest_headers("return=representation"),
                json=payload,
                timeout=8,
            )
            if r.status_code in (200, 201):
                _set_sync_status("online")
                clear_caches()
                return True, "Produto cadastrado no Supabase com sucesso!"
            if r.status_code == 409 or "duplicate" in r.text.lower():
                return False, "Já existe um produto cadastrado com esta descrição."
            logger.warning("Erro Supabase add_produto (%s): %s", r.status_code, r.text)
            return False, "Não foi possível cadastrar o produto no servidor."
        except Exception as e:
            logger.warning("Exceção Supabase add_produto: %s", e)
            _set_sync_status("offline_fallback", "Falha de conexão com Supabase")
            return False, "Falha de comunicação com o Supabase. Tente novamente."

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO produtos (codigo, descricao, unidade, fator_conversao, custo_padrao)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                payload["codigo"],
                payload["descricao"],
                payload["unidade"],
                payload["fator_conversao"],
                payload["custo_padrao"],
            ),
        )
        conn.commit()
        clear_caches()
        return True, "Produto cadastrado com sucesso!"
    except sqlite3.IntegrityError:
        return False, "Já existe um produto cadastrado com esta descrição."
    except Exception as e:
        logger.warning("Erro SQLite add_produto: %s", e)
        return False, "Erro ao cadastrar produto no banco local."
    finally:
        conn.close()


def update_produto(
    id_prod: int,
    codigo: int,
    descricao: str,
    unidade: str,
    fator_conversao: float,
    custo_padrao: float = 0.0,
) -> tuple[bool, str]:
    payload = {
        "codigo": int(codigo),
        "descricao": descricao.strip(),
        "unidade": unidade.strip().upper(),
        "fator_conversao": float(fator_conversao),
        "custo_padrao": float(custo_padrao),
    }
    if is_supabase_rest():
        url, _ = get_supabase_credentials()
        try:
            r = get_http_session().patch(
                f"{url}/rest/v1/produtos",
                params={"id": f"eq.{int(id_prod)}"},
                headers=_rest_headers(),
                json=payload,
                timeout=8,
            )
            if r.status_code in (200, 204):
                _set_sync_status("online")
                clear_caches()
                return True, "Produto atualizado com sucesso!"
            logger.warning("Erro Supabase update_produto (%s): %s", r.status_code, r.text)
            return False, "Não foi possível atualizar o produto no servidor."
        except Exception as e:
            logger.warning("Exceção Supabase update_produto: %s", e)
            _set_sync_status("offline_fallback", "Falha de conexão com Supabase")
            return False, "Falha de comunicação com o Supabase."

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            UPDATE produtos
            SET codigo = ?, descricao = ?, unidade = ?, fator_conversao = ?, custo_padrao = ?
            WHERE id = ?
            """,
            (
                payload["codigo"],
                payload["descricao"],
                payload["unidade"],
                payload["fator_conversao"],
                payload["custo_padrao"],
                int(id_prod),
            ),
        )
        conn.commit()
        clear_caches()
        return True, "Produto atualizado com sucesso!"
    except Exception as e:
        logger.warning("Erro SQLite update_produto: %s", e)
        return False, "Erro ao atualizar produto no banco local."
    finally:
        conn.close()


def upsert_produtos_batch(itens: list[dict[str, Any]]) -> tuple[bool, str, int]:
    """Atualiza somente os registros modificados no catálogo."""
    if not itens:
        return True, "Nenhuma alteração detectada.", 0
    salvos = 0
    erros = 0
    for item in itens:
        ok, _ = update_produto(
            id_prod=int(item["id"]),
            codigo=int(item["codigo"]),
            descricao=str(item["descricao"]),
            unidade=str(item["unidade"]),
            fator_conversao=float(item["fator_conversao"]),
            custo_padrao=float(item.get("custo_padrao", 0.0)),
        )
        if ok:
            salvos += 1
        else:
            erros += 1
    clear_caches()
    if erros > 0 and salvos == 0:
        return False, "Falha ao salvar alterações no catálogo.", 0
    if erros > 0:
        return True, f"{salvos} registro(s) atualizado(s); {erros} falha(s).", salvos
    return True, f"{salvos} registro(s) atualizado(s) com sucesso!", salvos


def update_custo_padrao_por_codigo(codigo: int, custo_padrao: float) -> None:
    """Atualiza o custo_padrao de um produto no catálogo pelo seu código."""
    if is_supabase_rest():
        url, _ = get_supabase_credentials()
        try:
            r = get_http_session().patch(
                f"{url}/rest/v1/produtos",
                params={"codigo": f"eq.{int(codigo)}"},
                headers=_rest_headers(),
                json={"custo_padrao": float(custo_padrao)},
                timeout=6,
            )
            if r.status_code in (200, 204):
                _set_sync_status("online")
                clear_caches()
                return
        except Exception as e:
            logger.warning("Aviso update_custo_padrao_por_codigo Supabase: %s", e)
    init_db_once(DB_FILE)
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "UPDATE produtos SET custo_padrao = ? WHERE codigo = ?",
            (float(custo_padrao), int(codigo)),
        )
        conn.commit()
    except Exception as e:
        logger.warning("Aviso update_custo_padrao_por_codigo SQLite: %s", e)
    finally:
        conn.close()
    clear_caches()


def delete_produto(id_prod: int) -> tuple[bool, str]:
    if is_supabase_rest():
        url, _ = get_supabase_credentials()
        try:
            r = get_http_session().delete(
                f"{url}/rest/v1/produtos",
                params={"id": f"eq.{int(id_prod)}"},
                headers=_rest_headers(),
                timeout=8,
            )
            if r.status_code in (200, 204):
                _set_sync_status("online")
                clear_caches()
                return True, "Produto excluído com sucesso!"
            logger.warning("Erro Supabase delete_produto (%s): %s", r.status_code, r.text)
            return False, "Não foi possível excluir o produto no servidor."
        except Exception as e:
            logger.warning("Exceção Supabase delete_produto: %s", e)
            return False, "Falha de comunicação com o Supabase."

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM produtos WHERE id = ?", (int(id_prod),))
        conn.commit()
        clear_caches()
        return True, "Produto excluído com sucesso!"
    except Exception as e:
        logger.warning("Erro SQLite delete_produto: %s", e)
        return False, "Erro ao excluir produto no banco local."
    finally:
        conn.close()


# ==============================================================================
# OPERAÇÕES DE NOTA FISCAL
# ==============================================================================

@st.cache_data(ttl="60s", max_entries=8)
def _fetch_nota_fiscal_cached(db_key: str, use_supa: bool) -> pd.DataFrame:
    cols = ["id", "codigo", "descricao", "quantidade", "valor_unitario", "valor_total", "data_registro"]
    if use_supa:
        url, _ = get_supabase_credentials()
        try:
            r = get_http_session().get(
                f"{url}/rest/v1/nota_fiscal",
                params={"select": ",".join(cols), "order": "id.asc"},
                headers=_rest_headers(),
                timeout=8,
            )
            if r.status_code == 200:
                _set_sync_status("online")
                rows = r.json()
                return pd.DataFrame(rows)[cols] if rows else pd.DataFrame(columns=cols)
            _set_sync_status("offline_fallback", f"HTTP {r.status_code}")
        except Exception as e:
            logger.warning("Supabase get_nota_fiscal falha: %s", e)
            _set_sync_status("offline_fallback", "Falha de conexão com Supabase")

    init_db_once(db_key)
    conn = get_connection()
    try:
        return pd.read_sql_query(
            "SELECT id, codigo, descricao, quantidade, valor_unitario, valor_total, data_registro "
            "FROM nota_fiscal ORDER BY id ASC",
            conn,
        )
    finally:
        conn.close()


def get_nota_fiscal() -> pd.DataFrame:
    return _fetch_nota_fiscal_cached(DB_FILE, is_supabase_rest()).copy()


def add_item_nota(
    codigo: int | None,
    descricao: str,
    quantidade: float,
    valor_unitario: float,
    valor_total: float,
) -> tuple[bool, str]:
    payload = {
        "codigo": int(codigo) if codigo is not None else None,
        "descricao": descricao.strip(),
        "quantidade": float(quantidade),
        "valor_unitario": float(valor_unitario),
        "valor_total": float(valor_total),
    }
    if is_supabase_rest():
        url, _ = get_supabase_credentials()
        try:
            r = get_http_session().post(
                f"{url}/rest/v1/nota_fiscal",
                headers=_rest_headers(),
                json=payload,
                timeout=8,
            )
            if r.status_code in (200, 201):
                _set_sync_status("online")
                clear_caches()
                return True, "Item salvo na nota fiscal com sucesso!"
            logger.warning("Erro Supabase add_item_nota (%s): %s", r.status_code, r.text)
            return False, "Não foi possível salvar o item na nota fiscal."
        except Exception as e:
            logger.warning("Exceção Supabase add_item_nota: %s", e)
            return False, "Falha de comunicação com o Supabase."

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO nota_fiscal (codigo, descricao, quantidade, valor_unitario, valor_total)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                payload["codigo"],
                payload["descricao"],
                payload["quantidade"],
                payload["valor_unitario"],
                payload["valor_total"],
            ),
        )
        conn.commit()
        clear_caches()
        return True, "Item salvo na nota fiscal com sucesso!"
    except Exception as e:
        logger.warning("Erro SQLite add_item_nota: %s", e)
        return False, "Erro ao salvar item na nota fiscal."
    finally:
        conn.close()


def update_item_nota(
    id_item: int,
    codigo: int | None,
    descricao: str,
    quantidade: float,
    valor_unitario: float,
    valor_total: float,
) -> tuple[bool, str]:
    payload = {
        "codigo": int(codigo) if codigo is not None else None,
        "descricao": descricao.strip(),
        "quantidade": float(quantidade),
        "valor_unitario": float(valor_unitario),
        "valor_total": float(valor_total),
    }
    if is_supabase_rest():
        url, _ = get_supabase_credentials()
        try:
            r = get_http_session().patch(
                f"{url}/rest/v1/nota_fiscal",
                params={"id": f"eq.{int(id_item)}"},
                headers=_rest_headers(),
                json=payload,
                timeout=8,
            )
            if r.status_code in (200, 204):
                _set_sync_status("online")
                clear_caches()
                return True, "Item da nota fiscal atualizado!"
            logger.warning("Erro Supabase update_item_nota (%s): %s", r.status_code, r.text)
            return False, "Não foi possível atualizar o item da nota fiscal."
        except Exception as e:
            logger.warning("Exceção Supabase update_item_nota: %s", e)
            return False, "Falha de comunicação com o Supabase."

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            UPDATE nota_fiscal
            SET codigo = ?, descricao = ?, quantidade = ?, valor_unitario = ?, valor_total = ?
            WHERE id = ?
            """,
            (
                payload["codigo"],
                payload["descricao"],
                payload["quantidade"],
                payload["valor_unitario"],
                payload["valor_total"],
                int(id_item),
            ),
        )
        conn.commit()
        clear_caches()
        return True, "Item da nota fiscal atualizado!"
    except Exception as e:
        logger.warning("Erro SQLite update_item_nota: %s", e)
        return False, "Erro ao atualizar item da nota fiscal."
    finally:
        conn.close()


def delete_item_nota(id_item: int) -> tuple[bool, str]:
    if is_supabase_rest():
        url, _ = get_supabase_credentials()
        try:
            r = get_http_session().delete(
                f"{url}/rest/v1/nota_fiscal",
                params={"id": f"eq.{int(id_item)}"},
                headers=_rest_headers(),
                timeout=8,
            )
            if r.status_code in (200, 204):
                _set_sync_status("online")
                clear_caches()
                return True, "Item removido com sucesso!"
            logger.warning("Erro Supabase delete_item_nota (%s): %s", r.status_code, r.text)
            return False, "Não foi possível remover o item."
        except Exception as e:
            logger.warning("Exceção Supabase delete_item_nota: %s", e)
            return False, "Falha de comunicação com o Supabase."

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM nota_fiscal WHERE id = ?", (int(id_item),))
        conn.commit()
        clear_caches()
        return True, "Item removido com sucesso!"
    except Exception as e:
        logger.warning("Erro SQLite delete_item_nota: %s", e)
        return False, "Erro ao remover item."
    finally:
        conn.close()


def replace_items_nota_por_codigo(itens: list[dict[str, Any]]) -> tuple[bool, str, int]:
    """Substitui itens da NF que já existam pelo mesmo código e insere os novos."""
    df_atual = get_nota_fiscal()
    mapa_existente: dict[int, int] = {}
    if not df_atual.empty:
        for _, row in df_atual.iterrows():
            if pd.notna(row.get("codigo")):
                mapa_existente[int(row["codigo"])] = int(row["id"])

    processados = 0
    for it in itens:
        cod = int(it["codigo"]) if it.get("codigo") is not None else None
        if cod is not None and cod in mapa_existente:
            ok, _ = update_item_nota(
                id_item=mapa_existente[cod],
                codigo=cod,
                descricao=str(it["descricao"]),
                quantidade=float(it["quantidade"]),
                valor_unitario=float(it["valor_unitario"]),
                valor_total=float(it["valor_total"]),
            )
        else:
            ok, _ = add_item_nota(
                codigo=cod,
                descricao=str(it["descricao"]),
                quantidade=float(it["quantidade"]),
                valor_unitario=float(it["valor_unitario"]),
                valor_total=float(it["valor_total"]),
            )
        if ok:
            processados += 1
    return True, f"{processados} item(ns) consolidado(s) na Nota Fiscal.", processados


def clear_nota_fiscal() -> tuple[bool, str]:
    if is_supabase_rest():
        url, _ = get_supabase_credentials()
        try:
            r = get_http_session().delete(
                f"{url}/rest/v1/nota_fiscal",
                params={"id": "gt.0"},
                headers=_rest_headers(),
                timeout=8,
            )
            if r.status_code in (200, 204):
                _set_sync_status("online")
                clear_caches()
                return True, "Nota fiscal limpa com sucesso!"
            logger.warning("Erro Supabase clear_nota_fiscal (%s): %s", r.status_code, r.text)
            return False, "Não foi possível limpar a nota fiscal no servidor."
        except Exception as e:
            logger.warning("Exceção Supabase clear_nota_fiscal: %s", e)
            return False, "Falha de comunicação com o Supabase."

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM nota_fiscal")
        conn.commit()
        clear_caches()
        return True, "Nota fiscal limpa com sucesso!"
    except Exception as e:
        logger.warning("Erro SQLite clear_nota_fiscal: %s", e)
        return False, "Erro ao limpar nota fiscal."
    finally:
        conn.close()


# ==============================================================================
# HISTÓRICO DE LOTES DE NOTAS DE PERDA (COM FALLBACK CLOUD EM rendimento_estado)
# ==============================================================================

_HIST_PERDA_COLS = [
    "id", "titulo", "origem", "operador", "qtd_arquivos", "qtd_itens",
    "valor_total", "valor_alvo", "tolerancia_pct", "resumo_json", "payload_json", "data_registro",
]

_HIST_EXCLUSAO_PERDA_COLS = [
    "id", "lote_id_original", "titulo", "origem", "operador", "motivo", "observacao",
    "qtd_arquivos", "qtd_itens", "valor_total", "notas_concluidas", "valor_ja_lancado", "data_exclusao",
]


def _listar_perdas_cloud_fallback() -> pd.DataFrame:
    """Lê os lotes de Notas de Perda armazenados no fallback cloud (rendimento_estado)."""
    import rendimento_engine as reng

    state = reng.load_state()
    lista = state.get("notas_perda_historico_cloud", [])
    if not isinstance(lista, list) or not lista:
        return pd.DataFrame(columns=_HIST_PERDA_COLS)
    rows_norm = []
    for item in lista:
        if not isinstance(item, dict):
            continue
        rows_norm.append({c: item.get(c) for c in _HIST_PERDA_COLS})
    if not rows_norm:
        return pd.DataFrame(columns=_HIST_PERDA_COLS)
    df = pd.DataFrame(rows_norm)[_HIST_PERDA_COLS]
    return df.sort_values("id", ascending=False).reset_index(drop=True)


def _upsert_perda_cloud_fallback(
    registro: dict[str, Any],
    lote_id: int | None = None,
    operador: str = "",
) -> tuple[bool, str, int | None]:
    """Grava ou atualiza um lote de Notas de Perda dentro de rendimento_estado (Supabase HTTP 200)."""
    import rendimento_engine as reng

    id_holder: list[int] = []
    agora_iso = datetime.now(BRT).strftime("%Y-%m-%d %H:%M:%S")

    def _mut(s: dict[str, Any]) -> None:
        lista = s.setdefault("notas_perda_historico_cloud", [])
        if not isinstance(lista, list):
            lista = []
            s["notas_perda_historico_cloud"] = lista

        if lote_id is not None:
            for item in lista:
                if isinstance(item, dict) and int(item.get("id", -1)) == int(lote_id):
                    item["titulo"] = registro["titulo"]
                    item["resumo_json"] = registro["resumo_json"]
                    item["payload_json"] = registro["payload_json"]
                    item["qtd_arquivos"] = registro["qtd_arquivos"]
                    item["qtd_itens"] = registro["qtd_itens"]
                    item["valor_total"] = registro["valor_total"]
                    item["valor_alvo"] = registro["valor_alvo"]
                    item["tolerancia_pct"] = registro["tolerancia_pct"]
                    id_holder.append(int(lote_id))
                    return

        max_id = max((int(it.get("id", 0) or 0) for it in lista if isinstance(it, dict)), default=0)
        novo_id = max_id + 1
        novo_reg = dict(registro)
        novo_reg["id"] = novo_id
        novo_reg["data_registro"] = agora_iso
        lista.insert(0, novo_reg)
        # Mantém os 25 lotes mais recentes para manter rendimento_estado leve
        if len(lista) > 25:
            del lista[25:]
        id_holder.append(novo_id)

    fresh, ok, _ = reng.update_state_atomic(_mut, operador=operador or registro.get("operador", "Admin"))
    try:
        if "rend_state" in st.session_state:
            st.session_state["rend_state"] = fresh
    except Exception:
        pass
    clear_caches()
    id_res = id_holder[0] if id_holder else lote_id
    if ok:
        return True, "Progresso do lote sincronizado na nuvem (Supabase)!", id_res
    return True, "Progresso do lote salvo localmente (contingência).", id_res


def _excluir_perda_cloud_fallback(id_lote: int) -> tuple[bool, str]:
    import rendimento_engine as reng

    removido = [False]

    def _mut(s: dict[str, Any]) -> None:
        lista = s.get("notas_perda_historico_cloud", [])
        if not isinstance(lista, list):
            return
        antes = len(lista)
        s["notas_perda_historico_cloud"] = [
            it for it in lista if not (isinstance(it, dict) and int(it.get("id", -1)) == int(id_lote))
        ]
        removido[0] = len(s["notas_perda_historico_cloud"]) < antes

    fresh, _, _ = reng.update_state_atomic(_mut, operador="Admin")
    try:
        if "rend_state" in st.session_state:
            st.session_state["rend_state"] = fresh
    except Exception:
        pass
    clear_caches()
    if removido[0]:
        return True, "Lote de perda excluído do histórico!"
    return False, "Lote não encontrado para exclusão."


def salvar_lote_nota_perda(
    titulo: str,
    origem: str,
    operador: str,
    qtd_arquivos: int,
    qtd_itens: int,
    valor_total: float,
    valor_alvo: float,
    tolerancia_pct: float,
    resumo: list[dict[str, Any]],
    payload: dict[str, Any],
) -> tuple[bool, str]:
    """Grava um lote de Notas de Perda no Supabase e/ou SQLite para auditoria e re-download."""
    registro = {
        "titulo": titulo.strip() or f"Lote Perda {datetime.now(BRT).strftime('%d/%m/%Y %H:%M')}",
        "origem": origem.strip() or "Planilha",
        "operador": operador.strip() or "Admin",
        "qtd_arquivos": int(qtd_arquivos),
        "qtd_itens": int(qtd_itens),
        "valor_total": float(valor_total),
        "valor_alvo": float(valor_alvo),
        "tolerancia_pct": float(tolerancia_pct),
        "resumo_json": json.dumps(resumo, ensure_ascii=False),
        "payload_json": json.dumps(payload, ensure_ascii=False),
    }

    if is_supabase_rest():
        url, _ = get_supabase_credentials()
        try:
            r = get_http_session().post(
                f"{url}/rest/v1/notas_perda_historico",
                headers=_rest_headers(),
                json=registro,
                timeout=10,
            )
            if r.status_code in (200, 201):
                _set_sync_status("online")
                clear_caches()
                return True, "Lote salvo no Histórico de Notas de Perda (Supabase)!"
            if r.status_code == 404:
                ok_fb, msg_fb, _ = _upsert_perda_cloud_fallback(registro, lote_id=None, operador=operador)
                return ok_fb, msg_fb
            logger.warning("Erro Supabase salvar_lote_nota_perda (%s): %s", r.status_code, r.text)
            return False, "Não foi possível gravar o lote no Supabase. Verifique se a tabela notas_perda_historico foi criada."
        except Exception as e:
            logger.warning("Exceção Supabase salvar_lote_nota_perda: %s", e)
            return False, "Falha de comunicação com o Supabase."

    init_db_once(DB_FILE)
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO notas_perda_historico (
                titulo, origem, operador, qtd_arquivos, qtd_itens,
                valor_total, valor_alvo, tolerancia_pct, resumo_json, payload_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                registro["titulo"],
                registro["origem"],
                registro["operador"],
                registro["qtd_arquivos"],
                registro["qtd_itens"],
                registro["valor_total"],
                registro["valor_alvo"],
                registro["tolerancia_pct"],
                registro["resumo_json"],
                registro["payload_json"],
            ),
        )
        conn.commit()
        clear_caches()
        return True, "Lote salvo no Histórico de Notas de Perda!"
    except Exception as e:
        logger.warning("Erro SQLite salvar_lote_nota_perda: %s", e)
        return False, "Erro ao salvar lote de perda no banco local."
    finally:
        conn.close()


def salvar_ou_atualizar_lote_nota_perda(
    titulo: str,
    origem: str,
    operador: str,
    qtd_arquivos: int,
    qtd_itens: int,
    valor_total: float,
    valor_alvo: float,
    tolerancia_pct: float,
    resumo: list[dict[str, Any]],
    payload: dict[str, Any],
    lote_id: int | None = None,
) -> tuple[bool, str, int | None]:
    """
    Insere um novo lote de Notas de Perda (retornando seu ID) ou atualiza in-place
    o progresso/checklist de um lote já salvo (`lote_id`) sem duplicar registros no histórico.
    """
    titulo_limpo = titulo.strip() or f"Lote Perda {datetime.now(BRT).strftime('%d/%m/%Y %H:%M')}"
    registro = {
        "titulo": titulo_limpo,
        "origem": origem.strip() or "Planilha",
        "operador": operador.strip() or "Admin",
        "qtd_arquivos": int(qtd_arquivos),
        "qtd_itens": int(qtd_itens),
        "valor_total": float(valor_total),
        "valor_alvo": float(valor_alvo),
        "tolerancia_pct": float(tolerancia_pct),
        "resumo_json": json.dumps(resumo, ensure_ascii=False),
        "payload_json": json.dumps(payload, ensure_ascii=False),
    }

    if is_supabase_rest():
        url, _ = get_supabase_credentials()
        try:
            session = get_http_session()
            if lote_id is not None:
                r = session.patch(
                    f"{url}/rest/v1/notas_perda_historico",
                    params={"id": f"eq.{int(lote_id)}"},
                    headers=_rest_headers("return=representation"),
                    json={
                        "titulo": registro["titulo"],
                        "resumo_json": registro["resumo_json"],
                        "payload_json": registro["payload_json"],
                    },
                    timeout=10,
                )
                if r.status_code in (200, 204):
                    _set_sync_status("online")
                    clear_caches()
                    return True, "Progresso do lote atualizado no Supabase!", int(lote_id)
                if r.status_code == 404:
                    return _upsert_perda_cloud_fallback(registro, lote_id=lote_id, operador=operador)

            r_ins = session.post(
                f"{url}/rest/v1/notas_perda_historico",
                headers=_rest_headers("return=representation"),
                json=registro,
                timeout=10,
            )
            if r_ins.status_code in (200, 201):
                _set_sync_status("online")
                clear_caches()
                rows_ins = r_ins.json() if r_ins.text else []
                novo_id = int(rows_ins[0]["id"]) if isinstance(rows_ins, list) and rows_ins and "id" in rows_ins[0] else None
                return True, "Lote salvo no Histórico de Notas de Perda (Supabase)!", novo_id
            if r_ins.status_code == 404:
                return _upsert_perda_cloud_fallback(registro, lote_id=lote_id, operador=operador)
            logger.warning("Erro Supabase salvar_ou_atualizar_lote_nota_perda (%s): %s", r_ins.status_code, r_ins.text)
            return False, "Não foi possível gravar o lote no Supabase.", lote_id
        except Exception as e:
            logger.warning("Exceção Supabase salvar_ou_atualizar_lote_nota_perda: %s", e)
            return False, "Falha de comunicação com o Supabase.", lote_id

    init_db_once(DB_FILE)
    conn = get_connection()
    cursor = conn.cursor()
    try:
        if lote_id is not None:
            cursor.execute(
                """
                UPDATE notas_perda_historico
                SET titulo = ?, resumo_json = ?, payload_json = ?
                WHERE id = ?
                """,
                (registro["titulo"], registro["resumo_json"], registro["payload_json"], int(lote_id)),
            )
            if cursor.rowcount > 0:
                conn.commit()
                clear_caches()
                return True, "Progresso do lote atualizado com sucesso!", int(lote_id)

        cursor.execute(
            """
            INSERT INTO notas_perda_historico (
                titulo, origem, operador, qtd_arquivos, qtd_itens,
                valor_total, valor_alvo, tolerancia_pct, resumo_json, payload_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                registro["titulo"],
                registro["origem"],
                registro["operador"],
                registro["qtd_arquivos"],
                registro["qtd_itens"],
                registro["valor_total"],
                registro["valor_alvo"],
                registro["tolerancia_pct"],
                registro["resumo_json"],
                registro["payload_json"],
            ),
        )
        novo_id = int(cursor.lastrowid) if cursor.lastrowid is not None else None
        conn.commit()
        clear_caches()
        return True, "Lote salvo no Histórico de Notas de Perda!", novo_id
    except Exception as e:
        logger.warning("Erro SQLite salvar_ou_atualizar_lote_nota_perda: %s", e)
        return False, "Erro ao salvar lote de perda no banco local.", lote_id
    finally:
        conn.close()


@st.cache_data(ttl="60s", max_entries=8)
def _fetch_hist_perda_cached(db_key: str, use_supa: bool) -> pd.DataFrame:
    cols = [
        "id", "titulo", "origem", "operador", "qtd_arquivos", "qtd_itens",
        "valor_total", "valor_alvo", "tolerancia_pct", "resumo_json", "payload_json", "data_registro",
    ]
    if use_supa:
        url, _ = get_supabase_credentials()
        try:
            r = get_http_session().get(
                f"{url}/rest/v1/notas_perda_historico",
                params={"select": ",".join(cols), "order": "id.desc"},
                headers=_rest_headers(),
                timeout=8,
            )
            if r.status_code == 200:
                _set_sync_status("online")
                rows = r.json()
                return pd.DataFrame(rows)[cols] if rows else pd.DataFrame(columns=cols)
            if r.status_code == 404:
                return _listar_perdas_cloud_fallback()
            logger.warning("Supabase listar_historico_notas_perda status %s", r.status_code)
        except Exception as e:
            logger.warning("Supabase listar_historico_notas_perda falha: %s", e)

    init_db_once(db_key)
    conn = get_connection()
    try:
        return pd.read_sql_query(
            f"SELECT {', '.join(cols)} FROM notas_perda_historico ORDER BY id DESC",
            conn,
        )
    except Exception:
        return pd.DataFrame(columns=cols)
    finally:
        conn.close()


def listar_historico_notas_perda() -> pd.DataFrame:
    return _fetch_hist_perda_cached(DB_FILE, is_supabase_rest()).copy()


def obter_lote_nota_perda(id_lote: int) -> dict[str, Any] | None:
    df = listar_historico_notas_perda()
    if df.empty:
        return None
    sub = df[df["id"] == int(id_lote)]
    if sub.empty:
        return None
    return sub.iloc[0].to_dict()


def excluir_lote_nota_perda(id_lote: int) -> tuple[bool, str]:
    if is_supabase_rest():
        url, _ = get_supabase_credentials()
        try:
            r = get_http_session().delete(
                f"{url}/rest/v1/notas_perda_historico",
                params={"id": f"eq.{int(id_lote)}"},
                headers=_rest_headers(),
                timeout=8,
            )
            if r.status_code in (200, 204):
                _set_sync_status("online")
                clear_caches()
                return True, "Lote de perda excluído do histórico!"
            if r.status_code == 404:
                return _excluir_perda_cloud_fallback(id_lote)
            return False, "Não foi possível excluir o lote no Supabase."
        except Exception as e:
            logger.warning("Exceção excluir_lote_nota_perda: %s", e)
            return False, "Falha de comunicação com o Supabase."

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM notas_perda_historico WHERE id = ?", (int(id_lote),))
        conn.commit()
        clear_caches()
        return True, "Lote de perda excluído do histórico!"
    except Exception as e:
        logger.warning("Erro SQLite excluir_lote_nota_perda: %s", e)
        return False, "Erro ao excluir lote."
    finally:
        conn.close()


# ==============================================================================
# HISTÓRICO DE EXCLUSÕES / ALTERAÇÕES DE LOTES DE PERDA (COM FALLBACK CLOUD)
# ==============================================================================

def _listar_exclusoes_perda_cloud_fallback() -> pd.DataFrame:
    """Lê o histórico de exclusões de lotes de Notas de Perda no fallback cloud (rendimento_estado)."""
    import rendimento_engine as reng

    state = reng.load_state()
    lista = state.get("notas_perda_exclusoes_cloud", [])
    if not isinstance(lista, list) or not lista:
        return pd.DataFrame(columns=_HIST_EXCLUSAO_PERDA_COLS)
    rows_norm = [{c: item.get(c) for c in _HIST_EXCLUSAO_PERDA_COLS} for item in lista if isinstance(item, dict)]
    if not rows_norm:
        return pd.DataFrame(columns=_HIST_EXCLUSAO_PERDA_COLS)
    df = pd.DataFrame(rows_norm)[_HIST_EXCLUSAO_PERDA_COLS]
    return df.sort_values("id", ascending=False).reset_index(drop=True)


def _registrar_exclusao_perda_cloud_fallback(
    registro: dict[str, Any],
    operador: str = "",
) -> tuple[bool, str]:
    """Grava registro de exclusão/alteração em rendimento_estado (Supabase HTTP 200)."""
    import rendimento_engine as reng

    agora_iso = datetime.now(BRT).strftime("%Y-%m-%d %H:%M:%S")

    def _mut(s: dict[str, Any]) -> None:
        lista = s.setdefault("notas_perda_exclusoes_cloud", [])
        if not isinstance(lista, list):
            lista = []
            s["notas_perda_exclusoes_cloud"] = lista
        max_id = max((int(it.get("id", 0) or 0) for it in lista if isinstance(it, dict)), default=0)
        novo_reg = dict(registro)
        novo_reg["id"] = max_id + 1
        novo_reg["data_exclusao"] = agora_iso
        lista.insert(0, novo_reg)
        if len(lista) > 100:
            del lista[100:]

    fresh, ok, _ = reng.update_state_atomic(_mut, operador=operador or registro.get("operador", "Admin"))
    try:
        if "rend_state" in st.session_state:
            st.session_state["rend_state"] = fresh
    except Exception:
        pass
    clear_caches()
    if ok:
        return True, "Exclusão registrada no Histórico de Exclusões (Supabase)!"
    return True, "Exclusão registrada localmente (contingência)."


def registrar_exclusao_lote_nota_perda(
    lote_id_original: int | None,
    titulo: str,
    origem: str,
    operador: str,
    motivo: str,
    observacao: str = "",
    qtd_arquivos: int = 0,
    qtd_itens: int = 0,
    valor_total: float = 0.0,
    notas_concluidas: str = "0/0",
    valor_ja_lancado: float = 0.0,
) -> tuple[bool, str]:
    """Registra um evento de exclusão/alteração de lote de Nota de Perda para auditoria."""
    registro = {
        "lote_id_original": int(lote_id_original) if lote_id_original is not None else None,
        "titulo": (titulo or "Lote de Perda").strip(),
        "origem": (origem or "Planilha").strip(),
        "operador": (operador or "Admin").strip(),
        "motivo": (motivo or "Exclusão manual").strip(),
        "observacao": (observacao or "").strip(),
        "qtd_arquivos": int(qtd_arquivos or 0),
        "qtd_itens": int(qtd_itens or 0),
        "valor_total": float(valor_total or 0.0),
        "notas_concluidas": str(notas_concluidas or "0/0").strip(),
        "valor_ja_lancado": float(valor_ja_lancado or 0.0),
    }

    if is_supabase_rest():
        url, _ = get_supabase_credentials()
        try:
            r = get_http_session().post(
                f"{url}/rest/v1/notas_perda_exclusoes_historico",
                headers=_rest_headers(),
                json=registro,
                timeout=10,
            )
            if r.status_code in (200, 201):
                _set_sync_status("online")
                clear_caches()
                return True, "Exclusão registrada no Histórico de Exclusões (Supabase)!"
            if r.status_code == 404:
                return _registrar_exclusao_perda_cloud_fallback(registro, operador=operador)
            logger.warning("Erro Supabase registrar_exclusao_lote_nota_perda (%s): %s", r.status_code, r.text)
            return False, "Não foi possível registrar a exclusão no Supabase."
        except Exception as e:
            logger.warning("Exceção Supabase registrar_exclusao_lote_nota_perda: %s", e)
            return False, "Falha de comunicação com o Supabase."

    init_db_once(DB_FILE)
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO notas_perda_exclusoes_historico (
                lote_id_original, titulo, origem, operador, motivo, observacao,
                qtd_arquivos, qtd_itens, valor_total, notas_concluidas, valor_ja_lancado
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                registro["lote_id_original"],
                registro["titulo"],
                registro["origem"],
                registro["operador"],
                registro["motivo"],
                registro["observacao"],
                registro["qtd_arquivos"],
                registro["qtd_itens"],
                registro["valor_total"],
                registro["notas_concluidas"],
                registro["valor_ja_lancado"],
            ),
        )
        conn.commit()
        clear_caches()
        return True, "Exclusão registrada no Histórico de Exclusões!"
    except Exception as e:
        logger.warning("Erro SQLite registrar_exclusao_lote_nota_perda: %s", e)
        return False, "Erro ao registrar exclusão no banco local."
    finally:
        conn.close()


@st.cache_data(ttl="60s", max_entries=8)
def _fetch_hist_exclusoes_perda_cached(db_key: str, use_supa: bool) -> pd.DataFrame:
    if use_supa:
        url, _ = get_supabase_credentials()
        try:
            r = get_http_session().get(
                f"{url}/rest/v1/notas_perda_exclusoes_historico",
                params={"select": ",".join(_HIST_EXCLUSAO_PERDA_COLS), "order": "id.desc"},
                headers=_rest_headers(),
                timeout=8,
            )
            if r.status_code == 200:
                _set_sync_status("online")
                rows = r.json()
                return pd.DataFrame(rows)[_HIST_EXCLUSAO_PERDA_COLS] if rows else pd.DataFrame(columns=_HIST_EXCLUSAO_PERDA_COLS)
            if r.status_code == 404:
                return _listar_exclusoes_perda_cloud_fallback()
            logger.warning("Supabase listar_historico_exclusoes_notas_perda status %s", r.status_code)
        except Exception as e:
            logger.warning("Supabase listar_historico_exclusoes_notas_perda falha: %s", e)

    init_db_once(db_key)
    conn = get_connection()
    try:
        return pd.read_sql_query(
            f"SELECT {', '.join(_HIST_EXCLUSAO_PERDA_COLS)} FROM notas_perda_exclusoes_historico ORDER BY id DESC",
            conn,
        )
    except Exception:
        return pd.DataFrame(columns=_HIST_EXCLUSAO_PERDA_COLS)
    finally:
        conn.close()


def listar_historico_exclusoes_notas_perda() -> pd.DataFrame:
    return _fetch_hist_exclusoes_perda_cached(DB_FILE, is_supabase_rest()).copy()


def excluir_lote_nota_perda_com_historico(
    lote_id: int | None,
    titulo: str,
    origem: str,
    operador: str,
    motivo: str,
    observacao: str = "",
    qtd_arquivos: int = 0,
    qtd_itens: int = 0,
    valor_total: float = 0.0,
    notas_concluidas: str = "0/0",
    valor_ja_lancado: float = 0.0,
) -> tuple[bool, str]:
    """Exclui um lote de Nota de Perda (se já salvo) e registra auditoria no Histórico de Exclusões."""
    if lote_id is not None:
        ok_del, msg_del = excluir_lote_nota_perda(int(lote_id))
        if not ok_del:
            return False, msg_del

    registrar_exclusao_lote_nota_perda(
        lote_id_original=lote_id,
        titulo=titulo,
        origem=origem,
        operador=operador,
        motivo=motivo,
        observacao=observacao,
        qtd_arquivos=qtd_arquivos,
        qtd_itens=qtd_itens,
        valor_total=valor_total,
        notas_concluidas=notas_concluidas,
        valor_ja_lancado=valor_ja_lancado,
    )
    return True, "Lote excluído e registrado no Histórico de Exclusões!"


# ==============================================================================
# BACKUP INTEGRAL & SINCRONIZAÇÃO (EXCEL E JSON)
# ==============================================================================

def export_all_to_excel() -> bytes:
    """Exporta catálogo (incluindo custo_padrao) e nota fiscal para Excel."""
    df_prod = get_produtos()
    df_nota = get_nota_fiscal()

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df_prod.to_excel(writer, sheet_name="Produtos_Fatores", index=False)
        df_nota.to_excel(writer, sheet_name="Nota_Fiscal", index=False)
    return output.getvalue()


def _parse_produtos_backup_excel(file_bytes: bytes) -> tuple[bool, str, list[dict[str, Any]]]:
    if not file_bytes or len(file_bytes) > MAX_IMPORT_BYTES:
        return False, "Arquivo vazio ou excede o limite de 25 MB.", []

    try:
        xls = pd.ExcelFile(io.BytesIO(file_bytes))
    except Exception:
        return False, "Arquivo Excel inválido ou corrompido.", []

    if "Produtos_Fatores" not in xls.sheet_names:
        return False, "A planilha precisa conter a aba 'Produtos_Fatores'.", []

    df = pd.read_excel(xls, "Produtos_Fatores")
    colunas_req = {"codigo", "descricao"}
    if not colunas_req.issubset(set(df.columns)):
        return False, "A aba 'Produtos_Fatores' precisa conter ao menos as colunas 'codigo' e 'descricao'.", []

    lote: list[dict[str, Any]] = []
    for _, row in df.iterrows():
        raw_desc = row.get("descricao")
        if pd.isna(raw_desc):
            continue
        desc = str(raw_desc).strip()
        if not desc:
            continue

        raw_cod = row.get("codigo")
        cod = int(float(raw_cod)) if pd.notna(raw_cod) else 0
        raw_unid = row.get("unidade")
        unid = str(raw_unid).strip().upper() if pd.notna(raw_unid) and str(raw_unid).strip() else "UN"
        raw_fator = row.get("fator_conversao")
        fator = float(raw_fator) if pd.notna(raw_fator) else 1.0
        if fator <= 0:
            fator = 1.0
        raw_custo = row.get("custo_padrao")
        custo = float(raw_custo) if pd.notna(raw_custo) else 0.0
        if custo < 0:
            custo = 0.0

        lote.append(
            {
                "codigo": cod,
                "descricao": desc,
                "unidade": unid,
                "fator_conversao": fator,
                "custo_padrao": custo,
            }
        )

    if not lote:
        return False, "Nenhum produto válido encontrado na aba 'Produtos_Fatores'.", []
    return True, f"{len(lote)} produto(s) pronto(s) para sincronização.", lote


def preview_backup_excel(file_bytes: bytes) -> tuple[bool, str, pd.DataFrame | None]:
    ok, msg, lote = _parse_produtos_backup_excel(file_bytes)
    if not ok:
        return False, msg, None
    return True, msg, pd.DataFrame(lote)


def import_backup_excel(file_bytes: bytes) -> tuple[bool, str]:
    """Importa catálogo de produtos preservando custo_padrao e tratando NaN com segurança."""
    ok, msg, lote = _parse_produtos_backup_excel(file_bytes)
    if not ok:
        return False, msg

    if is_supabase_rest():
        url, _ = get_supabase_credentials()
        try:
            r = get_http_session().post(
                f"{url}/rest/v1/produtos",
                params={"on_conflict": "descricao"},
                headers=_rest_headers("resolution=merge-duplicates"),
                json=lote,
                timeout=15,
            )
            if r.status_code not in (200, 201, 204):
                logger.warning("Erro Supabase import_backup_excel (%s): %s", r.status_code, r.text)
                return False, "Não foi possível sincronizar o catálogo com o Supabase."
            _set_sync_status("online")
            clear_caches()
            return True, f"{len(lote)} produto(s) sincronizado(s) com o Supabase (incluindo Custo Padrão)!"
        except Exception as e:
            logger.warning("Exceção Supabase import_backup_excel: %s", e)
            return False, "Falha de comunicação com o Supabase durante a importação."

    conn = get_connection()
    cursor = conn.cursor()
    try:
        for item in lote:
            cursor.execute(
                """
                INSERT INTO produtos (codigo, descricao, unidade, fator_conversao, custo_padrao)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(descricao) DO UPDATE SET
                    codigo = excluded.codigo,
                    unidade = excluded.unidade,
                    fator_conversao = excluded.fator_conversao,
                    custo_padrao = excluded.custo_padrao
                """,
                (
                    item["codigo"],
                    item["descricao"],
                    item["unidade"],
                    item["fator_conversao"],
                    item["custo_padrao"],
                ),
            )
        conn.commit()
        clear_caches()
        return True, f"{len(lote)} produto(s) importado(s) no banco local com sucesso!"
    except Exception as e:
        logger.warning("Erro SQLite import_backup_excel: %s", e)
        return False, "Erro ao importar backup no banco local."
    finally:
        conn.close()


def export_full_backup_json(
    rend_state: dict[str, Any],
    hist_rend: pd.DataFrame,
) -> bytes:
    """Gera backup integral JSON contendo Catálogo, NF, Estado Atual, Histórico Desossa e Histórico de Perdas."""
    df_prod = get_produtos()
    df_nota = get_nota_fiscal()
    df_hist_perda = listar_historico_notas_perda()
    df_hist_exclusoes = listar_historico_exclusoes_notas_perda()

    payload = {
        "schema_version": 2,
        "exported_at": datetime.now(BRT).isoformat(timespec="seconds"),
        "produtos": df_prod.to_dict(orient="records"),
        "nota_fiscal": df_nota.to_dict(orient="records"),
        "rendimento_estado": rend_state,
        "rendimento_historico": hist_rend.to_dict(orient="records") if not hist_rend.empty else [],
        "notas_perda_historico": df_hist_perda.to_dict(orient="records") if not df_hist_perda.empty else [],
        "notas_perda_exclusoes_historico": df_hist_exclusoes.to_dict(orient="records") if not df_hist_exclusoes.empty else [],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2, default=str).encode("utf-8")


def preview_full_backup_json(file_bytes: bytes) -> tuple[bool, str, dict[str, Any] | None]:
    if not file_bytes or len(file_bytes) > MAX_IMPORT_BYTES:
        return False, "Arquivo vazio ou excede 25 MB.", None
    try:
        data = json.loads(file_bytes.decode("utf-8"))
    except Exception:
        return False, "Arquivo JSON inválido ou codificação incompatível.", None

    if not isinstance(data, dict) or "produtos" not in data or "rendimento_estado" not in data:
        return False, "JSON não segue o schema de Backup Integral do Supermercado Jean.", None

    resumo = {
        "exported_at": data.get("exported_at", "N/D"),
        "produtos": len(data.get("produtos", [])),
        "nota_fiscal": len(data.get("nota_fiscal", [])),
        "rendimento_historico": len(data.get("rendimento_historico", [])),
        "notas_perda_historico": len(data.get("notas_perda_historico", [])),
        "data": data,
    }
    return True, "Backup JSON validado com sucesso.", resumo


def import_full_backup_json(
    file_bytes: bytes,
    rendimento_saver_fn: Callable[[dict[str, Any]], Any] | None = None,
) -> tuple[bool, str]:
    """Restaura produtos, estado operacional de desossa/caixaria, nota fiscal e histórico de perdas."""
    ok, msg, parsed = preview_full_backup_json(file_bytes)
    if not ok or not parsed:
        return False, msg

    data = parsed["data"]
    produtos = data.get("produtos", [])
    lote_prod = []
    for p in produtos:
        desc = str(p.get("descricao", "")).strip()
        if not desc:
            continue
        lote_prod.append(
            {
                "codigo": int(p.get("codigo", 0) or 0),
                "descricao": desc,
                "unidade": str(p.get("unidade", "UN") or "UN").strip().upper(),
                "fator_conversao": float(p.get("fator_conversao", 1.0) or 1.0),
                "custo_padrao": float(p.get("custo_padrao", 0.0) or 0.0),
            }
        )

    if lote_prod:
        if is_supabase_rest():
            url, _ = get_supabase_credentials()
            r = get_http_session().post(
                f"{url}/rest/v1/produtos",
                params={"on_conflict": "descricao"},
                headers=_rest_headers("resolution=merge-duplicates"),
                json=lote_prod,
                timeout=15,
            )
            if r.status_code not in (200, 201, 204):
                return False, "Falha ao restaurar catálogo no Supabase."
        else:
            conn = get_connection()
            cursor = conn.cursor()
            for item in lote_prod:
                cursor.execute(
                    """
                    INSERT INTO produtos (codigo, descricao, unidade, fator_conversao, custo_padrao)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(descricao) DO UPDATE SET
                        codigo = excluded.codigo,
                        unidade = excluded.unidade,
                        fator_conversao = excluded.fator_conversao,
                        custo_padrao = excluded.custo_padrao
                    """,
                    (
                        item["codigo"],
                        item["descricao"],
                        item["unidade"],
                        item["fator_conversao"],
                        item["custo_padrao"],
                    ),
                )
            conn.commit()
            conn.close()

    rend_state = data.get("rendimento_estado")
    if isinstance(rend_state, dict) and rendimento_saver_fn is not None:
        rendimento_saver_fn(rend_state)

    # Restaura Nota Fiscal se houver registros e substitui os atuais
    nf_itens = data.get("nota_fiscal", [])
    if isinstance(nf_itens, list):
        clear_nota_fiscal()
        for it in nf_itens:
            add_item_nota(
                codigo=it.get("codigo"),
                descricao=str(it.get("descricao", "")),
                quantidade=float(it.get("quantidade", 0.0) or 0.0),
                valor_unitario=float(it.get("valor_unitario", 0.0) or 0.0),
                valor_total=float(it.get("valor_total", 0.0) or 0.0),
            )

    # Restaura histórico de notas de perda faltantes sem duplicar títulos/datas idênticos
    hist_perda = data.get("notas_perda_historico", [])
    if isinstance(hist_perda, list) and hist_perda:
        atuais = listar_historico_notas_perda()
        chaves_existentes = set()
        if not atuais.empty:
            for _, row in atuais.iterrows():
                chaves_existentes.add((str(row.get("titulo", "")), str(row.get("data_registro", ""))[:19]))
        for hp in hist_perda:
            chave = (str(hp.get("titulo", "")), str(hp.get("data_registro", ""))[:19])
            if chave in chaves_existentes:
                continue
            try:
                res_obj = hp.get("resumo_json", "[]")
                pay_obj = hp.get("payload_json", "{}")
                resumo_list = json.loads(res_obj) if isinstance(res_obj, str) else res_obj
                payload_dict = json.loads(pay_obj) if isinstance(pay_obj, str) else pay_obj
                salvar_lote_nota_perda(
                    titulo=str(hp.get("titulo", "Backup")),
                    origem=str(hp.get("origem", "Backup")),
                    operador=str(hp.get("operador", "Admin")),
                    qtd_arquivos=int(hp.get("qtd_arquivos", 1) or 1),
                    qtd_itens=int(hp.get("qtd_itens", 0) or 0),
                    valor_total=float(hp.get("valor_total", 0.0) or 0.0),
                    valor_alvo=float(hp.get("valor_alvo", 0.0) or 0.0),
                    tolerancia_pct=float(hp.get("tolerancia_pct", 20.0) or 20.0),
                    resumo=resumo_list if isinstance(resumo_list, list) else [],
                    payload=payload_dict if isinstance(payload_dict, dict) else {},
                )
            except Exception:
                pass

    hist_exclusoes = data.get("notas_perda_exclusoes_historico", [])
    if isinstance(hist_exclusoes, list) and hist_exclusoes:
        atuais_exc = listar_historico_exclusoes_notas_perda()
        chaves_exc = set()
        if not atuais_exc.empty:
            for _, row in atuais_exc.iterrows():
                chaves_exc.add((str(row.get("titulo", "")), str(row.get("data_exclusao", ""))[:19]))
        for he in hist_exclusoes:
            chave_e = (str(he.get("titulo", "")), str(he.get("data_exclusao", ""))[:19])
            if chave_e in chaves_exc:
                continue
            try:
                registrar_exclusao_lote_nota_perda(
                    lote_id_original=he.get("lote_id_original"),
                    titulo=str(he.get("titulo", "Lote de Perda")),
                    origem=str(he.get("origem", "Planilha")),
                    operador=str(he.get("operador", "Admin")),
                    motivo=str(he.get("motivo", "Backup")),
                    observacao=str(he.get("observacao", "")),
                    qtd_arquivos=int(he.get("qtd_arquivos", 0) or 0),
                    qtd_itens=int(he.get("qtd_itens", 0) or 0),
                    valor_total=float(he.get("valor_total", 0.0) or 0.0),
                    notas_concluidas=str(he.get("notas_concluidas", "0/0") or "0/0"),
                    valor_ja_lancado=float(he.get("valor_ja_lancado", 0.0) or 0.0),
                )
            except Exception:
                pass

    clear_caches()
    return True, (
        f"Restauração integral concluída: {len(lote_prod)} produto(s), "
        f"{len(nf_itens)} item(ns) de NF e estado operacional atualizados!"
    )
