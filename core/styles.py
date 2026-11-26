"""Estilos visuais Dark Mode e componentes HTML seguros (com html.escape)."""

from __future__ import annotations

import html
import re
import streamlit as st

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _safe_color(color: str, fallback: str = "#F8FAFC") -> str:
    return color if _HEX_COLOR_RE.match(color or "") else fallback


def inject_global_css() -> None:
    """Injeta estilos executivos compatíveis com o tema Dark do Streamlit 1.67."""
    st.markdown(
        """
        <style>
            @import url('https://fonts.googleapis.com/css2?family=Outfit:wght@500;600;700;800&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=JetBrains+Mono:wght@500;600;700&display=swap');

            .stApp {
                font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
                background-color: #0B0F17;
                color: #F8FAFC;
            }

            .app-badge {
                display: inline-flex;
                align-items: center;
                gap: 6px;
                padding: 4px 12px;
                border-radius: 9999px;
                font-size: 0.74rem;
                font-weight: 700;
                text-transform: uppercase;
                letter-spacing: 0.08em;
                background: rgba(56, 189, 248, 0.12);
                color: #38BDF8;
                border: 1px solid rgba(56, 189, 248, 0.28);
                margin-bottom: 0.4rem;
            }

            .app-title {
                font-family: 'Outfit', sans-serif !important;
                font-size: 2.0rem;
                font-weight: 800;
                letter-spacing: -0.03em;
                line-height: 1.2;
                margin-bottom: 0.2rem;
                color: #FFFFFF;
            }

            .app-subtitle {
                font-size: 0.94rem;
                font-weight: 450;
                color: #94A3B8;
                line-height: 1.48;
                margin-bottom: 1.05rem;
            }

            .kpi-box,
            .kpi-box-accent {
                background: linear-gradient(145deg, #131B2A 0%, #0F172A 100%);
                border-radius: 12px;
                padding: 14px 16px;
                min-height: 94px;
                display: flex;
                flex-direction: column;
                justify-content: center;
            }

            .kpi-box {
                border: 1px solid rgba(255, 255, 255, 0.09);
            }

            .kpi-box-accent {
                background: linear-gradient(145deg, #132238 0%, #0F172A 100%);
                border: 1px solid rgba(56, 189, 248, 0.42);
                box-shadow: 0 4px 20px rgba(56, 189, 248, 0.12);
            }

            .kpi-label {
                font-size: 0.72rem;
                font-weight: 700;
                text-transform: uppercase;
                letter-spacing: 0.06em;
                color: #94A3B8;
                margin-bottom: 4px;
            }

            .kpi-val {
                font-family: 'Outfit', sans-serif !important;
                font-size: 1.42rem;
                font-weight: 800;
                color: #F8FAFC;
                line-height: 1.15;
            }

            .kpi-sub {
                font-size: 0.77rem;
                color: #38BDF8;
                font-family: 'JetBrains Mono', monospace;
                margin-top: 3px;
            }

            .summary-card {
                background: linear-gradient(145deg, #131B2A 0%, #0F172A 100%);
                border: 1px solid rgba(56, 189, 248, 0.35);
                border-radius: 16px;
                padding: 1.5rem 1.7rem;
                box-shadow: 0 10px 30px -5px rgba(0, 0, 0, 0.5), 0 0 20px -3px rgba(56, 189, 248, 0.14);
                position: relative;
                overflow: hidden;
            }

            .summary-card::before {
                content: "";
                position: absolute;
                top: 0;
                left: 0;
                right: 0;
                height: 4px;
                background: linear-gradient(90deg, #38BDF8 0%, #818CF8 50%, #34D399 100%);
            }

            .summary-title {
                font-family: 'Outfit', sans-serif !important;
                font-size: 0.82rem;
                font-weight: 700;
                text-transform: uppercase;
                letter-spacing: 0.08em;
                color: #38BDF8;
                margin-bottom: 0.4rem;
            }

            .summary-highlight-val {
                font-family: 'Outfit', sans-serif !important;
                font-size: 2.55rem;
                font-weight: 800;
                letter-spacing: -0.03em;
                color: #FFFFFF;
                line-height: 1.1;
                margin-bottom: 0.2rem;
            }

            .summary-unit-tag {
                font-size: 0.86rem;
                font-weight: 500;
                color: #94A3B8;
                margin-bottom: 1.25rem;
            }

            .metric-row {
                display: flex;
                justify-content: space-between;
                align-items: center;
                padding: 9px 0;
                border-top: 1px solid rgba(255, 255, 255, 0.08);
                font-size: 0.9rem;
            }

            .metric-row-label {
                color: #94A3B8;
            }

            .metric-row-val {
                font-weight: 700;
                color: #F8FAFC;
                font-family: 'JetBrains Mono', monospace;
            }

            .item-number-badge {
                font-family: 'Outfit', sans-serif !important;
                font-size: 0.95rem;
                font-weight: 700;
                color: #38BDF8;
            }

            .sidebar-pill {
                margin-top: 8px;
                display: inline-flex;
                align-items: center;
                gap: 6px;
                padding: 4px 10px;
                border-radius: 999px;
                background: rgba(255, 255, 255, 0.05);
                border: 1px solid rgba(255, 255, 255, 0.12);
                font-size: 0.72rem;
                font-weight: 700;
            }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_page_header(badge: str, title: str, subtitle: str) -> None:
    """Renderiza cabeçalho padronizado escapando conteúdo dinâmico."""
    st.html(
        f"""
        <div>
            <div class="app-badge">{html.escape(badge)}</div>
            <div class="app-title">{html.escape(title)}</div>
            <div class="app-subtitle">{html.escape(subtitle)}</div>
        </div>
        """
    )


def render_kpi_card(
    label: str,
    value: str,
    sub: str = "",
    accent: bool = False,
    value_color: str = "#F8FAFC",
) -> None:
    """Renderiza um KPI card seguro contra injeção HTML."""
    cls = "kpi-box-accent" if accent else "kpi-box"
    cor = _safe_color(value_color)
    st.html(
        f"""
        <div class="{cls}">
            <div class="kpi-label">{html.escape(label)}</div>
            <div class="kpi-val" style="color:{cor};">{html.escape(value)}</div>
            <div class="kpi-sub">{html.escape(sub)}</div>
        </div>
        """
    )


def render_sidebar_brand(
    status_label: str,
    status_color: str,
    operador: str,
    role: str,
) -> None:
    """Renderiza cabeçalho institucional da barra lateral."""
    cor = _safe_color(status_color, "#38BDF8")
    perfil_txt = "Gerência (Admin)" if role == "admin" else "Operador (Balança)"
    st.html(
        f"""
        <div style="padding: 0.25rem 0 0.6rem 0;">
            <div style="font-family: 'Outfit', sans-serif; font-size: 1.42rem; font-weight: 800; color: #FFFFFF;">
                Supermercado Jean
            </div>
            <div style="font-size: 0.8rem; color: #94A3B8; font-weight: 500;">
                Gestão de Açougue, Preço Médio & Perdas
            </div>
            <div class="sidebar-pill" style="color: {cor};">
                {html.escape(status_label)}
            </div>
            <div style="margin-top: 8px; font-size: 0.78rem; color: #CBD5E1;">
                Usuário: <b>{html.escape(operador)}</b> • <span>{html.escape(perfil_txt)}</span>
            </div>
        </div>
        """
    )
