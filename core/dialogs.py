"""Modais nativos (@st.dialog) de confirmação, arquivamento de lote e deduplicação de NF."""

from __future__ import annotations

from typing import Any, Callable
import streamlit as st


def dialog_confirmar_acao(
    titulo: str,
    mensagem: str,
    label_confirmar: str,
    on_confirm: Callable[[], None],
    tipo_alerta: str = "warning",
) -> None:
    """Abre um modal de confirmação antes de executar uma ação destrutiva."""

    @st.dialog(titulo)
    def _modal() -> None:
        if tipo_alerta == "error":
            st.error(mensagem)
        elif tipo_alerta == "info":
            st.info(mensagem)
        else:
            st.warning(mensagem)

        c1, c2 = st.columns(2)
        with c1:
            if st.button("Cancelar", key=f"dlg_cancel_{titulo}", width="stretch"):
                st.rerun()
        with c2:
            if st.button(
                label_confirmar,
                key=f"dlg_ok_{titulo}",
                type="primary",
                width="stretch",
            ):
                on_confirm()
                st.rerun()

    _modal()


def dialog_arquivar_e_limpar_lote(
    chave_desossa: str,
    titulo_peca: str,
    notas_padrao: str,
    on_arquivar_e_limpar: Callable[[str, str], None],
    on_somente_limpar: Callable[[], None],
) -> None:
    """Permite arquivar o fechamento no histórico antes de limpar as pesagens do lote."""

    @st.dialog(f"Limpar lote — {titulo_peca}")
    def _modal() -> None:
        st.info(
            "Recomendamos arquivar o fechamento atual no Histórico antes de zerar as pesagens "
            "para preservar o comparativo de rendimento e custo."
        )
        titulo_in = st.text_input(
            "Título do fechamento no histórico:",
            value=f"Fechamento {titulo_peca}",
            key=f"dlg_hist_titulo_{chave_desossa}",
        )
        notas_in = st.text_input(
            "Notas fiscais associadas:",
            value=str(notas_padrao or ""),
            key=f"dlg_hist_notas_{chave_desossa}",
        )

        c1, c2, c3 = st.columns(3)
        with c1:
            if st.button(
                "Arquivar & Limpar",
                key=f"dlg_arq_limpar_{chave_desossa}",
                type="primary",
                icon=":material/archive:",
                width="stretch",
            ):
                on_arquivar_e_limpar(titulo_in.strip(), notas_in.strip())
                st.rerun()
        with c2:
            if st.button(
                "Só Limpar",
                key=f"dlg_so_limpar_{chave_desossa}",
                icon=":material/cleaning_services:",
                width="stretch",
            ):
                on_somente_limpar()
                st.rerun()
        with c3:
            if st.button("Cancelar", key=f"dlg_cancel_lote_{chave_desossa}", width="stretch"):
                st.rerun()

    _modal()


def dialog_enviar_nf_conflito(
    novos: list[dict[str, Any]],
    duplicados: list[dict[str, Any]],
    on_substituir: Callable[[], None],
    on_adicionar_todos: Callable[[], None],
) -> None:
    """Modal para evitar duplicidade ao exportar cortes/receitas para a Nota Fiscal."""

    @st.dialog("Itens já presentes na Nota Fiscal")
    def _modal() -> None:
        nomes_dup = ", ".join(f"{d['codigo']} - {d['descricao']}" for d in duplicados[:5])
        extra = f" e mais {len(duplicados) - 5} item(ns)" if len(duplicados) > 5 else ""
        st.warning(
            f"Foram encontrados **{len(duplicados)}** item(ns) com código já lançado na Nota Fiscal "
            f"({nomes_dup}{extra}) e **{len(novos)}** item(ns) novo(s)."
        )
        st.caption("Escolha como deseja prosseguir:")

        c1, c2, c3 = st.columns(3)
        with c1:
            if st.button(
                "Substituir existentes",
                key="dlg_nf_sub",
                type="primary",
                width="stretch",
            ):
                on_substituir()
                st.rerun()
        with c2:
            if st.button(
                "Adicionar como novos",
                key="dlg_nf_dup",
                width="stretch",
            ):
                on_adicionar_todos()
                st.rerun()
        with c3:
            if st.button("Cancelar", key="dlg_nf_cancel", width="stretch"):
                st.rerun()

    _modal()
