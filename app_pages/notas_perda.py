"""Página 6: Inventário & Notas de Perda (Fracionador, Conversor 2 Colunas e Unificador)."""

from __future__ import annotations

import importlib
import json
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
    # Flags one-shot pós-exclusão processadas antes de qualquer widget ser instanciado
    if st.session_state.pop("np_reset_filtro_ctl", False):
        st.session_state.pop("np_filtro_ctl", None)
    if st.session_state.pop("np_reset_retomar_sel", False):
        st.session_state.pop("np_sel_retomar_lote", None)
    focar_upload_excel = bool(st.session_state.pop("np_focar_upload_excel", False))

    def _eh_lote_planilha(origem: str) -> bool:
        norm = str(origem or "").strip().lower()
        return norm in ("planilha", "excel", "upload") or ("planilha" in norm) or ("excel" in norm)

    def _abrir_dialogo_exclusao_excel(
        *,
        lote_id: int | None,
        titulo: str,
        origem: str,
        qtd_arquivos: int,
        qtd_itens: int,
        valor_total: float,
        feitos_qtd: int,
        valor_ja_lancado: float,
        key_suffix: str,
    ) -> None:
        resumo_prog_txt = f"{feitos_qtd}/{qtd_arquivos}"

        def _confirmar(motivo: str, obs: str) -> None:
            ok_ex, msg_ex = data_manager.excluir_lote_nota_perda_com_historico(
                lote_id=lote_id,
                titulo=titulo,
                origem=origem,
                operador=operador,
                motivo=motivo,
                observacao=obs,
                qtd_arquivos=qtd_arquivos,
                qtd_itens=qtd_itens,
                valor_total=valor_total,
                notas_concluidas=resumo_prog_txt,
                valor_ja_lancado=valor_ja_lancado,
            )
            if ok_ex:
                st.session_state["np_reset_retomar_sel"] = True
                res_atual = st.session_state.get("np_resultado")
                mesmo_ativo = False
                if isinstance(res_atual, dict):
                    if lote_id is None and res_atual.get("lote_id") is None:
                        mesmo_ativo = True
                    elif lote_id is not None and res_atual.get("lote_id") is not None:
                        mesmo_ativo = int(res_atual["lote_id"]) == int(lote_id)
                if mesmo_ativo or lote_id is None:
                    st.session_state.pop("np_resultado", None)
                    st.session_state.pop("np_filtro_tag", None)
                    st.session_state["np_reset_filtro_ctl"] = True
                    st.session_state["np_ocultar_autoload"] = True
                    st.session_state["np_focar_upload_excel"] = True
                    st.session_state["np_upload_ver"] = int(st.session_state.get("np_upload_ver", 0)) + 1
                st.toast(msg_ex, icon=":material/delete:")
            else:
                st.error(msg_ex)

        dialogs.dialog_excluir_lote_perda_excel(
            titulo_lote=titulo,
            origem=origem,
            resumo_progresso=resumo_prog_txt,
            valor_total=valor_total,
            valor_ja_lancado=valor_ja_lancado,
            on_confirmar=_confirmar,
            key_suffix=key_suffix,
        )

    def _carregar_lote_em_sessao(lote_dict: dict) -> bool:
        try:
            payload_np = json.loads(lote_dict["payload_json"]) if isinstance(lote_dict["payload_json"], str) else (lote_dict["payload_json"] or {})
        except Exception:
            payload_np = {}
        try:
            resumo_np = json.loads(lote_dict["resumo_json"]) if isinstance(lote_dict["resumo_json"], str) else (lote_dict["resumo_json"] or [])
        except Exception:
            resumo_np = []
        notas_rec = npe.reconstruir_notas_do_historico(payload_np)
        if not notas_rec:
            return False
        s_map = npe.extrair_status_notas_do_historico(payload_np, resumo_np)
        filtro_salvo = npe.extrair_filtro_checklist_do_historico(payload_np)
        for idx_n in range(1, len(notas_rec) + 1):
            nome_n = f"Nota_Perca_{idx_n:03d}.txt"
            s_map.setdefault(nome_n, {"feito": False, "concluido_em": "", "obs": ""})
        st.session_state["np_resultado"] = {
            "notas": notas_rec,
            "alvo": float(lote_dict.get("valor_alvo", 1000.0) or 1000.0),
            "tolerancia_pct": float(lote_dict.get("tolerancia_pct", 20.0) or 20.0),
            "origem": str(lote_dict.get("origem", "Histórico") or "Histórico"),
            "titulo": str(lote_dict.get("titulo", "Lote de Perda") or "Lote de Perda"),
            "modo": "Arquivo Único" if len(notas_rec) == 1 else "Fracionado",
            "status_map": s_map,
            "filtro_tag": filtro_salvo,
            "lote_id": int(lote_dict["id"]),
        }
        st.session_state["np_filtro_tag"] = filtro_salvo
        st.session_state["np_filtro_ctl"] = filtro_salvo
        st.session_state["np_ocultar_autoload"] = False
        return True

    def _persistir_checklist_lote(res_obj: dict) -> tuple[bool, str]:
        notas_l = res_obj["notas"]
        alvo_l = float(res_obj["alvo"])
        tol_l = float(res_obj["tolerancia_pct"])
        s_map_l = res_obj.setdefault("status_map", {})
        filtro_l = str(res_obj.get("filtro_tag", "todas") or "todas")
        resumo_atual_df = npe.gerar_resumo_notas(notas_l, alvo_l, tol_l, status_map=s_map_l)
        payload_ser = npe.serializar_notas_para_historico(notas_l, status_map=s_map_l, filtro_checklist=filtro_l)
        ok_s, msg_s, novo_id = data_manager.salvar_ou_atualizar_lote_nota_perda(
            titulo=res_obj.get("titulo") or "Lote de Perda",
            origem=res_obj.get("origem") or "Planilha",
            operador=operador,
            qtd_arquivos=len(notas_l),
            qtd_itens=sum(len(n) for n in notas_l),
            valor_total=float(resumo_atual_df["Valor"].sum()),
            valor_alvo=alvo_l,
            tolerancia_pct=tol_l,
            resumo=resumo_atual_df.to_dict(orient="records"),
            payload=payload_ser,
            lote_id=res_obj.get("lote_id"),
        )
        if ok_s and novo_id is not None:
            res_obj["lote_id"] = int(novo_id)
        return ok_s, msg_s

    veio_caixaria = bool(st.session_state.pop("np_importar_caixaria", False))
    veio_pa = bool(st.session_state.pop("np_importar_reconciliacao_pa", False))

    # Abertura direta vinda da página Histórico & Analytics
    abrir_lote_id = st.session_state.pop("np_abrir_lote_id", None)
    if abrir_lote_id is not None:
        lote_alvo_open = data_manager.obter_lote_nota_perda(int(abrir_lote_id))
        if lote_alvo_open and _carregar_lote_em_sessao(lote_alvo_open):
            st.toast(f"Lote #{abrir_lote_id} carregado no checklist!", icon=":material/checklist:")

    # Barra de retomada de lotes já salvos / em andamento no banco
    df_hist_np_top = data_manager.listar_historico_notas_perda()
    if not df_hist_np_top.empty:
        opcoes_retomar: dict[str, int] = {}
        meta_retomar: dict[int, dict] = {}
        primeiro_pendente_lbl: str | None = None
        primeiro_pendente_id: int | None = None
        for _, r_h in df_hist_np_top.iterrows():
            try:
                res_j = json.loads(r_h["resumo_json"]) if isinstance(r_h["resumo_json"], str) else (r_h["resumo_json"] or [])
            except Exception:
                res_j = []
            try:
                pay_j = json.loads(r_h["payload_json"]) if isinstance(r_h["payload_json"], str) else (r_h["payload_json"] or {})
            except Exception:
                pay_j = {}
            s_m_h = npe.extrair_status_notas_do_historico(pay_j, res_j)
            prog_h = npe.calcular_progresso_lote_perda(res_j, status_map=s_m_h)
            tag_h = (
                f"[CONCLUÍDO {prog_h['feitos_qtd']}/{prog_h['total_arquivos']}]"
                if prog_h["concluido_total"]
                else f"[PENDENTE {prog_h['feitos_qtd']}/{prog_h['total_arquivos']} • Falta R$ {prog_h['valor_pendente']:,.2f}]"
            )
            origem_r = str(r_h.get("origem", "Planilha") or "Planilha")
            lid_r = int(r_h["id"])
            lbl_h = f"#{lid_r} [{origem_r}] {tag_h} — {r_h['titulo']} ({str(r_h['data_registro'])[:10]})"
            opcoes_retomar[lbl_h] = lid_r
            meta_retomar[lid_r] = {
                "id": lid_r,
                "titulo": str(r_h.get("titulo", "Lote de Perda") or "Lote de Perda"),
                "origem": origem_r,
                "qtd_arquivos": int(prog_h["total_arquivos"]),
                "qtd_itens": int(r_h.get("qtd_itens", 0) or 0),
                "valor_total": float(prog_h["valor_total"]),
                "feitos_qtd": int(prog_h["feitos_qtd"]),
                "valor_ja_lancado": float(prog_h["valor_feito"]),
            }
            if not prog_h["concluido_total"] and primeiro_pendente_lbl is None:
                primeiro_pendente_lbl = lbl_h
                primeiro_pendente_id = lid_r

        # Auto-restauração ao reabrir a página após fechar o navegador (mantendo marcações e filtro!)
        if (
            "np_resultado" not in st.session_state
            and not veio_caixaria
            and not veio_pa
            and not st.session_state.get("np_ocultar_autoload", False)
        ):
            id_auto = primeiro_pendente_id if primeiro_pendente_id is not None else int(df_hist_np_top.iloc[0]["id"])
            lote_auto = data_manager.obter_lote_nota_perda(id_auto)
            if lote_auto:
                _carregar_lote_em_sessao(lote_auto)

        with st.expander(
            f"Retomar Lote Salvo / Em Andamento ({len(opcoes_retomar)} no histórico)",
            expanded=(primeiro_pendente_lbl is not None and "np_resultado" not in st.session_state),
        ):
            chaves_ret = list(opcoes_retomar.keys())
            idx_ret_def = chaves_ret.index(primeiro_pendente_lbl) if primeiro_pendente_lbl in chaves_ret else 0
            cr_sel, cr_btn, cr_del = st.columns([6, 2, 2], vertical_alignment="bottom")
            with cr_sel:
                sel_ret_lbl = st.selectbox(
                    "Selecione um lote salvo para continuar marcando as notas lançadas:",
                    options=chaves_ret,
                    index=idx_ret_def,
                    key="np_sel_retomar_lote",
                )
            meta_sel = meta_retomar[opcoes_retomar[sel_ret_lbl]]
            with cr_btn:
                if st.button("Carregar Checklist", type="primary", icon=":material/checklist:", width="stretch", key="btn_np_retomar_lote"):
                    lote_sel = data_manager.obter_lote_nota_perda(opcoes_retomar[sel_ret_lbl])
                    if lote_sel and _carregar_lote_em_sessao(lote_sel):
                        st.toast("Checklist do lote carregado!", icon=":material/checklist:")
                        st.rerun()
                    else:
                        st.warning("Não foi possível reconstruir as notas deste lote.")
            with cr_del:
                eh_excel_ret = _eh_lote_planilha(meta_sel["origem"])
                if st.button(
                    "Excluir Lote (Excel)",
                    icon=":material/delete:",
                    width="stretch",
                    key="btn_np_excluir_retomar",
                    disabled=not eh_excel_ret,
                    help=(
                        "Exclui este lote importado via Excel e registra no Histórico de Exclusões."
                        if eh_excel_ret
                        else "Disponível apenas para lotes criados via arquivo Excel/Planilha."
                    ),
                ):
                    _abrir_dialogo_exclusao_excel(
                        lote_id=meta_sel["id"],
                        titulo=meta_sel["titulo"],
                        origem=meta_sel["origem"],
                        qtd_arquivos=meta_sel["qtd_arquivos"],
                        qtd_itens=meta_sel["qtd_itens"],
                        valor_total=meta_sel["valor_total"],
                        feitos_qtd=meta_sel["feitos_qtd"],
                        valor_ja_lancado=meta_sel["valor_ja_lancado"],
                        key_suffix=f"ret_{meta_sel['id']}",
                    )

    tem_payload_pa = bool(st.session_state.get("np_reconciliacao_pa_payload"))
    tem_lote_ativo_tela = bool(st.session_state.get("np_resultado", {}).get("notas"))
    expandir_gerador = (not tem_lote_ativo_tela) or veio_caixaria or veio_pa or focar_upload_excel

    with st.expander(
        "Gerar Novo Lote de Perdas (Upload de Planilha / Caixaria / Ponta de Agulha)",
        expanded=expandir_gerador,
    ):
        opcoes_origem = [
            "Upload de Planilha (.xlsx / .xls)",
            "Importar Perdas da Caixaria (1 clique)",
            "Importar Quebra Residual — Ponta de Agulha (1 clique)",
        ]
        if focar_upload_excel:
            default_origem = "Upload de Planilha (.xlsx / .xls)"
            st.session_state["np_origem_ctl"] = default_origem
        elif veio_pa:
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
                key=f"np_upload_bruto_{int(st.session_state.get('np_upload_ver', 0))}",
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

            with st.container(border=True):
                st.markdown("###### Pré-visualização rápida (primeiros 100 itens)")
                df_prev = dados_preparados.copy()
                df_prev["quantidade_disponivel"] = df_prev["quantidade_disponivel"].astype(float)
                df_prev["custo"] = df_prev["custo"].astype(float)
                df_prev["valor_disponivel"] = df_prev["valor_disponivel"].astype(float)
                st.dataframe(
                    df_prev.head(100),
                    width="stretch",
                    hide_index=True,
                    height=220,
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

                        status_inicial = {
                            f"Nota_Perca_{i:03d}.txt": {"feito": False, "concluido_em": "", "obs": ""}
                            for i in range(1, len(notas_geradas) + 1)
                        }
                        novo_res = {
                            "notas": notas_geradas,
                            "alvo": alvo_calc,
                            "tolerancia_pct": float(tolerancia_pct),
                            "origem": origem_tag,
                            "titulo": titulo_lote.strip(),
                            "modo": modo_sel,
                            "status_map": status_inicial,
                            "filtro_tag": "todas",
                            "lote_id": None,
                        }
                        _persistir_checklist_lote(novo_res)
                        st.session_state["np_resultado"] = novo_res
                        st.session_state["np_filtro_tag"] = "todas"
                        st.session_state["np_filtro_ctl"] = "todas"
                        st.session_state["np_ocultar_autoload"] = False
                        st.toast(f"{len(notas_geradas)} arquivo(s) gerado(s) e salvo(s) no checklist!", icon=":material/receipt:")
                        st.rerun()
                    except ValueError as err:
                        st.error(str(err))

    # --------------------------------------------------------------------------
    # CHECKLIST PERSISTENTE & EXECUÇÃO DO LOTE FRACIONADO (FORA DO UPLOAD!)
    # --------------------------------------------------------------------------
    res_np = st.session_state.get("np_resultado")
    if res_np and res_np.get("notas"):
        notas = res_np["notas"]
        alvo = float(res_np["alvo"])
        tol_pct = float(res_np["tolerancia_pct"])
        status_map = res_np.setdefault("status_map", {})
        for idx_i in range(1, len(notas) + 1):
            status_map.setdefault(f"Nota_Perca_{idx_i:03d}.txt", {"feito": False, "concluido_em": "", "obs": ""})

        resumo_df = npe.gerar_resumo_notas(notas, alvo, tol_pct, status_map=status_map)
        prog = npe.calcular_progresso_lote_perda(resumo_df, status_map=status_map)
        fora_tol = int((~resumo_df["Dentro da tolerância"]).sum())
        val_tot_lote = float(prog["valor_total"])

        st.divider()
        lote_id_atual = res_np.get("lote_id")
        badge_sync = (
            f"Lote salvo `#{lote_id_atual}` — checklist e filtro salvos automaticamente no banco"
            if lote_id_atual is not None
            else "Rascunho atual — ao marcar qualquer nota ou alterar o filtro o lote é salvo automaticamente"
        )
        eh_lote_excel_ativo = _eh_lote_planilha(res_np.get("origem", ""))
        if eh_lote_excel_ativo:
            c_chk_h, c_chk_del, c_chk_close = st.columns([6, 2, 2], vertical_alignment="center")
        else:
            c_chk_h, c_chk_close = st.columns([8, 2], vertical_alignment="center")
            c_chk_del = None
        with c_chk_h:
            st.markdown(f"##### Checklist de Lançamento no ERP — **{res_np.get('titulo') or 'Lote de Perda'}**")
            st.caption(f"Origem: `{res_np.get('origem', '-')}` • Modo: `{res_np.get('modo', 'Fracionado')}` • {badge_sync}")
        if c_chk_del is not None:
            with c_chk_del:
                if st.button(
                    "Excluir Lote (Excel)",
                    icon=":material/delete:",
                    width="stretch",
                    key="btn_np_excluir_lote_ativo",
                    help="Exclui este lote gerado via Excel para corrigir o arquivo e registra a ação no Histórico de Exclusões.",
                ):
                    _abrir_dialogo_exclusao_excel(
                        lote_id=lote_id_atual,
                        titulo=str(res_np.get("titulo") or "Lote de Perda"),
                        origem=str(res_np.get("origem") or "Planilha"),
                        qtd_arquivos=len(notas),
                        qtd_itens=sum(len(n) for n in notas),
                        valor_total=val_tot_lote,
                        feitos_qtd=int(prog["feitos_qtd"]),
                        valor_ja_lancado=float(prog["valor_feito"]),
                        key_suffix=f"ativo_{lote_id_atual or 'draft'}",
                    )
        with c_chk_close:
            if st.button("Ocultar da Tela", icon=":material/close:", width="stretch", key="btn_np_fechar_tela"):
                st.session_state.pop("np_resultado", None)
                st.session_state["np_ocultar_autoload"] = True
                st.rerun()

        st.progress(
            prog["progresso_pct"],
            text=(
                f"Progresso de emissão: {prog['feitos_qtd']} de {prog['total_arquivos']} nota(s) concluída(s) "
                f"({prog['progresso_pct']*100:.1f}%) — Pendente: R$ {prog['valor_pendente']:,.2f}"
            ),
        )

        r1, r2, r3, r4 = st.columns(4)
        with r1:
            styles.render_kpi_card(
                "Notas Concluídas",
                f"{prog['feitos_qtd']} / {prog['total_arquivos']}",
                f"{prog['pendentes_qtd']} pendente(s) • Modo: {res_np['modo']}",
                accent=prog["concluido_total"],
                value_color="#34D399" if prog["concluido_total"] else "#38BDF8",
            )
        with r2:
            styles.render_kpi_card(
                "Valor Já Lançado",
                f"R$ {prog['valor_feito']:,.2f}",
                f"{prog['progresso_pct']*100:.1f}% de R$ {val_tot_lote:,.2f}",
                accent=True,
                value_color="#34D399",
            )
        with r3:
            styles.render_kpi_card(
                "Saldo Pendente no ERP",
                f"R$ {prog['valor_pendente']:,.2f}",
                "Falta importar no ERP" if prog["pendentes_qtd"] > 0 else "Lote 100% lançado!",
                value_color="#FBBF24" if prog["pendentes_qtd"] > 0 else "#34D399",
            )
        with r4:
            styles.render_kpi_card(
                "Fora da Tolerância",
                f"{fora_tol}",
                "Normalmente apenas a última nota (saldo)" if fora_tol > 0 else "100% dentro da tolerância",
                value_color="#FBBF24" if fora_tol > 0 else "#34D399",
            )

        st.markdown("<div style='height: 6px;'></div>", unsafe_allow_html=True)

        # Filtro de visualização (opções fixas + format_func p/ nunca perder seleção) + Ações em massa
        c_fil, c_all, c_none = st.columns([6, 2, 2], vertical_alignment="bottom")
        with c_fil:
            filtro_salvo_lote = str(res_np.get("filtro_tag", "todas") or "todas")
            if filtro_salvo_lote not in ("todas", "pendentes", "concluidas"):
                filtro_salvo_lote = "todas"
            if st.session_state.get("np_filtro_ctl") not in ("todas", "pendentes", "concluidas"):
                st.session_state["np_filtro_ctl"] = filtro_salvo_lote

            labels_fil = {
                "todas": f"Todas ({prog['total_arquivos']})",
                "pendentes": f"Pendentes ({prog['pendentes_qtd']})",
                "concluidas": f"Concluídas ({prog['feitos_qtd']})",
            }
            fil_raw = st.segmented_control(
                "Filtrar notas do checklist:",
                options=["todas", "pendentes", "concluidas"],
                format_func=lambda tag: labels_fil[tag],
                key="np_filtro_ctl",
                width="stretch",
            )
            filtro_tag = fil_raw if fil_raw in ("todas", "pendentes", "concluidas") else filtro_salvo_lote
            st.session_state["np_filtro_tag"] = filtro_tag
            if filtro_tag != filtro_salvo_lote:
                res_np["filtro_tag"] = filtro_tag
                _persistir_checklist_lote(res_np)

        with c_all:
            if st.button("Marcar Todas", icon=":material/done_all:", width="stretch", key="btn_np_mark_all", disabled=prog["concluido_total"]):
                carimbo = f"{reng.agora_br().strftime('%d/%m %H:%M')} ({operador})"
                for arq_k in list(status_map.keys()):
                    if not status_map[arq_k].get("feito"):
                        status_map[arq_k]["feito"] = True
                        status_map[arq_k]["concluido_em"] = carimbo
                _persistir_checklist_lote(res_np)
                st.toast("Todas as notas marcadas como feitas!", icon=":material/done_all:")
                st.rerun()

        with c_none:
            if st.button("Desmarcar Todas", icon=":material/remove_done:", width="stretch", key="btn_np_unmark_all", disabled=(prog["feitos_qtd"] == 0)):
                for arq_k in list(status_map.keys()):
                    status_map[arq_k]["feito"] = False
                    status_map[arq_k]["concluido_em"] = ""
                _persistir_checklist_lote(res_np)
                st.toast("Marcações redefinidas para pendente.", icon=":material/remove_done:")
                st.rerun()

        if filtro_tag == "pendentes":
            df_check_view = resumo_df[~resumo_df["Feito"]].copy()
        elif filtro_tag == "concluidas":
            df_check_view = resumo_df[resumo_df["Feito"]].copy()
        else:
            df_check_view = resumo_df.copy()

        if df_check_view.empty:
            st.info(
                "Nenhuma nota neste filtro. Alterne para **Todas** acima para ver o lote completo.",
                title="Filtro sem registros",
            )
        else:
            edited_check = st.data_editor(
                df_check_view,
                key=f"np_check_ed_{lote_id_atual or 'draft'}_{filtro_tag}",
                width="stretch",
                hide_index=True,
                column_config={
                    "Feito": st.column_config.CheckboxColumn("Feito?", width="small", default=False),
                    "Arquivo": st.column_config.TextColumn("Arquivo (.txt)", disabled=True, width="medium"),
                    "Itens": st.column_config.NumberColumn("Itens", disabled=True, width="small"),
                    "Valor": st.column_config.NumberColumn("Valor (R$)", disabled=True, format="R$ %.2f"),
                    "Diferença (%)": st.column_config.NumberColumn("Diferença (%)", disabled=True, format="%.2f%%"),
                    "Dentro da tolerância": st.column_config.CheckboxColumn("Na Tolerância", disabled=True, width="small"),
                    "Concluído em": st.column_config.TextColumn("Concluído em", disabled=True, width="medium"),
                    "Observação": st.column_config.TextColumn("Nº ERP / Obs.", width="medium", help="Opcional: anote o nº da nota gerada no ERP"),
                },
                alt="Checklist interativo das notas de perda geradas para marcar o que já foi lançado no ERP",
            )

            houve_mudanca_check = False
            carimbo_agora = f"{reng.agora_br().strftime('%d/%m %H:%M')} ({operador})"
            for _, row_c in edited_check.iterrows():
                arq_nome = str(row_c["Arquivo"])
                novo_feito = bool(row_c.get("Feito", False))
                nova_obs = str(row_c.get("Observação", "") or "").strip()
                ant = status_map.get(arq_nome, {"feito": False, "concluido_em": "", "obs": ""})
                ant_feito = bool(ant.get("feito", False))
                ant_obs = str(ant.get("obs", "") or "").strip()

                if novo_feito != ant_feito or nova_obs != ant_obs:
                    houve_mudanca_check = True
                    novo_conc = ant.get("concluido_em", "")
                    if novo_feito and not ant_feito:
                        novo_conc = carimbo_agora
                    elif not novo_feito and ant_feito:
                        novo_conc = ""
                    status_map[arq_nome] = {
                        "feito": novo_feito,
                        "concluido_em": novo_conc,
                        "obs": nova_obs,
                    }

            if houve_mudanca_check:
                ok_p, msg_p = _persistir_checklist_lote(res_np)
                if ok_p:
                    st.toast(msg_p, icon=":material/save:")
                else:
                    st.warning(msg_p)
                st.rerun()

        with st.expander("Inspecionar ou baixar uma nota individual (.txt)", expanded=False):
            opcoes_arq = resumo_df["Arquivo"].tolist()

            def _fmt_arq_ind(i: int) -> str:
                nome_f = opcoes_arq[i]
                feito_f = bool(status_map.get(nome_f, {}).get("feito", False))
                val_f = float(resumo_df.iloc[i]["Valor"])
                tag_f = "[FEITO]" if feito_f else "[PENDENTE]"
                return f"{tag_f} {nome_f} — R$ {val_f:,.2f}"

            sel_arq_idx = st.selectbox(
                "Selecione o arquivo para conferência ou download avulso:",
                options=list(range(len(opcoes_arq))),
                format_func=_fmt_arq_ind,
                key="np_inspecionar_idx",
            )
            nome_sel_ind = opcoes_arq[sel_arq_idx]
            txt_bytes_ind = npe.gerar_txt_nota(notas[sel_arq_idx])
            esta_feito_ind = bool(status_map.get(nome_sel_ind, {}).get("feito", False))

            ci1, ci2 = st.columns(2)
            with ci1:
                st.download_button(
                    f"Baixar {nome_sel_ind}",
                    data=txt_bytes_ind,
                    file_name=nome_sel_ind,
                    mime="text/plain",
                    type="primary",
                    icon=":material/download:",
                    width="stretch",
                    key=f"dl_np_ind_{sel_arq_idx}",
                )
            with ci2:
                lbl_tog = "Reabrir como Pendente" if esta_feito_ind else "Marcar esta Nota como Feita"
                ico_tog = ":material/undo:" if esta_feito_ind else ":material/check_circle:"
                if st.button(lbl_tog, icon=ico_tog, width="stretch", key=f"btn_np_tog_ind_{sel_arq_idx}"):
                    novo_st_ind = not esta_feito_ind
                    status_map[nome_sel_ind] = {
                        "feito": novo_st_ind,
                        "concluido_em": f"{reng.agora_br().strftime('%d/%m %H:%M')} ({operador})" if novo_st_ind else "",
                        "obs": status_map.get(nome_sel_ind, {}).get("obs", ""),
                    }
                    _persistir_checklist_lote(res_np)
                    st.toast(f"{nome_sel_ind} {'marcada como feita' if novo_st_ind else 'reaberta como pendente'}!", icon=ico_tog)
                    st.rerun()

            txt_preview = txt_bytes_ind.decode("utf-8")
            st.code("\n".join(txt_preview.splitlines()[:80]), language="text")

        # Barra de downloads do pacote (Completo, Somente Pendentes, CSV e Salvar Lote)
        c_dl1, c_dl_pend, c_dl2, c_save_h = st.columns(4)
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
                zip_bytes = npe.gerar_zip_notas_perda(
                    notas,
                    alvo,
                    tol_pct,
                    incluir_conferencia_xlsx=True,
                    status_map=status_map,
                    somente_pendentes=False,
                )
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
        with c_dl_pend:
            pode_zip_pend = len(notas) > 1 and prog["pendentes_qtd"] > 0 and prog["feitos_qtd"] > 0
            if pode_zip_pend:
                zip_pend_bytes = npe.gerar_zip_notas_perda(
                    notas,
                    alvo,
                    tol_pct,
                    incluir_conferencia_xlsx=True,
                    status_map=status_map,
                    somente_pendentes=True,
                )
                st.download_button(
                    f"Baixar Só Pendentes ({prog['pendentes_qtd']}) (.zip)",
                    data=zip_pend_bytes,
                    file_name="Notas_Perda_Pendentes.zip",
                    mime="application/zip",
                    icon=":material/pending_actions:",
                    width="stretch",
                    key="dl_np_zip_pend",
                )
            else:
                st.button(
                    "Baixar Só Pendentes (.zip)",
                    icon=":material/pending_actions:",
                    width="stretch",
                    disabled=True,
                    key="dl_np_zip_pend_dis",
                    help="Disponível quando houver notas já marcadas como feitas e notas ainda pendentes.",
                )
        with c_dl2:
            st.download_button(
                "Baixar Conferência (.csv)",
                data=resumo_df.to_csv(index=False, sep=";").encode("utf-8-sig"),
                file_name="Resumo_Notas_Perda.csv",
                mime="text/csv",
                icon=":material/download:",
                width="stretch",
                key="dl_np_csv",
            )
        with c_save_h:
            lbl_btn_save = "Atualizar Lote Salvo" if lote_id_atual is not None else "Arquivar Lote no Histórico"
            if st.button(
                lbl_btn_save,
                icon=":material/archive:",
                width="stretch",
                key="btn_arquivar_np_hist",
            ):
                ok_h, msg_h = _persistir_checklist_lote(res_np)
                if ok_h:
                    st.toast(msg_h, icon=":material/archive:")
                    st.success(msg_h)
                    st.rerun()
                else:
                    st.error(msg_h)

    # --------------------------------------------------------------------------
    # HISTÓRICO DE EXCLUSÕES / ALTERAÇÕES DE LOTES (EXCEL)
    # --------------------------------------------------------------------------
    df_exc_np = data_manager.listar_historico_exclusoes_notas_perda()
    with st.expander(
        f"Histórico de Exclusões / Alterações de Lotes (Excel) ({len(df_exc_np)})",
        expanded=False,
    ):
        if df_exc_np.empty:
            st.caption("Nenhum lote importado via Excel foi excluído ou alterado até o momento.")
        else:
            df_exc_view = pd.DataFrame(
                {
                    "Data/Hora": df_exc_np["data_exclusao"].astype(str).str.slice(0, 16),
                    "Lote #": df_exc_np["lote_id_original"].apply(lambda v: f"#{int(v)}" if pd.notna(v) else "Rascunho"),
                    "Título": df_exc_np["titulo"].astype(str),
                    "Motivo": df_exc_np["motivo"].astype(str),
                    "Observação": df_exc_np["observacao"].fillna("").astype(str).replace("", "-"),
                    "Operador": df_exc_np["operador"].fillna("-").astype(str),
                    "Arquivos": df_exc_np["qtd_arquivos"].fillna(0).astype(int),
                    "Progresso Anterior": df_exc_np["notas_concluidas"].fillna("0/0").astype(str),
                    "Valor Total (R$)": df_exc_np["valor_total"].fillna(0.0).astype(float).round(2),
                    "Já Lançado (R$)": df_exc_np["valor_ja_lancado"].fillna(0.0).astype(float).round(2),
                }
            )
            st.dataframe(
                df_exc_view,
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
                data=df_exc_view.to_csv(index=False, sep=";").encode("utf-8-sig"),
                file_name="Historico_Exclusoes_Lotes_Perda.csv",
                mime="text/csv",
                icon=":material/download:",
                width="stretch",
                key="dl_np_hist_exclusoes_csv",
            )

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
