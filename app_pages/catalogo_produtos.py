"""Página 4: Catálogo de Produtos, Custos & Fatores (Exclusivo Admin)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import data_manager
from core import auth, dialogs, styles

auth.require_admin()

styles.render_page_header(
    "GESTÃO DE CADASTROS & PRECIFICAÇÃO",
    "Catálogo de Produtos, Custos & Fatores",
    "Gerencie o cadastro central de matérias-primas e cortes, atualize o Custo Padrão e configure fatores de rendimento.",
)

tab_lista, tab_novo = st.tabs(["Catálogo Geral de Produtos", "Cadastrar Novo Produto / Corte"])

with tab_lista:
    produtos_df = data_manager.get_produtos()

    col_pesq, col_kpi_total = st.columns([3, 2], vertical_alignment="bottom")
    with col_pesq:
        termo_pesquisa = st.text_input(
            "Pesquisar no Catálogo:",
            "",
            placeholder="Digite a descrição ou código do produto...",
            icon=":material/search:",
            key="cat_pesq",
        )
    with col_kpi_total:
        st.html(
            f"""
            <div style="background: #131B2A; border: 1px solid rgba(255, 255, 255, 0.1); border-radius: 10px; height: 42px; padding: 0 18px; display: flex; align-items: center; justify-content: flex-end;">
                <span style="font-size: 0.8rem; font-weight: 700; color: #94A3B8; text-transform: uppercase;">Itens Cadastrados:</span>
                <span style="font-family: 'Outfit', sans-serif; font-size: 1.25rem; font-weight: 800; color: #38BDF8; margin-left: 8px;">{len(produtos_df)} registros</span>
            </div>
            """
        )

    df_filtrado = produtos_df.copy()
    if termo_pesquisa.strip():
        termo = termo_pesquisa.strip().lower()
        df_filtrado = df_filtrado[
            df_filtrado["descricao"].str.lower().str.contains(termo, na=False)
            | df_filtrado["codigo"].astype(str).str.contains(termo, na=False)
        ]

    edited_produtos = st.data_editor(
        df_filtrado,
        key="editor_produtos",
        width="stretch",
        column_config={
            "id": st.column_config.NumberColumn("ID", disabled=True, width="small"),
            "codigo": st.column_config.NumberColumn("Código", step=1, format="%d", width="small"),
            "descricao": st.column_config.TextColumn("Descrição do Produto / Corte", width="large"),
            "unidade": st.column_config.SelectboxColumn("Unidade", options=["UN", "KG", "L", "CX", "PCT", "G"], width="small"),
            "fator_conversao": st.column_config.NumberColumn("Fator de Rendimento", step=0.005, format="%.4f"),
            "custo_padrao": st.column_config.NumberColumn("Custo Unitário Padrão (R$)", step=0.01, format="R$ %.2f"),
        },
        hide_index=True,
        alt="Catálogo editável de produtos, fatores e custos padrão",
    )

    col_salvar_edicao, _ = st.columns([2, 3])
    with col_salvar_edicao:
        if st.button("Salvar Alterações no Catálogo", type="primary", icon=":material/save:", width="stretch", key="btn_cat_save"):
            # Diff inteligente: envia atualização apenas para linhas realmente modificadas
            orig_map = {int(r["id"]): r for _, r in df_filtrado.iterrows()}
            itens_alterados = []
            for _, row in edited_produtos.iterrows():
                pid = int(row["id"])
                orig = orig_map.get(pid)
                if orig is None:
                    continue
                cod_n = int(row["codigo"]) if pd.notna(row["codigo"]) else int(orig["codigo"])
                desc_n = str(row["descricao"]).strip() if pd.notna(row["descricao"]) else str(orig["descricao"])
                unid_n = str(row["unidade"]).strip().upper() if pd.notna(row["unidade"]) else str(orig["unidade"])
                fator_n = float(row["fator_conversao"]) if pd.notna(row["fator_conversao"]) else float(orig["fator_conversao"])
                custo_n = float(row.get("custo_padrao", 0.0)) if pd.notna(row.get("custo_padrao", 0.0)) else 0.0

                if (
                    cod_n != int(orig["codigo"])
                    or desc_n != str(orig["descricao"]).strip()
                    or unid_n != str(orig["unidade"]).strip().upper()
                    or abs(fator_n - float(orig["fator_conversao"])) > 1e-6
                    or abs(custo_n - float(orig.get("custo_padrao", 0.0))) > 1e-4
                ):
                    itens_alterados.append(
                        {
                            "id": pid,
                            "codigo": cod_n,
                            "descricao": desc_n,
                            "unidade": unid_n,
                            "fator_conversao": fator_n,
                            "custo_padrao": custo_n,
                        }
                    )

            if not itens_alterados:
                st.info("Nenhuma alteração detectada na tabela.")
            else:
                ok, msg, _ = data_manager.upsert_produtos_batch(itens_alterados)
                if ok:
                    st.toast(msg, icon=":material/save:")
                    st.rerun()
                else:
                    st.error(msg)

    if not produtos_df.empty:
        st.divider()
        st.markdown("##### Remover Produto do Catálogo")
        col_sel_del, col_btn_del = st.columns([4, 1], vertical_alignment="bottom")
        with col_sel_del:
            prod_para_excluir = st.selectbox(
                "Selecione o registro para exclusão:",
                options=produtos_df["descricao"].tolist(),
                key="select_del_prod",
            )
        with col_btn_del:
            if st.button("Excluir", icon=":material/delete:", width="stretch", key="btn_cat_del"):
                id_excluir = int(produtos_df[produtos_df["descricao"] == prod_para_excluir]["id"].values[0])

                def _do_del_prod() -> None:
                    sucesso, msg = data_manager.delete_produto(id_excluir)
                    if sucesso:
                        st.toast(msg, icon=":material/delete:")
                    else:
                        st.error(msg)

                dialogs.dialog_confirmar_acao(
                    "Confirmar exclusão de produto",
                    f"Tem certeza que deseja excluir **{prod_para_excluir}** do catálogo? Esta ação não pode ser desfeita.",
                    "Sim, excluir produto",
                    _do_del_prod,
                    tipo_alerta="error",
                )

with tab_novo:
    st.markdown("##### Novo Registro de Produto, Matéria-Prima ou Corte")
    with st.form("form_novo_produto", clear_on_submit=True):
        col_cod_n, col_desc_n = st.columns([1, 3], vertical_alignment="bottom")
        with col_cod_n:
            novo_cod = st.number_input("Código Interno / ERP:", min_value=1, step=1, value=10001)
        with col_desc_n:
            novo_desc = st.text_input("Descrição do Produto:", placeholder="Ex: ALCATRA BOVINA KG ou MP LEITE CONDENSADO")

        col_unid_n, col_fator_n, col_custo_n = st.columns([1, 1, 1], vertical_alignment="bottom")
        with col_unid_n:
            novo_unid = st.selectbox("Unidade de Medida:", options=["KG", "UN", "L", "CX", "PCT", "G"])
        with col_fator_n:
            novo_fator = st.number_input(
                "Fator de Conversão Padrão:",
                min_value=0.0001,
                value=1.0,
                step=0.05,
                format="%.4f",
            )
        with col_custo_n:
            novo_custo_pad_in = st.number_input(
                "Custo Unitário Padrão (R$):",
                min_value=0.0,
                value=None,
                step=0.01,
                format="%.2f",
                placeholder="Ex: 38,93",
            )
            novo_custo_pad = float(novo_custo_pad_in or 0.0)

        btn_cadastrar = st.form_submit_button("Cadastrar no Catálogo", type="primary", icon=":material/add:")

        if btn_cadastrar:
            if not novo_desc.strip():
                st.error("A descrição do produto é obrigatória.")
            else:
                sucesso, msg = data_manager.add_produto(
                    codigo=int(novo_cod),
                    descricao=novo_desc,
                    unidade=novo_unid,
                    fator_conversao=float(novo_fator),
                    custo_padrao=novo_custo_pad,
                )
                if sucesso:
                    st.toast(f"Produto '{novo_desc}' cadastrado com sucesso!", icon=":material/add:")
                    st.success(f"{novo_desc} registrado no catálogo.")
                else:
                    st.error(msg)
