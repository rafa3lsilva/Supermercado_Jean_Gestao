"""Página 3: Calculadora de Preço Médio Ponderado (Exclusivo Admin)."""

from __future__ import annotations

import streamlit as st

import data_manager
from core import auth, dialogs, styles

auth.require_admin()

styles.render_page_header(
    "MÓDULO OPERACIONAL",
    "Calculadora de Preço Médio",
    "Adicione insumos ou compras, cada um com seu fator de conversão de rendimento. O sistema pondera os custos em tempo real.",
)

produtos_df = data_manager.get_produtos()

if produtos_df.empty:
    st.warning("Nenhuma matéria-prima cadastrada. Acesse 'Catálogo de Produtos & Custos' para cadastrar.")
    st.stop()

produtos_dict = {
    int(r["id"]): {
        "codigo": int(r["codigo"]),
        "descricao": str(r["descricao"]),
        "unidade": str(r["unidade"]),
        "fator": float(r["fator_conversao"]),
    }
    for _, r in produtos_df.iterrows()
}

if "itens_calculo" not in st.session_state or len(st.session_state.itens_calculo) == 0:
    primeiro_id = list(produtos_dict.keys())[0]
    st.session_state.itens_calculo = [
        {
            "uid": 1,
            "produto_id": primeiro_id,
            "quantidade": 0.0,
            "custo_unitario": 0.0,
            "fator": produtos_dict[primeiro_id]["fator"],
        }
    ]
    st.session_state.proximo_uid = 2

col_itens, col_resumo = st.columns([7, 5], gap="large")

with col_itens:
    st.markdown("##### Itens / Lotes da Composição")
    st.caption("Adicione quantos itens ou compras desejar. Cada item puxa o seu fator de conversão automaticamente.")

    itens_processados = []
    itens_para_remover = []

    for idx, item in enumerate(st.session_state.itens_calculo):
        uid = item["uid"]
        with st.container(border=True):
            c_num, c_remover = st.columns([5, 1])
            with c_num:
                st.markdown(f"<div class='item-number-badge'>Item #{idx + 1}</div>", unsafe_allow_html=True)
            with c_remover:
                if len(st.session_state.itens_calculo) > 1:
                    if st.button("", icon=":material/delete:", key=f"del_{uid}", help="Remover este item"):
                        itens_para_remover.append(idx)

            opcoes_idx = list(produtos_dict.keys())
            current_idx = opcoes_idx.index(item["produto_id"]) if item["produto_id"] in opcoes_idx else 0

            novo_prod_id = st.selectbox(
                "Matéria-Prima:",
                options=opcoes_idx,
                format_func=lambda pid: f"{produtos_dict[pid]['descricao']}  [Cód: {produtos_dict[pid]['codigo']}]",
                index=current_idx,
                key=f"prod_sel_{uid}",
            )

            if novo_prod_id != item["produto_id"]:
                item["produto_id"] = novo_prod_id
                item["fator"] = produtos_dict[novo_prod_id]["fator"]
                st.rerun()

            col_qtd, col_custo, col_fator = st.columns([3, 3, 2], vertical_alignment="bottom")
            unidade = produtos_dict[item["produto_id"]]["unidade"]
            is_peso = unidade.upper() in ["KG", "G", "L"]
            step_qtd = 0.005 if is_peso else 1.0
            fmt_qtd = "%.3f" if is_peso else "%.2f"

            with col_qtd:
                qtd_atual = float(item.get("quantidade", 0.0) or 0.0)
                qtd_in = st.number_input(
                    f"Quantidade ({unidade}):",
                    min_value=0.0,
                    value=qtd_atual if qtd_atual > 0 else None,
                    step=step_qtd,
                    format=fmt_qtd,
                    placeholder="Ex: 10,000" if is_peso else "Ex: 10,00",
                    key=f"qtd_{uid}",
                )
                item["quantidade"] = float(qtd_in or 0.0)

            with col_custo:
                custo_atual = float(item.get("custo_unitario", 0.0) or 0.0)
                custo_in = st.number_input(
                    "Custo Unitário (R$):",
                    min_value=0.0,
                    value=custo_atual if custo_atual > 0 else None,
                    step=0.01,
                    format="%.2f",
                    placeholder="Ex: 38,93",
                    key=f"custo_{uid}",
                )
                item["custo_unitario"] = float(custo_in or 0.0)

            with col_fator:
                item["fator"] = st.number_input(
                    "Fator:",
                    min_value=0.0001,
                    value=float(item.get("fator", 1.0)),
                    step=0.05,
                    format="%.4f",
                    key=f"fator_{uid}",
                    help="Fator de conversão / rendimento deste insumo.",
                )

            qtd_com_fator = item["quantidade"] * item["fator"]
            valor_total_item = item["quantidade"] * item["custo_unitario"]

            st.html(
                f"""
                <div style="display: flex; justify-content: space-between; align-items: center; margin-top: 6px; padding-top: 8px; border-top: 1px dashed rgba(255, 255, 255, 0.08); font-size: 0.85rem;">
                    <span style="color: #94A3B8;">Rendimento c/ Fator: <b style="color: #A5B4FC; font-family: 'JetBrains Mono';">{qtd_com_fator:,.3f}</b></span>
                    <span style="color: #94A3B8;">Subtotal: <b style="color: #34D399; font-family: 'JetBrains Mono';">R$ {valor_total_item:,.2f}</b></span>
                </div>
                """
            )

            itens_processados.append(
                {
                    "produto_id": item["produto_id"],
                    "codigo": produtos_dict[item["produto_id"]]["codigo"],
                    "descricao": produtos_dict[item["produto_id"]]["descricao"],
                    "quantidade": item["quantidade"],
                    "custo_unitario": item["custo_unitario"],
                    "fator": item["fator"],
                    "qtd_com_fator": qtd_com_fator,
                    "valor_total": valor_total_item,
                }
            )

    if itens_para_remover:
        for idx in reversed(itens_para_remover):
            st.session_state.itens_calculo.pop(idx)
        st.rerun()

    col_add, col_reset = st.columns([2, 1])
    with col_add:
        if st.button("Adicionar Outro Insumo / Lote", icon=":material/add:", width="stretch", key="btn_pm_add"):
            primeiro_id = list(produtos_dict.keys())[0]
            st.session_state.itens_calculo.append(
                {
                    "uid": st.session_state.proximo_uid,
                    "produto_id": primeiro_id,
                    "quantidade": 0.0,
                    "custo_unitario": 0.0,
                    "fator": produtos_dict[primeiro_id]["fator"],
                }
            )
            st.session_state.proximo_uid += 1
            st.rerun()

    with col_reset:
        if st.button("Reiniciar", icon=":material/refresh:", width="stretch", key="btn_pm_reset"):
            primeiro_id = list(produtos_dict.keys())[0]
            st.session_state.itens_calculo = [
                {
                    "uid": st.session_state.proximo_uid,
                    "produto_id": primeiro_id,
                    "quantidade": 0.0,
                    "custo_unitario": 0.0,
                    "fator": produtos_dict[primeiro_id]["fator"],
                }
            ]
            st.session_state.proximo_uid += 1
            st.rerun()

with col_resumo:
    st.markdown("##### Painel Executivo de Fechamento")
    st.caption("Consolidação automática ponderada com base no rendimento de cada insumo.")

    total_gasto = sum(it["valor_total"] for it in itens_processados)
    total_rendimento = sum(it["qtd_com_fator"] for it in itens_processados)
    total_volume_comprado = sum(it["quantidade"] for it in itens_processados)
    preco_medio_ponderado = (total_gasto / total_rendimento) if total_rendimento > 0 else 0.0

    st.html(
        f"""
        <div class="summary-card">
            <div class="summary-title">Preço Médio Ponderado Final</div>
            <div class="summary-highlight-val">R$ {preco_medio_ponderado:,.2f}</div>
            <div class="summary-unit-tag">Custo unitário por rendimento efetivo da composição</div>
            <div class="metric-row">
                <span class="metric-row-label">Custo Total Gasto:</span>
                <span class="metric-row-val" style="color: #34D399;">R$ {total_gasto:,.2f}</span>
            </div>
            <div class="metric-row">
                <span class="metric-row-label">Rendimento Efetivo Total:</span>
                <span class="metric-row-val" style="color: #A5B4FC;">{total_rendimento:,.3f}</span>
            </div>
            <div class="metric-row">
                <span class="metric-row-label">Quantidade Física Total:</span>
                <span class="metric-row-val">{total_volume_comprado:,.3f}</span>
            </div>
            <div class="metric-row">
                <span class="metric-row-label">Total de Itens no Cálculo:</span>
                <span class="metric-row-val">{len(itens_processados)}</span>
            </div>
        </div>
        """
    )

    st.markdown("<br>", unsafe_allow_html=True)

    with st.container(border=True):
        st.markdown("###### Registrar na Nota Fiscal")
        nomes_produtos = list(dict.fromkeys(it["descricao"] for it in itens_processados))
        cod_sugerido = itens_processados[0]["codigo"] if itens_processados else 0

        if len(nomes_produtos) == 1:
            desc_sugerida = nomes_produtos[0]
        else:
            desc_sugerida = f"MIX: {' + '.join([n.replace('MP ', '').replace('(LANCH)', '').strip() for n in nomes_produtos[:3]])}"

        nome_registro = st.text_input("Descrição do Item para a Nota Fiscal:", value=desc_sugerida, key="pm_desc_nf")

        if st.button("Salvar na Lista da Nota Fiscal", type="primary", icon=":material/save:", width="stretch", key="btn_pm_save_nf"):
            if total_rendimento <= 0 or total_gasto <= 0:
                st.error("Preencha ao menos uma quantidade e custo unitário maiores que zero.")
            else:
                item_envio = {
                    "codigo": cod_sugerido,
                    "descricao": nome_registro.strip(),
                    "quantidade": round(total_rendimento, 3),
                    "valor_unitario": round(preco_medio_ponderado, 2),
                    "valor_total": round(total_gasto, 2),
                }
                df_nf = data_manager.get_nota_fiscal()
                cods_nf = set(int(c) for c in df_nf["codigo"].dropna()) if not df_nf.empty else set()
                if cod_sugerido in cods_nf:
                    def _sub() -> None:
                        data_manager.replace_items_nota_por_codigo([item_envio])
                        st.toast(f"'{nome_registro}' atualizado na Nota Fiscal!", icon=":material/save:")

                    def _add() -> None:
                        data_manager.add_item_nota(**item_envio)
                        st.toast(f"'{nome_registro}' adicionado à Nota Fiscal!", icon=":material/save:")

                    dialogs.dialog_enviar_nf_conflito([], [item_envio], _sub, _add)
                else:
                    sucesso, msg = data_manager.add_item_nota(**item_envio)
                    if sucesso:
                        st.toast(f"'{nome_registro}' registrado com sucesso na Nota Fiscal!", icon=":material/save:")
                        st.success(f"Registrado com Preço Médio de R$ {preco_medio_ponderado:,.2f} e Total de R$ {total_gasto:,.2f}.")
                    else:
                        st.error(msg)
