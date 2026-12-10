"""Página 6: Inventário & Notas de Perda (Fracionador, Conversor 2 Colunas e Unificador)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import data_manager
import nota_perda_engine as npe
import rendimento_engine as reng
from core import auth, styles

auth.require_admin()
operador = auth.current_operator()

styles.render_page_header(
    "INVENTÁRIO & BAIXA DE PERDAS PARA ERP",
    "Inventário & Notas de Perda",
    "Fracionamento exato de notas de perda por valor alvo (com integração direta da Caixaria), conversor 2 colunas e unificação de contagens.",
)

tab_frac, tab_2col, tab_unif = st.tabs(
    [
        "1. Fracionador & Emissão de Notas de Perda",
        "2. Conversor Rápido (2 Colunas -> .txt)",
        "3. Unificador de Contagens (.xls / .xlsx)",
    ]
)

# ------------------------------------------------------------------------------
# ABA 1: FRACIONADOR & INTEGRAÇÃO COM CAIXARIA + HISTÓRICO
# ------------------------------------------------------------------------------
with tab_frac:
    veio_caixaria = bool(st.session_state.pop("np_importar_caixaria", False))
    veio_pa = bool(st.session_state.pop("np_importar_reconciliacao_pa", False))
    tem_payload_pa = bool(st.session_state.get("np_reconciliacao_pa_payload"))

    opcoes_origem = [
        "Upload de Planilha (.xlsx / .xls)",
        "Importar Perdas da Caixaria (1 clique)",
        "Importar Quebra Residual — Ponta de Agulha (1 clique)",
    ]
    if veio_pa:
        default_origem = "Importar Quebra Residual — Ponta de Agulha (1 clique)"
    elif veio_caixaria:
        default_origem = "Importar Perdas da Caixaria (1 clique)"
    else:
        default_origem = st.session_state.get("np_origem_sel", opcoes_origem[0])
        if default_origem not in opcoes_origem:
            default_origem = opcoes_origem[0]

    origem_raw = st.segmented_control(
        "Fonte dos itens de perda:",
        options=opcoes_origem,
        default=default_origem,
        key="np_origem_ctl",
        width="stretch",
    )
    origem_sel = origem_raw or default_origem
    st.session_state["np_origem_sel"] = origem_sel

    dados_preparados: pd.DataFrame | None = None
    stats_prep: dict = {}
    origem_tag = "Planilha"

    if "Ponta de Agulha" in origem_sel:
        origem_tag = "Reconciliação Ponta de Agulha"
        payload_pa = st.session_state.get("np_reconciliacao_pa_payload", [])
        dados_preparados, stats_prep = npe.preparar_dados_reconciliacao_pa(payload_pa)
        if dados_preparados.empty:
            st.info(
                "Nenhuma quebra residual de Ponta de Agulha enviada no momento. "
                "Acesse 'Gestão Ponta de Agulha -> 3. Fechamento, Câmara & Reconciliação ERP' e clique em 'Enviar Quebra Extra p/ Notas de Perda (.txt)'.",
                title="Sem quebra residual pendente",
            )
        else:
            st.success(
                f"{stats_prep['validos']} item(ns) importado(s) da Reconciliação de Ponta de Agulha — "
                f"Total disponível: R$ {stats_prep['valor_total_disponivel']:,.2f}.",
                title="Quebra residual carregada",
            )
    elif "Caixaria" in origem_sel:
        origem_tag = "Caixaria"
        dados_preparados, stats_prep = npe.preparar_dados_da_caixaria(st.session_state.rend_state)
        if dados_preparados.empty:
            st.info(
                "Nenhuma perda com peso > 0 e custo unitário > 0 encontrada na Caixaria no momento. "
                "Registre pesagens na aba 'Gestão de Caixaria -> Perdas & Descartes' ou envie uma planilha."
            )
        else:
            st.success(
                f"{stats_prep['validos']} corte(s) importado(s) da Caixaria — "
                f"Total disponível: R$ {stats_prep['valor_total_disponivel']:,.2f}."
            )
            if stats_prep.get("ignorados_sem_custo", 0) > 0:
                st.warning(f"{stats_prep['ignorados_sem_custo']} item(ns) com peso na Caixaria foram ignorados por estarem sem custo unitário.")
    else:
        up_plan = st.file_uploader(
            "Selecione a planilha de faltas / inventário (.xlsx ou .xls):",
            type=["xlsx", "xls"],
            key="np_upload_bruto",
        )
        if up_plan is not None:
            try:
                bruto = npe.ler_planilha_flexivel(up_plan.getvalue(), filename=up_plan.name, header=0)
            except ValueError as err:
                st.error(str(err))
                bruto = None

            if bruto is not None:
                if bruto.empty or bruto.shape[1] < 4:
                    st.error("A planilha está vazia ou precisa ter ao menos 4 colunas (Código, Quantidade, Custo, Unidade).")
                else:
                    colunas = [str(c) for c in bruto.columns]
                    bruto.columns = colunas
                    st.markdown("###### Mapeamento das Colunas (Auto-Detectado)")
                    m1, m2, m3, m4, m5 = st.columns(5)
                    col_cod = m1.selectbox("Código:", colunas, index=npe.localizar_coluna(colunas, ["cod", "código", "ean"]), key="np_col_cod")
                    col_qtd = m2.selectbox("Quantidade:", colunas, index=npe.localizar_coluna(colunas, ["ajuste", "quant", "qtd", "saldo"], 3), key="np_col_qtd")
                    col_custo = m3.selectbox("Custo Unitário:", colunas, index=npe.localizar_coluna(colunas, ["custo", "preço", "preco"], 4), key="np_col_custo")
                    col_unid = m4.selectbox("Unidade:", colunas, index=npe.localizar_coluna(colunas, ["unid", "und"], 2), key="np_col_unid")
                    op_desc = ["(Nenhuma)"] + colunas
                    idx_desc = npe.localizar_coluna(colunas, ["descr", "produto", "nome"], 1) + 1
                    col_desc_sel = m5.selectbox("Descrição (Opcional):", op_desc, index=min(idx_desc, len(op_desc) - 1), key="np_col_desc")
                    col_desc = None if col_desc_sel == "(Nenhuma)" else col_desc_sel

                    aceitar_neg = st.toggle(
                        "Converter quantidades negativas (faltas exportadas com sinal '-') em positivas",
                        value=True,
                        key="np_aceitar_neg",
                    )
                    dados_preparados, stats_prep = npe.preparar_dados_perda(
                        bruto,
                        col_codigo=col_cod,
                        col_qtd=col_qtd,
                        col_custo=col_custo,
                        col_unidade=col_unid,
                        col_desc=col_desc,
                        aceitar_negativos=aceitar_neg,
                    )
                    if stats_prep.get("ignorados", 0) > 0:
                        st.caption(
                            f"Linhas lidas: {stats_prep['total_linhas']} | "
                            f"Válidas: {stats_prep['validos']} | "
                            f"Ignoradas (custo/qtd zero ou inválidas): {stats_prep['ignorados']} | "
                            f"Negativos convertidos: {stats_prep['negativos_convertidos']}"
                        )

    if dados_preparados is not None and not dados_preparados.empty:
        k1, k2, k3 = st.columns(3)
        with k1:
            styles.render_kpi_card("Itens Válidos", f"{len(dados_preparados)}", f"Origem: {origem_tag}")
        with k2:
            styles.render_kpi_card(
                "Valor Total Disponível",
                f"R$ {stats_prep['valor_total_disponivel']:,.2f}",
                "Soma física x custo unitário",
                accent=True,
                value_color="#34D399",
            )
        with k3:
            qtd_peso = int(dados_preparados["unidade"].apply(npe.eh_unidade_peso).sum())
            styles.render_kpi_card("Distribuição de Unidades", f"{qtd_peso} KG / {len(dados_preparados) - qtd_peso} UN", "KG usa 3 casas | UN usa inteiro")

        with st.expander("Pré-visualizar itens prontos para emissão", expanded=False):
            df_prev = dados_preparados.copy()
            df_prev["quantidade_disponivel"] = df_prev["quantidade_disponivel"].astype(float)
            df_prev["custo"] = df_prev["custo"].astype(float)
            df_prev["valor_disponivel"] = df_prev["valor_disponivel"].astype(float)
            st.dataframe(
                df_prev.head(200),
                width="stretch",
                hide_index=True,
                alt="Pré-visualização dos itens válidos para nota de perda",
            )

        with st.container(border=True):
            st.markdown("###### Parâmetros de Geração")
            p1, p2, p3, p4, p5 = st.columns([2, 2, 2, 2, 3], vertical_alignment="bottom")
            with p1:
                modo_raw = st.segmented_control(
                    "Modo de emissão:",
                    options=["Fracionado", "Arquivo Único"],
                    default=st.session_state.get("np_modo_sel", "Fracionado"),
                    key="np_modo_ctl",
                    width="stretch",
                )
                modo_sel = modo_raw or "Fracionado"
                st.session_state["np_modo_sel"] = modo_sel
            with p2:
                valor_nota = st.number_input(
                    "Valor Alvo / Nota (R$):",
                    min_value=1.0,
                    value=1000.0,
                    step=100.0,
                    format="%.2f",
                    disabled=(modo_sel == "Arquivo Único"),
                    key="np_valor_alvo",
                )
            with p3:
                tolerancia_pct = st.slider(
                    "Tolerância (%):",
                    min_value=0,
                    max_value=30,
                    value=20,
                    format="%d%%",
                    disabled=(modo_sel == "Arquivo Único"),
                    key="np_tolerancia",
                )
            with p4:
                max_itens = st.number_input(
                    "Máx. Itens / Nota (0=livre):",
                    min_value=0,
                    value=0,
                    step=10,
                    disabled=(modo_sel == "Arquivo Único"),
                    key="np_max_itens",
                )
            with p5:
                titulo_lote = st.text_input(
                    "Título do Lote (Histórico):",
                    value=f"Perda {origem_tag} {reng.agora_br().strftime('%d/%m %H:%M')}",
                    key="np_titulo_lote",
                )

            if st.button("Processar e Gerar Arquivos", type="primary", icon=":material/receipt:", width="stretch", key="btn_proc_np"):
                try:
                    if modo_sel == "Arquivo Único":
                        notas_geradas = npe.gerar_nota_unica(dados_preparados)
                        alvo_calc = float(stats_prep["valor_total_disponivel"]) or 1.0
                    else:
                        notas_geradas = npe.fracionar_notas_perda(
                            dados_preparados,
                            valor_nota=valor_nota,
                            max_itens_por_nota=int(max_itens) if max_itens > 0 else None,
                        )
                        alvo_calc = float(valor_nota)

                    st.session_state["np_resultado"] = {
                        "notas": notas_geradas,
                        "alvo": alvo_calc,
                        "tolerancia_pct": float(tolerancia_pct),
                        "origem": origem_tag,
                        "titulo": titulo_lote.strip(),
                        "modo": modo_sel,
                    }
                    st.toast(f"{len(notas_geradas)} arquivo(s) gerado(s) com sucesso!", icon=":material/receipt:")
                except ValueError as err:
                    st.error(str(err))

        res_np = st.session_state.get("np_resultado")
        if res_np and res_np.get("notas"):
            notas = res_np["notas"]
            alvo = res_np["alvo"]
            tol_pct = res_np["tolerancia_pct"]
            resumo_df = npe.gerar_resumo_notas(notas, alvo, tol_pct)
            fora_tol = int((~resumo_df["Dentro da tolerância"]).sum())
            val_tot_lote = float(resumo_df["Valor"].sum())

            r1, r2, r3 = st.columns(3)
            with r1:
                styles.render_kpi_card("Arquivos Gerados", f"{len(notas)}", f"Modo: {res_np['modo']}")
            with r2:
                styles.render_kpi_card("Valor Total Processado", f"R$ {val_tot_lote:,.2f}", "Conferido em aritmética Decimal", accent=True, value_color="#34D399")
            with r3:
                styles.render_kpi_card(
                    "Fora da Tolerância",
                    f"{fora_tol}",
                    "Normalmente apenas a última nota (saldo)" if fora_tol > 0 else "100% dentro da tolerância",
                    value_color="#FBBF24" if fora_tol > 0 else "#34D399",
                )

            st.dataframe(
                resumo_df,
                width="stretch",
                hide_index=True,
                column_config={
                    "Valor": st.column_config.NumberColumn("Valor (R$)", format="R$ %.2f"),
                    "Diferença (%)": st.column_config.NumberColumn("Diferença (%)", format="%.2f%%"),
                },
                alt="Resumo dos arquivos de nota de perda gerados",
            )

            with st.expander("Inspecionar conteúdo (.txt) de um arquivo gerado", expanded=False):
                opcoes_arq = resumo_df["Arquivo"].tolist()
                sel_arq_idx = st.selectbox(
                    "Selecione o arquivo para conferência:",
                    options=list(range(len(opcoes_arq))),
                    format_func=lambda i: opcoes_arq[i],
                    key="np_inspecionar_idx",
                )
                txt_preview = npe.gerar_txt_nota(notas[sel_arq_idx]).decode("utf-8")
                st.code("\n".join(txt_preview.splitlines()[:80]), language="text")

            c_dl1, c_dl2, c_save_h = st.columns(3)
            with c_dl1:
                if len(notas) == 1:
                    st.download_button(
                        "Baixar Nota_Perca_001.txt",
                        data=npe.gerar_txt_nota(notas[0]),
                        file_name="Nota_Perca_001.txt",
                        mime="text/plain",
                        type="primary",
                        icon=":material/download:",
                        width="stretch",
                        key="dl_np_txt_unico",
                    )
                else:
                    zip_bytes = npe.gerar_zip_notas_perda(notas, alvo, tol_pct, incluir_conferencia_xlsx=True)
                    st.download_button(
                        "Baixar Pacote Completo (.zip)",
                        data=zip_bytes,
                        file_name="Notas_Perda.zip",
                        mime="application/zip",
                        type="primary",
                        icon=":material/download:",
                        width="stretch",
                        key="dl_np_zip",
                    )
            with c_dl2:
                if len(notas) > 1:
                    st.download_button(
                        "Baixar Somente Conferência (.csv)",
                        data=resumo_df.to_csv(index=False, sep=";").encode("utf-8"),
                        file_name="Resumo_Notas_Perda.csv",
                        mime="text/csv",
                        icon=":material/download:",
                        width="stretch",
                        key="dl_np_csv",
                    )
            with c_save_h:
                if st.button(
                    "Arquivar Lote no Histórico",
                    icon=":material/archive:",
                    width="stretch",
                    key="btn_arquivar_np_hist",
                ):
                    payload_ser = npe.serializar_notas_para_historico(notas)
                    qtd_itens_tot = sum(len(n) for n in notas)
                    ok_h, msg_h = data_manager.salvar_lote_nota_perda(
                        titulo=res_np["titulo"] or "Lote de Perda",
                        origem=res_np["origem"],
                        operador=operador,
                        qtd_arquivos=len(notas),
                        qtd_itens=qtd_itens_tot,
                        valor_total=val_tot_lote,
                        valor_alvo=alvo,
                        tolerancia_pct=tol_pct,
                        resumo=resumo_df.to_dict(orient="records"),
                        payload=payload_ser,
                    )
                    if ok_h:
                        st.toast(msg_h, icon=":material/archive:")
                        st.success(msg_h)
                    else:
                        st.error(msg_h)

# ------------------------------------------------------------------------------
# ABA 2: CONVERSOR RÁPIDO 2 COLUNAS -> .TXT
# ------------------------------------------------------------------------------
with tab_2col:
    st.markdown("##### Conversor Rápido (Planilha 2 Colunas sem cabeçalho -> `CODIGO;QUANTIDADE`)")
    st.caption("Ideal para planilhas diretas como `Nota_Perca.xlsx`: Coluna A = Código (incluindo EAN-13/14), Coluna B = Quantidade.")

    up_2col = st.file_uploader(
        "Selecione a planilha de 2 colunas (.xlsx ou .xls):",
        type=["xlsx", "xls"],
        key="np_up_2col",
    )
    if up_2col is not None:
        try:
            txt_bytes, df_prev_2c = npe.converter_planilha_duas_colunas(up_2col.getvalue(), filename=up_2col.name)
            st.success(f"{len(df_prev_2c)} linha(s) convertida(s) com validação Decimal!")
            st.dataframe(
                df_prev_2c.head(100),
                width="stretch",
                hide_index=True,
                alt="Pré-visualização da conversão 2 colunas",
            )
            st.download_button(
                "Baixar Nota_Perca.txt",
                data=txt_bytes,
                file_name="Nota_Perca.txt",
                mime="text/plain",
                type="primary",
                icon=":material/download:",
                width="stretch",
                key="dl_2col_txt",
            )
        except ValueError as err:
            st.error(str(err))

# ------------------------------------------------------------------------------
# ABA 3: UNIFICADOR DE CONTAGENS (.XLS / .XLSX)
# ------------------------------------------------------------------------------
with tab_unif:
    st.markdown("##### Unificador de Planilhas de Contagem de Inventário")
    st.caption("Envie múltiplos arquivos `.xls` ou `.xlsx` de contagem para concatená-los em uma única planilha Excel padronizada.")

    ups_contagem = st.file_uploader(
        "Selecione os arquivos de contagem (.xls / .xlsx):",
        type=["xls", "xlsx"],
        accept_multiple_files=True,
        key="np_up_unif",
    )
    incluir_orig = st.checkbox("Adicionar coluna `Arquivo_Origem` identificando cada contagem", value=True, key="np_chk_origem")

    if ups_contagem:
        if st.button("Unificar Planilhas", type="primary", icon=":material/merge:", width="stretch", key="btn_unif_exec"):
            try:
                lista_arqs = [(f.name, f.getvalue()) for f in ups_contagem]
                df_unif, rel_unif, xlsx_unif = npe.unificar_planilhas_contagem(lista_arqs, incluir_origem=incluir_orig)
                st.session_state["np_unif_res"] = {
                    "df_preview": df_unif.head(200),
                    "total_linhas": len(df_unif),
                    "relatorio": pd.DataFrame(rel_unif),
                    "xlsx_bytes": xlsx_unif,
                }
            except ValueError as err:
                st.error(str(err))

    res_unif = st.session_state.get("np_unif_res")
    if res_unif:
        st.success(f"Consolidação pronta: {res_unif['total_linhas']} linha(s) unificadas!")
        c_u1, c_u2 = st.columns([4, 6])
        with c_u1:
            st.dataframe(res_unif["relatorio"], width="stretch", hide_index=True, alt="Status por arquivo de contagem")
        with c_u2:
            st.dataframe(res_unif["df_preview"], width="stretch", hide_index=True, alt="Pré-visualização da contagem unificada")
        st.download_button(
            "Baixar Contagem_Unificada.xlsx",
            data=res_unif["xlsx_bytes"],
            file_name=f"Contagem_Unificada_{reng.agora_br().strftime('%Y-%m-%d')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
            icon=":material/download:",
            width="stretch",
            key="dl_unif_xlsx",
        )
