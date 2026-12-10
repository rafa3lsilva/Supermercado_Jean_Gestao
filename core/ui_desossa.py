"""Componentes reutilizáveis de Desossa com @st.fragment, Undo, Alertas e RBAC."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import rendimento_engine as reng
from core import auth, dialogs, styles


def _set_feedback(chave: str, tipo: str, msg: str) -> None:
    st.session_state[f"_fb_{chave}"] = {"tipo": tipo, "msg": msg}


def _render_feedback(chave: str) -> None:
    fb = st.session_state.pop(f"_fb_{chave}", None)
    if not fb:
        return
    if fb["tipo"] == "success":
        st.success(fb["msg"])
    elif fb["tipo"] == "error":
        st.error(fb["msg"])
    else:
        st.warning(fb["msg"])


def _render_alertas_quebra(calc: dict, lote_em_andamento: bool = False) -> None:
    if calc["peso_peca"] <= 0:
        return
    if calc["perda_verificada"] < -0.05:
        st.error(
            f"A soma dos cortes + descarte ({calc['rendimento_total'] + calc['perda_apontada']:,.3f} kg) "
            f"ultrapassou o peso de entrada ({calc['peso_peca']:,.3f} kg) em "
            f"{abs(calc['perda_verificada']):,.3f} kg. Verifique se há pesagem duplicada ou pesagens de um lote anterior.",
            title="Quebra operacional negativa detectada",
        )
    elif lote_em_andamento and calc["perda_verificada"] > 0.05:
        st.info(
            f"Lote em andamento na banca: restam **{calc['perda_verificada']:,.3f} kg** a apontar entre cortes e limpeza "
            f"(apontado até agora: {calc['rendimento_total'] + calc['perda_apontada']:,.3f} kg de {calc['peso_peca']:,.3f} kg).",
            title="Pesagem em andamento",
        )
    elif calc["perda_verificada_pct"] > 0.025:
        st.warning(
            f"A quebra operacional não apontada atingiu {calc['perda_verificada_pct']*100:.2f}% "
            f"({calc['perda_verificada']:,.3f} kg), acima da referência de 2,50%. Confira os apontamentos de limpeza.",
            title="Quebra operacional acima da tolerância",
        )


@st.fragment
def render_painel_desossa(
    chave_desossa: str,
    part_base: str = "rendimento",
    gerenciado_por_nfs: bool = False,
) -> None:
    """Painel completo de uma peça de desossa isolado em fragmento com suporte a RBAC e Undo."""
    admin = auth.is_admin()
    operador = auth.current_operator()
    state = st.session_state.rend_state
    dados_peca = state["desossas"][chave_desossa]
    calc = reng.calcular_desossa(dados_peca, part_base=part_base)

    # 1. Cabeçalho Editável da Carcaça / Peça
    with st.container(border=True):
        st.markdown(f"##### Parâmetros de Entrada do Lote — **{dados_peca['titulo']}**")
        if gerenciado_por_nfs:
            st.caption(
                "Peso de entrada, custo de aquisição e notas fiscais estão sincronizados automaticamente com a aba "
                "'1. Entrada de NFs & Pré-Rendimento ERP'. Informe abaixo apenas o Descarte / Limpeza apontado na banca."
                if admin
                else "Peso de entrada e notas fiscais controlados pelo lote de NFs da gerência. Registre abaixo a limpeza e os cortes na balança."
            )
        if admin:
            c1, c2, c3, c4, c5 = st.columns([3, 2, 3, 2, 2], vertical_alignment="bottom")
        else:
            c1, c3, c4 = st.columns([4, 4, 2], vertical_alignment="bottom")
            c2 = None
            c5 = None

        with c1:
            novo_peso_str = st.text_input(
                "Peso de Entrada da Peça/Carcaça (KG):",
                value=str(dados_peca.get("peso_peca_str", "")),
                key=f"peso_peca_{chave_desossa}",
                placeholder="Ex: 527,40 + 478,00",
                help="Informe o peso total ou múltiplos lotes separados por espaço ou +",
                disabled=gerenciado_por_nfs,
            )

        if admin and c2 is not None:
            with c2:
                custo_atual_peca = float(dados_peca.get("custo_kg", 0.0) or 0.0)
                novo_custo_kg_in = st.number_input(
                    "Custo Aquisição / KG (R$):",
                    min_value=0.0,
                    value=custo_atual_peca if custo_atual_peca > 0 else None,
                    step=0.01,
                    format="%.2f",
                    placeholder="Ex: 24,12",
                    key=f"custo_kg_{chave_desossa}",
                    disabled=gerenciado_por_nfs,
                )
                novo_custo_kg = float(novo_custo_kg_in or 0.0)
        else:
            novo_custo_kg = float(dados_peca.get("custo_kg", 0.0) or 0.0)

        with c3:
            nova_perda_str = st.text_input(
                "Descarte / Limpeza Apontada (KG):",
                value=str(dados_peca.get("perda_apontada_str", "")),
                key=f"perda_ap_{chave_desossa}",
                placeholder="Ex: 6,455 + 9,045",
                help="Informe as pesagens de osso, sebo e aparas descartadas",
            )

        with c4:
            novas_notas = st.text_input(
                "Nº Nota(s) Fiscal(is):",
                value=str(dados_peca.get("notas", "")),
                key=f"notas_{chave_desossa}",
                placeholder="Ex: 16774",
                disabled=gerenciado_por_nfs,
            )

        if admin and c5 is not None:
            with c5:
                if st.button(
                    "Limpar Lote",
                    key=f"btn_zerar_{chave_desossa}",
                    icon=":material/cleaning_services:",
                    width="stretch",
                    help="Arquiva opcionalmente no histórico e limpa as pesagens deste lote",
                ):
                    def _arquivar_e_limpar(titulo_h: str, notas_h: str) -> None:
                        resumo = reng.gerar_resumo_consolidado(st.session_state.rend_state)
                        reng.salvar_historico_fechamento(
                            titulo_h or f"Lote {dados_peca['titulo']}",
                            notas_h,
                            resumo,
                            st.session_state.rend_state,
                            operador=operador,
                        )
                        def _mut(s: dict) -> None:
                            p = s["desossas"][chave_desossa]
                            for c in p["cortes"]:
                                c["pesagens"] = ""
                            p["perda_apontada_str"] = ""
                            p["peso_peca_str"] = ""
                        fresh, _, _ = reng.update_state_atomic(_mut, operador=operador)
                        st.session_state.rend_state = fresh
                        st.toast("Lote arquivado no histórico e limpo!", icon=":material/archive:")

                    def _so_limpar() -> None:
                        def _mut(s: dict) -> None:
                            p = s["desossas"][chave_desossa]
                            for c in p["cortes"]:
                                c["pesagens"] = ""
                            p["perda_apontada_str"] = ""
                            p["peso_peca_str"] = ""
                        fresh, _, _ = reng.update_state_atomic(_mut, operador=operador)
                        st.session_state.rend_state = fresh
                        st.toast("Pesagens do lote redefinidas!", icon=":material/cleaning_services:")

                    dialogs.dialog_arquivar_e_limpar_lote(
                        chave_desossa=chave_desossa,
                        titulo_peca=dados_peca["titulo"],
                        notas_padrao=str(dados_peca.get("notas", "")),
                        on_arquivar_e_limpar=_arquivar_e_limpar,
                        on_somente_limpar=_so_limpar,
                    )

        if (
            (not gerenciado_por_nfs and novo_peso_str != dados_peca.get("peso_peca_str"))
            or (not gerenciado_por_nfs and admin and abs(novo_custo_kg - float(dados_peca.get("custo_kg", 0.0))) > 1e-4)
            or nova_perda_str != dados_peca.get("perda_apontada_str")
            or (not gerenciado_por_nfs and novas_notas != dados_peca.get("notas"))
        ):
            def _mut_cabecalho(s: dict) -> None:
                p = s["desossas"][chave_desossa]
                if not gerenciado_por_nfs:
                    p["peso_peca_str"] = novo_peso_str
                    if admin:
                        p["custo_kg"] = novo_custo_kg
                    p["notas"] = novas_notas
                p["perda_apontada_str"] = nova_perda_str

            fresh, ok, msg = reng.update_state_atomic(_mut_cabecalho, operador=operador)
            st.session_state.rend_state = fresh
            if not ok:
                st.warning(msg)
            st.rerun()

    # 2. Barra de KPIs (Admin vê financeiro completo; Operador vê apenas físico)
    if admin:
        k1, k2, k3, k4, k5, k6 = st.columns(6)
        with k1:
            styles.render_kpi_card(
                "Peso de Entrada",
                f"{calc['peso_peca']:,.3f} kg",
                f"Custo Total: R$ {calc['custo_total_entrada']:,.2f}",
            )
        with k2:
            styles.render_kpi_card(
                "Rendimento Líquido",
                f"{calc['rendimento_total']:,.3f} kg",
                f"Aproveitamento: {calc['rendimento_pct']*100:.2f}%",
                accent=True,
                value_color="#34D399",
            )
        with k3:
            styles.render_kpi_card(
                "Quebra Apontada",
                f"{calc['perda_apontada']:,.3f} kg",
                f"{calc['perda_apontada_pct']*100:.2f}% ({calc['qtd_pesagens_perda']} pesagens)",
                value_color="#FBBF24",
            )
        with k4:
            cor_verif = "#F87171" if (calc["perda_verificada"] < -0.05 or abs(calc["perda_verificada_pct"]) > 0.025) else "#A5B4FC"
            styles.render_kpi_card(
                "Quebra Operacional",
                f"{calc['perda_verificada']:,.3f} kg",
                f"{calc['perda_verificada_pct']*100:.2f}% (Não apontada)",
                value_color=cor_verif,
            )
        with k5:
            styles.render_kpi_card(
                "Receita Projetada",
                f"R$ {calc['venda_total']:,.2f}",
                "Faturamento Estimado",
                value_color="#38BDF8",
            )
        with k6:
            styles.render_kpi_card(
                "Markup / Margem",
                f"{calc['mkp_pct']*100:.2f}%",
                f"Margem Bruta: {calc['mkd_pct']*100:.2f}%",
                accent=True,
            )
    else:
        k1, k2, k3, k4 = st.columns(4)
        with k1:
            styles.render_kpi_card(
                "Peso de Entrada",
                f"{calc['peso_peca']:,.3f} kg",
                f"{calc['qtd_lotes_peca']} lote(s) de entrada",
            )
        with k2:
            styles.render_kpi_card(
                "Rendimento Líquido",
                f"{calc['rendimento_total']:,.3f} kg",
                f"Aproveitamento: {calc['rendimento_pct']*100:.2f}%",
                accent=True,
                value_color="#34D399",
            )
        with k3:
            styles.render_kpi_card(
                "Quebra Apontada",
                f"{calc['perda_apontada']:,.3f} kg",
                f"{calc['perda_apontada_pct']*100:.2f}% ({calc['qtd_pesagens_perda']} pesagens)",
                value_color="#FBBF24",
            )
        with k4:
            cor_verif = "#F87171" if (calc["perda_verificada"] < -0.05 or abs(calc["perda_verificada_pct"]) > 0.025) else "#A5B4FC"
            styles.render_kpi_card(
                "Quebra Operacional",
                f"{calc['perda_verificada']:,.3f} kg",
                f"{calc['perda_verificada_pct']*100:.2f}% (Não apontada)",
                value_color=cor_verif,
            )

    lote_ativo = bool(gerenciado_por_nfs and dados_peca.get("lote_status") == "em_andamento")
    _render_alertas_quebra(calc, lote_em_andamento=lote_ativo)

    # 3. Lançador Rápido de Balança (PDV) + Botão Desfazer
    opcoes_cortes = [f"{c['codigo']} - {c['corte']}" for c in dados_peca["cortes"]]
    opcoes_cortes.append("QUEBRA / DESCARTE APONTADO (OSSO/SEBO)")

    with st.form(key=f"form_bip_{chave_desossa}", clear_on_submit=True, border=True):
        c_bip1, c_bip2, c_bip3 = st.columns([4, 4, 2], vertical_alignment="bottom")
        with c_bip1:
            corte_bip = st.selectbox(
                "1. Selecionar Corte para Pesagem:",
                options=opcoes_cortes,
                key=f"bip_sel_{chave_desossa}",
            )
        with c_bip2:
            peso_bip_str = st.text_input(
                "2. Informar Peso(s) da Balança (KG) [Enter]:",
                placeholder="Ex: 12,450  ou  12,45 9,80 11,20",
                key=f"bip_in_{chave_desossa}",
                help="Digite um ou mais pesos separados por espaço e pressione Enter para acumular.",
            )
        with c_bip3:
            submitted_bip = st.form_submit_button(
                "Registrar Peso",
                type="primary",
                icon=":material/add:",
                width="stretch",
            )

        if submitted_bip:
            texto_bip = str(peso_bip_str or "").strip()
            soma_bip, qtd_bip, _, _ = reng.parse_pesagens(texto_bip)
            if not texto_bip or reng.tem_token_invalido_pesagem(texto_bip) or soma_bip <= 0:
                _set_feedback(
                    f"bip_{chave_desossa}",
                    "error",
                    f"Peso inválido ({texto_bip or 'vazio'}). Digite valores numéricos maiores que zero (ex: 12,450 ou ,874).",
                )
            else:
                eh_perda = corte_bip.startswith("QUEBRA")
                cod_alvo = None if eh_perda else int(corte_bip.split(" - ")[0])

                def _mut_bip(s: dict) -> None:
                    p = s["desossas"][chave_desossa]
                    if eh_perda:
                        p["perda_apontada_str"] = reng.append_pesagem(p.get("perda_apontada_str", ""), texto_bip)
                    else:
                        for c in p["cortes"]:
                            if int(c["codigo"]) == cod_alvo:
                                c["pesagens"] = reng.append_pesagem(c.get("pesagens", ""), texto_bip)
                                break

                fresh, ok, msg = reng.update_state_atomic(_mut_bip, operador=operador)
                st.session_state.rend_state = fresh
                st.session_state.setdefault("undo_desossa", {})[chave_desossa] = {
                    "eh_perda": eh_perda,
                    "cod_alvo": cod_alvo,
                    "qtd_tokens": qtd_bip,
                    "soma_kg": soma_bip,
                    "label": corte_bip,
                }
                if ok:
                    _set_feedback(
                        f"bip_{chave_desossa}",
                        "success",
                        f"+{soma_bip:.3f} kg ({qtd_bip} pesagem/ns) registrado em {corte_bip}!",
                    )
                else:
                    _set_feedback(f"bip_{chave_desossa}", "warning", msg)
                st.rerun()

    undo_info = st.session_state.get("undo_desossa", {}).get(chave_desossa)
    c_fb, c_undo = st.columns([8, 2], vertical_alignment="center")
    with c_fb:
        _render_feedback(f"bip_{chave_desossa}")
    with c_undo:
        if undo_info:
            if st.button(
                f"Desfazer (+{undo_info['soma_kg']:.3f} kg)",
                key=f"btn_undo_{chave_desossa}",
                icon=":material/undo:",
                width="stretch",
                help=f"Remove a última inserção em {undo_info['label']}",
            ):
                def _mut_undo(s: dict) -> None:
                    p = s["desossas"][chave_desossa]
                    if undo_info["eh_perda"]:
                        nova_s, _ = reng.remover_ultima_pesagem(
                            p.get("perda_apontada_str", ""), undo_info["qtd_tokens"]
                        )
                        p["perda_apontada_str"] = nova_s
                    else:
                        for c in p["cortes"]:
                            if int(c["codigo"]) == undo_info["cod_alvo"]:
                                nova_s, _ = reng.remover_ultima_pesagem(
                                    c.get("pesagens", ""), undo_info["qtd_tokens"]
                                )
                                c["pesagens"] = nova_s
                                break

                fresh, _, _ = reng.update_state_atomic(_mut_undo, operador=operador)
                st.session_state.rend_state = fresh
                st.session_state["undo_desossa"].pop(chave_desossa, None)
                st.toast("Última pesagem revertida!", icon=":material/undo:")
                st.rerun()

    # 4. Busca Rápida + Grade de Cortes (colunas financeiras ocultas para Operador)
    busca_corte = st.text_input(
        "Filtrar corte por código ou descrição:",
        value="",
        key=f"busca_corte_{chave_desossa}",
        placeholder="Digite código ou nome do corte...",
        icon=":material/search:",
    )

    linhas_grid = []
    for l in calc["linhas"]:
        if busca_corte.strip():
            termo = busca_corte.strip().lower()
            if termo not in l["corte"].lower() and termo not in str(l["codigo"]):
                continue
        row_data = {
            "codigo": l["codigo"],
            "corte": l["corte"],
            "pesagens": l["pesagens"],
            "qtd_pesos": l["qtd_pesagens"],
            "peso_kg": round(l["peso_kg"], 3),
            "part_pct": round(l["part_pct"] * 100, 2),
        }
        if admin:
            row_data["custo_kg"] = round(l["custo_kg"], 2)
            row_data["preco_venda"] = round(l["preco_venda"], 2)
            row_data["venda_total"] = round(l["venda_total"], 2)
        linhas_grid.append(row_data)

    df_grid = pd.DataFrame(linhas_grid)
    if df_grid.empty:
        st.info("Nenhum corte encontrado para o filtro informado.")
        return

    col_cfg = {
        "codigo": st.column_config.NumberColumn("Código", disabled=True, width="small"),
        "corte": st.column_config.TextColumn("Descrição do Corte", disabled=True, width="medium"),
        "pesagens": st.column_config.TextColumn(
            "Registro de Pesagens (KG)",
            width="large",
            help="Insira ou edite os pesos separados por espaço ou + (ex: 9,785 + 11,435).",
        ),
        "qtd_pesos": st.column_config.NumberColumn("Lotes", disabled=True, width="small"),
        "peso_kg": st.column_config.NumberColumn("Peso Acumulado (KG)", disabled=True, format="%.3f"),
        "part_pct": st.column_config.NumberColumn("Participação (%)", disabled=True, format="%.2f%%"),
    }
    if admin:
        col_cfg.update(
            {
                "custo_kg": st.column_config.NumberColumn("Custo Apurado / KG", disabled=True, format="R$ %.2f"),
                "preco_venda": st.column_config.NumberColumn("Preço Venda / KG", format="%.2f", step=0.01),
                "venda_total": st.column_config.NumberColumn("Receita Total (R$)", disabled=True, format="R$ %.2f"),
            }
        )

    edited_df = st.data_editor(
        df_grid,
        key=f"editor_des_{chave_desossa}",
        width="stretch",
        hide_index=True,
        column_config=col_cfg,
        alt=f"Tabela de cortes e pesagens de {dados_peca['titulo']}",
    )

    # Identifica alterações pelo código do corte (seguro mesmo com filtro de busca ativo)
    mapa_orig = {int(c["codigo"]): c for c in dados_peca["cortes"]}
    alteracoes: dict[int, dict] = {}
    for _, row in edited_df.iterrows():
        cod_row = int(row["codigo"])
        corte_orig = mapa_orig.get(cod_row)
        if not corte_orig:
            continue
        nova_str_pesos = str(row["pesagens"]) if pd.notna(row["pesagens"]) else ""
        mudou_peso = nova_str_pesos != corte_orig.get("pesagens", "")
        novo_pv = float(row["preco_venda"]) if (admin and "preco_venda" in row and pd.notna(row["preco_venda"])) else float(corte_orig.get("preco_venda", 0.0))
        mudou_pv = admin and abs(novo_pv - float(corte_orig.get("preco_venda", 0.0))) > 1e-4
        if mudou_peso or mudou_pv:
            alteracoes[cod_row] = {"pesagens": nova_str_pesos, "preco_venda": novo_pv}

    if alteracoes:
        def _mut_grid(s: dict) -> None:
            for c in s["desossas"][chave_desossa]["cortes"]:
                cod_c = int(c["codigo"])
                if cod_c in alteracoes:
                    c["pesagens"] = alteracoes[cod_c]["pesagens"]
                    if admin:
                        c["preco_venda"] = alteracoes[cod_c]["preco_venda"]

        fresh, _, _ = reng.update_state_atomic(_mut_grid, operador=operador)
        st.session_state.rend_state = fresh
        st.rerun()
