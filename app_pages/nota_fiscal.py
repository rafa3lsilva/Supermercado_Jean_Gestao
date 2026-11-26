"""Página 5: Consolidação de Nota Fiscal com edição/exclusão individual (Exclusivo Admin)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import data_manager
from core import auth, dialogs, styles

auth.require_admin()

styles.render_page_header(
    "FECHAMENTO & CONSOLIDAÇÃO FINANCEIRA",
    "Consolidação de Itens para Nota Fiscal",
    "Conferência, edição unitária, remoção seletiva de itens e exportação gerencial em Excel (.xlsx) ou CSV.",
)

df_nota = data_manager.get_nota_fiscal()

if df_nota.empty:
    st.info("Nenhum lançamento consolidado até o momento. Utilize a 'Calculadora de Preço Médio' ou 'Rendimento & Desossa' para registrar itens.")
    st.stop()

total_itens = len(df_nota)
valor_total_nota = float(df_nota["valor_total"].sum())
quantidade_total = float(df_nota["quantidade"].sum())

m1, m2, m3 = st.columns(3)
with m1:
    styles.render_kpi_card("Total de Lançamentos", str(total_itens), "Itens na lista atual")
with m2:
    styles.render_kpi_card("Volume Total Consolidado", f"{quantidade_total:,.3f}", "Soma das quantidades")
with m3:
    styles.render_kpi_card("Valor Total Consolidado", f"R$ {valor_total_nota:,.2f}", "Total da consolidação", accent=True, value_color="#34D399")

st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)

df_edit = df_nota[["id", "codigo", "descricao", "quantidade", "valor_unitario", "valor_total", "data_registro"]].copy()
df_edit.insert(0, "excluir", False)

edited_nf = st.data_editor(
    df_edit,
    key="editor_nota_fiscal",
    width="stretch",
    hide_index=True,
    column_config={
        "excluir": st.column_config.CheckboxColumn("Excluir?", width="small", default=False),
        "id": st.column_config.NumberColumn("Nº", disabled=True, width="small"),
        "codigo": st.column_config.NumberColumn("Código", width="small", step=1),
        "descricao": st.column_config.TextColumn("Descrição do Produto", width="large"),
        "quantidade": st.column_config.NumberColumn("Volume Apurado", format="%.3f", step=0.005, min_value=0.0),
        "valor_unitario": st.column_config.NumberColumn("Custo Médio Unit. (R$)", format="%.2f", step=0.01, min_value=0.0),
        "valor_total": st.column_config.NumberColumn("Valor Total (R$)", disabled=True, format="R$ %.2f"),
        "data_registro": st.column_config.TextColumn("Data / Hora", disabled=True),
    },
    alt="Tabela editável de itens consolidados na Nota Fiscal",
)

c_act1, c_act2 = st.columns([3, 7], vertical_alignment="center")
with c_act1:
    if st.button("Aplicar Edições / Excluir Marcados", type="primary", icon=":material/save:", width="stretch", key="btn_nf_aplicar"):
        orig_map = {int(r["id"]): r for _, r in df_nota.iterrows()}
        removidos = 0
        atualizados = 0

        for _, row in edited_nf.iterrows():
            id_item = int(row["id"])
            if bool(row.get("excluir", False)):
                ok, _ = data_manager.delete_item_nota(id_item)
                if ok:
                    removidos += 1
                continue

            orig = orig_map.get(id_item)
            if orig is None:
                continue
            cod_n = int(row["codigo"]) if pd.notna(row["codigo"]) else None
            desc_n = str(row["descricao"]).strip() if pd.notna(row["descricao"]) else str(orig["descricao"])
            qtd_n = float(row["quantidade"]) if pd.notna(row["quantidade"]) else float(orig["quantidade"])
            vu_n = float(row["valor_unitario"]) if pd.notna(row["valor_unitario"]) else float(orig["valor_unitario"])
            vt_n = round(qtd_n * vu_n, 2)

            cod_ant = int(orig["codigo"]) if pd.notna(orig["codigo"]) else None
            if (
                cod_n != cod_ant
                or desc_n != str(orig["descricao"]).strip()
                or abs(qtd_n - float(orig["quantidade"])) > 1e-4
                or abs(vu_n - float(orig["valor_unitario"])) > 1e-4
            ):
                ok, _ = data_manager.update_item_nota(id_item, cod_n, desc_n, qtd_n, vu_n, vt_n)
                if ok:
                    atualizados += 1

        if removidos or atualizados:
            st.toast(f"{atualizados} atualizado(s), {removidos} removido(s).", icon=":material/save:")
            st.rerun()
        else:
            st.info("Nenhuma alteração ou exclusão marcada.")

st.divider()
col_down_excel, col_down_csv, col_limpar = st.columns([2, 2, 2])

with col_down_excel:
    with st.popover("Exportar Excel (.xlsx)", icon=":material/download:", width="stretch"):
        st.caption("Gera a planilha consolidada sob demanda.")
        if st.button("Gerar Excel da Nota", type="primary", key="btn_nf_gen_xlsx", width="stretch"):
            st.session_state["_nf_xlsx_bytes"] = data_manager.export_all_to_excel()
        if "_nf_xlsx_bytes" in st.session_state:
            st.download_button(
                label="Baixar Consolidacao_Nota_Fiscal.xlsx",
                data=st.session_state["_nf_xlsx_bytes"],
                file_name="Consolidacao_Nota_Fiscal.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary",
                icon=":material/download:",
                width="stretch",
                key="dl_nf_xlsx",
            )

with col_down_csv:
    csv_bytes = df_nota.to_csv(index=False).encode("utf-8")
    st.download_button(
        label="Exportar CSV",
        data=csv_bytes,
        file_name="Consolidacao_Nota_Fiscal.csv",
        mime="text/csv",
        icon=":material/download:",
        width="stretch",
        key="dl_nf_csv",
    )

with col_limpar:
    if st.button("Limpar Consolidação", icon=":material/delete:", width="stretch", key="btn_nf_clear"):
        def _do_clear_nf() -> None:
            sucesso, msg = data_manager.clear_nota_fiscal()
            if sucesso:
                st.toast(msg, icon=":material/delete:")
            else:
                st.error(msg)

        dialogs.dialog_confirmar_acao(
            "Limpar toda a Consolidação de Nota Fiscal",
            "Esta ação removerá todos os lançamentos da tabela de Nota Fiscal. Deseja continuar?",
            "Sim, limpar tudo",
            _do_clear_nf,
            tipo_alerta="error",
        )
