"""Página 8: Backup Integral (JSON + Excel), Restauração Validada e Segurança (Exclusivo Admin)."""

from __future__ import annotations

import streamlit as st

import data_manager
import rendimento_engine as reng
from core import auth, styles

auth.require_admin()
operador = auth.current_operator()

styles.render_page_header(
    "SEGURANÇA DE DADOS & CREDENCIAIS",
    "Backup Integral & Segurança",
    "Exporte backups completos (Catálogo, Desossa, Caixaria, NF e Históricos), restaure com pré-visualização e gere hashes seguros de senha.",
)

col_bkp_down, col_bkp_up = st.columns(2, gap="large")

with col_bkp_down:
    with st.container(border=True):
        st.markdown("#### Exportar Backup Completo")
        st.caption(
            "O **Backup Integral (.json)** salva 100% do ecossistema (Catálogo com Custo Padrão, "
            "Estado Atual da Desossa/Caixaria/Receitas, Nota Fiscal e Históricos). "
            "O **Excel (.xlsx)** exporta Catálogo + Nota Fiscal para edição em planilha."
        )
        c_d1, c_d2 = st.columns(2)
        with c_d1:
            if st.button("Gerar Backup JSON Integral", type="primary", icon=":material/archive:", width="stretch", key="btn_gen_bkp_json"):
                hist_rend = reng.listar_historico()
                st.session_state["_bkp_json_bytes"] = data_manager.export_full_backup_json(
                    st.session_state.rend_state, hist_rend
                )
            if "_bkp_json_bytes" in st.session_state:
                st.download_button(
                    label="Baixar Backup_Integral.json",
                    data=st.session_state["_bkp_json_bytes"],
                    file_name="Backup_Integral_Supermercado_Jean.json",
                    mime="application/json",
                    type="primary",
                    icon=":material/download:",
                    width="stretch",
                    key="dl_bkp_json",
                )
        with c_d2:
            if st.button("Gerar Excel Catálogo + NF", icon=":material/table_view:", width="stretch", key="btn_gen_bkp_xlsx"):
                st.session_state["_bkp_xlsx_bytes"] = data_manager.export_all_to_excel()
            if "_bkp_xlsx_bytes" in st.session_state:
                st.download_button(
                    label="Baixar Catálogo_e_NF.xlsx",
                    data=st.session_state["_bkp_xlsx_bytes"],
                    file_name="Backup_Gerencial_Supermercado_Jean.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    icon=":material/download:",
                    width="stretch",
                    key="dl_bkp_xlsx",
                )

with col_bkp_up:
    with st.container(border=True):
        st.markdown("#### Importar / Restaurar com Pré-Visualização")
        st.caption("Carregue um **Backup Integral (.json)** ou uma planilha **Catálogo (.xlsx)** para validar antes de aplicar.")
        arquivo_up = st.file_uploader("Selecione o arquivo (.json ou .xlsx):", type=["json", "xlsx"], key="bkp_uploader")

        if arquivo_up is not None:
            raw_bytes = arquivo_up.getvalue()
            if arquivo_up.name.lower().endswith(".json"):
                ok_prev, msg_prev, resumo_j = data_manager.preview_full_backup_json(raw_bytes)
                if not ok_prev or not resumo_j:
                    st.error(msg_prev)
                else:
                    st.info(
                        f"Data do Backup: `{resumo_j['exported_at']}` | "
                        f"Produtos: `{resumo_j['produtos']}` | NF: `{resumo_j['nota_fiscal']}` | "
                        f"Hist. Perdas: `{resumo_j['notas_perda_historico']}`"
                    )
                    if st.button("Confirmar Restauração Integral (.json)", type="primary", icon=":material/restore:", width="stretch", key="btn_rest_json"):
                        def _save_rend(st_dict: dict) -> None:
                            reng.save_state(st_dict, operador=operador)
                            st.session_state.rend_state = reng.ensure_state_meta(st_dict)

                        ok_imp, msg_imp = data_manager.import_full_backup_json(raw_bytes, rendimento_saver_fn=_save_rend)
                        if ok_imp:
                            st.toast(msg_imp, icon=":material/restore:")
                            st.success(msg_imp)
                            st.rerun()
                        else:
                            st.error(msg_imp)
            else:
                ok_prev, msg_prev, df_prev = data_manager.preview_backup_excel(raw_bytes)
                if not ok_prev or df_prev is None:
                    st.error(msg_prev)
                else:
                    st.info(msg_prev)
                    st.dataframe(df_prev.head(20), width="stretch", hide_index=True, alt="Pré-visualização do catálogo a importar")
                    if st.button("Confirmar Sincronização (.xlsx)", type="primary", icon=":material/upload:", width="stretch", key="btn_rest_xlsx"):
                        ok_imp, msg_imp = data_manager.import_backup_excel(raw_bytes)
                        if ok_imp:
                            st.toast(msg_imp, icon=":material/upload:")
                            st.success(msg_imp)
                            st.rerun()
                        else:
                            st.error(msg_imp)

st.divider()
with st.container(border=True):
    st.markdown("#### Segurança de Acesso & Gerador de Hash PBKDF2")
    creds = auth.get_configured_credentials()
    s1, s2 = st.columns(2)
    with s1:
        if creds["admin_is_hashed"]:
            st.success("Perfil Admin protegido por hash PBKDF2-HMAC-SHA256.")
        elif creds["admin_using_legacy_key"]:
            st.warning(
                "Perfil Admin usando chave legada `APP_PASSWORD` em texto plano. "
                "Gere um hash abaixo e atualize `ADMIN_PASSWORD_HASH` em `.streamlit/secrets.toml`."
            )
        else:
            st.info("Perfil Admin configurado via `ADMIN_PASSWORD`. Recomendado migrar para `ADMIN_PASSWORD_HASH`.")
    with s2:
        if creds["operador_is_hashed"]:
            st.success("Perfil Operador protegido por hash PBKDF2-HMAC-SHA256.")
        elif creds["operador_configured"]:
            st.info("Perfil Operador configurado em texto plano. Recomendado usar `OPERADOR_PASSWORD_HASH`.")
        else:
            st.warning(
                "Perfil Operador ainda não configurado nos secrets (`OPERADOR_PASSWORD_HASH`). "
                "Gere um hash abaixo para habilitar o acesso restrito da balança."
            )

    with st.form("form_gerar_hash"):
        c_g1, c_g2, c_g3 = st.columns([3, 4, 2], vertical_alignment="bottom")
        with c_g1:
            alvo_hash = st.selectbox("Chave de destino:", options=["ADMIN_PASSWORD_HASH", "OPERADOR_PASSWORD_HASH"])
        with c_g2:
            nova_senha_hash = st.text_input("Nova senha para gerar hash:", type="password", placeholder="Digite a senha forte")
        with c_g3:
            btn_hash = st.form_submit_button("Gerar Hash", type="primary", icon=":material/key:", width="stretch")

        if btn_hash:
            if len(nova_senha_hash.strip()) < 6:
                st.error("Use uma senha com pelo menos 6 caracteres.")
            else:
                hash_gerado = auth.hash_password(nova_senha_hash.strip())
                st.code(f'{alvo_hash} = "{hash_gerado}"', language="toml")
                st.caption("Copie a linha acima para `.streamlit/secrets.toml` (local) ou para os Secrets do Streamlit Cloud.")
