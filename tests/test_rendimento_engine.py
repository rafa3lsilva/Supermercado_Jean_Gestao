"""Testes unitários para o motor de rendimento, desossa, undo e concorrência atômica."""

from __future__ import annotations

import io
import os
import tempfile
import unittest

import openpyxl

os.environ["DISABLE_SUPABASE"] = "1"

import data_manager  # noqa: E402
import rendimento_engine as reng  # noqa: E402


class TestRendimentoEngine(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self._orig_db = data_manager.DB_FILE
        self._orig_reng_db = reng.DB_FILE
        tmp_db = os.path.join(self._tmpdir.name, "test_rend.db")
        data_manager.DB_FILE = tmp_db
        reng.DB_FILE = tmp_db
        data_manager.clear_caches()
        reng.clear_state_cache()
        data_manager.init_db()
        reng.init_rendimento_tables()

    def tearDown(self) -> None:
        data_manager.DB_FILE = self._orig_db
        reng.DB_FILE = self._orig_reng_db
        data_manager.clear_caches()
        reng.clear_state_cache()
        self._tmpdir.cleanup()

    def test_parse_pesagens_e_remover_ultima(self) -> None:
        total, qtd, pesos, norm = reng.parse_pesagens("=12,67 + ,874 10.5")
        self.assertAlmostEqual(total, 24.044, places=3)
        self.assertEqual(qtd, 3)
        self.assertEqual(pesos, [12.67, 0.874, 10.5])
        self.assertEqual(norm, "12.67 + 0.874 + 10.5")

        self.assertTrue(reng.tem_token_invalido_pesagem("12,5 abc"))
        self.assertTrue(reng.tem_token_invalido_pesagem("-5"))
        self.assertFalse(reng.tem_token_invalido_pesagem("12,5 + ,874"))

        nova, rem = reng.remover_ultima_pesagem(norm, qtd_tokens=2)
        self.assertEqual(nova, "12.67")
        self.assertEqual(rem, [0.874, 10.5])

    def test_calculo_desossa_e_consolidado_bovino(self) -> None:
        state = reng.get_default_state()
        bov = reng.calcular_consolidado_bovino(state)
        self.assertGreater(bov["peso_boi_casado"], 500.0)
        self.assertGreater(bov["rendimento_total"], 400.0)
        self.assertGreater(bov["venda_total"], bov["custo_total_boi_casado"])
        self.assertEqual(len(bov["linhas"]), 23)

    def test_zerar_todos_os_pesos_limpa_extras_traseiro(self) -> None:
        state = reng.get_default_state()
        self.assertTrue(state["bovino_extras_traseiro"]["3376"]["pesagens"])
        reng.zerar_todos_os_pesos(state)
        for ext in state["bovino_extras_traseiro"].values():
            self.assertEqual(ext["pesagens"], "")
            self.assertEqual(ext["peso"], 0.0)

    def test_exportar_excel_inclui_carne_sol_suina(self) -> None:
        state = reng.get_default_state()
        xlsx_bytes = reng.exportar_relatorio_rendimento_excel(state)
        wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), read_only=True)
        self.assertIn("CARNE_SOL_SUINA", wb.sheetnames)
        self.assertIn("BOVINO_CONSOLIDADO", wb.sheetnames)
        wb.close()

    def test_update_state_atomic_preserva_edicoes_paralelas(self) -> None:
        # Sessão 1 altera corte 6025 do DIANTEIRO; Sessão 2 altera corte 6022 do DIANTEIRO
        def _mut_1(s: dict) -> None:
            for c in s["desossas"]["DIANTEIRO"]["cortes"]:
                if c["codigo"] == 6025:
                    c["pesagens"] = reng.append_pesagem(c["pesagens"], "5,555")

        def _mut_2(s: dict) -> None:
            for c in s["desossas"]["DIANTEIRO"]["cortes"]:
                if c["codigo"] == 6022:
                    c["pesagens"] = reng.append_pesagem(c["pesagens"], "7,777")

        _, ok1, _ = reng.update_state_atomic(_mut_1, operador="Operador")
        s_final, ok2, _ = reng.update_state_atomic(_mut_2, operador="Admin")
        self.assertTrue(ok1 and ok2)

        cortes = {c["codigo"]: c["pesagens"] for c in s_final["desossas"]["DIANTEIRO"]["cortes"]}
        self.assertIn("5.555", cortes[6025])
        self.assertIn("7.777", cortes[6022])
        self.assertEqual(s_final["_meta"]["atualizado_por"], "Admin")
        self.assertGreaterEqual(s_final["_meta"]["versao"], 3)


if __name__ == "__main__":
    unittest.main()
