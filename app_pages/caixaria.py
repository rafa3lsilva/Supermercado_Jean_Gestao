"""Página 2: Gestão de Caixaria, Conversão & Perdas (com RBAC, Fragmentos e Undo)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import data_manager
import rendimento_engine as reng
from core import auth, dialogs, styles, ui_desossa

admin = auth.is_admin()
operador = auth.current_operator()

dados_cx = st.session_state.rend_state["caixaria"]
calc_cx = reng.calcular_caixaria(dados_cx)
produtos_df_cx = data_manager.get_produtos() if admin else pd.DataFrame()

if admin:
    col_cx_head, col_cx_sync, col_cx_np, col_cx_zerar = st.columns([4, 2, 2, 2], vertical_alignment="center")
else:
    col_cx_head = st.container()
    col_cx_sync = col_cx_np = col_cx_zerar = None

with col_cx_head:
    styles.render_page_header(
        "CONTROLE OPERACIONAL DE CAIXARIA",
        "Gestão de Caixaria, Conversão & Perdas",
        (
            "Controle integrado de transformação entre cortes (Saída -> Entrada), apuração de custo médio de conversão e registro de descartes."
            if admin
            else "Registro rápido de conversão entre cortes e apontamento físico de descartes na balança."
        ),
    )

if admin and col_cx_sync is not None and col_cx_np is not None and col_cx_zerar is not None:
    with col_cx_sync:
        if st.button(
            "Sincronizar Custos",
            type="primary",
            icon=":material/sync:",
            width="stretch",
            key="btn_cx_sync_cat",
            help="Atualiza os custos unitários da Caixaria a partir do Catálogo de Produtos",
        ):
            def _mut_sync_cx(s: dict) -> None:
                mapa_cad = {
                    int(r["codigo"]): float(r.get("custo_padrao", 0.0))
                    for _, r in produtos_df_cx.iterrows()
                    if float(r.get("custo_padrao", 0.0)) > 0
                }
                for item_p in s["caixaria"]["perdas_custos"]:
                    cod_p = int(item_p["codigo"])
                    if cod_p in mapa_cad:
                        item_p["custo_kg"] = mapa_cad[cod_p]

            fresh, _, _ = reng.update_state_atomic(_mut_sync_cx, operador=operador)
            st.session_state.rend_state = fresh
            st.toast("Custos sincronizados a partir do Catálogo!", icon=":material/sync:")
            st.rerun()

    with col_cx_np:
        if st.button(
            "Gerar Notas de Perda",
            icon=":material/inventory:",
            width="stretch",
            key="btn_cx_to_np",
            help="Envia automaticamente as perdas pesadas na Caixaria para o Gerador de Notas de Perda",
        ):
            st.session_state["np_importar_caixaria"] = True
            st.switch_page("app_pages/notas_perda.py")

    with col_cx_zerar:
        if st.button(
            "Limpar Movimentação",
            icon=":material/cleaning_services:",
            width="stretch",
            key="btn_cx_limpar",
        ):
            def _do_limpar_cx() -> None:
                def _mut(s: dict) -> None:
                    cx = s["caixaria"]
                    for p in cx.get("perdas_custos", []):
                        p["pesagens_perda"] = ""
                    for s_it in cx.get("saidas", []):
                        s_it["pesagens_saida"] = ""
                    for e_it in cx.get("entradas", []):
                        e_it["pesagens_entrada"] = ""

                fresh, _, _ = reng.update_state_atomic(_mut, operador=operador)
                st.session_state.rend_state = fresh
                st.toast("Movimentações da Caixaria redefinidas!", icon=":material/cleaning_services:")

            dialogs.dialog_confirmar_acao(
                "Limpar movimentação da Caixaria",
                "Deseja zerar todas as pesagens de Saída, Entrada e Perdas da Caixaria?",
                "Sim, limpar movimentação",
                _do_limpar_cx,
            )

# Adicionar produto do catálogo (exclusivo Admin)
if admin:
    with st.expander("Adicionar Produto do Catálogo à Operação de Caixaria", expanded=False):
        if not produtos_df_cx.empty:
            c_inc1, c_inc2, c_inc3, c_inc4 = st.columns([4, 2, 2, 2], vertical_alignment="bottom")
            opcoes_cad_cx = [f"{int(r['codigo'])} - {r['descricao']}" for _, r in produtos_df_cx.iterrows()]
            with c_inc1:
                sel_novo_cx = st.selectbox("Produto do Catálogo:", options=opcoes_cad_cx, key="sel_add_prod_cx")
            with c_inc2:
                onde_inc = st.selectbox(
                    "Disponibilizar em:",
                    options=["Todas as Listas (Saída, Entrada e Perda)", "Saídas e Perdas", "Somente Entradas"],
                    key="onde_add_cx",
                )
            with c_inc3:
                custo_inc_man_in = st.number_input(
                    "Custo Unitário (R$/KG):",
                    min_value=0.0,
                    value=None,
                    step=0.01,
                    format="%.2f",
                    placeholder="Ex: 38,93",
                    key="num_custo_add_cx",
                )
                custo_inc_man = float(custo_inc_man_in or 0.0)
            with c_inc4:
                if st.button("Habilitar Produto", type="primary", icon=":material/add:", width="stretch", key="btn_hab_cx"):
                    cod_inc = int(sel_novo_cx.split(" - ")[0])
                    row_prod = produtos_df_cx[produtos_df_cx["codigo"] == cod_inc].iloc[0]
                    nome_inc = str(row_prod["descricao"]).strip()
                    custo_final_inc = custo_inc_man if custo_inc_man > 0 else float(row_prod.get("custo_padrao", 0.0))

                    def _mut_add_cx(s: dict) -> None:
                        cx_s = s["caixaria"]
                        if not any(int(x["codigo"]) == cod_inc for x in cx_s["perdas_custos"]):
                            cx_s["perdas_custos"].append(
                                {"codigo": cod_inc, "corte": nome_inc, "pesagens_perda": "", "custo_kg": custo_final_inc}
                            )
                        if "Saída" in onde_inc and not any(int(x["codigo"]) == cod_inc for x in cx_s["saidas"]):
                            cx_s["saidas"].append({"codigo": cod_inc, "corte": nome_inc, "pesagens_saida": ""})
                        if ("Entrada" in onde_inc or "Todas" in onde_inc) and not any(int(x["codigo"]) == cod_inc for x in cx_s["entradas"]):
                            cx_s["entradas"].append({"codigo": cod_inc, "corte": nome_inc, "pesagens_entrada": ""})

                    if custo_final_inc > 0:
                        data_manager.update_custo_padrao_por_codigo(cod_inc, custo_final_inc)
                    fresh, _, _ = reng.update_state_atomic(_mut_add_cx, operador=operador)
                    st.session_state.rend_state = fresh
                    st.toast(f"'{nome_inc}' habilitado na Caixaria!", icon=":material/add:")
                    st.rerun()

# KPIs Gerais da Caixaria (Admin vê R$; Operador vê apenas físico)
if admin:
    ck1, ck2, ck3, ck4, ck5 = st.columns(5)
    with ck1:
        styles.render_kpi_card("Total de Perdas", f"R$ {calc_cx['total_valor_perda']:,.2f}", f"Volume: {calc_cx['total_peso_perda']:,.3f} kg", value_color="#F87171")
    with ck2:
        styles.render_kpi_card("Volume de Saída", f"{calc_cx['total_peso_saida']:,.3f} kg", "Enviado p/ Transformação", accent=True)
    with ck3:
        styles.render_kpi_card("Custo de Saída", f"R$ {calc_cx['total_valor_saida']:,.2f}", "Valor em Reprocessamento", accent=True, value_color="#38BDF8")
    with ck4:
        styles.render_kpi_card("Custo Médio Conversão", f"R$ {calc_cx['custo_medio_saida']:,.2f}/kg", "Rateado por KG", value_color="#FBBF24")
    with ck5:
        cor_dif = "#34D399" if abs(calc_cx["diferenca_peso"]) < 0.005 else "#F87171"
        styles.render_kpi_card("Volume de Entrada", f"{calc_cx['total_peso_entrada']:,.3f} kg", f"Rateado: R$ {calc_cx['total_nota_entrada']:,.2f}", value_color=cor_dif)
else:
    ck1, ck2, ck3 = st.columns(3)
    with ck1:
        styles.render_kpi_card("Volume Descartado", f"{calc_cx['total_peso_perda']:,.3f} kg", "Apontado em Perdas", value_color="#F87171")
    with ck2:
        styles.render_kpi_card("Volume Total de Saída", f"{calc_cx['total_peso_saida']:,.3f} kg", "Enviado p/ Transformação", accent=True)
    with ck3:
        cor_dif = "#34D399" if abs(calc_cx["diferenca_peso"]) < 0.005 else "#F87171"
        styles.render_kpi_card("Volume Total de Entrada", f"{calc_cx['total_peso_entrada']:,.3f} kg", f"Diferença física: {calc_cx['diferenca_peso']:+,.3f} kg", value_color=cor_dif)

st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)


@st.fragment
def _render_aba_conversao() -> None:
    st_state = st.session_state.rend_state
    cx = st_state["caixaria"]
    calc = reng.calcular_caixaria(cx)
    mapa_custo_atual = {int(x["codigo"]): float(x.get("custo_kg", 0.0)) for x in cx["perdas_custos"]}
    opcoes_cx_s = [f"{item['codigo']} - {item['corte']}" for item in cx["saidas"]]
    opcoes_cx_e = [f"{item['codigo']} - {item['corte']}" for item in cx["entradas"]]
    idx_padrao_e = next((i for i, s in enumerate(opcoes_cx_e) if "6030" in s), 0)

    with st.form("form_bip_cx_unificado", clear_on_submit=True, border=True):
        st.markdown("###### Registro Rápido de Conversão (Saída de Corte -> Entrada Reprocessada)")
        if admin:
            cu1, cu2, cu3, cu4, cu5 = st.columns([3, 3, 2, 2, 2], vertical_alignment="bottom")
        else:
            cu1, cu2, cu3, cu5 = st.columns([3, 3, 3, 2], vertical_alignment="bottom")
            cu4 = None

        with cu1:
            sel_cx_s = st.selectbox("1. Corte de Origem (Saída):", options=opcoes_cx_s, key="sel_unif_cx_s")
        with cu2:
            sel_cx_e = st.selectbox("2. Produto Resultante (Entrada):", options=opcoes_cx_e, index=idx_padrao_e, key="sel_unif_cx_e")
        with cu3:
            val_cx_unif = st.text_input("3. Peso(s) (KG) [Enter]:", placeholder="Ex: 1,496 2,29", key="in_cx_unif_peso")

        if admin and cu4 is not None:
            with cu4:
                custo_man_unif_in = st.number_input(
                    "4. Custo Manual (Opcional):",
                    min_value=0.0,
                    value=None,
                    step=0.01,
                    format="%.2f",
                    placeholder="Ex: 38,93",
                    key="in_cx_unif_custo",
                )
                custo_man_unif = float(custo_man_unif_in or 0.0)
        else:
            custo_man_unif = 0.0

        with cu5:
            sub_cx_unif = st.form_submit_button("Registrar", type="primary", icon=":material/add:", width="stretch")

        if sub_cx_unif:
            texto_peso_unif = str(val_cx_unif or "").strip()
            peso_invalido = reng.tem_token_invalido_pesagem(texto_peso_unif)
            soma_v, qtd_v, _, _ = reng.parse_pesagens(texto_peso_unif)
            cod_s = int(sel_cx_s.split(" - ")[0])
            cod_e = int(sel_cx_e.split(" - ")[0])

            if texto_peso_unif and (peso_invalido or soma_v <= 0):
                ui_desossa._set_feedback("cx_unif", "error", f"Peso inválido ('{texto_peso_unif}'). Informe valores maiores que zero.")
            elif soma_v > 0:
                def _mut_conv(s: dict) -> None:
                    cx_s = s["caixaria"]
                    if admin and custo_man_unif > 0:
                        for item_p in cx_s["perdas_custos"]:
                            if int(item_p["codigo"]) == cod_s:
                                item_p["custo_kg"] = float(custo_man_unif)
                                break
                    for item in cx_s["saidas"]:
                        if int(item["codigo"]) == cod_s:
                            item["pesagens_saida"] = reng.append_pesagem(item.get("pesagens_saida", ""), texto_peso_unif)
                            break
                    for item in cx_s["entradas"]:
                        if int(item["codigo"]) == cod_e:
                            item["pesagens_entrada"] = reng.append_pesagem(item.get("pesagens_entrada", ""), texto_peso_unif)
                            break

                if admin and custo_man_unif > 0:
                    data_manager.update_custo_padrao_por_codigo(cod_s, float(custo_man_unif))
                fresh, _, _ = reng.update_state_atomic(_mut_conv, operador=operador)
                st.session_state.rend_state = fresh
                st.session_state["undo_cx_conv"] = {
                    "cod_s": cod_s,
                    "cod_e": cod_e,
                    "qtd_tokens": qtd_v,
                    "soma_kg": soma_v,
                    "label": f"{sel_cx_s} -> {sel_cx_e}",
                }
                ui_desossa._set_feedback(
                    "cx_unif",
                    "success",
                    f"+{soma_v:.3f} kg ({qtd_v} pesagem/ns) registrado: {sel_cx_s} -> {sel_cx_e}!",
                )
                st.rerun()
            elif admin and custo_man_unif > 0:
                def _mut_custo_only(s: dict) -> None:
                    for item_p in s["caixaria"]["perdas_custos"]:
                        if int(item_p["codigo"]) == cod_s:
                            item_p["custo_kg"] = float(custo_man_unif)
                            break
                data_manager.update_custo_padrao_por_codigo(cod_s, float(custo_man_unif))
                fresh, _, _ = reng.update_state_atomic(_mut_custo_only, operador=operador)
                st.session_state.rend_state = fresh
                ui_desossa._set_feedback("cx_unif", "success", f"Custo de {sel_cx_s} atualizado para R$ {custo_man_unif:.2f}/kg!")
                st.rerun()
            else:
                ui_desossa._set_feedback("cx_unif", "warning", "Informe um peso válido maior que zero.")

    undo_conv = st.session_state.get("undo_cx_conv")
    cfb, cundo = st.columns([8, 2], vertical_alignment="center")
    with cfb:
        ui_desossa._render_feedback("cx_unif")
    with cundo:
        if undo_conv:
            if st.button(f"Desfazer (+{undo_conv['soma_kg']:.3f} kg)", key="btn_undo_cx_conv", icon=":material/undo:", width="stretch"):
                def _mut_uc(s: dict) -> None:
                    cx_s = s["caixaria"]
                    for item in cx_s["saidas"]:
                        if int(item["codigo"]) == undo_conv["cod_s"]:
                            nova_s, _ = reng.remover_ultima_pesagem(item.get("pesagens_saida", ""), undo_conv["qtd_tokens"])
                            item["pesagens_saida"] = nova_s
                            break
                    for item in cx_s["entradas"]:
                        if int(item["codigo"]) == undo_conv["cod_e"]:
                            nova_e, _ = reng.remover_ultima_pesagem(item.get("pesagens_entrada", ""), undo_conv["qtd_tokens"])
                            item["pesagens_entrada"] = nova_e
                            break
                fresh, _, _ = reng.update_state_atomic(_mut_uc, operador=operador)
                st.session_state.rend_state = fresh
                st.session_state.pop("undo_cx_conv", None)
                st.toast("Conversão desfeita!", icon=":material/undo:")
                st.rerun()

    col_tab_s, col_tab_e = st.columns(2, gap="medium")
    with col_tab_s:
        titulo_s = (
            f"###### Cortes de Saída (`Total: {calc['total_peso_saida']:,.3f} kg` | `R$ {calc['total_valor_saida']:,.2f}`)"
            if admin
            else f"###### Cortes de Saída (`Total: {calc['total_peso_saida']:,.3f} kg`)"
        )
        st.markdown(titulo_s)
        rows_s = []
        for l in calc["linhas_saidas"]:
            r_s = {
                "codigo": l["codigo"],
                "corte": l["corte"],
                "pesagens_saida": l["pesagens_saida"],
                "qtd_pesagens": l["qtd_pesagens"],
                "peso_kg": round(l["peso_kg"], 3),
            }
            if admin:
                r_s["custo_kg"] = round(l["custo_kg"], 2)
                r_s["total_rs"] = round(l["total_rs"], 2)
            rows_s.append(r_s)

        cfg_s = {
            "codigo": st.column_config.NumberColumn("Código", disabled=True, width="small"),
            "corte": st.column_config.TextColumn("Corte de Origem", disabled=True, width="medium"),
            "pesagens_saida": st.column_config.TextColumn("Pesagens de Saída", width="medium"),
            "qtd_pesagens": st.column_config.NumberColumn("Lotes", disabled=True, width="small"),
            "peso_kg": st.column_config.NumberColumn("Peso Total (KG)", disabled=True, format="%.3f"),
        }
        if admin:
            cfg_s["custo_kg"] = st.column_config.NumberColumn("Custo Unit. (R$)", format="%.2f", step=0.01)
            cfg_s["total_rs"] = st.column_config.NumberColumn("Custo Total (R$)", disabled=True, format="R$ %.2f")

        ed_s = st.data_editor(
            pd.DataFrame(rows_s),
            key="ed_cx_saidas",
            width="stretch",
            hide_index=True,
            height=500,
            column_config=cfg_s,
            alt="Tabela de cortes de saída da Caixaria",
        )
        alt_s: dict[int, dict] = {}
        orig_s_map = {int(x["codigo"]): x for x in cx["saidas"]}
        for _, r in ed_s.iterrows():
            cod_row = int(r["codigo"])
            orig = orig_s_map.get(cod_row)
            if not orig:
                continue
            ns_str = str(r["pesagens_saida"]) if pd.notna(r["pesagens_saida"]) else ""
            custo_ant = mapa_custo_atual.get(cod_row, 0.0)
            nc_val = float(r["custo_kg"]) if (admin and "custo_kg" in r and pd.notna(r["custo_kg"])) else custo_ant
            if ns_str != orig.get("pesagens_saida", "") or (admin and abs(nc_val - custo_ant) > 1e-4):
                alt_s[cod_row] = {"pesagens_saida": ns_str, "custo_kg": nc_val, "mudou_custo": admin and abs(nc_val - custo_ant) > 1e-4}

        if alt_s:
            for cod_row, info in alt_s.items():
                if info["mudou_custo"]:
                    data_manager.update_custo_padrao_por_codigo(cod_row, info["custo_kg"])
            def _mut_s_tbl(s: dict) -> None:
                for it in s["caixaria"]["saidas"]:
                    c_id = int(it["codigo"])
                    if c_id in alt_s:
                        it["pesagens_saida"] = alt_s[c_id]["pesagens_saida"]
                for it_p in s["caixaria"]["perdas_custos"]:
                    c_id = int(it_p["codigo"])
                    if c_id in alt_s and alt_s[c_id]["mudou_custo"]:
                        it_p["custo_kg"] = alt_s[c_id]["custo_kg"]
            fresh, _, _ = reng.update_state_atomic(_mut_s_tbl, operador=operador)
            st.session_state.rend_state = fresh
            st.rerun()

    with col_tab_e:
        titulo_e = (
            f"###### Produtos de Entrada (`Total: {calc['total_peso_entrada']:,.3f} kg` | `Rateado: R$ {calc['custo_medio_saida']:,.2f}/kg`)"
            if admin
            else f"###### Produtos de Entrada (`Total: {calc['total_peso_entrada']:,.3f} kg`)"
        )
        st.markdown(titulo_e)
        rows_e = []
        for l in calc["linhas_entradas"]:
            r_e = {
                "codigo": l["codigo"],
                "corte": l["corte"],
                "pesagens_entrada": l["pesagens_entrada"],
                "qtd_pesagens": l["qtd_pesagens"],
                "peso_kg": round(l["peso_kg"], 3),
            }
            if admin:
                r_e["t_nota_rs"] = round(l["t_nota_rs"], 2)
                r_e["custo_medio_rateado"] = round(l["custo_medio_rateado"], 2)
                r_e["custo_tabela_ref"] = round(l["custo_tabela_ref"], 2)
            rows_e.append(r_e)

        cfg_e = {
            "codigo": st.column_config.NumberColumn("Código", disabled=True, width="small"),
            "corte": st.column_config.TextColumn("Produto Resultante", disabled=True, width="medium"),
            "pesagens_entrada": st.column_config.TextColumn("Pesagens de Entrada", width="medium"),
            "qtd_pesagens": st.column_config.NumberColumn("Lotes", disabled=True, width="small"),
            "peso_kg": st.column_config.NumberColumn("Peso Total (KG)", disabled=True, format="%.3f"),
        }
        if admin:
            cfg_e["t_nota_rs"] = st.column_config.NumberColumn("Valor Rateado (R$)", disabled=True, format="R$ %.2f")
            cfg_e["custo_medio_rateado"] = st.column_config.NumberColumn("Custo Conversão / KG", disabled=True, format="R$ %.2f")
            cfg_e["custo_tabela_ref"] = st.column_config.NumberColumn("Custo Catálogo / KG", disabled=True, format="R$ %.2f")

        ed_e = st.data_editor(
            pd.DataFrame(rows_e),
            key="ed_cx_entradas",
            width="stretch",
            hide_index=True,
            height=500,
            column_config=cfg_e,
            alt="Tabela de produtos de entrada da Caixaria",
        )
        alt_e: dict[int, str] = {}
        orig_e_map = {int(x["codigo"]): x for x in cx["entradas"]}
        for _, r in ed_e.iterrows():
            cod_row = int(r["codigo"])
            orig = orig_e_map.get(cod_row)
            if not orig:
                continue
            ne_str = str(r["pesagens_entrada"]) if pd.notna(r["pesagens_entrada"]) else ""
            if ne_str != orig.get("pesagens_entrada", ""):
                alt_e[cod_row] = ne_str
        if alt_e:
            def _mut_e_tbl(s: dict) -> None:
                for it in s["caixaria"]["entradas"]:
                    c_id = int(it["codigo"])
                    if c_id in alt_e:
                        it["pesagens_entrada"] = alt_e[c_id]
            fresh, _, _ = reng.update_state_atomic(_mut_e_tbl, operador=operador)
            st.session_state.rend_state = fresh
            st.rerun()


@st.fragment
def _render_aba_perdas() -> None:
    st_state = st.session_state.rend_state
    cx = st_state["caixaria"]
    calc = reng.calcular_caixaria(cx)
    opcoes_cx_p = [f"{item['codigo']} - {item['corte']}" for item in cx["perdas_custos"]]

    with st.form("form_bip_cx_perdas", clear_on_submit=True, border=True):
        if admin:
            cp1, cp2, cp3, cp4 = st.columns([4, 3, 2, 2], vertical_alignment="bottom")
        else:
            cp1, cp2, cp4 = st.columns([4, 4, 2], vertical_alignment="bottom")
            cp3 = None

        with cp1:
            sel_cx_p = st.selectbox("1. Selecionar Corte Descartado:", options=opcoes_cx_p, key="sel_bip_cx_p")
        with cp2:
            val_cx_p = st.text_input("2. Peso(s) de Perda (KG) [Enter]:", placeholder="Ex: 0,694 0,940", key="in_cx_p_peso")

        if admin and cp3 is not None:
            with cp3:
                custo_man_p_in = st.number_input("3. Custo Manual (Opcional):", min_value=0.0, value=None, step=0.01, format="%.2f", placeholder="Ex: 38,93", key="in_cx_p_custo")
                custo_man_p = float(custo_man_p_in or 0.0)
        else:
            custo_man_p = 0.0

        with cp4:
            sub_cx_p = st.form_submit_button("Registrar Perda", type="primary", icon=":material/add:", width="stretch")

        if sub_cx_p:
            texto_peso_p = str(val_cx_p or "").strip()
            peso_p_invalido = reng.tem_token_invalido_pesagem(texto_peso_p)
            soma_v, qtd_v, _, _ = reng.parse_pesagens(texto_peso_p)
            cod_alvo = int(sel_cx_p.split(" - ")[0])

            if texto_peso_p and (peso_p_invalido or soma_v <= 0):
                ui_desossa._set_feedback("cx_perdas", "error", f"Peso inválido ('{texto_peso_p}'). Informe valores maiores que zero.")
            elif soma_v > 0:
                def _mut_perda(s: dict) -> None:
                    for item in s["caixaria"]["perdas_custos"]:
                        if int(item["codigo"]) == cod_alvo:
                            if admin and custo_man_p > 0:
                                item["custo_kg"] = float(custo_man_p)
                            item["pesagens_perda"] = reng.append_pesagem(item.get("pesagens_perda", ""), texto_peso_p)
                            break

                if admin and custo_man_p > 0:
                    data_manager.update_custo_padrao_por_codigo(cod_alvo, float(custo_man_p))
                fresh, _, _ = reng.update_state_atomic(_mut_perda, operador=operador)
                st.session_state.rend_state = fresh
                st.session_state["undo_cx_perda"] = {
                    "cod_alvo": cod_alvo,
                    "qtd_tokens": qtd_v,
                    "soma_kg": soma_v,
                    "label": sel_cx_p,
                }
                ui_desossa._set_feedback("cx_perdas", "success", f"+{soma_v:.3f} kg ({qtd_v} pesagem/ns) registrado em Perdas ({sel_cx_p})!")
                st.rerun()
            elif admin and custo_man_p > 0:
                def _mut_custo_p(s: dict) -> None:
                    for item in s["caixaria"]["perdas_custos"]:
                        if int(item["codigo"]) == cod_alvo:
                            item["custo_kg"] = float(custo_man_p)
                            break
                data_manager.update_custo_padrao_por_codigo(cod_alvo, float(custo_man_p))
                fresh, _, _ = reng.update_state_atomic(_mut_custo_p, operador=operador)
                st.session_state.rend_state = fresh
                ui_desossa._set_feedback("cx_perdas", "success", f"Custo de {sel_cx_p} atualizado para R$ {custo_man_p:.2f}/kg!")
                st.rerun()
            else:
                ui_desossa._set_feedback("cx_perdas", "warning", "Informe um peso válido maior que zero.")

    undo_p = st.session_state.get("undo_cx_perda")
    cp_fb, cp_undo = st.columns([8, 2], vertical_alignment="center")
    with cp_fb:
        ui_desossa._render_feedback("cx_perdas")
    with cp_undo:
        if undo_p:
            if st.button(f"Desfazer (+{undo_p['soma_kg']:.3f} kg)", key="btn_undo_cx_perda", icon=":material/undo:", width="stretch"):
                def _mut_up(s: dict) -> None:
                    for item in s["caixaria"]["perdas_custos"]:
                        if int(item["codigo"]) == undo_p["cod_alvo"]:
                            nova_p, _ = reng.remover_ultima_pesagem(item.get("pesagens_perda", ""), undo_p["qtd_tokens"])
                            item["pesagens_perda"] = nova_p
                            break
                fresh, _, _ = reng.update_state_atomic(_mut_up, operador=operador)
                st.session_state.rend_state = fresh
                st.session_state.pop("undo_cx_perda", None)
                st.toast("Lançamento de perda revertido!", icon=":material/undo:")
                st.rerun()

    rows_p = []
    for l in calc["linhas_perdas"]:
        r_p = {
            "codigo": l["codigo"],
            "corte": l["corte"],
            "pesagens_perda": l["pesagens_perda"],
            "qtd_pesagens": l["qtd_pesagens"],
            "peso_kg": round(l["peso_kg"], 3),
        }
        if admin:
            r_p["custo_kg"] = round(l["custo_kg"], 2)
            r_p["total_rs"] = round(l["total_rs"], 2)
        rows_p.append(r_p)

    cfg_p = {
        "codigo": st.column_config.NumberColumn("Código", disabled=True, width="small"),
        "corte": st.column_config.TextColumn("Descrição do Corte", disabled=True, width="medium"),
        "pesagens_perda": st.column_config.TextColumn("Registro de Pesagens Descartadas (KG)", width="large"),
        "qtd_pesagens": st.column_config.NumberColumn("Lotes", disabled=True, width="small"),
        "peso_kg": st.column_config.NumberColumn("Peso Descartado (KG)", disabled=True, format="%.3f"),
    }
    if admin:
        cfg_p["custo_kg"] = st.column_config.NumberColumn("Custo Unitário (R$)", format="%.2f", step=0.01)
        cfg_p["total_rs"] = st.column_config.NumberColumn("Valor da Perda (R$)", disabled=True, format="R$ %.2f")

    ed_p = st.data_editor(
        pd.DataFrame(rows_p),
        key="ed_cx_perdas",
        width="stretch",
        hide_index=True,
        height=500,
        column_config=cfg_p,
        alt="Tabela de perdas e descartes da Caixaria",
    )

    alt_p: dict[int, dict] = {}
    orig_p_map = {int(x["codigo"]): x for x in cx["perdas_custos"]}
    for _, r in ed_p.iterrows():
        cod_row = int(r["codigo"])
        orig = orig_p_map.get(cod_row)
        if not orig:
            continue
        np_str = str(r["pesagens_perda"]) if pd.notna(r["pesagens_perda"]) else ""
        c_ant = float(orig.get("custo_kg", 0.0))
        nc_val = float(r["custo_kg"]) if (admin and "custo_kg" in r and pd.notna(r["custo_kg"])) else c_ant
        mudou_custo = admin and abs(nc_val - c_ant) > 1e-4
        if np_str != orig.get("pesagens_perda", "") or mudou_custo:
            alt_p[cod_row] = {"pesagens_perda": np_str, "custo_kg": nc_val, "mudou_custo": mudou_custo}

    if alt_p:
        for cod_row, info in alt_p.items():
            if info["mudou_custo"]:
                data_manager.update_custo_padrao_por_codigo(cod_row, info["custo_kg"])
        def _mut_p_tbl(s: dict) -> None:
            for it in s["caixaria"]["perdas_custos"]:
                c_id = int(it["codigo"])
                if c_id in alt_p:
                    it["pesagens_perda"] = alt_p[c_id]["pesagens_perda"]
                    if alt_p[c_id]["mudou_custo"]:
                        it["custo_kg"] = alt_p[c_id]["custo_kg"]
        fresh, _, _ = reng.update_state_atomic(_mut_p_tbl, operador=operador)
        st.session_state.rend_state = fresh
        st.rerun()


titulo_tab1 = (
    f"1. Conversão Unificada: Saídas -> Entradas ({calc_cx['total_peso_saida']:,.3f} kg | R$ {calc_cx['custo_medio_saida']:,.2f}/kg)"
    if admin
    else f"1. Conversão Unificada: Saídas -> Entradas ({calc_cx['total_peso_saida']:,.3f} kg)"
)
titulo_tab2 = (
    f"2. Registro de Perdas & Descartes (R$ {calc_cx['total_valor_perda']:,.2f})"
    if admin
    else f"2. Registro de Perdas & Descartes ({calc_cx['total_peso_perda']:,.3f} kg)"
)

tab_cx_unif, tab_cx_perdas = st.tabs([titulo_tab1, titulo_tab2])
with tab_cx_unif:
    _render_aba_conversao()
with tab_cx_perdas:
    _render_aba_perdas()
