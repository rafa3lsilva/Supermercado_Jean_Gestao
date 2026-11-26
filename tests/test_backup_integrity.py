"""Testes de integridade de Backup Integral (JSON + Excel preservando custo_padrao e NaN)."""

from __future__ import annotations

import io
import os
import tempfile
import unittest

import pandas as pd

os.environ["DISABLE_SUPABASE"] = "1"

import data_manager  # noqa: E402
import rendimento_engine as reng  # noqa: E402


class TestBackupIntegrity(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self._orig_db = data_manager.DB_FILE
        self._orig_reng_db = reng.DB_FILE
        tmp_db = os.path.join(self._tmpdir.name, "test_bkp.db")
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

    def test_excel_backup_preserva_custo_padrao_e_trata_nan(self) -> None:
        ok, _ = data_manager.add_produto(7777, "CORTE TESTE BKP", "KG", 1.0, custo_padrao=42.75)
        self.assertTrue(ok)
        xlsx_bytes = data_manager.export_all_to_excel()

        # Altera custo e reimporta para garantir restauração do custo_padrao
        data_manager.update_custo_padrao_por_codigo(7777, 10.0)
        ok_imp, _ = data_manager.import_backup_excel(xlsx_bytes)
        self.assertTrue(ok_imp)

        df = data_manager.get_produtos()
        row = df[df["codigo"] == 7777].iloc[0]
        self.assertAlmostEqual(float(row["custo_padrao"]), 42.75, places=2)

        # Planilha com NaN em custo_padrao e fator_conversao não deve quebrar
        buf = io.BytesIO()
        df_nan = pd.DataFrame(
            [
                {"codigo": 8888, "descricao": "ITEM COM NAN", "unidade": None, "fator_conversao": None, "custo_padrao": None},
                {"codigo": None, "descricao": None, "unidade": "UN", "fator_conversao": 1.0, "custo_padrao": 0.0},
            ]
        )
        with pd.ExcelWriter(buf, engine="openpyxl") as w:
            df_nan.to_excel(w, sheet_name="Produtos_Fatores", index=False)

        ok_nan, _ = data_manager.import_backup_excel(buf.getvalue())
        self.assertTrue(ok_nan)
        df2 = data_manager.get_produtos()
        self.assertTrue((df2["descricao"] == "ITEM COM NAN").any())

    def test_full_backup_json_roundtrip(self) -> None:
        data_manager.clear_nota_fiscal()
        data_manager.add_produto(9991, "INSUMO JSON", "KG", 1.25, custo_padrao=18.5)
        data_manager.add_item_nota(9991, "INSUMO JSON", 10.0, 18.5, 185.0)
        data_manager.salvar_lote_nota_perda(
            titulo="Lote BKP Teste",
            origem="Planilha",
            operador="Admin",
            qtd_arquivos=1,
            qtd_itens=1,
            valor_total=100.0,
            valor_alvo=100.0,
            tolerancia_pct=20.0,
            resumo=[{"Arquivo": "Nota_Perca_001.txt", "Itens": 1, "Valor": 100.0}],
            payload={"notas": []},
        )
        state = reng.get_default_state()
        state["desossas"]["CARNEIRO"]["notas"] = "NF-9991"
        hist_r = reng.listar_historico()

        bkp_bytes = data_manager.export_full_backup_json(state, hist_r)

        # Limpa dados e restaura a partir do JSON
        data_manager.clear_nota_fiscal()
        state_zerado = reng.zerar_todos_os_pesos(reng.get_default_state())
        self.assertEqual(state_zerado["desossas"]["CARNEIRO"]["notas"], "")

        restored_holder = {}
        ok_imp, _ = data_manager.import_full_backup_json(
            bkp_bytes,
            rendimento_saver_fn=lambda d: restored_holder.update(d),
        )
        self.assertTrue(ok_imp)
        self.assertEqual(restored_holder["desossas"]["CARNEIRO"]["notas"], "NF-9991")
        self.assertEqual(len(data_manager.get_nota_fiscal()), 1)


if __name__ == "__main__":
    unittest.main()
