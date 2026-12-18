"""Autenticação, hashing PBKDF2, proteção contra força bruta, timeout e RBAC."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
from typing import Any

import streamlit as st

MAX_FAILED_ATTEMPTS = 5
LOCKOUT_SECONDS = 60
PBKDF2_ITERATIONS = 200_000
PBKDF2_PREFIX = "pbkdf2_sha256"

ROLE_ADMIN = "admin"
ROLE_OPERADOR = "operador"


def hash_password(password: str, iterations: int = PBKDF2_ITERATIONS) -> str:
    """Gera hash PBKDF2-HMAC-SHA256 com salt aleatório no formato pbkdf2_sha256$iter$salt$hash."""
    if not password:
        raise ValueError("A senha não pode ser vazia.")
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    )
    return f"{PBKDF2_PREFIX}${iterations}${salt}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """Verifica senha contra hash PBKDF2 ou string configurada usando comparação constante."""
    if not password or not stored:
        return False
    stored = stored.strip()
    if stored.startswith(f"{PBKDF2_PREFIX}$"):
        parts = stored.split("$")
        if len(parts) != 4:
            return False
        _, iter_str, salt, expected_hex = parts
        try:
            iterations = int(iter_str)
        except ValueError:
            return False
        if iterations < 10_000:
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            iterations,
        )
        return hmac.compare_digest(dk.hex(), expected_hex)
    return hmac.compare_digest(password.encode("utf-8"), stored.encode("utf-8"))


def _read_secret(key: str) -> str:
    env_val = os.environ.get(key, "").strip()
    if env_val:
        return env_val
    try:
        if key in st.secrets:
            return str(st.secrets[key]).strip()
    except Exception:
        pass
    return ""


def get_configured_credentials() -> dict[str, Any]:
    """Lê credenciais configuradas via variáveis de ambiente ou st.secrets (sem fallback hardcoded)."""
    admin_hash = _read_secret("ADMIN_PASSWORD_HASH")
    admin_plain = _read_secret("ADMIN_PASSWORD")
    legacy_plain = _read_secret("APP_PASSWORD")
    admin_secret = admin_hash or admin_plain or legacy_plain

    operador_hash = _read_secret("OPERADOR_PASSWORD_HASH")
    operador_plain = _read_secret("OPERADOR_PASSWORD")
    operador_secret = operador_hash or operador_plain

    return {
        "admin_secret": admin_secret,
        "admin_configured": bool(admin_secret),
        "admin_is_hashed": bool(admin_hash and admin_hash.startswith(f"{PBKDF2_PREFIX}$")),
        "admin_using_legacy_key": bool(not admin_hash and not admin_plain and legacy_plain),
        "operador_secret": operador_secret,
        "operador_configured": bool(operador_secret),
        "operador_is_hashed": bool(operador_hash and operador_hash.startswith(f"{PBKDF2_PREFIX}$")),
    }


def get_session_timeout_minutes(role: str | None = None) -> int:
    """Retorna timeout de inatividade em minutos."""
    raw = _read_secret("SESSION_TIMEOUT_MINUTES")
    if raw:
        try:
            val = int(raw)
            if val > 0:
                return val
        except ValueError:
            pass
    if role == ROLE_OPERADOR:
        return 120
    return 60


def authenticate(perfil: str, senha: str) -> tuple[bool, str]:
    """Autentica um usuário contra as credenciais configuradas para o perfil solicitado."""
    perfil_norm = (perfil or "").strip().lower()
    if perfil_norm not in (ROLE_ADMIN, ROLE_OPERADOR):
        return False, "Perfil de acesso inválido."

    senha_clean = (senha or "").strip()
    if not senha_clean:
        return False, "Informe a senha de acesso."

    creds = get_configured_credentials()
    if perfil_norm == ROLE_ADMIN:
        if not creds["admin_configured"]:
            return False, (
                "Credencial de Admin não configurada. Defina ADMIN_PASSWORD_HASH "
                "(ou APP_PASSWORD) em .streamlit/secrets.toml ou variáveis de ambiente."
            )
        if verify_password(senha_clean, creds["admin_secret"]):
            return True, "Autenticado como Admin."
        return False, "Senha incorreta para o perfil Admin."

    if not creds["operador_configured"]:
        return False, (
            "Senha do perfil Operador ainda não configurada. "
            "Peça à gerência para definir OPERADOR_PASSWORD_HASH nos secrets."
        )
    if verify_password(senha_clean, creds["operador_secret"]):
        return True, "Autenticado como Operador."
    return False, "Senha incorreta para o perfil Operador."


def check_lockout(state: dict[str, Any], now_ts: float | None = None) -> tuple[bool, int]:
    """Verifica se a sessão está temporariamente bloqueada por tentativas inválidas."""
    now = time.time() if now_ts is None else now_ts
    until = float(state.get("_auth_lockout_until", 0.0) or 0.0)
    if until > now:
        return True, max(1, int(until - now))
    return False, 0


def record_failed_attempt(state: dict[str, Any], now_ts: float | None = None) -> tuple[bool, int, int]:
    """Registra tentativa falha e ativa bloqueio temporário após MAX_FAILED_ATTEMPTS."""
    now = time.time() if now_ts is None else now_ts
    attempts = int(state.get("_auth_failed_attempts", 0) or 0) + 1
    state["_auth_failed_attempts"] = attempts
    if attempts >= MAX_FAILED_ATTEMPTS:
        state["_auth_lockout_until"] = now + LOCKOUT_SECONDS
        state["_auth_failed_attempts"] = 0
        return True, LOCKOUT_SECONDS, MAX_FAILED_ATTEMPTS
    return False, 0, MAX_FAILED_ATTEMPTS - attempts


def reset_failed_attempts(state: dict[str, Any]) -> None:
    """Limpa contadores de erro após autenticação válida."""
    state["_auth_failed_attempts"] = 0
    state["_auth_lockout_until"] = 0.0


def is_authenticated() -> bool:
    if "autenticado" not in st.session_state:
        st.session_state.autenticado = False
    return bool(st.session_state["autenticado"])


def current_role() -> str:
    role = str(st.session_state.get("perfil_logado", ROLE_OPERADOR)).strip().lower()
    return role if role in (ROLE_ADMIN, ROLE_OPERADOR) else ROLE_OPERADOR


def is_admin() -> bool:
    return is_authenticated() and current_role() == ROLE_ADMIN


def current_operator() -> str:
    return str(st.session_state.get("operador_logado", "Operador")).strip() or "Operador"


def logout(reason: str = "") -> None:
    """Encerra a sessão autenticada mantendo mensagens opcionais para tela de login."""
    st.session_state.autenticado = False
    st.session_state.pop("perfil_logado", None)
    st.session_state.pop("last_activity_ts", None)
    if reason:
        st.session_state["_auth_logout_reason"] = reason


def touch_session(now_ts: float | None = None) -> None:
    if is_authenticated():
        st.session_state["last_activity_ts"] = time.time() if now_ts is None else now_ts


def check_session_timeout(now_ts: float | None = None) -> bool:
    """Encerra a sessão caso o tempo de inatividade exceda o limite configurado."""
    if not is_authenticated():
        return False
    now = time.time() if now_ts is None else now_ts
    last_ts = float(st.session_state.get("last_activity_ts", now) or now)
    timeout_sec = get_session_timeout_minutes(current_role()) * 60
    if (now - last_ts) > timeout_sec:
        logout("Sessão encerrada por inatividade. Faça login novamente.")
        return True
    return False


def require_admin() -> None:
    """Garante que apenas o perfil Admin acesse a página atual."""
    if not is_admin():
        st.error(
            "Acesso restrito ao perfil Gerência (Admin). "
            "Entre com uma conta administrativa para visualizar este módulo.",
            title="Permissão insuficiente",
        )
        st.stop()


def render_login_gate() -> None:
    """Renderiza a tela de login corporativa com escolha de perfil e proteção anti-bruteforce."""
    st.markdown(
        """
        <style>
            section[data-testid="stSidebar"],
            div[data-testid="stSidebarNav"],
            div[data-testid="stSidebarCollapsedControl"],
            div[data-testid="collapsedControl"] {
                display: none !important;
            }
        </style>
        """,
        unsafe_allow_html=True,
    )
    creds = get_configured_credentials()
    logout_reason = st.session_state.pop("_auth_logout_reason", "")

    _, col_login, _ = st.columns([3, 4, 3])
    with col_login:
        st.markdown("<div style='height: 44px;'></div>", unsafe_allow_html=True)
        with st.container(border=True):
            st.markdown(
                """
                <div style="text-align: center; padding: 10px 0 18px 0;">
                    <div class="app-badge">ACESSO SEGURO • RBAC</div>
                    <div style="font-family: 'Outfit', sans-serif; font-size: 1.8rem; font-weight: 800; color: #FFFFFF; margin-top: 6px;">
                        Supermercado Jean
                    </div>
                    <div style="font-size: 0.9rem; color: #94A3B8; margin-top: 4px;">
                        Central de Rendimento, Desossa, Perdas & Preço Médio
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            if logout_reason:
                st.warning(logout_reason, title="Sessão expirada")

            if not creds["admin_configured"] and not creds["operador_configured"]:
                st.error(
                    "Nenhuma credencial configurada em `.streamlit/secrets.toml` ou variáveis de ambiente. "
                    "Defina `ADMIN_PASSWORD_HASH` (ou `ADMIN_PASSWORD` / `APP_PASSWORD`) e `OPERADOR_PASSWORD_HASH`.",
                    title="Configuração pendente",
                )

            with st.form("form_login_acesso"):
                perfil_label = st.segmented_control(
                    "Perfil de acesso:",
                    options=["Gerência (Admin)", "Balança / Açougue (Operador)"],
                    default="Gerência (Admin)",
                    key="login_perfil_seg",
                    width="stretch",
                )
                perfil_selecionado = (
                    ROLE_OPERADOR
                    if perfil_label and "Operador" in perfil_label
                    else ROLE_ADMIN
                )

                default_user = "Gerência" if perfil_selecionado == ROLE_ADMIN else "Açougue"
                usuario_input = st.text_input(
                    "Nome do operador / responsável:",
                    value=default_user,
                    placeholder="Ex: Jean, Carlos, Balança 01",
                    key="login_usuario_in",
                )
                senha_input = st.text_input(
                    "Senha de acesso:",
                    type="password",
                    placeholder="Digite sua senha",
                    key="login_senha_in",
                )
                btn_entrar = st.form_submit_button(
                    "Entrar no sistema",
                    type="primary",
                    icon=":material/lock:",
                    width="stretch",
                )

                if btn_entrar:
                    bloqueado, segundos_rest = check_lockout(st.session_state)
                    if bloqueado:
                        st.error(
                            f"Muitas tentativas incorretas. Aguarde {segundos_rest}s para tentar novamente.",
                            title="Acesso temporariamente bloqueado",
                        )
                    else:
                        ok, msg = authenticate(perfil_selecionado, senha_input)
                        if ok:
                            reset_failed_attempts(st.session_state)
                            st.session_state.autenticado = True
                            st.session_state.perfil_logado = perfil_selecionado
                            st.session_state.operador_logado = (
                                usuario_input.strip()
                                or ("Admin" if perfil_selecionado == ROLE_ADMIN else "Operador")
                            )
                            touch_session()
                            st.rerun()
                        else:
                            locked, wait_s, remaining = record_failed_attempt(st.session_state)
                            if locked:
                                st.error(
                                    f"Limite de {MAX_FAILED_ATTEMPTS} tentativas atingido. Bloqueado por {wait_s}s.",
                                    title="Acesso bloqueado",
                                )
                            else:
                                st.error(f"{msg} ({remaining} tentativa(s) restante(s)).")
