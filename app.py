"""Entrypoint principal do Supermercado Jean Gestão (Streamlit 1.67.0)."""

from __future__ import annotations

import streamlit as st

import data_manager
import rendimento_engine as reng
from core import auth, styles

st.set_page_config(
    page_title="Supermercado Jean - Gestão Integrada",
    page_icon="🥩",
    layout="wide",
    initial_sidebar_state="expanded" if st.session_state.get("autenticado", False) else "collapsed",
)

styles.inject_global_css()


@st.cache_resource
def _init_all_tables_once(db_path: str, use_supa: bool) -> bool:
    if not use_supa:
        data_manager.init_db_once(db_path)
        reng.init_rendimento_tables()
    return True


_init_all_tables_once(data_manager.DB_FILE, data_manager.is_supabase_rest())

if auth.check_session_timeout():
    st.rerun()

if not auth.is_authenticated():
    login_page = st.navigation(
        [st.Page(auth.render_login_gate, title="Acesso ao Sistema", icon=":material/lock:")],
        position="hidden",
    )
    login_page.run()
    st.stop()

auth.touch_session()

latest_state = reng.load_state()
if (
    "rend_state" not in st.session_state
    or st.session_state.rend_state.get("_meta", {}).get("versao")
    != latest_state.get("_meta", {}).get("versao")
):
    st.session_state.rend_state = latest_state


def _status_conexao_ui() -> tuple[str, str]:
    supa_ativo = data_manager.is_supabase_rest()
    sync = data_manager.get_sync_status()
    if not supa_ativo:
        return "SQLite Local (database.db)", "#38BDF8"
    if sync["mode"] == "offline_fallback":
        return "Contingência Offline (SQLite)", "#F87171"
    return "Supabase Conectado", "#34D399"


with st.sidebar:
    status_label, status_cor = _status_conexao_ui()
    styles.render_sidebar_brand(
        status_label=status_label,
        status_color=status_cor,
        operador=auth.current_operator(),
        role=auth.current_role(),
    )

    sync_info = data_manager.get_sync_status()
    if sync_info["mode"] == "offline_fallback":
        st.warning(
            "Conexão com o Supabase instável no momento. Operando temporariamente sobre o cache local.",
            title="Modo contingência",
        )

    meta = st.session_state.rend_state.get("_meta", {})
    versao = meta.get("versao", 1)
    atualizado_por = meta.get("atualizado_por") or "-"
    atualizado_em = meta.get("atualizado_em") or "-"
    st.caption(f"Versão do lote: `v{versao}` • Último: `{atualizado_por}` ({atualizado_em})")

    c_sb1, c_sb2 = st.columns(2)
    with c_sb1:
        if st.button("Sincronizar", icon=":material/sync:", key="btn_sb_sync", width="stretch"):
            data_manager.clear_caches()
            reng.clear_state_cache()
            st.session_state.rend_state = reng.load_state()
            st.toast("Dados sincronizados com o banco!", icon=":material/sync:")
            st.rerun()
    with c_sb2:
        if st.button("Sair", icon=":material/logout:", key="btn_sb_logout", width="stretch"):
            auth.logout()
            st.rerun()

    st.divider()
    st.markdown(
        """
        <div style="background: rgba(56, 189, 248, 0.08); border: 1px solid rgba(56, 189, 248, 0.25); border-radius: 10px; padding: 12px;">
            <div style="font-weight: 700; font-size: 0.82rem; color: #38BDF8; margin-bottom: 4px;">Lançamento Multiponto</div>
            <div style="font-size: 0.78rem; color: #CBD5E1; line-height: 1.45;">
                Nos campos de <b>Pesagens</b>, informe múltiplos pesos separados por <b>espaço</b> ou <b>+</b>
                (ex: <code>12,67 6,305 10,95</code> ou <code>,874</code>).
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# Construção dinâmica de páginas conforme perfil RBAC
paginas_operacao = [
    st.Page(
        "app_pages/desossa_rendimento.py",
        title="Rendimento & Desossa",
        icon=":material/scale:",
        default=True,
        help="Apontamento de desossa bovina, suína, ovina, receitas e miúdos.",
    ),
    st.Page(
        "app_pages/ponta_agulha.py",
        title="Gestão Ponta de Agulha",
        icon=":material/content_cut:",
        help="Pré-rendimento por NF, apontamento de banca e reconciliação ERP da Ponta de Agulha.",
    ),
    st.Page(
        "app_pages/caixaria.py",
        title="Gestão de Caixaria",
        icon=":material/inventory_2:",
        help="Conversão entre cortes (saída e entrada) e controle de descartes.",
    ),
]

if auth.is_admin():
    nav_pages = {
        "Operação Açougue": paginas_operacao,
        "Precificação & Fiscal": [
            st.Page(
                "app_pages/calculadora_pm.py",
                title="Calculadora de Preço Médio",
                icon=":material/calculate:",
                help="Ponderação de custos por fator de rendimento e envio para Nota Fiscal.",
            ),
            st.Page(
                "app_pages/catalogo_produtos.py",
                title="Catálogo de Produtos & Custos",
                icon=":material/list_alt:",
                help="Cadastro central de matérias-primas, fatores e custo unitário padrão.",
            ),
            st.Page(
                "app_pages/nota_fiscal.py",
                title="Consolidação de Nota Fiscal",
                icon=":material/receipt_long:",
                help="Conferência, edição unitária e exportação de itens consolidados.",
            ),
            st.Page(
                "app_pages/notas_perda.py",
                title="Inventário & Notas de Perda",
                icon=":material/inventory:",
                help="Fracionador de notas de perda, conversor 2 colunas e unificador de inventário.",
            ),
        ],
        "Gestão & Governança": [
            st.Page(
                "app_pages/historico_analytics.py",
                title="Histórico & Analytics",
                icon=":material/monitoring:",
                help="Fechamentos arquivados, gráficos de margem/rendimento e histórico de perdas.",
            ),
            st.Page(
                "app_pages/backup_seguranca.py",
                title="Backup & Segurança",
                icon=":material/shield_lock:",
                help="Backup integral JSON/Excel, restauração validada e gerador de hash PBKDF2.",
            ),
        ],
    }
else:
    nav_pages = {"Operação Balança": paginas_operacao}

pagina_atual = st.navigation(nav_pages, position="sidebar")
pagina_atual.run()
