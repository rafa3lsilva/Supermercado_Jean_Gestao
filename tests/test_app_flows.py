"""Testes headless de interface (AppTest) para RBAC, navegação e fluxos operacionais."""

from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from core import auth


class TestAppFlows(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls._db_path = os.path.join(cls._tmpdir.name, "apptest.db")
        cls._admin_pw = "AdminTest#2026"
        cls._oper_pw = "OperTest#2026"
        cls._env_patch = patch.dict(
            os.environ,
            {
                "DISABLE_SUPABASE": "1",
                "ADMIN_PASSWORD_HASH": auth.hash_password(cls._admin_pw, iterations=10_000),
                "OPERADOR_PASSWORD_HASH": auth.hash_password(cls._oper_pw, iterations=10_000),
                "ADMIN_PASSWORD": "",
                "APP_PASSWORD": "",
                "OPERADOR_PASSWORD": "",
            },
            clear=False,
        )
        cls._env_patch.start()

        import data_manager
        import rendimento_engine as reng

        cls._orig_dm_db = data_manager.DB_FILE
        cls._orig_re_db = reng.DB_FILE
        data_manager.DB_FILE = cls._db_path
        reng.DB_FILE = cls._db_path
        data_manager.clear_caches()
        reng.clear_state_cache()
        data_manager.init_db()
        reng.init_rendimento_tables()

    @classmethod
    def tearDownClass(cls) -> None:
        import data_manager
        import rendimento_engine as reng

        data_manager.DB_FILE = cls._orig_dm_db
        reng.DB_FILE = cls._orig_re_db
        data_manager.clear_caches()
        reng.clear_state_cache()
        cls._env_patch.stop()
        cls._tmpdir.cleanup()

    def _login(self, role_label: str, senha: str) -> AppTest:
        at = AppTest.from_file("../app.py", default_timeout=15).run(timeout=15)
        self.assertFalse(at.exception)
        at.get("segmented_control")[0].set_value(role_label)
        at.text_input(key="login_senha_in").set_value(senha)
        at.form_submit_button[0].click().run(timeout=15)
        self.assertFalse(at.exception)
        return at

    def test_login_invalido_bloqueia_acesso(self) -> None:
        at = AppTest.from_file("../app.py", default_timeout=15).run(timeout=15)
        self.assertEqual(len(at.sidebar), 0)
        at.text_input(key="login_senha_in").set_value("senha_errada")
        at.form_submit_button[0].click().run(timeout=15)
        self.assertFalse(at.exception)
        self.assertTrue(at.error)
        self.assertFalse(at.session_state["autenticado"])
        self.assertEqual(len(at.sidebar), 0)

    def test_operador_nao_ve_financeiro_nem_paginas_admin(self) -> None:
        at = self._login("Balança / Açougue (Operador)", self._oper_pw)
        self.assertEqual(at.session_state["perfil_logado"], "operador")

        # Verifica que não há cifrões nem indicadores financeiros na página Desossa (Consolidada e Peça)
        html_txt = "\n".join(el.value for el in at.html)
        self.assertNotIn("R$", html_txt)
        self.assertNotIn("Markup", html_txt)
        self.assertNotIn("Receita Projetada", html_txt)

        # Ponta de Agulha acessível ao Operador e sem nenhum valor financeiro
        at.switch_page("app_pages/ponta_agulha.py").run(timeout=15)
        self.assertFalse(at.exception)
        html_pa = "\n".join(el.value for el in at.html)
        self.assertNotIn("R$", html_pa)
        self.assertNotIn("Markup", html_pa)
        self.assertNotIn("Receita Projetada", html_pa)

        # Caixaria acessível e sem valores financeiros
        at.switch_page("app_pages/caixaria.py").run(timeout=15)
        self.assertFalse(at.exception)
        html_cx = "\n".join(el.value for el in at.html)
        self.assertNotIn("R$", html_cx)

        # Páginas administrativas não registradas para Operador
        for restrita in [
            "app_pages/catalogo_produtos.py",
            "app_pages/notas_perda.py",
            "app_pages/backup_seguranca.py",
        ]:
            with self.assertRaises(ValueError):
                at.switch_page(restrita)

    def test_admin_acessa_todas_as_8_paginas_e_lanca_com_undo(self) -> None:
        at = self._login("Gerência (Admin)", self._admin_pw)
        self.assertEqual(at.session_state["perfil_logado"], "admin")

        # Seleciona Dianteiro e testa lançamento de peso + Desfazer
        at.get("segmented_control")[0].set_value("Dianteiro (Boi Casado)").run(timeout=15)
        self.assertFalse(at.exception)
        at.text_input(key="bip_in_DIANTEIRO").set_value("1,234")
        at.form_submit_button[0].click().run(timeout=15)
        self.assertFalse(at.exception)
        self.assertTrue(at.button(key="btn_undo_DIANTEIRO"))
        at.button(key="btn_undo_DIANTEIRO").click().run(timeout=15)
        self.assertFalse(at.exception)

        # Navega pelas demais 8 páginas do Admin (incluindo Gestão Ponta de Agulha) garantindo renderização sem exceções
        for page_path in [
            "app_pages/ponta_agulha.py",
            "app_pages/caixaria.py",
            "app_pages/calculadora_pm.py",
            "app_pages/catalogo_produtos.py",
            "app_pages/nota_fiscal.py",
            "app_pages/notas_perda.py",
            "app_pages/historico_analytics.py",
            "app_pages/backup_seguranca.py",
        ]:
            at.switch_page(page_path).run(timeout=15)
            self.assertFalse(at.exception, msg=f"Exceção na página {page_path}: {at.exception}")

    def test_admin_cadastra_nf_pre_rendimento_ponta_agulha(self) -> None:
        at = self._login("Gerência (Admin)", self._admin_pw)
        at.switch_page("app_pages/ponta_agulha.py").run(timeout=15)
        self.assertFalse(at.exception)

        at.text_input(key="pa_nf_num_PA_MASTERBOI").set_value("NF-99001")
        at.number_input(key="pa_nf_peso_PA_MASTERBOI").set_value(406.86)
        at.number_input(key="pa_nf_custo_PA_MASTERBOI").set_value(20.98)
        at.form_submit_button[0].click().run(timeout=15)
        self.assertFalse(at.exception)

        nfs = at.session_state["rend_state"]["desossas"]["PA_MASTERBOI"]["nfs_ciclo"]
        self.assertTrue(any(nf["numero_nf"] == "NF-99001" for nf in nfs))

    def test_admin_fraciona_notas_perda_e_marca_checklist(self) -> None:
        at = self._login("Gerência (Admin)", self._admin_pw)
        at.switch_page("app_pages/notas_perda.py").run(timeout=15)
        self.assertFalse(at.exception)

        # Seleciona origem Caixaria (já possui perdas semente) e fraciona por R$ 150,00
        at.get("segmented_control")[0].set_value("Importar Perdas da Caixaria (1 clique)").run(timeout=15)
        self.assertFalse(at.exception)
        at.number_input(key="np_valor_alvo").set_value(150.0)
        at.button(key="btn_proc_np").click().run(timeout=15)
        self.assertFalse(at.exception)

        res_np = at.session_state["np_resultado"]
        self.assertGreaterEqual(len(res_np["notas"]), 2)
        self.assertIsNotNone(res_np["lote_id"])

        # Alterna o filtro para "pendentes"
        at.get("segmented_control")[2].set_value("pendentes").run(timeout=15)
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["np_resultado"]["filtro_tag"], "pendentes")

        # Simula fechar a página e abrir uma nova sessão do navegador: lote e filtro "pendentes" devem voltar!
        at_nova = self._login("Gerência (Admin)", self._admin_pw)
        at_nova.switch_page("app_pages/notas_perda.py").run(timeout=15)
        self.assertFalse(at_nova.exception)
        self.assertIn("np_resultado", at_nova.session_state)
        self.assertEqual(at_nova.session_state["np_resultado"]["filtro_tag"], "pendentes")
        self.assertEqual(at_nova.session_state["np_filtro_ctl"], "pendentes")

        # Marca todas como feitas via botão rápido e verifica persistência automática do lote_id
        at_nova.button(key="btn_np_mark_all").click().run(timeout=15)
        self.assertFalse(at_nova.exception)
        res_pos = at_nova.session_state["np_resultado"]
        self.assertIsNotNone(res_pos["lote_id"])
        self.assertTrue(all(v["feito"] for v in res_pos["status_map"].values()))

    def test_admin_exclui_lote_excel_e_visualiza_historico(self) -> None:
        import data_manager

        # Garante que um lote criado via Planilha/Excel exiba o botão de exclusão
        notas_dummy = [[{"codigo": "123", "descricao": "ITEM A", "unidade": "UN", "quantidade": "1", "custo": "10.00", "total": "10.00"}]]
        ok_ins, _, lid_excel = data_manager.salvar_ou_atualizar_lote_nota_perda(
            titulo="Lote Planilha Errada AppTest",
            origem="Planilha",
            operador="Admin",
            qtd_arquivos=1,
            qtd_itens=1,
            valor_total=10.0,
            valor_alvo=10.0,
            tolerancia_pct=20.0,
            resumo=[{"Feito": False, "Arquivo": "Nota_Perca_001.txt", "Itens": 1, "Valor": 10.0, "Diferença (%)": 0.0, "Dentro da tolerância": True, "Concluído em": "", "Observação": ""}],
            payload={"notas": notas_dummy, "status_notas": {"Nota_Perca_001.txt": {"feito": False, "concluido_em": "", "obs": ""}}, "filtro_checklist": "todas"},
            lote_id=None,
        )
        self.assertTrue(ok_ins)
        self.assertIsNotNone(lid_excel)

        at = self._login("Gerência (Admin)", self._admin_pw)
        at.switch_page("app_pages/notas_perda.py").run(timeout=15)
        self.assertFalse(at.exception)
        # O lote Excel pendente é auto-restaurado e exibe o botão de exclusão
        self.assertEqual(at.session_state["np_resultado"]["lote_id"], lid_excel)
        self.assertTrue(at.button(key="btn_np_excluir_lote_ativo"))
        self.assertFalse(at.button(key="btn_np_excluir_retomar").disabled)

        # Executa exclusão com histórico e verifica renderização em notas_perda e historico_analytics
        ok_ex, _ = data_manager.excluir_lote_nota_perda_com_historico(
            lote_id=lid_excel,
            titulo="Lote Planilha Errada AppTest",
            origem="Planilha",
            operador="Admin",
            motivo="Carregamento de arquivo Excel errado",
            observacao="Teste AppTest",
            qtd_arquivos=1,
            qtd_itens=1,
            valor_total=10.0,
            notas_concluidas="0/1",
            valor_ja_lancado=0.0,
        )
        self.assertTrue(ok_ex)

        at.switch_page("app_pages/notas_perda.py").run(timeout=15)
        self.assertFalse(at.exception)
        df_exc = data_manager.listar_historico_exclusoes_notas_perda()
        self.assertFalse(df_exc.empty)
        self.assertIn("Lote Planilha Errada AppTest", df_exc["titulo"].tolist())

        at.switch_page("app_pages/historico_analytics.py").run(timeout=15)
        self.assertFalse(at.exception)


if __name__ == "__main__":
    unittest.main()
