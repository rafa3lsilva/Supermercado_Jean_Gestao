"""Página 1: Central de Rendimento, Desossa, Receitas & Controle de Miúdos."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import data_manager
import rendimento_engine as reng
from core import auth, dialogs, styles, ui_desossa

admin = auth.is_admin()
operador = auth.current_operator()

col_head_l, col_head_r = st.columns([7, 3], vertical_alignment="center")
with col_head_l:
    styles.render_page_header(
        "GESTÃO DE AÇOUGUE & PRODUÇÃO PRÓPRIA",
        "Rendimento de Desossa & Precificação" if admin else "Apontamento de Desossa & Balança",
        (
            "Apuração técnica de rendimento por carcaça, custo médio ponderado por corte, fichas de produção e controle de miúdos."
            if admin
            else "Lançamento rápido de pesagens por carcaça, acompanhamento físico de rendimento e controle de miúdos."
        ),
    )

with col_head_r:
    if admin:
        with st.popover("Exportar Relatório (.xlsx)", icon=":material/download:", width="stretch"):
            st.caption("Gera a planilha completa com todas as abas de Desossa, Receitas, Caixaria e Miúdos sob demanda.")
            if st.button("Gerar arquivo Excel agora", type="primary", key="btn_gerar_rel_des", width="stretch"):
                st.session_state["_rel_desossa_xlsx"] = reng.exportar_relatorio_rendimento_excel(
                    st.session_state.rend_state
                )
            if "_rel_desossa_xlsx" in st.session_state:
                st.download_button(
                    label="Baixar Relatório Gerencial (.xlsx)",
                    data=st.session_state["_rel_desossa_xlsx"],
                    file_name=f"Relatorio_Rendimento_Acougue_{reng.agora_br().strftime('%Y-%m-%d')}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    type="primary",
                    icon=":material/download:",
                    width="stretch",
                    key="btn_dl_rel_des",
                )

fluxo_acougue = st.tabs(
    [
        "1. Desossa Bovina & Consolidação",
        "2. Desossa Suína & Ovina",
        "3. Produção Própria & Receitas",
        "4. Controle de Miúdos & Pesagens Extras",
    ]
)

# ------------------------------------------------------------------------------
# FLUXO 1: BOVINO & MASTERBOI
# ------------------------------------------------------------------------------
with fluxo_acougue[0]:
    opcoes_bov = [
        "Visão Consolidada",
        "Dianteiro (Boi Casado)",
        "Traseiro (Boi Casado)",
        "Dianteiro Masterboi",
    ]
    sub_bov_default = st.session_state.get("seg_bov_sel", "Visão Consolidada")
    if sub_bov_default not in opcoes_bov:
        sub_bov_default = "Visão Consolidada"
    sub_bov_raw = st.segmented_control(
        "Selecione a Operação Bovina:",
        options=opcoes_bov,
        default=sub_bov_default,
        key="seg_bov_ctl",
        width="stretch",
    )
    sub_bov = sub_bov_raw or sub_bov_default
    st.session_state["seg_bov_sel"] = sub_bov

    if sub_bov == "Visão Consolidada":
        bov = reng.calcular_consolidado_bovino(st.session_state.rend_state)
        st.markdown("##### Indicadores Globais — Boi Casado (`Dianteiro + Traseiro + Ponta de Agulha`)")

        if admin:
            b1, b2, b3, b4, b5, b6 = st.columns(6)
            with b1:
                styles.render_kpi_card(
                    "Peso Total Entrada",
                    f"{bov['peso_boi_casado']:,.3f} kg",
                    f"D:{bov['res_dianteiro']['peso_peca']:g} | T:{bov['res_traseiro']['peso_peca']:g} | PA:{bov['res_pa']['peso_peca']:g}",
                )
            with b2:
                styles.render_kpi_card(
                    "Custo Total Entrada",
                    f"R$ {bov['custo_total_boi_casado']:,.2f}",
                    f"Custo Médio: R$ {bov['custo_kg_boi_casado']:,.2f}/kg",
                )
            with b3:
                styles.render_kpi_card(
                    "Rendimento Líquido",
                    f"{bov['rendimento_total']:,.3f} kg",
                    f"Aproveitamento: {bov['rendimento_pct']*100:.2f}%",
                    accent=True,
                    value_color="#34D399",
                )
            with b4:
                styles.render_kpi_card(
                    "Quebra Total",
                    f"{bov['perda_apontada']:,.3f} kg",
                    f"{bov['perda_apontada_pct']*100:.2f}% | Operac.: {bov['perda_verificada']:,.3f} kg",
                    value_color="#FBBF24",
                )
            with b5:
                styles.render_kpi_card(
                    "Receita Projetada",
                    f"R$ {bov['venda_total']:,.2f}",
                    "Faturamento Boi Casado",
                    value_color="#38BDF8",
                )
            with b6:
                styles.render_kpi_card(
                    "Markup / Margem",
                    f"{bov['mkp_pct']*100:.2f}%",
                    f"Margem Bruta: {bov['mkd_pct']*100:.2f}%",
                    accent=True,
                )
        else:
            b1, b2, b3, b4 = st.columns(4)
            with b1:
                styles.render_kpi_card(
                    "Peso Total Entrada",
                    f"{bov['peso_boi_casado']:,.3f} kg",
                    f"D:{bov['res_dianteiro']['peso_peca']:g} | T:{bov['res_traseiro']['peso_peca']:g} | PA:{bov['res_pa']['peso_peca']:g}",
                )
            with b2:
                styles.render_kpi_card(
                    "Rendimento Líquido",
                    f"{bov['rendimento_total']:,.3f} kg",
                    f"Aproveitamento: {bov['rendimento_pct']*100:.2f}%",
                    accent=True,
                    value_color="#34D399",
                )
            with b3:
                styles.render_kpi_card(
                    "Quebra Apontada",
                    f"{bov['perda_apontada']:,.3f} kg",
                    f"{bov['perda_apontada_pct']*100:.2f}% sobre entrada",
                    value_color="#FBBF24",
                )
            with b4:
                styles.render_kpi_card(
                    "Quebra Operacional",
                    f"{bov['perda_verificada']:,.3f} kg",
                    f"{bov['perda_verificada_pct']*100:.2f}% (Não apontada)",
                    value_color="#A5B4FC",
                )

        st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)
        if admin and (bov.get("pa_boi_em_pre_rendimento") or bov.get("pa_mb_em_pre_rendimento")):
            fontes_pre = []
            if bov.get("pa_boi_em_pre_rendimento"):
                fontes_pre.append("Ponta de Agulha (Boi Casado)")
            if bov.get("pa_mb_em_pre_rendimento"):
                fontes_pre.append("P. A. Masterboi")
            st.info(
                f"Os custos e volumes de **{' e '.join(fontes_pre)}** nesta consolidação estão usando o **Pré-Rendimento Ativo** "
                "enquanto o lote segue em andamento na banca. Ao concluir o ciclo em **Gestão Ponta de Agulha**, o valor passa para o Real.",
                title="Proteção de Pré-Rendimento ativa",
            )

        col_bov_t, col_bov_pa, col_bov_z = st.columns([6, 2, 2], vertical_alignment="center")
        with col_bov_t:
            st.markdown(
                "##### Matriz Consolidada por Corte (Boi Casado + Masterboi & Caixas)"
                if admin
                else "##### Matriz Física Consolidada por Corte (Boi Casado + Masterboi & Caixas)"
            )
            st.caption(
                "Consolida automaticamente o Boi Casado com os lotes Masterboi. "
                "Nos cortes exclusivos de Traseiro é possível informar pesos adicionais em caixa."
            )
        with col_bov_pa:
            if st.button(
                "Gestão Ponta de Agulha",
                icon=":material/content_cut:",
                width="stretch",
                key="btn_go_pa_page",
            ):
                st.switch_page("app_pages/ponta_agulha.py")
        with col_bov_z:
            if admin:
                if st.button(
                    "Limpar Compras Extras (Traseiro)",
                    icon=":material/cleaning_services:",
                    width="stretch",
                    key="btn_limpar_extras_tras",
                ):
                    def _do_limpar_ext() -> None:
                        def _mut(s: dict) -> None:
                            for ext_v in s.get("bovino_extras_traseiro", {}).values():
                                ext_v["pesagens"] = ""
                                ext_v["peso"] = 0.0
                        fresh, _, _ = reng.update_state_atomic(_mut, operador=operador)
                        st.session_state.rend_state = fresh
                        st.toast("Compras adicionais de Traseiro redefinidas!", icon=":material/cleaning_services:")

                    dialogs.dialog_confirmar_acao(
                        "Limpar compras extras de Traseiro",
                        "Deseja zerar os pesos adicionais em caixa informados nos cortes de Traseiro?",
                        "Sim, limpar extras",
                        _do_limpar_ext,
                    )

        linhas_bov = []
        for l in bov["linhas"]:
            row_b = {
                "codigo": l["codigo"],
                "corte": l["corte"],
                "peso_bovino": round(l["peso_bovino"], 3),
                "part_pct": round(l["part_pct"] * 100, 2),
                "pesagens_col_o": l["pesagens_col_o"],
                "peso_masterboi": round(l["peso_masterboi"], 3),
                "origem_mb": l["origem_masterboi"],
            }
            if admin:
                row_b["custo_bovino"] = round(l["custo_bovino"], 2)
                row_b["preco_venda"] = round(l["preco_venda"], 2)
                row_b["venda_total"] = round(l["venda_total"], 2)
                row_b["preco_medio_final"] = round(l["preco_medio_final"], 2)
                row_b["custo_masterboi"] = round(l["custo_masterboi"], 2)
            linhas_bov.append(row_b)

        df_bov_view = pd.DataFrame(linhas_bov)
        col_cfg_bov = {
            "codigo": st.column_config.NumberColumn("Código", disabled=True, width="small"),
            "corte": st.column_config.TextColumn("Descrição do Corte", disabled=True, width="medium"),
            "peso_bovino": st.column_config.NumberColumn("Peso Boi Casado (KG)", disabled=True, format="%.3f"),
            "part_pct": st.column_config.NumberColumn("Part. (%)", disabled=True, format="%.2f%%"),
            "pesagens_col_o": st.column_config.TextColumn("Lotes Adicionais (KG)", width="medium"),
            "peso_masterboi": st.column_config.NumberColumn("Peso Adicional Total (KG)", disabled=True, format="%.3f"),
            "origem_mb": st.column_config.TextColumn("Fonte Lote Adicional", disabled=True, width="medium"),
        }
        if admin:
            col_cfg_bov.update(
                {
                    "custo_bovino": st.column_config.NumberColumn("Custo Desossa (R$)", disabled=True, format="R$ %.2f"),
                    "preco_venda": st.column_config.NumberColumn("Preço Venda (R$)", disabled=True, format="R$ %.2f"),
                    "venda_total": st.column_config.NumberColumn("Receita Desossa (R$)", disabled=True, format="R$ %.2f"),
                    "preco_medio_final": st.column_config.NumberColumn("Custo Médio Final (R$)", disabled=True, format="R$ %.2f"),
                    "custo_masterboi": st.column_config.NumberColumn("Custo Adicional (R$)", format="%.2f", step=0.01),
                }
            )

        edited_bov = st.data_editor(
            df_bov_view,
            key="editor_bovino_consolidado",
            width="stretch",
            hide_index=True,
            height=620,
            column_config=col_cfg_bov,
            alt="Matriz consolidada de cortes bovinos",
        )

        extras_orig = st.session_state.rend_state.get("bovino_extras_traseiro", {})
        mudancas_ext: dict[str, dict] = {}
        for _, r in edited_bov.iterrows():
            cod_str = str(int(r["codigo"]))
            if cod_str not in extras_orig:
                continue
            nova_str_o = str(r["pesagens_col_o"]).strip() if pd.notna(r["pesagens_col_o"]) else ""
            p_soma, _, _, _ = reng.parse_pesagens(nova_str_o)
            ant_str_o = str(extras_orig[cod_str].get("pesagens", ""))
            ant_c = float(extras_orig[cod_str].get("custo", 0.0))
            c_novo = float(r["custo_masterboi"]) if (admin and "custo_masterboi" in r and pd.notna(r["custo_masterboi"])) else ant_c
            if nova_str_o != ant_str_o or (admin and abs(c_novo - ant_c) > 1e-4):
                mudancas_ext[cod_str] = {"pesagens": nova_str_o, "peso": p_soma, "custo": c_novo}

        if mudancas_ext:
            def _mut_ext(s: dict) -> None:
                ex = s.setdefault("bovino_extras_traseiro", {})
                for k_cod, val in mudancas_ext.items():
                    ex[k_cod] = val

            fresh, _, _ = reng.update_state_atomic(_mut_ext, operador=operador)
            st.session_state.rend_state = fresh
            st.rerun()

        if admin:
            with st.container(border=True):
                c_nf1, c_nf2 = st.columns([7, 3], vertical_alignment="center")
                with c_nf1:
                    st.markdown("###### Exportar Cortes Consolidados para a Nota Fiscal")
                    st.caption("Transfere os cortes com volume apurado utilizando o **Custo Médio Final Ponderado**.")
                with c_nf2:
                    if st.button(
                        "Registrar Cortes na Nota Fiscal",
                        type="primary",
                        icon=":material/save:",
                        width="stretch",
                        key="btn_reg_cortes_nf",
                    ):
                        itens_envio = []
                        for l in bov["linhas"]:
                            peso_tot = l["peso_bovino"] + l["peso_masterboi"]
                            pm_final = l["preco_medio_final"]
                            if peso_tot > 0 and pm_final > 0:
                                itens_envio.append(
                                    {
                                        "codigo": int(l["codigo"]),
                                        "descricao": l["corte"],
                                        "quantidade": round(peso_tot, 3),
                                        "valor_unitario": round(pm_final, 2),
                                        "valor_total": round(peso_tot * pm_final, 2),
                                    }
                                )
                        if not itens_envio:
                            st.warning("Nenhum corte com peso e custo válido para enviar.")
                        else:
                            df_nf_atual = data_manager.get_nota_fiscal()
                            cods_nf = set(int(c) for c in df_nf_atual["codigo"].dropna()) if not df_nf_atual.empty else set()
                            duplicados = [x for x in itens_envio if x["codigo"] in cods_nf]
                            novos = [x for x in itens_envio if x["codigo"] not in cods_nf]

                            if duplicados:
                                def _sub() -> None:
                                    _, msg_r, n_ok = data_manager.replace_items_nota_por_codigo(itens_envio)
                                    st.toast(msg_r, icon=":material/save:")

                                def _add_all() -> None:
                                    for x in itens_envio:
                                        data_manager.add_item_nota(**x)
                                    st.toast(f"{len(itens_envio)} cortes adicionados à Nota Fiscal!", icon=":material/save:")

                                dialogs.dialog_enviar_nf_conflito(novos, duplicados, _sub, _add_all)
                            else:
                                for x in itens_envio:
                                    data_manager.add_item_nota(**x)
                                st.toast(f"{len(itens_envio)} cortes registrados na Nota Fiscal!", icon=":material/save:")

    elif sub_bov == "Dianteiro (Boi Casado)":
        ui_desossa.render_painel_desossa("DIANTEIRO", part_base="peca")
    elif sub_bov == "Traseiro (Boi Casado)":
        ui_desossa.render_painel_desossa("TRASEIRO", part_base="rendimento")
    elif sub_bov == "Dianteiro Masterboi":
        ui_desossa.render_painel_desossa("DIANTEIRO_MASTERBOI", part_base="peca")

# ------------------------------------------------------------------------------
# FLUXO 2: SUÍNO & CARNEIRO
# ------------------------------------------------------------------------------
with fluxo_acougue[1]:
    sub_sc_raw = st.segmented_control(
        "Selecione a Linha de Desossa:",
        options=["Desossa Suína (Carcaça)", "Desossa Ovina (Carneiro)"],
        default=st.session_state.get("seg_sc_sel", "Desossa Suína (Carcaça)"),
        key="seg_sc_ctl",
        width="stretch",
    )
    sub_sc = sub_sc_raw or st.session_state.get("seg_sc_sel", "Desossa Suína (Carcaça)")
    st.session_state["seg_sc_sel"] = sub_sc

    if "Suína" in sub_sc:
        ui_desossa.render_painel_desossa("SUINO", part_base="rendimento")
    else:
        ui_desossa.render_painel_desossa("CARNEIRO", part_base="peca")

# ------------------------------------------------------------------------------
# FLUXO 3: RECEITAS & PRODUÇÃO PRÓPRIA
# ------------------------------------------------------------------------------
with fluxo_acougue[2]:
    mapa_chave_rec = {
        "Kit Feijoada (Cód. 4457)": "KIT_FEIJOADA",
        "Carne de Sol Bovina (Cód. 3311)": "CARNE_SOL_BOVINA",
        "Carne de Sol Suína (Cód. 30515)": "CARNE_SOL_SUINA",
        "Panelada Bovina (Cód. 6456)": "PANELADA",
    }
    opcoes_rec = list(mapa_chave_rec.keys())

    if admin:
        col_rec_sel, col_rec_sync = st.columns([7, 3], vertical_alignment="bottom")
    else:
        col_rec_sel = st.container()
        col_rec_sync = None

    with col_rec_sel:
        sub_rec_raw = st.segmented_control(
            "Selecione a Ficha Técnica de Produção:",
            options=opcoes_rec,
            default=st.session_state.get("seg_rec_sel", opcoes_rec[0]),
            key="seg_rec_ctl",
            width="stretch",
        )
        sub_rec = sub_rec_raw or st.session_state.get("seg_rec_sel", opcoes_rec[0])
        st.session_state["seg_rec_sel"] = sub_rec

    if admin and col_rec_sync is not None:
        with col_rec_sync:
            if st.button(
                "Sincronizar Custos c/ Desossa",
                icon=":material/sync:",
                width="stretch",
                key="btn_sync_rec_desossa",
            ):
                def _mut_sync_rec(s: dict) -> None:
                    mapa_custos = reng.obter_mapa_custos_atualizados(s)
                    for rec_obj in s["receitas"].values():
                        for ing in rec_obj["ingredientes"]:
                            cod_i = int(ing["codigo"])
                            if cod_i in mapa_custos and mapa_custos[cod_i] > 0:
                                ing["custo_kg"] = mapa_custos[cod_i]

                fresh, _, _ = reng.update_state_atomic(_mut_sync_rec, operador=operador)
                st.session_state.rend_state = fresh
                st.toast("Custos dos insumos atualizados com a Desossa!", icon=":material/sync:")
                st.rerun()

    chave_rec_atual = mapa_chave_rec[sub_rec]
    dados_rec = st.session_state.rend_state["receitas"][chave_rec_atual]
    calc_r = reng.calcular_receita(dados_rec)

    with st.container(border=True):
        if admin:
            c_r1, c_r2, c_r3, c_r4 = st.columns([4, 2, 2, 2], vertical_alignment="bottom")
        else:
            c_r1 = st.container()
            c_r2 = c_r3 = c_r4 = None

        with c_r1:
            novo_rend_str = st.text_input(
                f"Volume Final Produzido — {dados_rec['produto']} (KG):",
                value=str(dados_rec.get("rendimento_str", "")),
                key=f"rend_str_{chave_rec_atual}",
                placeholder="Ex: 18,40 + 12,055",
            )

        if admin and c_r2 is not None and c_r3 is not None and c_r4 is not None:
            with c_r2:
                pv_rec_atual = float(dados_rec.get("preco_venda", 0.0) or 0.0)
                novo_pv_rec_in = st.number_input(
                    "Preço de Venda / KG (R$):",
                    min_value=0.0,
                    value=pv_rec_atual if pv_rec_atual > 0 else None,
                    step=0.01,
                    format="%.2f",
                    placeholder="Ex: 38,93",
                    key=f"pv_rec_{chave_rec_atual}",
                )
                novo_pv_rec = float(novo_pv_rec_in or 0.0)
            with c_r3:
                if st.button(
                    "Enviar p/ Nota Fiscal",
                    key=f"nf_rec_{chave_rec_atual}",
                    type="primary",
                    icon=":material/save:",
                    width="stretch",
                ):
                    if calc_r["rendimento_final"] > 0 and calc_r["custo_un_produzido"] > 0:
                        data_manager.add_item_nota(
                            codigo=dados_rec["codigo"],
                            descricao=dados_rec["produto"],
                            quantidade=round(calc_r["rendimento_final"], 3),
                            valor_unitario=round(calc_r["custo_un_produzido"], 2),
                            valor_total=round(calc_r["custo_total_insumos"], 2),
                        )
                        st.toast(f"{dados_rec['produto']} registrado na Nota Fiscal!", icon=":material/save:")
                    else:
                        st.warning("Informe o volume produzido e os insumos antes de registrar.")
            with c_r4:
                if st.button(
                    "Limpar Ficha",
                    key=f"zerar_rec_{chave_rec_atual}",
                    icon=":material/cleaning_services:",
                    width="stretch",
                ):
                    def _do_zerar_rec() -> None:
                        def _mut(s: dict) -> None:
                            r_obj = s["receitas"][chave_rec_atual]
                            r_obj["rendimento_str"] = ""
                            for ing in r_obj.get("ingredientes", []):
                                ing["pesagens"] = ""
                        fresh, _, _ = reng.update_state_atomic(_mut, operador=operador)
                        st.session_state.rend_state = fresh
                        st.toast(f"Pesagens de {dados_rec['produto']} redefinidas!", icon=":material/cleaning_services:")

                    dialogs.dialog_confirmar_acao(
                        f"Limpar ficha — {dados_rec['produto']}",
                        "Deseja zerar o volume produzido e as pesagens de todos os insumos desta ficha?",
                        "Sim, limpar ficha",
                        _do_zerar_rec,
                    )
        else:
            novo_pv_rec = float(dados_rec.get("preco_venda", 0.0) or 0.0)

        if novo_rend_str != dados_rec.get("rendimento_str") or (admin and abs(novo_pv_rec - float(dados_rec.get("preco_venda", 0.0))) > 1e-4):
            def _mut_rec_top(s: dict) -> None:
                r_obj = s["receitas"][chave_rec_atual]
                r_obj["rendimento_str"] = novo_rend_str
                if admin:
                    r_obj["preco_venda"] = novo_pv_rec
            fresh, _, _ = reng.update_state_atomic(_mut_rec_top, operador=operador)
            st.session_state.rend_state = fresh
            st.rerun()

    if admin:
        rk1, rk2, rk3, rk4, rk5 = st.columns(5)
        with rk1:
            styles.render_kpi_card("Total de Insumos", f"{calc_r['peso_total_insumos']:,.3f} kg", f"Custo Total: R$ {calc_r['custo_total_insumos']:,.2f}")
        with rk2:
            styles.render_kpi_card("Produção Acabada", f"{calc_r['rendimento_final']:,.3f} kg", f"{calc_r['qtd_pesos_rend']} lotes apontados", accent=True, value_color="#34D399")
        with rk3:
            label_q = "Quebra de Processo" if calc_r["quebra_kg"] >= 0 else "Ganho de Rendimento"
            styles.render_kpi_card(label_q, f"{calc_r['quebra_kg']:,.3f} kg", f"{calc_r['quebra_pct']*100:.2f}% sobre insumos", value_color="#FBBF24")
        with rk4:
            styles.render_kpi_card("Custo Final / KG", f"R$ {calc_r['custo_un_produzido']:,.2f}", f"Preço Venda: R$ {calc_r['preco_venda']:,.2f}/kg", accent=True, value_color="#38BDF8")
        with rk5:
            styles.render_kpi_card("Markup / Margem", f"{calc_r['mkp_pct']*100:.2f}%", f"Margem Bruta: {calc_r['mkd_pct']*100:.2f}%")
    else:
        rk1, rk2, rk3 = st.columns(3)
        with rk1:
            styles.render_kpi_card("Total de Insumos", f"{calc_r['peso_total_insumos']:,.3f} kg", "Matéria-prima pesada")
        with rk2:
            styles.render_kpi_card("Produção Acabada", f"{calc_r['rendimento_final']:,.3f} kg", f"{calc_r['qtd_pesos_rend']} lotes apontados", accent=True, value_color="#34D399")
        with rk3:
            label_q = "Quebra de Processo" if calc_r["quebra_kg"] >= 0 else "Ganho de Rendimento"
            styles.render_kpi_card(label_q, f"{calc_r['quebra_kg']:,.3f} kg", f"{calc_r['quebra_pct']*100:.2f}% sobre insumos", value_color="#FBBF24")

    st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)

    linhas_rec_ui = []
    for l in calc_r["linhas"]:
        row_r = {
            "codigo": l["codigo"],
            "ingrediente": l["ingrediente"],
            "pesagens": l["pesagens"],
            "qtd_pesos": l["qtd_pesagens"],
            "peso_kg": round(l["peso_kg"], 3),
            "part_pct": round(l["part_pct"] * 100, 2),
        }
        if admin:
            row_r["custo_kg"] = round(l["custo_kg"], 2)
            row_r["custo_total"] = round(l["custo_total"], 2)
        linhas_rec_ui.append(row_r)

    col_cfg_rec = {
        "codigo": st.column_config.NumberColumn("Código", disabled=True, width="small"),
        "ingrediente": st.column_config.TextColumn("Matéria-Prima / Ingrediente", disabled=True, width="medium"),
        "pesagens": st.column_config.TextColumn("Pesagens Utilizadas (KG)", width="large"),
        "qtd_pesos": st.column_config.NumberColumn("Lotes", disabled=True, width="small"),
        "peso_kg": st.column_config.NumberColumn("Peso Total (KG)", disabled=True, format="%.3f"),
        "part_pct": st.column_config.NumberColumn("Participação (%)", disabled=True, format="%.2f%%"),
    }
    if admin:
        col_cfg_rec.update(
            {
                "custo_kg": st.column_config.NumberColumn("Custo Unitário (R$)", format="%.2f", step=0.01),
                "custo_total": st.column_config.NumberColumn("Custo Total (R$)", disabled=True, format="R$ %.2f"),
            }
        )

    edited_rec = st.data_editor(
        pd.DataFrame(linhas_rec_ui),
        key=f"editor_rec_{chave_rec_atual}",
        width="stretch",
        hide_index=True,
        column_config=col_cfg_rec,
        alt=f"Ingredientes da ficha técnica {dados_rec['produto']}",
    )

    mapa_ing_orig = {int(ing["codigo"]): ing for ing in dados_rec["ingredientes"]}
    alt_rec: dict[int, dict] = {}
    for _, r in edited_rec.iterrows():
        cod_i = int(r["codigo"])
        ing_orig = mapa_ing_orig.get(cod_i)
        if not ing_orig:
            continue
        n_pes = str(r["pesagens"]) if pd.notna(r["pesagens"]) else ""
        n_ckg = float(r["custo_kg"]) if (admin and "custo_kg" in r and pd.notna(r["custo_kg"])) else float(ing_orig.get("custo_kg", 0.0))
        if n_pes != ing_orig.get("pesagens", "") or (admin and abs(n_ckg - float(ing_orig.get("custo_kg", 0.0))) > 1e-4):
            alt_rec[cod_i] = {"pesagens": n_pes, "custo_kg": n_ckg}

    if alt_rec:
        def _mut_rec_grid(s: dict) -> None:
            for ing in s["receitas"][chave_rec_atual]["ingredientes"]:
                cod_i = int(ing["codigo"])
                if cod_i in alt_rec:
                    ing["pesagens"] = alt_rec[cod_i]["pesagens"]
                    if admin:
                        ing["custo_kg"] = alt_rec[cod_i]["custo_kg"]
        fresh, _, _ = reng.update_state_atomic(_mut_rec_grid, operador=operador)
        st.session_state.rend_state = fresh
        st.rerun()

    if chave_rec_atual == "PANELADA":
        with st.container(border=True):
            st.markdown("###### Dimensionamento de Batelada — Proporção Padrão (44% Tripa Fina | 40% Bucho | 16% Mocotó)")
            col_sim_p, col_sim_res = st.columns([2, 5])
            with col_sim_p:
                lote_alvo = st.number_input(
                    "Meta de Produção (KG):",
                    min_value=1.0,
                    value=float(dados_rec.get("meta_simulacao_kg", 96.0)),
                    step=5.0,
                    key="num_meta_panelada",
                )
                if abs(lote_alvo - float(dados_rec.get("meta_simulacao_kg", 96.0))) > 1e-4:
                    def _mut_meta_p(s: dict) -> None:
                        s["receitas"]["PANELADA"]["meta_simulacao_kg"] = lote_alvo
                    fresh, _, _ = reng.update_state_atomic(_mut_meta_p, operador=operador)
                    st.session_state.rend_state = fresh
            with col_sim_res:
                st.markdown(
                    f"""
                    - **5710 - TRIPA FINA (Meta 44%)**: `{lote_alvo * 0.44:,.3f} kg` *(Participação real no lote: `{calc_r['linhas'][0]['part_pct']*100:.1f}%`)*
                    - **5709 - BUCHO BOVINO (Meta 40%)**: `{lote_alvo * 0.40:,.3f} kg` *(Participação real no lote: `{calc_r['linhas'][1]['part_pct']*100:.1f}%`)*
                    - **4342 - MOCOTÓ BOVINO (Meta 16%)**: `{lote_alvo * 0.16:,.3f} kg` *(Participação real no lote: `{calc_r['linhas'][2]['part_pct']*100:.1f}%`)*
                    """
                )

# ------------------------------------------------------------------------------
# FLUXO 4: CONTROLE DE MIÚDOS & PESAGENS EXTRAS
# ------------------------------------------------------------------------------
with fluxo_acougue[3]:
    lista_anot = st.session_state.rend_state.setdefault("anotacoes", [])
    linhas_anot, soma_geral_anot, total_tickets_anot = reng.calcular_anotacoes(lista_anot)

    col_t_anot, col_z_anot = st.columns([8, 2], vertical_alignment="center")
    with col_t_anot:
        st.markdown("##### Controle Consolidado de Miúdos, Subprodutos & Pesagens Operacionais")
        st.caption(
            "Acompanhamento centralizado de Fígado Bovino, Coração Bovino, Panelada, Picadinho, "
            "Carne Moída, Bife Amaciado, Sarrabulho, Pé Suíno, Orelha Suína, Buchada e Frissura."
        )
    with col_z_anot:
        if admin:
            if st.button(
                "Limpar Pesagens",
                icon=":material/cleaning_services:",
                width="stretch",
                key="btn_limpar_anot",
            ):
                def _do_limpar_anot() -> None:
                    def _mut(s: dict) -> None:
                        for a in s.get("anotacoes", []):
                            a["pesagens"] = ""
                    fresh, _, _ = reng.update_state_atomic(_mut, operador=operador)
                    st.session_state.rend_state = fresh
                    st.toast("Pesagens de Miúdos redefinidas!", icon=":material/cleaning_services:")

                dialogs.dialog_confirmar_acao(
                    "Limpar pesagens de Miúdos",
                    "Deseja zerar todas as pesagens apontadas na aba de Miúdos e Pesagens Extras?",
                    "Sim, limpar pesagens",
                    _do_limpar_anot,
                )

    opcoes_anot = [f"{a['codigo']} - {a['item']} ({a['origem']})" for a in lista_anot]
    with st.form(key="form_bip_anotacoes", clear_on_submit=True, border=True):
        ca1, ca2, ca3 = st.columns([4, 4, 2], vertical_alignment="bottom")
        with ca1:
            sel_anot = st.selectbox("1. Selecionar Item / Subproduto:", options=opcoes_anot, key="sel_bip_anot")
        with ca2:
            val_anot_str = st.text_input(
                "2. Informar Peso(s) da Balança (KG) [Enter]:",
                placeholder="Ex: 5,400  ou  5,40 6,10 4,85",
                key="in_bip_anot",
            )
        with ca3:
            sub_anot = st.form_submit_button("Registrar Peso", type="primary", icon=":material/add:", width="stretch")

        if sub_anot:
            texto_anot = str(val_anot_str or "").strip()
            soma_a, qtd_a, _, _ = reng.parse_pesagens(texto_anot)
            if not texto_anot or reng.tem_token_invalido_pesagem(texto_anot) or soma_a <= 0:
                ui_desossa._set_feedback(
                    "bip_anot",
                    "error",
                    f"Peso inválido ({texto_anot or 'vazio'}). Informe um peso válido maior que zero.",
                )
            else:
                cod_sel = int(sel_anot.split(" - ")[0])

                def _mut_anot(s: dict) -> None:
                    for a in s.get("anotacoes", []):
                        if int(a["codigo"]) == cod_sel:
                            a["pesagens"] = reng.append_pesagem(a.get("pesagens", ""), texto_anot)
                            break

                fresh, _, _ = reng.update_state_atomic(_mut_anot, operador=operador)
                st.session_state.rend_state = fresh
                st.session_state["undo_anot"] = {
                    "cod_sel": cod_sel,
                    "qtd_tokens": qtd_a,
                    "soma_kg": soma_a,
                    "label": sel_anot,
                }
                ui_desossa._set_feedback(
                    "bip_anot",
                    "success",
                    f"+{soma_a:.3f} kg ({qtd_a} pesagem/ns) registrado em {sel_anot}!",
                )
                st.rerun()

    undo_anot = st.session_state.get("undo_anot")
    ca_fb, ca_undo = st.columns([8, 2], vertical_alignment="center")
    with ca_fb:
        ui_desossa._render_feedback("bip_anot")
    with ca_undo:
        if undo_anot:
            if st.button(
                f"Desfazer (+{undo_anot['soma_kg']:.3f} kg)",
                key="btn_undo_anot",
                icon=":material/undo:",
                width="stretch",
            ):
                def _mut_u_anot(s: dict) -> None:
                    for a in s.get("anotacoes", []):
                        if int(a["codigo"]) == undo_anot["cod_sel"]:
                            nova_s, _ = reng.remover_ultima_pesagem(a.get("pesagens", ""), undo_anot["qtd_tokens"])
                            a["pesagens"] = nova_s
                            break
                fresh, _, _ = reng.update_state_atomic(_mut_u_anot, operador=operador)
                st.session_state.rend_state = fresh
                st.session_state.pop("undo_anot", None)
                st.toast("Última pesagem revertida!", icon=":material/undo:")
                st.rerun()

    ak1, ak2, ak3 = st.columns(3)
    with ak1:
        styles.render_kpi_card("Volume Total Apurado", f"{soma_geral_anot:,.3f} kg", f"{len(linhas_anot)} itens em acompanhamento", accent=True, value_color="#34D399")
    with ak2:
        styles.render_kpi_card("Total de Pesagens", f"{total_tickets_anot} lotes", "Consolidação automática")
    with ak3:
        peso_buchada = next((x["peso_total_kg"] for x in linhas_anot if x["codigo"] == 14338), 0.0)
        peso_frissura = next((x["peso_total_kg"] for x in linhas_anot if x["codigo"] == 27025), 0.0)
        styles.render_kpi_card("Volume Ovino (Buchada & Frissura)", f"{peso_buchada + peso_frissura:,.3f} kg", f"Buchada: {peso_buchada:,.3f} kg | Frissura: {peso_frissura:,.3f} kg", value_color="#38BDF8")

    st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)

    df_anot_grid = pd.DataFrame(
        [
            {
                "codigo": l["codigo"],
                "item": l["item"],
                "origem": l["origem"],
                "pesagens": l["pesagens"],
                "qtd_pesagens": l["qtd_pesagens"],
                "peso_total_kg": round(l["peso_total_kg"], 3),
                "observacao": l["observacao"],
            }
            for l in linhas_anot
        ]
    )

    ed_anot = st.data_editor(
        df_anot_grid,
        key="editor_topico_anotacoes",
        width="stretch",
        hide_index=True,
        num_rows="dynamic" if admin else "fixed",
        column_config={
            "codigo": st.column_config.NumberColumn("Código", width="small", step=1, disabled=not admin),
            "item": st.column_config.TextColumn("Descrição do Item", width="medium", disabled=not admin),
            "origem": st.column_config.SelectboxColumn(
                "Categoria / Setor",
                options=["Bovino / Miúdos", "Bovino / Produção", "Bovino / Extra", "Suíno", "Carneiro", "Geral"],
                width="small",
                disabled=not admin,
            ),
            "pesagens": st.column_config.TextColumn("Registro de Pesagens (KG)", width="large"),
            "qtd_pesagens": st.column_config.NumberColumn("Lotes", disabled=True, width="small"),
            "peso_total_kg": st.column_config.NumberColumn("Peso Acumulado (KG)", disabled=True, format="%.3f"),
            "observacao": st.column_config.TextColumn("Observações / Referência", width="small"),
        },
        alt="Tabela de controle de miúdos e pesagens extras",
    )

    nova_lista_anot = []
    mudou_anot = len(ed_anot) != len(lista_anot)
    for idx, r in ed_anot.iterrows():
        cod_v = int(r["codigo"]) if pd.notna(r["codigo"]) else 0
        item_v = str(r["item"]).strip() if pd.notna(r["item"]) else "NOVO ITEM"
        orig_v = str(r["origem"]) if pd.notna(r["origem"]) else "Geral"
        pes_v = str(r["pesagens"]) if pd.notna(r["pesagens"]) else ""
        obs_v = str(r["observacao"]) if pd.notna(r["observacao"]) else ""
        nova_lista_anot.append(
            {"codigo": cod_v, "item": item_v, "origem": orig_v, "pesagens": pes_v, "observacao": obs_v}
        )
        if idx < len(lista_anot):
            ant = lista_anot[idx]
            if (
                cod_v != int(ant.get("codigo", 0))
                or item_v != ant.get("item", "")
                or orig_v != ant.get("origem", "")
                or pes_v != ant.get("pesagens", "")
                or obs_v != ant.get("observacao", "")
            ):
                mudou_anot = True

    if mudou_anot:
        def _mut_anot_tbl(s: dict) -> None:
            s["anotacoes"] = nova_lista_anot
        fresh, _, _ = reng.update_state_atomic(_mut_anot_tbl, operador=operador)
        st.session_state.rend_state = fresh
        st.rerun()
