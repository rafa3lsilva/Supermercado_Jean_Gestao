"""Página dedicada: Gestão de Ponta de Agulha, Pré-Rendimento por NF & Reconciliação ERP."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import data_manager
import rendimento_engine as reng
from core import auth, dialogs, styles, ui_desossa

admin = auth.is_admin()
operador = auth.current_operator()
reng.ensure_pre_rendimento_schema(st.session_state.rend_state)

col_head_l, col_head_r = st.columns([7, 3], vertical_alignment="center")
with col_head_l:
    styles.render_page_header(
        "OPERAÇÃO DEDICADA DE PONTA DE AGULHA",
        "Gestão Ponta de Agulha & Pré-Rendimento" if admin else "Apontamento de Ponta de Agulha (Balança)",
        (
            "Pré-rendimento imediato na chegada de cada NF (custo real antes da venda), apontamento de banca e reconciliação ERP com virada de câmara."
            if admin
            else "Lançamento rápido de pesagens na balança e acompanhamento físico da Ponta de Agulha."
        ),
    )

with col_head_r:
    if admin:
        with st.popover("Exportar Relatório (.xlsx)", icon=":material/download:", width="stretch"):
            st.caption("Gera a planilha completa incluindo a aba de Pré-Rendimento e Reconciliação de PA.")
            if st.button("Gerar arquivo Excel agora", type="primary", key="btn_gerar_rel_pa", width="stretch"):
                st.session_state["_rel_pa_xlsx"] = reng.exportar_relatorio_rendimento_excel(
                    st.session_state.rend_state
                )
            if "_rel_pa_xlsx" in st.session_state:
                st.download_button(
                    label="Baixar Relatório Gerencial (.xlsx)",
                    data=st.session_state["_rel_pa_xlsx"],
                    file_name=f"Relatorio_Ponta_Agulha_{reng.agora_br().strftime('%Y-%m-%d')}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    type="primary",
                    icon=":material/download:",
                    width="stretch",
                    key="btn_dl_rel_pa",
                )

mapa_pa_ui = {
    "Ponta de Agulha Masterboi (Caixa)": "PA_MASTERBOI",
    "Ponta de Agulha (Boi Casado)": "PONTA_AGULHA",
}
opcoes_pa = list(mapa_pa_ui.keys())
sel_pa_raw = st.segmented_control(
    "Selecione a linha de Ponta de Agulha:",
    options=opcoes_pa,
    default=st.session_state.get("seg_pa_sel", opcoes_pa[0]),
    key="seg_pa_ctl",
    width="stretch",
)
sel_pa = sel_pa_raw or st.session_state.get("seg_pa_sel", opcoes_pa[0])
st.session_state["seg_pa_sel"] = sel_pa
chave_pa = mapa_pa_ui[sel_pa]

state = st.session_state.rend_state
dados_peca = state["desossas"][chave_pa]
gerenciado_nfs = bool(dados_peca.get("nfs_ciclo"))

# ------------------------------------------------------------------------------
# PERFIL OPERADOR (BALANÇA): VISÃO 100% FÍSICA, ZERO FINANCEIRO
# ------------------------------------------------------------------------------
if not admin:
    ui_desossa.render_painel_desossa(
        chave_pa,
        part_base="rendimento",
        gerenciado_por_nfs=gerenciado_nfs,
    )
    st.stop()

# ------------------------------------------------------------------------------
# PERFIL ADMIN (GERÊNCIA): PRÉ-RENDIMENTO, BANCA & RECONCILIAÇÃO ERP
# ------------------------------------------------------------------------------
rec = reng.calcular_reconciliacao_pa(state, chave_pa)
cfg_padrao = state["pre_rendimento_padrao"][chave_pa]
pv_3366 = next((float(c.get("preco_venda", 0.0)) for c in dados_peca.get("cortes", []) if int(c["codigo"]) == 3366), 28.60)
modo_cons_lbl = "Pré-Rendimento Ativo" if (rec["tem_nfs_ciclo"] and rec["lote_status"] == "em_andamento") else "Real da Banca"
cor_modo_cons = "#38BDF8" if modo_cons_lbl == "Pré-Rendimento Ativo" else "#34D399"

k1, k2, k3, k4, k5 = st.columns(5)
with k1:
    styles.render_kpi_card(
        "Volume Bruto no Ciclo",
        f"{rec['peso_bruto_total_kg']:,.3f} kg",
        f"{rec['qtd_nfs']} NF(s) • Bruto: R$ {rec['custo_medio_bruto_kg']:,.2f}/kg",
    )
with k2:
    styles.render_kpi_card(
        "Custo Real PA (3366)",
        f"R$ {rec['custo_pre_3366']:,.2f}/kg",
        f"Pré-Rendimento • Venda: R$ {pv_3366:,.2f}/kg",
        accent=True,
        value_color="#34D399",
    )
with k3:
    styles.render_kpi_card(
        "Progresso da Banca",
        f"{rec['apontado_total_banca_kg']:,.3f} kg",
        f"{rec['progresso_banca_pct']*100:.1f}% de {rec['peso_processado_kg']:,.3f} kg",
        value_color="#A5B4FC",
    )
with k4:
    styles.render_kpi_card(
        "Saldo Intacto Câmara",
        f"{rec['saldo_camara_kg']:,.3f} kg",
        "Descontado na reconciliação",
        value_color="#FBBF24",
    )
with k5:
    styles.render_kpi_card(
        "Visão Consolidada (BOVINO)",
        modo_cons_lbl,
        "Protege o custo durante o lote",
        accent=True,
        value_color=cor_modo_cons,
    )

st.markdown("<div style='height: 8px;'></div>", unsafe_allow_html=True)

if rec["tem_conflito_pesagens_antigas"]:
    c_conf1, c_conf2 = st.columns([7, 3], vertical_alignment="center")
    with c_conf1:
        st.warning(
            f"A banca ainda possui **{rec['apontado_total_banca_kg']:,.3f} kg** de pesagens acumuladas "
            f"enquanto o ciclo atual de NFs soma **{rec['peso_bruto_total_kg']:,.3f} kg**. "
            "Se essas pesagens são de um lote anterior (ou dos dados de exemplo), limpe a banca mantendo suas NFs atuais.",
            title="Pesagens antigas detectadas na banca",
        )
    with c_conf2:
        if st.button(
            "Zerar Pesagens Antigas (Manter NFs)",
            type="primary",
            icon=":material/cleaning_services:",
            width="stretch",
            key=f"btn_pa_limpar_banca_conflito_{chave_pa}",
        ):
            def _mut_limpar_banca(s: dict) -> None:
                reng.limpar_pesagens_banca_pa(s, chave_pa)

            fresh, _, _ = reng.update_state_atomic(_mut_limpar_banca, operador=operador)
            st.session_state.rend_state = fresh
            st.toast("Pesagens antigas zeradas! Suas NFs do ciclo atual foram preservadas.", icon=":material/check_circle:")
            st.rerun()

tab_nf, tab_banca, tab_reconc = st.tabs(
    [
        "1. Entrada de NFs & Pré-Rendimento ERP",
        "2. Apontamento de Banca & Cortes",
        "3. Fechamento, Câmara & Reconciliação ERP",
    ]
)

# ------------------------------------------------------------------------------
# ABA 1: ENTRADA DE NFs & ESPELHO DE PRÉ-RENDIMENTO ERP
# ------------------------------------------------------------------------------
with tab_nf:
    if not rec["tem_nfs_ciclo"] and rec["peso_bruto_total_kg"] > 0:
        c_mig1, c_mig2 = st.columns([7, 3], vertical_alignment="center")
        with c_mig1:
            st.info(
                f"Este lote possui `{rec['peso_bruto_total_kg']:,.3f} kg` no formato legado (sem controle individual de NFs). "
                "Converta em 1 clique para gerar os espelhos individuais de Pré-Rendimento e habilitar a reconciliação completa.",
                title="Lote legado detectado",
            )
        with c_mig2:
            if st.button(
                "Converter Lote em NFs Pré-Lançadas",
                type="primary",
                icon=":material/transform:",
                width="stretch",
                key=f"btn_pa_migrar_{chave_pa}",
            ):
                def _mut_migrar(s: dict) -> None:
                    reng.importar_lote_legado_para_nfs_pa(s, chave_pa)

                fresh, _, _ = reng.update_state_atomic(_mut_migrar, operador=operador)
                st.session_state.rend_state = fresh
                st.toast("Lote convertido em NFs pré-lançadas com sucesso!", icon=":material/check_circle:")
                st.rerun()

    col_nf_l, col_nf_r = st.columns([5, 7], gap="large")

    with col_nf_l:
        with st.form(key=f"form_pa_add_nf_{chave_pa}", clear_on_submit=True, border=True):
            st.markdown("###### Registrar Nova NF Recebida (Gera Pré-Rendimento na Hora)")
            c_f1, c_f2 = st.columns(2)
            with c_f1:
                nf_num_in = st.text_input(
                    "Nº da Nota Fiscal:",
                    placeholder="Ex: 137766",
                    key=f"pa_nf_num_{chave_pa}",
                )
            with c_f2:
                nf_peso_in = st.number_input(
                    "Peso Bruto da NF (KG):",
                    min_value=0.0,
                    value=None,
                    step=1.0,
                    format="%.3f",
                    placeholder="Ex: 406,860",
                    key=f"pa_nf_peso_{chave_pa}",
                )
            custo_default = float(dados_peca.get("custo_kg", 20.98) or 20.98)
            nf_custo_in = st.number_input(
                "Custo Unitário na NF (R$/KG):",
                min_value=0.0,
                value=custo_default if custo_default > 0 else 20.98,
                step=0.01,
                format="%.2f",
                key=f"pa_nf_custo_{chave_pa}",
            )
            tem_pesagens_banca = rec["apontado_total_banca_kg"] > 0.005
            eh_primeira_nf = len(dados_peca.get("nfs_ciclo", [])) == 0
            limpar_antigas_in = False
            if eh_primeira_nf and tem_pesagens_banca:
                limpar_antigas_in = st.checkbox(
                    f"Zerar pesagens antigas da banca ({rec['apontado_total_banca_kg']:,.3f} kg) ao iniciar esta 1ª NF",
                    value=True,
                    key=f"pa_chk_limpar_banca_{chave_pa}",
                )
            submit_nf = st.form_submit_button(
                "Registrar NF & Calcular Pré-Rendimento",
                type="primary",
                icon=":material/add_circle:",
                width="stretch",
            )
            if submit_nf:
                peso_v = float(nf_peso_in or 0.0)
                custo_v = float(nf_custo_in or 0.0)
                if peso_v <= 0 or custo_v <= 0:
                    st.error("Informe um peso bruto e custo unitário maiores que zero.", title="Dados inválidos")
                else:
                    novo_uid_holder: list[str] = []

                    def _mut_add_nf(s: dict) -> None:
                        reg_nf = reng.adicionar_nf_ciclo_pa(
                            s,
                            chave_pa,
                            nf_num_in,
                            peso_v,
                            custo_v,
                            limpar_banca_se_primeira_nf=limpar_antigas_in,
                        )
                        novo_uid_holder.append(reg_nf["uid"])

                    fresh, _, _ = reng.update_state_atomic(_mut_add_nf, operador=operador)
                    st.session_state.rend_state = fresh
                    if novo_uid_holder:
                        st.session_state[f"pa_nf_view_uid_{chave_pa}"] = novo_uid_holder[0]
                    st.toast(f"NF {nf_num_in or 'nova'} registrada e pré-calculada!", icon=":material/check_circle:")
                    st.rerun()

        # Lista de NFs no ciclo atual
        nfs_lista = dados_peca.get("nfs_ciclo", [])
        with st.container(border=True):
            st.markdown(f"###### NFs Ativas no Ciclo ({len(nfs_lista)})")
            if not nfs_lista:
                st.caption("Nenhuma NF cadastrada neste ciclo ainda. Cadastre a NF acima ao receber a mercadoria.")
            else:
                df_nfs = pd.DataFrame(
                    [
                        {
                            "NF / Origem": nf["numero_nf"],
                            "Tipo": "Saldo Câmara (Já Pré-Lançado)" if nf.get("origem_tipo") == "saldo_camara_anterior" else "NF Fornecedor",
                            "Data": nf.get("data_entrada", "-"),
                            "Peso Bruto (KG)": round(float(nf["peso_bruto_kg"]), 3),
                            "Custo NF (R$)": round(float(nf["custo_kg_nf"]), 2),
                            "Total NF (R$)": round(float(nf["custo_total_nf"]), 2),
                        }
                        for nf in nfs_lista
                    ]
                )
                st.dataframe(
                    df_nfs,
                    width="stretch",
                    hide_index=True,
                    alt=f"Notas fiscais registradas no ciclo de {dados_peca['titulo']}",
                )
                opcoes_rm = {
                    f"{nf['numero_nf']} ({float(nf['peso_bruto_kg']):,.3f} kg • R$ {float(nf['custo_total_nf']):,.2f})": nf["uid"]
                    for nf in nfs_lista
                }
                c_rm1, c_rm2 = st.columns([7, 3], vertical_alignment="bottom")
                with c_rm1:
                    sel_rm = st.selectbox(
                        "Remover NF lançada por engano:",
                        options=list(opcoes_rm.keys()),
                        key=f"sel_rm_nf_{chave_pa}",
                    )
                with c_rm2:
                    if st.button("Remover", icon=":material/delete:", width="stretch", key=f"btn_rm_nf_{chave_pa}"):
                        uid_rm = opcoes_rm[sel_rm]

                        def _do_rm_nf() -> None:
                            def _mut_rm(s: dict) -> None:
                                reng.remover_nf_ciclo_pa(s, chave_pa, uid_rm)

                            fresh, _, _ = reng.update_state_atomic(_mut_rm, operador=operador)
                            st.session_state.rend_state = fresh
                            st.toast("NF removida do ciclo!", icon=":material/delete:")

                        dialogs.dialog_confirmar_acao(
                            "Remover NF do ciclo",
                            f"Deseja remover **{sel_rm}** deste ciclo? Caso já tenha sido lançada no ERP, lembre-se de estornar lá também.",
                            "Sim, remover NF",
                            _do_rm_nf,
                            tipo_alerta="warning",
                        )

        # Calibragem da Média Histórica Padrão
        with st.expander("Configurar Média Histórica Padrão (Calibragem)", expanded=False):
            idx_atual = cfg_padrao["indices_pct"]
            modo_map = {"Automático (Média Móvel)": "auto", "Manual (Fixo)": "manual"}
            modo_atual_lbl = "Automático (Média Móvel)" if cfg_padrao.get("modo_calibragem") == "auto" else "Manual (Fixo)"
            novo_modo_lbl = st.segmented_control(
                "Modo de calibragem dos percentuais:",
                options=list(modo_map.keys()),
                default=modo_atual_lbl,
                key=f"seg_cal_modo_{chave_pa}",
                width="stretch",
            )
            novo_modo = modo_map.get(novo_modo_lbl or modo_atual_lbl, "auto")

            nova_janela = st.number_input(
                "Janela da média móvel (últimos N fechamentos válidos):",
                min_value=1,
                max_value=20,
                value=int(cfg_padrao.get("janela_historico", 5)),
                step=1,
                key=f"num_cal_jan_{chave_pa}",
                disabled=(novo_modo == "manual"),
            )

            cp1, cp2 = st.columns(2)
            with cp1:
                pct_3366 = st.number_input(
                    "3366 - Ponta de Agulha (%):",
                    min_value=0.0,
                    max_value=100.0,
                    value=round(idx_atual["3366"] * 100.0, 2),
                    step=0.1,
                    format="%.2f",
                    key=f"pct_3366_{chave_pa}",
                )
                pct_6032 = st.number_input(
                    "6032 - Picadinho (%):",
                    min_value=0.0,
                    max_value=100.0,
                    value=round(idx_atual["6032"] * 100.0, 2),
                    step=0.1,
                    format="%.2f",
                    key=f"pct_6032_{chave_pa}",
                )
                pct_perda_ap = st.number_input(
                    "Perda Apontada — Osso/Sebo (%):",
                    min_value=0.0,
                    max_value=100.0,
                    value=round(idx_atual.get("perda_apontada", 0.08) * 100.0, 2),
                    step=0.1,
                    format="%.2f",
                    key=f"pct_perda_ap_{chave_pa}",
                )
            with cp2:
                pct_6030 = st.number_input(
                    "6030 - Carne Moída (%):",
                    min_value=0.0,
                    max_value=100.0,
                    value=round(idx_atual["6030"] * 100.0, 2),
                    step=0.1,
                    format="%.2f",
                    key=f"pct_6030_{chave_pa}",
                )
                soma_4 = pct_3366 + pct_6030 + pct_6032 + pct_perda_ap
                pct_perda_ver_auto = round(max(0.0, 100.0 - soma_4), 2)
                st.number_input(
                    "Perda Verificada — Operacional (%):",
                    min_value=0.0,
                    max_value=100.0,
                    value=pct_perda_ver_auto,
                    disabled=True,
                    format="%.2f",
                    key=f"pct_perda_ver_{chave_pa}",
                )
                st.caption(f"Quebra Total Estimada: **{pct_perda_ap + pct_perda_ver_auto:.2f}%** (Apontada + Verificada)")

            if soma_4 > 100.01:
                st.error(f"A soma dos cortes + Perda Apontada ({soma_4:.2f}%) excede 100%.", title="Soma inválida")

            cb1, cb2 = st.columns(2)
            with cb1:
                if st.button("Salvar Padrão", type="primary", icon=":material/save:", width="stretch", key=f"btn_save_cal_{chave_pa}"):
                    if soma_4 > 100.01:
                        st.error("Corrija os percentuais para não ultrapassarem 100%.")
                    else:
                        def _mut_cal(s: dict) -> None:
                            c_p = s["pre_rendimento_padrao"][chave_pa]
                            c_p["modo_calibragem"] = novo_modo
                            c_p["janela_historico"] = int(nova_janela)
                            c_p["indices_pct"] = reng.normalizar_indices_pre_rendimento(
                                {
                                    "3366": pct_3366 / 100.0,
                                    "6030": pct_6030 / 100.0,
                                    "6032": pct_6032 / 100.0,
                                    "perda_apontada": pct_perda_ap / 100.0,
                                    "perda_verificada": max(0.0, 100.0 - soma_4) / 100.0,
                                },
                                fallback_chave=chave_pa,
                            )

                        fresh, _, _ = reng.update_state_atomic(_mut_cal, operador=operador)
                        st.session_state.rend_state = fresh
                        st.toast("Padrão de Pré-Rendimento atualizado!", icon=":material/save:")
                        st.rerun()
            with cb2:
                if st.button("Recalcular do Histórico", icon=":material/history:", width="stretch", key=f"btn_recalc_hist_{chave_pa}"):
                    def _mut_recalc(s: dict) -> None:
                        reng.recalibrar_indice_historico_pa(s, chave_pa, forcar_atualizacao=True)

                    fresh, _, _ = reng.update_state_atomic(_mut_recalc, operador=operador)
                    st.session_state.rend_state = fresh
                    st.toast("Índices recalculados a partir do histórico!", icon=":material/history:")
                    st.rerun()

    with col_nf_r:
        with st.container(border=True):
            st.markdown("###### Espelho Imediato para Lançamento no ERP (Dia 1 — Antes da Venda)")
            nfs_lista = dados_peca.get("nfs_ciclo", [])
            if not nfs_lista:
                st.info(
                    "Cadastre uma NF à esquerda para gerar automaticamente o espelho exato de **Nota de Saída (Bruta)** "
                    "e **Nota de Entrada (Pré-Rendimento com Custo Real)** pronto para digitar no ERP.",
                    title="Aguardando NF do ciclo",
                )
            else:
                opcoes_espelho: dict[str, str] = {}
                for nf in reversed(nfs_lista):
                    lbl_tag = "[Saldo Câmara]" if nf.get("origem_tipo") == "saldo_camara_anterior" else f"NF {nf['numero_nf']}"
                    opcoes_espelho[f"{lbl_tag} — {float(nf['peso_bruto_kg']):,.3f} kg ({nf.get('data_entrada', '')})"] = nf["uid"]
                opcoes_espelho["Consolidado de Todas as NFs do Ciclo"] = "__TOTAL__"

                uid_pref = st.session_state.get(f"pa_nf_view_uid_{chave_pa}")
                chaves_esp = list(opcoes_espelho.keys())
                idx_esp = next((i for i, k in enumerate(chaves_esp) if opcoes_espelho[k] == uid_pref), 0)
                sel_esp_lbl = st.selectbox(
                    "Visualizar espelho ERP de:",
                    options=chaves_esp,
                    index=idx_esp,
                    key=f"sel_esp_nf_{chave_pa}",
                )
                sel_uid = opcoes_espelho[sel_esp_lbl]

                if sel_uid == "__TOTAL__":
                    snap_view = rec["pre_acumulado"]
                    titulo_esp = f"Consolidado ({len(nfs_lista)} NFs)"
                    eh_saldo_ant = False
                else:
                    nf_obj = next(nf for nf in nfs_lista if nf["uid"] == sel_uid)
                    snap_view = nf_obj["snapshot_pre_rendimento"]
                    titulo_esp = f"NF {nf_obj['numero_nf']}"
                    eh_saldo_ant = nf_obj.get("origem_tipo") == "saldo_camara_anterior"

                if eh_saldo_ant:
                    st.warning(
                        "Este registro é saldo de caixas intactas transportado do ciclo anterior e **já foi pré-lançado no ERP**. "
                        "Use apenas para conferência — não lance novamente.",
                        title="Já pré-lançado no ciclo anterior",
                    )

                # Passo 1: Nota de Saída Bruta
                st.markdown("**Passo 1 — Nota de Saída no ERP (Baixa do Peso/Custo Bruto da NF)**")
                df_saida_erp = pd.DataFrame(
                    [
                        {
                            "Código": 3366,
                            "Descrição": "PONTA DE AGULHA (ENTRADA BRUTA NF)",
                            "Peso Saída (KG)": round(float(snap_view["peso_bruto_kg"]), 3),
                            "Custo NF (R$/KG)": round(float(snap_view["custo_kg_nf"]), 2),
                            "Valor Total Saída (R$)": round(float(snap_view["custo_total_nf"]), 2),
                        }
                    ]
                )
                st.dataframe(
                    df_saida_erp,
                    width="stretch",
                    hide_index=True,
                    alt=f"Espelho da Nota de Saída Bruta ERP para {titulo_esp}",
                )

                # Passo 2: Nota de Entrada (Pré-Rendimento com Custo Real)
                st.markdown("**Passo 2 — Nota de Entrada no ERP (Cortes Estimados com Custo Real)**")
                linhas_ent_erp = [
                    {
                        "Código": int(c["codigo"]),
                        "Corte": c["corte"],
                        "% Peça": round(float(c["pct_peca"]) * 100.0, 2),
                        "Peso Entrada (KG)": round(float(c["peso_est_kg"]), 3),
                        "Custo Real ERP (R$/KG)": round(float(c["custo_est_kg_erp"]), 4),
                        "Preço Venda (R$/KG)": round(float(c["preco_venda"]), 2),
                        "Subtotal Entrada (R$)": round(float(c["custo_est_total"]), 2),
                    }
                    for c in snap_view["cortes"]
                    if float(c["peso_est_kg"]) > 0
                ]
                df_ent_erp = pd.DataFrame(linhas_ent_erp)
                st.dataframe(
                    df_ent_erp,
                    width="stretch",
                    hide_index=True,
                    column_config={
                        "% Peça": st.column_config.NumberColumn("% Peça", format="%.2f%%"),
                        "Peso Entrada (KG)": st.column_config.NumberColumn("Peso Entrada (KG)", format="%.3f"),
                        "Custo Real ERP (R$/KG)": st.column_config.NumberColumn("Custo Real ERP (R$/KG)", format="R$ %.4f"),
                        "Preço Venda (R$/KG)": st.column_config.NumberColumn("Preço Venda (R$/KG)", format="R$ %.2f"),
                        "Subtotal Entrada (R$)": st.column_config.NumberColumn("Subtotal Entrada (R$)", format="R$ %.2f"),
                    },
                    alt=f"Espelho da Nota de Entrada Pré-Rendimento ERP para {titulo_esp}",
                )

                soma_ent = round(sum(r["Subtotal Entrada (R$)"] for r in linhas_ent_erp), 2)
                st.markdown("**Detalhamento das Perdas Estimadas na NF (Já absorvidas no custo acima)**")
                df_perdas_est = pd.DataFrame(
                    [
                        {
                            "Tipo de Perda": "PERDA (APONTADA) — Limpeza / Osso / Sebo",
                            "Peso Estimado (KG)": round(float(snap_view.get("perda_apontada_est_kg", 0.0)), 3),
                            "% sobre Peça": round(float(snap_view.get("perda_apontada_est_pct", 0.0)) * 100.0, 2),
                        },
                        {
                            "Tipo de Perda": "PERDA (VERIFIC.) — Quebra Operacional / Invisível",
                            "Peso Estimado (KG)": round(float(snap_view.get("perda_verificada_est_kg", 0.0)), 3),
                            "% sobre Peça": round(float(snap_view.get("perda_verificada_est_pct", 0.0)) * 100.0, 2),
                        },
                        {
                            "Tipo de Perda": "QUEBRA TOTAL ESTIMADA (Apontada + Verificada)",
                            "Peso Estimado (KG)": round(float(snap_view.get("quebra_est_kg", 0.0)), 3),
                            "% sobre Peça": round(float(snap_view.get("quebra_est_pct", 0.0)) * 100.0, 2),
                        },
                    ]
                )
                st.dataframe(
                    df_perdas_est,
                    width="stretch",
                    hide_index=True,
                    column_config={
                        "Peso Estimado (KG)": st.column_config.NumberColumn("Peso Estimado (KG)", format="%.3f"),
                        "% sobre Peça": st.column_config.NumberColumn("% sobre Peça", format="%.2f%%"),
                    },
                    alt=f"Detalhamento de perda apontada e perda verificada estimadas para {titulo_esp}",
                )
                st.caption(
                    f"Conferência contábil: **Total Saída = R$ {snap_view['custo_total_nf']:,.2f}** | "
                    f"**Total Entrada = R$ {soma_ent:,.2f}** | "
                    f"Rendimento estimado: **{snap_view['rendimento_est_kg']:,.3f} kg ({snap_view['rendimento_est_pct']*100:.2f}%)** | "
                    f"Margem projetada: **{snap_view['mkd_est_pct']*100:.2f}%**."
                )

                ce1, ce2 = st.columns(2)
                with ce1:
                    csv_esp = df_ent_erp.to_csv(index=False, sep=";").encode("utf-8-sig")
                    st.download_button(
                        "Baixar Espelho (.csv)",
                        data=csv_esp,
                        file_name=f"Espelho_Pre_Rendimento_{chave_pa}_{reng.agora_br().strftime('%Y%m%d')}.csv",
                        mime="text/csv",
                        icon=":material/download:",
                        width="stretch",
                        key=f"dl_esp_csv_{chave_pa}",
                    )
                with ce2:
                    if st.button(
                        "Enviar p/ Consolidação de NF",
                        icon=":material/receipt_long:",
                        width="stretch",
                        key=f"btn_esp_send_nf_{chave_pa}",
                        disabled=eh_saldo_ant or not linhas_ent_erp,
                    ):
                        itens_envio = [
                            {
                                "codigo": int(r["Código"]),
                                "descricao": f"{r['Corte']} (PRÉ-REND {titulo_esp})",
                                "quantidade": round(float(r["Peso Entrada (KG)"]), 3),
                                "valor_unitario": round(float(r["Custo Real ERP (R$/KG)"]), 2),
                                "valor_total": round(float(r["Subtotal Entrada (R$)"]), 2),
                            }
                            for r in linhas_ent_erp
                        ]
                        df_nf_atual = data_manager.get_nota_fiscal()
                        cods_nf = set(int(c) for c in df_nf_atual["codigo"].dropna()) if not df_nf_atual.empty else set()
                        duplicados = [x for x in itens_envio if x["codigo"] in cods_nf]
                        novos = [x for x in itens_envio if x["codigo"] not in cods_nf]
                        if duplicados:
                            def _sub_pa() -> None:
                                _, msg_r, _ = data_manager.replace_items_nota_por_codigo(itens_envio)
                                st.toast(msg_r, icon=":material/save:")

                            def _add_pa() -> None:
                                for x in itens_envio:
                                    data_manager.add_item_nota(**x)
                                st.toast(f"{len(itens_envio)} cortes adicionados à Nota Fiscal!", icon=":material/save:")

                            dialogs.dialog_enviar_nf_conflito(novos, duplicados, _sub_pa, _add_pa)
                        else:
                            for x in itens_envio:
                                data_manager.add_item_nota(**x)
                            st.toast(f"{len(itens_envio)} cortes enviados para Consolidação de NF!", icon=":material/save:")

# ------------------------------------------------------------------------------
# ABA 2: APONTAMENTO DE BANCA & CORTES
# ------------------------------------------------------------------------------
with tab_banca:
    ui_desossa.render_painel_desossa(
        chave_pa,
        part_base="rendimento",
        gerenciado_por_nfs=gerenciado_nfs,
    )

# ------------------------------------------------------------------------------
# ABA 3: FECHAMENTO, CÂMARA & RECONCILIAÇÃO ERP
# ------------------------------------------------------------------------------
with tab_reconc:
    with st.container(border=True):
        st.markdown("###### Parâmetros de Conferência & Controle da Consolidação")
        cr1, cr2 = st.columns([4, 6], vertical_alignment="bottom")
        with cr1:
            max_cam = float(rec["peso_bruto_total_kg"]) if rec["peso_bruto_total_kg"] > 0 else 10000.0
            novo_saldo_cam = st.number_input(
                "Saldo de Caixas Intactas na Câmara (KG):",
                min_value=0.0,
                max_value=max_cam,
                value=min(float(dados_peca.get("saldo_camara_intacto_kg", 0.0)), max_cam),
                step=1.0,
                format="%.3f",
                key=f"num_saldo_cam_{chave_pa}",
                help="Peso bruto de caixas fechadas que ainda não foram abertas na banca. Será descontado da reconciliação e virado automaticamente para o próximo ciclo.",
            )
            if abs(novo_saldo_cam - float(dados_peca.get("saldo_camara_intacto_kg", 0.0))) > 1e-4:
                def _mut_cam(s: dict) -> None:
                    s["desossas"][chave_pa]["saldo_camara_intacto_kg"] = round(float(novo_saldo_cam), 3)

                fresh, _, _ = reng.update_state_atomic(_mut_cam, operador=operador)
                st.session_state.rend_state = fresh
                st.rerun()

        with cr2:
            status_map = {
                "Em Andamento (Usar Pré-Rendimento na Visão BOVINO)": "em_andamento",
                "Pronto / Fechado (Usar Real na Visão BOVINO)": "fechado",
            }
            lbl_st_atual = (
                "Em Andamento (Usar Pré-Rendimento na Visão BOVINO)"
                if dados_peca.get("lote_status") == "em_andamento"
                else "Pronto / Fechado (Usar Real na Visão BOVINO)"
            )
            novo_st_lbl = st.segmented_control(
                "Modo na Visão Consolidada (BOVINO):",
                options=list(status_map.keys()),
                default=lbl_st_atual,
                key=f"seg_lote_st_{chave_pa}",
                width="stretch",
            )
            novo_st = status_map.get(novo_st_lbl or lbl_st_atual, dados_peca.get("lote_status", "fechado"))
            if novo_st != dados_peca.get("lote_status"):
                def _mut_st(s: dict) -> None:
                    s["desossas"][chave_pa]["lote_status"] = novo_st

                fresh, _, _ = reng.update_state_atomic(_mut_st, operador=operador)
                st.session_state.rend_state = fresh
                st.rerun()

    st.markdown("##### Quadro Comparativo — Pré-Lançado Consumido vs. Real Pesado na Banca")
    linhas_comp_ui = [
        {
            "Código": str(r["codigo"]),
            "Item / Corte": r["corte"],
            "Pré-Lançado (KG)": r["peso_pre_kg"],
            "Real Banca (KG)": r["peso_real_kg"],
            "Diferença (KG)": r["delta_kg"],
            "Custo Pré (R$/KG)": r["custo_pre_kg"],
            "Custo Real (R$/KG)": r["custo_real_kg"],
            "Ação ERP": r["acao_erp"],
        }
        for r in rec["linhas_comparativo"]
    ]
    linhas_comp_ui.extend(
        [
            {
                "Código": "-",
                "Item / Corte": "PERDA (APONTADA) — Limpeza / Osso / Sebo",
                "Pré-Lançado (KG)": rec["perda_apontada_pre_kg"],
                "Real Banca (KG)": rec["perda_apontada_real_kg"],
                "Diferença (KG)": rec["delta_perda_apontada_kg"],
                "Custo Pré (R$/KG)": rec["custo_pre_3366"],
                "Custo Real (R$/KG)": rec["custo_pre_3366"],
                "Ação ERP": (
                    "ACIMA DA META"
                    if rec["delta_perda_apontada_kg"] > 0.005
                    else ("ABAIXO DA META" if rec["delta_perda_apontada_kg"] < -0.005 else "DENTRO DA META")
                ),
            },
            {
                "Código": "-",
                "Item / Corte": "PERDA (VERIFIC.) — Quebra Operacional / Invisível",
                "Pré-Lançado (KG)": rec["perda_verificada_pre_kg"],
                "Real Banca (KG)": rec["perda_verificada_real_kg"],
                "Diferença (KG)": rec["delta_perda_verificada_kg"],
                "Custo Pré (R$/KG)": rec["custo_pre_3366"],
                "Custo Real (R$/KG)": rec["custo_pre_3366"],
                "Ação ERP": (
                    "EXCESSO NA BANCA"
                    if rec["perda_verificada_real_kg"] < -0.05
                    else ("ACIMA DA META" if rec["delta_perda_verificada_kg"] > 0.005 else "DENTRO DA META")
                ),
            },
            {
                "Código": "-",
                "Item / Corte": "QUEBRA TOTAL CONSOLIDADA (Apontada + Verificada)",
                "Pré-Lançado (KG)": rec["quebra_pre_kg"],
                "Real Banca (KG)": rec["quebra_real_kg"],
                "Diferença (KG)": round(rec["quebra_real_kg"] - rec["quebra_pre_kg"], 3),
                "Custo Pré (R$/KG)": rec["custo_pre_3366"],
                "Custo Real (R$/KG)": rec["custo_pre_3366"],
                "Ação ERP": (
                    "QUEBRA EXTRA (NOTA DE PERDA)"
                    if rec["quebra_extra_kg"] > 0.005
                    else ("GANHO DE RENDIMENTO" if rec["ganho_rendimento_kg"] > 0.005 else "DENTRO DA META")
                ),
            },
        ]
    )
    st.dataframe(
        pd.DataFrame(linhas_comp_ui),
        width="stretch",
        hide_index=True,
        column_config={
            "Pré-Lançado (KG)": st.column_config.NumberColumn("Pré-Lançado (KG)", format="%.3f"),
            "Real Banca (KG)": st.column_config.NumberColumn("Real Banca (KG)", format="%.3f"),
            "Diferença (KG)": st.column_config.NumberColumn("Diferença (KG)", format="%+.3f"),
            "Custo Pré (R$/KG)": st.column_config.NumberColumn("Custo Pré (R$/KG)", format="R$ %.2f"),
            "Custo Real (R$/KG)": st.column_config.NumberColumn("Custo Real (R$/KG)", format="R$ %.2f"),
        },
        alt="Quadro comparativo entre pré-rendimento consumido e pesagem real na banca",
    )

    col_v1, col_v2 = st.columns([6, 6], gap="large")

    with col_v1:
        with st.container(border=True):
            st.markdown("###### Opção 1 — Espelho Direto de Nota Interna de Ajuste Residual")
            if not rec["espelho_ajuste_erp"]:
                st.success("Nenhuma diferença relevante de peso entre o Pré-Lançado e o Real.", title="Estoque zerado de desvios")
            else:
                df_aj = pd.DataFrame(
                    [
                        {
                            "Código": it["codigo"],
                            "Corte": it["corte"],
                            "Movimento": it["tipo_movimento"],
                            "Quantidade (KG)": it["quantidade_kg"],
                            "Custo Ref. (R$/KG)": it["custo_unitario_rs"],
                            "Valor Total (R$)": it["valor_total_rs"],
                        }
                        for it in rec["espelho_ajuste_erp"]
                    ]
                )
                st.dataframe(
                    df_aj,
                    width="stretch",
                    hide_index=True,
                    alt="Espelho de nota interna de ajuste residual por corte",
                )
                st.download_button(
                    "Baixar Espelho de Ajuste (.csv)",
                    data=df_aj.to_csv(index=False, sep=";").encode("utf-8-sig"),
                    file_name=f"Ajuste_Reconciliacao_{chave_pa}_{reng.agora_br().strftime('%Y%m%d')}.csv",
                    mime="text/csv",
                    icon=":material/download:",
                    width="stretch",
                    key=f"dl_aj_csv_{chave_pa}",
                )

    with col_v2:
        with st.container(border=True):
            st.markdown("###### Opção 2 — Integrações Rápidas (1 Clique) & Fechamento do Ciclo")

            if rec["quebra_extra_kg"] > 0.005:
                st.warning(
                    f"Quebra excedente de **{rec['quebra_extra_kg']:,.3f} kg** (≈ R$ {rec['quebra_extra_rs']:,.2f}) acima da média histórica.",
                    title="Quebra extra pronta para Nota de Perda",
                )
            elif rec["ganho_rendimento_kg"] > 0.005:
                st.success(
                    f"A limpeza superou a média histórica com ganho de **+{rec['ganho_rendimento_kg']:,.3f} kg**. "
                    "Use a Entrada Complementar do Espelho ao lado para incorporar o ganho no estoque.",
                    title="Ganho de rendimento apurado",
                )

            if st.button(
                f"Enviar Quebra Extra ({rec['quebra_extra_kg']:,.3f} kg) p/ Notas de Perda (.txt)",
                icon=":material/inventory:",
                width="stretch",
                key=f"btn_pa_to_np_{chave_pa}",
                disabled=(rec["quebra_extra_kg"] <= 0.005 or rec["custo_pre_3366"] <= 0),
            ):
                st.session_state["np_reconciliacao_pa_payload"] = [
                    {
                        "codigo": "3366",
                        "descricao": f"PONTA DE AGULHA (QUEBRA EXTRA - {dados_peca['titulo']})",
                        "unidade": "KG",
                        "quantidade": rec["quebra_extra_kg"],
                        "custo": rec["custo_pre_3366"],
                    }
                ]
                st.session_state["np_importar_reconciliacao_pa"] = True
                st.switch_page("app_pages/notas_perda.py")

            conv_lista = rec["conversoes_caixaria"]
            lbl_conv = (
                " + ".join(f"{c['peso_kg']:,.3f} kg -> {c['corte_entrada']}" for c in conv_lista)
                if conv_lista
                else "Sem desvio de conversão"
            )
            if st.button(
                f"Registrar Reclassificação na Caixaria ({lbl_conv})",
                icon=":material/swap_horiz:",
                width="stretch",
                key=f"btn_pa_to_cx_{chave_pa}",
                disabled=not bool(conv_lista),
            ):
                def _mut_pa_cx(s: dict) -> None:
                    cx_s = s["caixaria"]
                    if rec["custo_pre_3366"] > 0:
                        for p_it in cx_s.get("perdas_custos", []):
                            if int(p_it["codigo"]) == 3366:
                                p_it["custo_kg"] = rec["custo_pre_3366"]
                                break
                    for cv in conv_lista:
                        peso_txt = f"{cv['peso_kg']:.3f}"
                        for s_it in cx_s.get("saidas", []):
                            if int(s_it["codigo"]) == 3366:
                                s_it["pesagens_saida"] = reng.append_pesagem(s_it.get("pesagens_saida", ""), peso_txt)
                                break
                        for e_it in cx_s.get("entradas", []):
                            if int(e_it["codigo"]) == int(cv["codigo_entrada"]):
                                e_it["pesagens_entrada"] = reng.append_pesagem(e_it.get("pesagens_entrada", ""), peso_txt)
                                break

                fresh, _, _ = reng.update_state_atomic(_mut_pa_cx, operador=operador)
                st.session_state.rend_state = fresh
                st.toast("Reclassificação registrada na Caixaria com sucesso!", icon=":material/swap_horiz:")

            st.divider()
            if st.button(
                "Fechar Ciclo, Recalibrar Média & Virar Câmara",
                type="primary",
                icon=":material/archive:",
                width="stretch",
                key=f"btn_pa_fechar_{chave_pa}",
                disabled=(rec["peso_bruto_total_kg"] <= 0 and rec["apontado_total_banca_kg"] <= 0),
            ):
                def _do_fechar_ciclo(titulo_h: str) -> None:
                    ok_f, msg_f, _ = reng.fechar_ciclo_pa_e_virar_camara(
                        st.session_state.rend_state,
                        chave_pa=chave_pa,
                        titulo_fechamento=titulo_h,
                        operador=operador,
                    )
                    if ok_f:
                        st.session_state.rend_state = reng.load_state()
                        st.toast(msg_f, icon=":material/check_circle:")
                    else:
                        st.error(msg_f)

                dialogs.dialog_fechar_ciclo_pa(
                    chave_pa=chave_pa,
                    titulo_peca=dados_peca["titulo"],
                    notas_padrao=str(dados_peca.get("notas", "")),
                    rec_info=rec,
                    modo_calibragem=cfg_padrao.get("modo_calibragem", "auto"),
                    on_confirmar=_do_fechar_ciclo,
                )
