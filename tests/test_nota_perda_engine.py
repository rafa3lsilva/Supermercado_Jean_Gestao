"""Testes unitários para o motor de Notas de Perda, Conversor 2 Colunas e Unificador."""

from __future__ import annotations

from decimal import Decimal
import io
import unittest
from zipfile import ZipFile

import pandas as pd

import nota_perda_engine as npe
import rendimento_engine as reng


class TestNotaPerdaEngine(unittest.TestCase):
    def test_parse_codigo_seguro_preserva_ean14_e_zeros(self) -> None:
        self.assertEqual(npe.parse_codigo_seguro("59717548545451"), "59717548545451")
        self.assertEqual(npe.parse_codigo_seguro(59717548545451), "59717548545451")
        self.assertEqual(npe.parse_codigo_seguro("00789123456"), "00789123456")
        self.assertEqual(npe.parse_codigo_seguro("1234.0"), "1234")
        self.assertIsNone(npe.parse_codigo_seguro("12.34"))
        self.assertIsNone(npe.parse_codigo_seguro(None))

    def test_parse_decimal_br_e_negativos(self) -> None:
        self.assertEqual(npe.parse_decimal_br("R$ 1.234,56"), Decimal("1234.56"))
        self.assertEqual(npe.parse_decimal_br("12,50"), Decimal("12.50"))
        self.assertEqual(npe.parse_decimal_br("-15,5"), Decimal("-15.5"))

        df_bruto = pd.DataFrame(
            [
                {"Cod": "59717548545451", "Desc": "PROD A", "Unid": "UN", "Ajuste": "-5", "Custo": "R$ 10,00"},
                {"Cod": "310", "Desc": "MACAXEIRA KG", "Unid": "KG", "Ajuste": "2,500", "Custo": "4,00"},
                {"Cod": "", "Desc": "INVALIDO", "Unid": "UN", "Ajuste": "1", "Custo": "5,00"},
            ]
        )
        df_ok, stats = npe.preparar_dados_perda(
            df_bruto, "Cod", "Ajuste", "Custo", "Unid", col_desc="Desc", aceitar_negativos=True
        )
        self.assertEqual(stats["validos"], 2)
        self.assertEqual(stats["negativos_convertidos"], 1)
        self.assertEqual(stats["ignorados"], 1)
        self.assertEqual(df_ok.iloc[0]["codigo"], "59717548545451")
        self.assertEqual(df_ok.iloc[0]["quantidade_disponivel"], Decimal("5"))

    def test_fracionar_notas_decimal_sem_estouro_e_limite_itens(self) -> None:
        dados = pd.DataFrame(
            [
                {
                    "codigo": "101",
                    "descricao": "CARNE KG",
                    "unidade": "KG",
                    "quantidade_disponivel": Decimal("10.000"),
                    "custo": Decimal("33.33"),
                    "valor_disponivel": Decimal("333.30"),
                },
                {
                    "codigo": "102",
                    "descricao": "ITEM UN",
                    "unidade": "UN",
                    "quantidade_disponivel": Decimal("15"),
                    "custo": Decimal("19.00"),
                    "valor_disponivel": Decimal("285.00"),
                },
                {
                    "codigo": "103",
                    "descricao": "ITEM B UN",
                    "unidade": "UN",
                    "quantidade_disponivel": Decimal("8"),
                    "custo": Decimal("25.00"),
                    "valor_disponivel": Decimal("200.00"),
                },
            ]
        )
        notas = npe.fracionar_notas_perda(dados, valor_nota=100.0, max_itens_por_nota=2)
        self.assertGreater(len(notas), 1)
        for nota in notas:
            self.assertLessEqual(len(nota), 2)
            total_nota = sum(nota["total"])
            self.assertLessEqual(total_nota, Decimal("100.00"))
            for row in nota.itertuples(index=False):
                if row.unidade == "UN":
                    self.assertEqual(row.quantidade, row.quantidade.to_integral_value())

    def test_integracao_caixaria_para_notas_perda_e_zip_historico(self) -> None:
        state = reng.get_default_state()
        df_cx, stats = npe.preparar_dados_da_caixaria(state)
        self.assertGreater(stats["validos"], 0)
        notas = npe.fracionar_notas_perda(df_cx, valor_nota=150.0)
        payload = npe.serializar_notas_para_historico(notas)
        reconstruidas = npe.reconstruir_notas_do_historico(payload)
        self.assertEqual(len(notas), len(reconstruidas))

        zip_bytes = npe.gerar_zip_notas_perda(reconstruidas, valor_nota=150.0, tolerancia_pct=20.0)
        with ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            nomes = zf.namelist()
            self.assertIn("Resumo.csv", nomes)
            self.assertIn("Conferencia_Detalhada.xlsx", nomes)
            self.assertIn("Nota_Perca_001.txt", nomes)

    def test_conversor_duas_colunas_e_unificador(self) -> None:
        buf = io.BytesIO()
        df_2c = pd.DataFrame([["59717548545451", 3], ["83", "4,500"]])
        with pd.ExcelWriter(buf, engine="openpyxl") as w:
            df_2c.to_excel(w, index=False, header=False)

        txt_bytes, prev = npe.converter_planilha_duas_colunas(buf.getvalue(), "Nota_Perca.xlsx")
        self.assertEqual(len(prev), 2)
        self.assertEqual(txt_bytes.decode("utf-8").splitlines(), ["59717548545451;3", "83;4.5"])

        # Unificador
        b1, b2 = io.BytesIO(), io.BytesIO()
        pd.DataFrame([{"Cod": 1, "Qtd": 10}]).to_excel(b1, index=False)
        pd.DataFrame([{"Cod": 2, "Qtd": 20}]).to_excel(b2, index=False)
        df_u, rel, xlsx_u = npe.unificar_planilhas_contagem(
            [("cont1.xlsx", b1.getvalue()), ("cont2.xlsx", b2.getvalue())],
            incluir_origem=True,
        )
        self.assertEqual(len(df_u), 2)
        self.assertEqual(len(rel), 2)
        self.assertIn("Arquivo_Origem", df_u.columns)
        self.assertTrue(len(xlsx_u) > 0)

    def test_checklist_progresso_e_zip_somente_pendentes_preserva_nomes(self) -> None:
        state = reng.get_default_state()
        df_cx, _ = npe.preparar_dados_da_caixaria(state)
        notas = npe.fracionar_notas_perda(df_cx, valor_nota=150.0)
        self.assertGreaterEqual(len(notas), 3)

        status_map = {
            "Nota_Perca_001.txt": {"feito": True, "concluido_em": "17/12 16:40 (Admin)", "obs": "NF 9001"},
            "Nota_Perca_002.txt": {"feito": False, "concluido_em": "", "obs": ""},
            "Nota_Perca_003.txt": {"feito": False, "concluido_em": "", "obs": ""},
        }
        resumo_df = npe.gerar_resumo_notas(notas, 150.0, 20.0, status_map=status_map)
        self.assertTrue(bool(resumo_df.iloc[0]["Feito"]))
        self.assertEqual(resumo_df.iloc[0]["Observação"], "NF 9001")

        prog = npe.calcular_progresso_lote_perda(resumo_df, status_map=status_map)
        self.assertEqual(prog["feitos_qtd"], 1)
        self.assertEqual(prog["pendentes_qtd"], len(notas) - 1)
        self.assertGreater(prog["valor_feito"], 0.0)
        self.assertGreater(prog["valor_pendente"], 0.0)
        self.assertAlmostEqual(prog["valor_feito"] + prog["valor_pendente"], prog["valor_total"], places=2)

        # Serialização + extração retrocompatível (status + filtro)
        payload = npe.serializar_notas_para_historico(notas, status_map=status_map, filtro_checklist="pendentes")
        status_rec = npe.extrair_status_notas_do_historico(payload, resumo_df.to_dict(orient="records"))
        self.assertTrue(status_rec["Nota_Perca_001.txt"]["feito"])
        self.assertEqual(status_rec["Nota_Perca_001.txt"]["obs"], "NF 9001")
        self.assertEqual(npe.extrair_filtro_checklist_do_historico(payload), "pendentes")
        self.assertEqual(npe.extrair_filtro_checklist_do_historico({}), "todas")

        # ZIP somente pendentes deve excluir Nota_Perca_001.txt e preservar numeração Nota_Perca_002.txt!
        zip_pend = npe.gerar_zip_notas_perda(notas, 150.0, 20.0, status_map=status_map, somente_pendentes=True)
        with ZipFile(io.BytesIO(zip_pend), "r") as zf:
            nomes = zf.namelist()
            self.assertNotIn("Nota_Perca_001.txt", nomes)
            self.assertIn("Nota_Perca_002.txt", nomes)
            self.assertIn("Resumo.csv", nomes)
            self.assertIn("Conferencia_Detalhada.xlsx", nomes)

    def test_salvar_ou_atualizar_lote_nota_perda_sem_duplicar(self) -> None:
        import os
        import tempfile
        import data_manager

        orig_db = data_manager.DB_FILE
        orig_dis = os.environ.get("DISABLE_SUPABASE")
        os.environ["DISABLE_SUPABASE"] = "1"
        with tempfile.TemporaryDirectory() as tmpdir:
            data_manager.DB_FILE = os.path.join(tmpdir, "test_np_upd.db")
            data_manager.clear_caches()
            data_manager.init_db()
            try:
                ok1, _, lid = data_manager.salvar_ou_atualizar_lote_nota_perda(
                    titulo="Lote Checklist Teste",
                    origem="Caixaria",
                    operador="Admin",
                    qtd_arquivos=2,
                    qtd_itens=4,
                    valor_total=300.0,
                    valor_alvo=150.0,
                    tolerancia_pct=20.0,
                    resumo=[{"Feito": False, "Arquivo": "Nota_Perca_001.txt", "Valor": 150.0}],
                    payload={"notas": [], "status_notas": {"Nota_Perca_001.txt": {"feito": False}}},
                    lote_id=None,
                )
                self.assertTrue(ok1)
                self.assertIsNotNone(lid)

                ok2, _, lid2 = data_manager.salvar_ou_atualizar_lote_nota_perda(
                    titulo="Lote Checklist Teste",
                    origem="Caixaria",
                    operador="Admin",
                    qtd_arquivos=2,
                    qtd_itens=4,
                    valor_total=300.0,
                    valor_alvo=150.0,
                    tolerancia_pct=20.0,
                    resumo=[{"Feito": True, "Arquivo": "Nota_Perca_001.txt", "Valor": 150.0}],
                    payload={"notas": [], "status_notas": {"Nota_Perca_001.txt": {"feito": True, "obs": "NF 10"}}},
                    lote_id=lid,
                )
                self.assertTrue(ok2)
                self.assertEqual(lid2, lid)
                df_h = data_manager.listar_historico_notas_perda()
                self.assertEqual(len(df_h), 1)
                self.assertIn("NF 10", df_h.iloc[0]["payload_json"])
            finally:
                data_manager.DB_FILE = orig_db
                if orig_dis is None:
                    os.environ.pop("DISABLE_SUPABASE", None)
                else:
                    os.environ["DISABLE_SUPABASE"] = orig_dis
                data_manager.clear_caches()

    def test_fallback_cloud_rendimento_estado_quando_tabela_perda_404(self) -> None:
        import os
        import tempfile
        from unittest.mock import MagicMock, patch
        import data_manager

        orig_db = data_manager.DB_FILE
        orig_reng_db = reng.DB_FILE
        orig_dis = os.environ.get("DISABLE_SUPABASE")
        os.environ["DISABLE_SUPABASE"] = "1"
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_db = os.path.join(tmpdir, "test_fb_cloud.db")
            data_manager.DB_FILE = tmp_db
            reng.DB_FILE = tmp_db
            data_manager.clear_caches()
            reng.clear_state_cache()
            data_manager.init_db()
            reng.init_rendimento_tables()
            try:
                fake_resp_404 = MagicMock(status_code=404, text="Not Found")
                fake_session = MagicMock()
                fake_session.post.return_value = fake_resp_404
                fake_session.patch.return_value = fake_resp_404
                fake_session.get.return_value = fake_resp_404
                fake_session.delete.return_value = fake_resp_404

                with patch.object(data_manager, "is_supabase_rest", return_value=True), \
                     patch.object(data_manager, "get_supabase_credentials", return_value=("https://fake.supabase.co", "key")), \
                     patch.object(data_manager, "get_http_session", return_value=fake_session):
                    ok1, _, lid = data_manager.salvar_ou_atualizar_lote_nota_perda(
                        titulo="Lote Fallback Cloud",
                        origem="Planilha",
                        operador="Admin",
                        qtd_arquivos=2,
                        qtd_itens=4,
                        valor_total=200.0,
                        valor_alvo=100.0,
                        tolerancia_pct=20.0,
                        resumo=[{"Feito": False, "Arquivo": "Nota_Perca_001.txt", "Valor": 100.0}],
                        payload={"notas": [], "status_notas": {"Nota_Perca_001.txt": {"feito": False}}, "filtro_checklist": "pendentes"},
                        lote_id=None,
                    )
                    self.assertTrue(ok1)
                    self.assertEqual(lid, 1)

                    df_h = data_manager.listar_historico_notas_perda()
                    self.assertEqual(len(df_h), 1)
                    self.assertIn("pendentes", df_h.iloc[0]["payload_json"])

                    ok_del, _ = data_manager.excluir_lote_nota_perda(1)
                    self.assertTrue(ok_del)
                    self.assertTrue(data_manager.listar_historico_notas_perda().empty)
            finally:
                data_manager.DB_FILE = orig_db
                reng.DB_FILE = orig_reng_db
                if orig_dis is None:
                    os.environ.pop("DISABLE_SUPABASE", None)
                else:
                    os.environ["DISABLE_SUPABASE"] = orig_dis
                data_manager.clear_caches()
                reng.clear_state_cache()

    def test_excluir_lote_excel_registra_historico_sqlite_e_fallback_cloud(self) -> None:
        import os
        import tempfile
        from unittest.mock import MagicMock, patch
        import data_manager

        orig_db = data_manager.DB_FILE
        orig_reng_db = reng.DB_FILE
        orig_dis = os.environ.get("DISABLE_SUPABASE")
        os.environ["DISABLE_SUPABASE"] = "1"
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_db = os.path.join(tmpdir, "test_exc_hist.db")
            data_manager.DB_FILE = tmp_db
            reng.DB_FILE = tmp_db
            data_manager.clear_caches()
            reng.clear_state_cache()
            data_manager.init_db()
            reng.init_rendimento_tables()
            try:
                # 1) SQLite local
                ok_ins, _, lid = data_manager.salvar_ou_atualizar_lote_nota_perda(
                    titulo="Lote Excel Errado",
                    origem="Planilha",
                    operador="Admin",
                    qtd_arquivos=3,
                    qtd_itens=10,
                    valor_total=950.0,
                    valor_alvo=350.0,
                    tolerancia_pct=20.0,
                    resumo=[{"Feito": True, "Arquivo": "Nota_Perca_001.txt", "Valor": 300.0}],
                    payload={"notas": []},
                    lote_id=None,
                )
                self.assertTrue(ok_ins)
                self.assertIsNotNone(lid)

                ok_ex, _ = data_manager.excluir_lote_nota_perda_com_historico(
                    lote_id=lid,
                    titulo="Lote Excel Errado",
                    origem="Planilha",
                    operador="Admin",
                    motivo="Carregamento de arquivo Excel errado",
                    observacao="Subi planilha do mês anterior",
                    qtd_arquivos=3,
                    qtd_itens=10,
                    valor_total=950.0,
                    notas_concluidas="1/3",
                    valor_ja_lancado=300.0,
                )
                self.assertTrue(ok_ex)
                self.assertTrue(data_manager.listar_historico_notas_perda().empty)

                df_exc = data_manager.listar_historico_exclusoes_notas_perda()
                self.assertEqual(len(df_exc), 1)
                row_e = df_exc.iloc[0]
                self.assertEqual(row_e["titulo"], "Lote Excel Errado")
                self.assertEqual(row_e["motivo"], "Carregamento de arquivo Excel errado")
                self.assertEqual(row_e["observacao"], "Subi planilha do mês anterior")
                self.assertEqual(row_e["notas_concluidas"], "1/3")
                self.assertAlmostEqual(float(row_e["valor_ja_lancado"]), 300.0)
                self.assertAlmostEqual(float(row_e["valor_total"]), 950.0)

                # 2) Fallback cloud (Supabase HTTP 404)
                fake_resp_404 = MagicMock(status_code=404, text="Not Found")
                fake_session = MagicMock()
                fake_session.post.return_value = fake_resp_404
                fake_session.patch.return_value = fake_resp_404
                fake_session.get.return_value = fake_resp_404
                fake_session.delete.return_value = fake_resp_404

                with patch.object(data_manager, "is_supabase_rest", return_value=True), \
                     patch.object(data_manager, "get_supabase_credentials", return_value=("https://fake.supabase.co", "key")), \
                     patch.object(data_manager, "get_http_session", return_value=fake_session):
                    ok_c, _, lid_c = data_manager.salvar_ou_atualizar_lote_nota_perda(
                        titulo="Lote Cloud Excel",
                        origem="Planilha",
                        operador="Admin",
                        qtd_arquivos=2,
                        qtd_itens=4,
                        valor_total=400.0,
                        valor_alvo=200.0,
                        tolerancia_pct=20.0,
                        resumo=[{"Feito": False, "Arquivo": "Nota_Perca_001.txt", "Valor": 200.0}],
                        payload={"notas": []},
                        lote_id=None,
                    )
                    self.assertTrue(ok_c)
                    ok_dc, _ = data_manager.excluir_lote_nota_perda_com_historico(
                        lote_id=lid_c,
                        titulo="Lote Cloud Excel",
                        origem="Planilha",
                        operador="Admin",
                        motivo="Alteração / correção na planilha Excel",
                        observacao="Removido item duplicado",
                        qtd_arquivos=2,
                        qtd_itens=4,
                        valor_total=400.0,
                        notas_concluidas="0/2",
                        valor_ja_lancado=0.0,
                    )
                    self.assertTrue(ok_dc)
                    self.assertTrue(data_manager.listar_historico_notas_perda().empty)

                    df_exc_cloud = data_manager.listar_historico_exclusoes_notas_perda()
                    self.assertEqual(len(df_exc_cloud), 1)
                    self.assertEqual(df_exc_cloud.iloc[0]["titulo"], "Lote Cloud Excel")
                    self.assertEqual(df_exc_cloud.iloc[0]["motivo"], "Alteração / correção na planilha Excel")
            finally:
                data_manager.DB_FILE = orig_db
                reng.DB_FILE = orig_reng_db
                if orig_dis is None:
                    os.environ.pop("DISABLE_SUPABASE", None)
                else:
                    os.environ["DISABLE_SUPABASE"] = orig_dis
                data_manager.clear_caches()
                reng.clear_state_cache()


if __name__ == "__main__":
    unittest.main()
