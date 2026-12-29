"""Página 7: Histórico de Fechamentos, Analytics & Histórico de Notas de Perda (Exclusivo Admin)."""

from __future__ import annotations

import importlib
import json
import altair as alt
import pandas as pd
import streamlit as st

import data_manager
import nota_perda_engine as npe
import rendimento_engine as reng
from core import auth, dialogs, styles

if not hasattr(data_manager, "listar_historico_exclusoes_notas_perda") or not hasattr(data_manager, "excluir_lote_nota_perda_com_historico"):
    importlib.reload(data_manager)
if not hasattr(dialogs, "dialog_excluir_lote_perda_excel"):
    importlib.reload(dialogs)

auth.require_admin()
operador = auth.current_operator()

styles.render_page_header(
    "INTELIGÊNCIA GERENCIAL & AUDITORIA",
    "Histórico de Fechamentos & Analytics",
    "Acompanhe gráficos de rendimento e margens, arquive fechamentos e re-baixe lotes passados de Notas de Perda.",
)

tab_desossa_hist, tab_perdas_hist = st.tabs(
    [
        "1. Desossa, Rendimento & Margens",
        "2. Histórico de Lotes de Notas de Perda",
    ]
)

# ------------------------------------------------------------------------------
# ABA 1: DESOSSA & RENDIMENTO
# ------------------------------------------------------------------------------
with tab_desossa_hist:
    state = st.session_state.rend_state
    bov = reng.calcular_consolidado_bovino(state)

    with st.container(border=True):
        st.markdown("##### Arquivar Fechamento Atual")
        c_h1, c_h2, c_h3 = st.columns([4, 3, 2], vertical_alignment="bottom")
        with c_h1:
            titulo_h = st.text_input(
                "Título do Fechamento:",
                value=f"Fechamento Açougue {reng.agora_br().strftime('%d/%m/%Y %H:%M')}",
                key="hist_titulo_in",
            )
        with c_h2:
            notas_auto = ", ".join(
                sorted(
                    {
                        str(p.get("notas", "")).strip()
                        for p in state.get("desossas", {}).values()
                        if str(p.get("notas", "")).strip()
                    }
                )
            )
            notas_h = st.text_input("Notas Fiscais Relacionadas:", value=notas_auto, key="hist_notas_in")
        with c_h3:
            if st.button("Arquivar Snapshot", type="primary", icon=":material/archive:", width="stretch", key="btn_arch_snap"):
                resumo = reng.gerar_resumo_consolidado(state)
                ok, msg = reng.salvar_historico_fechamento(titulo_h, notas_h, resumo, state, operador=operador)
                if ok:
                    st.toast(msg, icon=":material/archive:")
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)

    st.markdown("##### Painel Gráfico do Lote Atual (Boi Casado)")
    g1, g2 = st.columns(2, gap="medium")

    with g1:
        df_comp = pd.DataFrame(
            [
                {
                    "Peça": nome_lbl,
                    "Rendimento (KG)": round(res["rendimento_total"], 2),
                    "Quebra Apontada (KG)": round(res["perda_apontada"], 2),
                    "Quebra Operacional (KG)": round(max(res["perda_verificada"], 0.0), 2),
                }
                for nome_lbl, res in [
                    ("Dianteiro", bov["res_dianteiro"]),
                    ("Traseiro", bov["res_traseiro"]),
                    ("Ponta Agulha", bov["res_pa"]),
                    ("Diant. Masterboi", bov["res_dm"]),
                    ("PA Masterboi", bov["res_pam"]),
                ]
            ]
        )
        df_comp_melt = df_comp.melt(id_vars=["Peça"], var_name="Categoria", value_name="Peso (KG)")
        chart_comp = (
            alt.Chart(df_comp_melt)
            .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
            .encode(
                x=alt.X("Peso (KG):Q", title="Peso (KG)"),
                y=alt.Y("Peça:N", sort="-x", title=""),
                color=alt.Color("Categoria:N", title="Tipo"),
                tooltip=["Peça:N", "Categoria:N", alt.Tooltip("Peso (KG):Q", format=",.2f")],
            )
            .properties(height=300, title="Composição por Peça (Rendimento vs Quebras)")
        )
        st.altair_chart(chart_comp, width="stretch", alt="Composição de rendimento e quebras por peça bovina")

    with g2:
        linhas_top = [l for l in bov["linhas"] if l["venda_total"] > 0]
        if linhas_top:
            df_top = pd.DataFrame(
                [
                    {
                        "Corte": l["corte"],
                        "Receita Projetada (R$)": round(l["venda_total"], 2),
                        "Participação (%)": round(l["part_pct"] * 100, 2),
                    }
                    for l in sorted(linhas_top, key=lambda x: x["venda_total"], reverse=True)[:10]
                ]
            )
            chart_top = (
                alt.Chart(df_top)
                .mark_bar(color="#38BDF8", cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
                .encode(
                    x=alt.X("Receita Projetada (R$):Q", title="Receita Projetada (R$)"),
                    y=alt.Y("Corte:N", sort="-x", title=""),
                    tooltip=[
                        "Corte:N",
                        alt.Tooltip("Receita Projetada (R$):Q", format=",.2f"),
                        alt.Tooltip("Participação (%):Q", format=".2f"),
                    ],
                )
                .properties(height=300, title="Top 10 Cortes por Receita Projetada (Boi Casado)")
            )
            st.altair_chart(chart_top, width="stretch", alt="Ranking dos 10 principais cortes bovinos por receita projetada")
        else:
            st.info("Informe pesagens e preços de venda para visualizar o ranking de receita.")

    st.divider()
    st.markdown("##### Histórico de Fechamentos Arquivados")
    df_hist = reng.listar_historico()

    if df_hist.empty:
        st.info("Nenhum fechamento arquivado ainda. Use o botão 'Arquivar Snapshot' acima para iniciar a série histórica.")
    else:
        serie_hist = []
        for _, row in df_hist.iterrows():
            try:
                res = json.loads(row["resumo_json"]) if isinstance(row["resumo_json"], str) else row["resumo_json"]
            except Exception:
                res = {}
            serie_hist.append(
                {
                    "ID": int(row["id"]),
                    "Título": row["titulo_fechamento"],
                    "Data": str(row["data_registro"])[:16],
                    "Operador": row.get("operador", "") or "-",
                    "Notas": row.get("notas_fiscais", "") or "-",
                    "Peso Entrada (KG)": float(res.get("bovino_peso_entrada", 0.0)),
                    "Aproveit. (%)": float(res.get("bovino_rendimento_pct", 0.0)),
                    "Custo Médio (R$/kg)": float(res.get("bovino_custo_kg", 0.0)),
                    "Markup (%)": float(res.get("bovino_mkp_pct", 0.0)),
                }
            )
        df_hist_view = pd.DataFrame(serie_hist)

        if len(df_hist_view) >= 2:
            df_plot_hist = df_hist_view.sort_values("ID").copy()
            chart_evo = (
                alt.Chart(df_plot_hist)
                .mark_line(point=True, color="#34D399")
                .encode(
                    x=alt.X("Título:N", sort=None, title="Fechamento"),
                    y=alt.Y("Aproveit. (%):Q", title="Aproveitamento Boi Casado (%)"),
                    tooltip=["Título:N", "Data:N", "Aproveit. (%):Q", "Custo Médio (R$/kg):Q", "Markup (%):Q"],
                )
                .properties(height=250, title="Evolução Histórica de Aproveitamento (%)")
            )
            st.altair_chart(chart_evo, width="stretch", alt="Evolução do aproveitamento percentual entre fechamentos arquivados")

        st.dataframe(df_hist_view, width="stretch", hide_index=True, alt="Tabela de fechamentos de desossa arquivados")

        opcoes_h = {
            f"#{r['ID']} - {r['Título']} ({r['Data']})": int(r["ID"])
            for _, r in df_hist_view.iterrows()
        }
        sel_h_label = st.selectbox("Selecionar fechamento para ações:", options=list(opcoes_h.keys()), key="sel_hist_acao")
        sel_h_id = opcoes_h[sel_h_label]
        reg_h = reng.obter_historico_por_id(sel_h_id)

        if reg_h:
            ah1, ah2, ah3 = st.columns(3)
            with ah1:
                if st.button("Preparar Excel deste Fechamento", icon=":material/download:", width="stretch", key="btn_prep_h_xlsx"):
                    dados_h = json.loads(reg_h["dados_json"]) if isinstance(reg_h["dados_json"], str) else reg_h["dados_json"]
                    st.session_state["_hist_xlsx_bytes"] = reng.exportar_relatorio_rendimento_excel(dados_h)
                if "_hist_xlsx_bytes" in st.session_state:
                    st.download_button(
                        "Baixar Excel Histórico (.xlsx)",
                        data=st.session_state["_hist_xlsx_bytes"],
                        file_name=f"Fechamento_{sel_h_id}.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        type="primary",
                        icon=":material/download:",
                        width="stretch",
                        key="dl_hist_xlsx",
                    )
            with ah2:
                if st.button("Restaurar para Edição Atual", icon=":material/restore:", width="stretch", key="btn_rest_h"):
                    def _do_rest_h() -> None:
                        dados_h = json.loads(reg_h["dados_json"]) if isinstance(reg_h["dados_json"], str) else reg_h["dados_json"]
                        reng.save_state(dados_h, operador=operador)
                        st.session_state.rend_state = reng.ensure_state_meta(dados_h)
                        st.toast("Fechamento restaurado para edição atual!", icon=":material/restore:")

                    dialogs.dialog_confirmar_acao(
                        "Restaurar fechamento histórico",
                        f"Isso substituirá os dados atuais em edição pelo fechamento **{reg_h['titulo_fechamento']}**. Deseja continuar?",
                        "Sim, restaurar",
                        _do_rest_h,
                    )
            with ah3:
                if st.button("Excluir Registro", icon=":material/delete:", width="stretch", key="btn_del_h"):
                    def _do_del_h() -> None:
                        ok, msg = reng.delete_historico(sel_h_id)
                        if ok:
                            st.toast(msg, icon=":material/delete:")
                        else:
                            st.error(msg)

                    dialogs.dialog_confirmar_acao(
                        "Excluir fechamento histórico",
                        f"Deseja excluir permanentemente o fechamento **{reg_h['titulo_fechamento']}**?",
                        "Sim, excluir",
                        _do_del_h,
                        tipo_alerta="error",
                    )

# ------------------------------------------------------------------------------
# ABA 2: HISTÓRICO DE LOTES DE NOTAS DE PERDA
# ------------------------------------------------------------------------------
with tab_perdas_hist:
    df_np = data_manager.listar_historico_notas_perda()
    if df_np.empty:
        st.info("Nenhum lote de Nota de Perda arquivado até o momento. Gere um lote na página 'Inventário & Notas de Perda' e clique em 'Arquivar Lote no Histórico'.")
    else:
        linhas_np_hist = []
        for _, r in df_np.iterrows():
            try:
                res_j = json.loads(r["resumo_json"]) if isinstance(r["resumo_json"], str) else (r["resumo_json"] or [])
            except Exception:
                res_j = []
            try:
                pay_j = json.loads(r["payload_json"]) if isinstance(r["payload_json"], str) else (r["payload_json"] or {})
            except Exception:
                pay_j = {}
            s_m_h = npe.extrair_status_notas_do_historico(pay_j, res_j)
            prog_h = npe.calcular_progresso_lote_perda(res_j, status_map=s_m_h)
            linhas_np_hist.append(
                {
                    "ID": int(r["id"]),
                    "Título": r["titulo"],
                    "Origem": r["origem"],
                    "Operador": r["operador"] or "-",
                    "Arquivos (.txt)": int(r["qtd_arquivos"]),
                    "Progresso ERP": f"{prog_h['feitos_qtd']}/{prog_h['total_arquivos']} ({prog_h['progresso_pct']*100:.0f}%)",
                    "Itens": int(r["qtd_itens"]),
                    "Valor Total (R$)": round(float(r["valor_total"]), 2),
                    "Alvo (R$)": round(float(r["valor_alvo"]), 2),
                    "Data": str(r["data_registro"])[:16],
                }
            )
        df_np_view = pd.DataFrame(linhas_np_hist)

        chart_np = (
            alt.Chart(df_np_view.sort_values("ID"))
            .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
            .encode(
                x=alt.X("Título:N", sort=None, title="Lote"),
                y=alt.Y("Valor Total (R$):Q", title="Valor Total Emitido (R$)"),
                color=alt.Color("Origem:N", title="Origem"),
                tooltip=["Título:N", "Origem:N", "Arquivos (.txt):Q", alt.Tooltip("Valor Total (R$):Q", format=",.2f"), "Data:N"],
            )
            .properties(height=250, title="Histórico de Notas de Perda Emitidas (R$)")
        )
        st.altair_chart(chart_np, width="stretch", alt="Histórico de valores emitidos em notas de perda por lote")

        st.dataframe(
            df_np_view,
            width="stretch",
            hide_index=True,
            column_config={"Valor Total (R$)": st.column_config.NumberColumn(format="R$ %.2f"), "Alvo (R$)": st.column_config.NumberColumn(format="R$ %.2f")},
            alt="Tabela de lotes arquivados de Notas de Perda",
        )

        opcoes_np = {f"#{r['ID']} - {r['Título']} (R$ {r['Valor Total (R$)']:,.2f})": int(r["ID"]) for _, r in df_np_view.iterrows()}
        sel_np_lbl = st.selectbox("Selecionar lote para re-download ou exclusão:", options=list(opcoes_np.keys()), key="sel_np_hist")
        sel_np_id = opcoes_np[sel_np_lbl]
        lote_np = data_manager.obter_lote_nota_perda(sel_np_id)

        if lote_np:
            c_np_chk, c_np1, c_np2 = st.columns(3)
            with c_np_chk:
                if st.button(
                    "Abrir Checklist p/ Continuar",
                    type="primary",
                    icon=":material/checklist:",
                    width="stretch",
                    key="btn_np_open_chk",
                ):
                    st.session_state["np_abrir_lote_id"] = int(sel_np_id)
                    st.switch_page("app_pages/notas_perda.py")
            with c_np1:
                if st.button("Reconstruir Pacote (.zip)", icon=":material/download:", width="stretch", key="btn_np_rebuilt_zip"):
                    payload_np = json.loads(lote_np["payload_json"]) if isinstance(lote_np["payload_json"], str) else lote_np["payload_json"]
                    resumo_np_l = json.loads(lote_np["resumo_json"]) if isinstance(lote_np["resumo_json"], str) else (lote_np["resumo_json"] or [])
                    s_map_rec = npe.extrair_status_notas_do_historico(payload_np, resumo_np_l)
                    notas_rec = npe.reconstruir_notas_do_historico(payload_np)
                    if notas_rec:
                        st.session_state["_np_hist_zip"] = npe.gerar_zip_notas_perda(
                            notas_rec,
                            float(lote_np.get("valor_alvo", 1000.0) or 1000.0),
                            float(lote_np.get("tolerancia_pct", 20.0) or 20.0),
                            status_map=s_map_rec,
                        )
                    else:
                        st.warning("Este registro não possui itens detalhados para reconstrução.")
                if "_np_hist_zip" in st.session_state:
                    st.download_button(
                        "Baixar Notas_Perda_Historico.zip",
                        data=st.session_state["_np_hist_zip"],
                        file_name=f"Notas_Perda_Lote_{sel_np_id}.zip",
                        mime="application/zip",
                        type="primary",
                        icon=":material/download:",
                        width="stretch",
                        key="dl_np_hist_zip",
                    )
            with c_np2:
                if st.button("Excluir Lote do Histórico", icon=":material/delete:", width="stretch", key="btn_del_np_hist"):
                    origem_lote_h = str(lote_np.get("origem", "") or "")
                    eh_excel_h = origem_lote_h.strip().lower() in ("planilha", "excel", "upload") or ("planilha" in origem_lote_h.lower()) or ("excel" in origem_lote_h.lower())
                    if eh_excel_h:
                        try:
                            res_j_del = json.loads(lote_np["resumo_json"]) if isinstance(lote_np["resumo_json"], str) else (lote_np["resumo_json"] or [])
                        except Exception:
                            res_j_del = []
                        try:
                            pay_j_del = json.loads(lote_np["payload_json"]) if isinstance(lote_np["payload_json"], str) else (lote_np["payload_json"] or {})
                        except Exception:
                            pay_j_del = {}
                        s_m_del = npe.extrair_status_notas_do_historico(pay_j_del, res_j_del)
                        prog_del = npe.calcular_progresso_lote_perda(res_j_del, status_map=s_m_del)

                        def _do_del_np_excel(motivo: str, obs: str) -> None:
                            ok, msg = data_manager.excluir_lote_nota_perda_com_historico(
                                lote_id=int(sel_np_id),
                                titulo=str(lote_np.get("titulo", "Lote de Perda")),
                                origem=origem_lote_h or "Planilha",
                                operador=operador,
                                motivo=motivo,
                                observacao=obs,
                                qtd_arquivos=int(prog_del["total_arquivos"]),
                                qtd_itens=int(lote_np.get("qtd_itens", 0) or 0),
                                valor_total=float(prog_del["valor_total"]),
                                notas_concluidas=f"{prog_del['feitos_qtd']}/{prog_del['total_arquivos']}",
                                valor_ja_lancado=float(prog_del["valor_feito"]),
                            )
                            if ok:
                                st.toast(msg, icon=":material/delete:")
                            else:
                                st.error(msg)

                        dialogs.dialog_excluir_lote_perda_excel(
                            titulo_lote=str(lote_np.get("titulo", "Lote de Perda")),
                            origem=origem_lote_h or "Planilha",
                            resumo_progresso=f"{prog_del['feitos_qtd']}/{prog_del['total_arquivos']}",
                            valor_total=float(prog_del["valor_total"]),
                            valor_ja_lancado=float(prog_del["valor_feito"]),
                            on_confirmar=_do_del_np_excel,
                            key_suffix=f"hist_{sel_np_id}",
                        )
                    else:
                        def _do_del_np() -> None:
                            ok, msg = data_manager.excluir_lote_nota_perda(sel_np_id)
                            if ok:
                                st.toast(msg, icon=":material/delete:")
                            else:
                                st.error(msg)

                        dialogs.dialog_confirmar_acao(
                            "Excluir lote de Notas de Perda",
                            f"Deseja excluir permanentemente o lote **{lote_np['titulo']}** do histórico?",
                            "Sim, excluir lote",
                            _do_del_np,
                            tipo_alerta="error",
                        )

    st.divider()
    st.markdown("##### Histórico de Exclusões / Alterações de Lotes (Excel)")
    df_exc_hist = data_manager.listar_historico_exclusoes_notas_perda()
    if df_exc_hist.empty:
        st.caption("Nenhum lote importado via Excel foi excluído ou alterado até o momento.")
    else:
        df_exc_hist_view = pd.DataFrame(
            {
                "Data/Hora": df_exc_hist["data_exclusao"].astype(str).str.slice(0, 16),
                "Lote #": df_exc_hist["lote_id_original"].apply(lambda v: f"#{int(v)}" if pd.notna(v) else "Rascunho"),
                "Título": df_exc_hist["titulo"].astype(str),
                "Motivo": df_exc_hist["motivo"].astype(str),
                "Observação": df_exc_hist["observacao"].fillna("").astype(str).replace("", "-"),
                "Operador": df_exc_hist["operador"].fillna("-").astype(str),
                "Arquivos": df_exc_hist["qtd_arquivos"].fillna(0).astype(int),
                "Progresso Anterior": df_exc_hist["notas_concluidas"].fillna("0/0").astype(str),
                "Valor Total (R$)": df_exc_hist["valor_total"].fillna(0.0).astype(float).round(2),
                "Já Lançado (R$)": df_exc_hist["valor_ja_lancado"].fillna(0.0).astype(float).round(2),
            }
        )
        st.dataframe(
            df_exc_hist_view,
            width="stretch",
            hide_index=True,
            column_config={
                "Valor Total (R$)": st.column_config.NumberColumn(format="R$ %.2f"),
                "Já Lançado (R$)": st.column_config.NumberColumn(format="R$ %.2f"),
            },
            alt="Histórico de exclusões e alterações de lotes de notas de perda criados via Excel",
        )
        st.download_button(
            "Baixar Histórico de Exclusões (.csv)",
            data=df_exc_hist_view.to_csv(index=False, sep=";").encode("utf-8-sig"),
            file_name="Historico_Exclusoes_Lotes_Perda.csv",
            mime="text/csv",
            icon=":material/download:",
            width="stretch",
            key="dl_hist_exclusoes_csv",
        )
