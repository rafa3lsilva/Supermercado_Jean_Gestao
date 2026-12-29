"""Modais nativos (@st.dialog) de confirmação, arquivamento de lote e deduplicação de NF."""

from __future__ import annotations

from typing import Any, Callable
import streamlit as st


def dialog_confirmar_acao(
    titulo: str,
    mensagem: str,
    label_confirmar: str,
    on_confirm: Callable[[], None],
    tipo_alerta: str = "warning",
) -> None:
    """Abre um modal de confirmação antes de executar uma ação destrutiva."""

    @st.dialog(titulo)
    def _modal() -> None:
        if tipo_alerta == "error":
            st.error(mensagem)
        elif tipo_alerta == "info":
            st.info(mensagem)
        else:
            st.warning(mensagem)

        c1, c2 = st.columns(2)
        with c1:
            if st.button("Cancelar", key=f"dlg_cancel_{titulo}", width="stretch"):
                st.rerun()
        with c2:
            if st.button(
                label_confirmar,
                key=f"dlg_ok_{titulo}",
                type="primary",
                width="stretch",
            ):
                on_confirm()
                st.rerun()

    _modal()


def dialog_arquivar_e_limpar_lote(
    chave_desossa: str,
    titulo_peca: str,
    notas_padrao: str,
    on_arquivar_e_limpar: Callable[[str, str], None],
    on_somente_limpar: Callable[[], None],
) -> None:
    """Permite arquivar o fechamento no histórico antes de limpar as pesagens do lote."""

    @st.dialog(f"Limpar lote — {titulo_peca}")
    def _modal() -> None:
        st.info(
            "Recomendamos arquivar o fechamento atual no Histórico antes de zerar as pesagens "
            "para preservar o comparativo de rendimento e custo."
        )
        titulo_in = st.text_input(
            "Título do fechamento no histórico:",
            value=f"Fechamento {titulo_peca}",
            key=f"dlg_hist_titulo_{chave_desossa}",
        )
        notas_in = st.text_input(
            "Notas fiscais associadas:",
            value=str(notas_padrao or ""),
            key=f"dlg_hist_notas_{chave_desossa}",
        )

        c1, c2, c3 = st.columns(3)
        with c1:
            if st.button(
                "Arquivar & Limpar",
                key=f"dlg_arq_limpar_{chave_desossa}",
                type="primary",
                icon=":material/archive:",
                width="stretch",
            ):
                on_arquivar_e_limpar(titulo_in.strip(), notas_in.strip())
                st.rerun()
        with c2:
            if st.button(
                "Só Limpar",
                key=f"dlg_so_limpar_{chave_desossa}",
                icon=":material/cleaning_services:",
                width="stretch",
            ):
                on_somente_limpar()
                st.rerun()
        with c3:
            if st.button("Cancelar", key=f"dlg_cancel_lote_{chave_desossa}", width="stretch"):
                st.rerun()

    _modal()


def dialog_enviar_nf_conflito(
    novos: list[dict[str, Any]],
    duplicados: list[dict[str, Any]],
    on_substituir: Callable[[], None],
    on_adicionar_todos: Callable[[], None],
) -> None:
    """Modal para evitar duplicidade ao exportar cortes/receitas para a Nota Fiscal."""

    @st.dialog("Itens já presentes na Nota Fiscal")
    def _modal() -> None:
        nomes_dup = ", ".join(f"{d['codigo']} - {d['descricao']}" for d in duplicados[:5])
        extra = f" e mais {len(duplicados) - 5} item(ns)" if len(duplicados) > 5 else ""
        st.warning(
            f"Foram encontrados **{len(duplicados)}** item(ns) com código já lançado na Nota Fiscal "
            f"({nomes_dup}{extra}) e **{len(novos)}** item(ns) novo(s)."
        )
        st.caption("Escolha como deseja prosseguir:")

        c1, c2, c3 = st.columns(3)
        with c1:
            if st.button(
                "Substituir existentes",
                key="dlg_nf_sub",
                type="primary",
                width="stretch",
            ):
                on_substituir()
                st.rerun()
        with c2:
            if st.button(
                "Adicionar como novos",
                key="dlg_nf_dup",
                width="stretch",
            ):
                on_adicionar_todos()
                st.rerun()
        with c3:
            if st.button("Cancelar", key="dlg_nf_cancel", width="stretch"):
                st.rerun()

    _modal()


def dialog_fechar_ciclo_pa(
    chave_pa: str,
    titulo_peca: str,
    notas_padrao: str,
    rec_info: dict[str, Any],
    modo_calibragem: str,
    on_confirmar: Callable[[str], None],
) -> None:
    """Confirma encerramento do ciclo de Ponta de Agulha, calibragem histórica e virada de câmara."""

    @st.dialog(f"Fechar ciclo — {titulo_peca}")
    def _modal() -> None:
        peso_proc = float(rec_info.get("peso_processado_kg", 0.0))
        saldo_cam = float(rec_info.get("saldo_camara_kg", 0.0))
        quebra_extra = float(rec_info.get("quebra_extra_kg", 0.0))
        ganho_rend = float(rec_info.get("ganho_rendimento_kg", 0.0))
        amostra_ok = bool(rec_info.get("amostra_valida_calibragem", False))

        st.info(
            f"Peso efetivamente processado na banca: **{peso_proc:,.3f} kg** | "
            f"Quebra extra: **{quebra_extra:,.3f} kg** | Ganho de rendimento: **{ganho_rend:,.3f} kg**.",
            title="Resumo do fechamento",
        )

        if saldo_cam > 0.005:
            st.warning(
                f"Existem **{saldo_cam:,.3f} kg** de caixas intactas na câmara fria. "
                "Esse saldo será transportado automaticamente para o próximo ciclo marcado como "
                "**Já Pré-Lançado no ERP** (sem gerar lançamento duplicado).",
                title="Virada automática de câmara",
            )

        if modo_calibragem == "auto":
            if amostra_ok:
                st.success(
                    "A média histórica ponderada desta guia será recalibrada automaticamente com os dados reais deste ciclo.",
                    title="Auto-calibragem ativa",
                )
            else:
                st.warning(
                    "Os apontamentos da banca ainda não atingiram o critério mínimo de amostra completa (≥ 50% de rendimento sem quebra negativa). "
                    "O fechamento será arquivado sem alterar a média histórica atual.",
                    title="Média histórica preservada",
                )
        else:
            st.caption("Modo de calibragem atual: **Manual (Fixo)** — os percentuais padrão não serão alterados.")

        titulo_in = st.text_input(
            "Título do fechamento no histórico:",
            value=f"Ciclo {titulo_peca} ({notas_padrao[:28]})" if notas_padrao else f"Ciclo {titulo_peca}",
            key=f"dlg_pa_titulo_{chave_pa}",
        )

        c1, c2 = st.columns(2)
        with c1:
            if st.button("Cancelar", key=f"dlg_pa_cancel_{chave_pa}", width="stretch"):
                st.rerun()
        with c2:
            if st.button(
                "Confirmar Fechamento",
                key=f"dlg_pa_ok_{chave_pa}",
                type="primary",
                icon=":material/check_circle:",
                width="stretch",
            ):
                on_confirmar(titulo_in.strip())
                st.rerun()

    _modal()


def dialog_excluir_lote_perda_excel(
    titulo_lote: str,
    origem: str,
    resumo_progresso: str,
    valor_total: float,
    valor_ja_lancado: float,
    on_confirmar: Callable[[str, str], None],
    key_suffix: str = "ativo",
) -> None:
    """Confirma exclusão de lote criado via Excel registrando motivo no Histórico de Exclusões."""

    @st.dialog("Excluir lote de perda (Excel)")
    def _modal() -> None:
        st.error(
            f"Deseja excluir o lote **{titulo_lote}**?\n\n"
            f"- **Origem:** `{origem}`\n"
            f"- **Valor Total:** `R$ {valor_total:,.2f}`\n"
            f"- **Progresso:** `{resumo_progresso}`"
        )
        if valor_ja_lancado > 0:
            st.warning(
                f"Atenção: já existem notas marcadas como lançadas no ERP "
                f"totalizando **R$ {valor_ja_lancado:,.2f}**. O registro dessa exclusão "
                "ficará salvo no Histórico de Exclusões para auditoria.",
                title="Notas já marcadas como feitas",
            )

        motivo_sel = st.selectbox(
            "Motivo da exclusão / alteração:",
            options=[
                "Carregamento de arquivo Excel errado",
                "Alteração / correção na planilha Excel",
                "Mapeamento incorreto de colunas",
                "Parâmetros de fracionamento alterados",
                "Outro motivo",
            ],
            key=f"dlg_exc_np_motivo_{key_suffix}",
        )
        obs_in = st.text_input(
            "Observação (opcional):",
            placeholder="Ex.: Planilha corrigida sem itens duplicados",
            key=f"dlg_exc_np_obs_{key_suffix}",
        )

        c1, c2 = st.columns(2)
        with c1:
            if st.button("Cancelar", key=f"dlg_exc_np_cancel_{key_suffix}", width="stretch"):
                st.rerun()
        with c2:
            if st.button(
                "Sim, excluir lote",
                key=f"dlg_exc_np_ok_{key_suffix}",
                type="primary",
                icon=":material/delete:",
                width="stretch",
            ):
                on_confirmar(motivo_sel, obs_in.strip())
                st.rerun()

    _modal()
