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

    def test_pre_rendimento_nf_fecha_centavos_e_custo_real(self) -> None:
        state = reng.get_default_state()
        peca = state["desossas"]["PA_MASTERBOI"]
        indices = state["pre_rendimento_padrao"]["PA_MASTERBOI"]["indices_pct"]
        snap = reng.calcular_pre_rendimento_nf(406.860, 20.98, peca["cortes"], indices)

        self.assertAlmostEqual(snap["custo_total_nf"], 8535.92, places=2)
        soma_entrada = round(sum(c["custo_est_total"] for c in snap["cortes"]), 2)
        self.assertAlmostEqual(soma_entrada, snap["custo_total_nf"], places=2)

        corte_pa = next(c for c in snap["cortes"] if c["codigo"] == 3366)
        self.assertAlmostEqual(corte_pa["custo_est_kg"], 23.22, delta=0.05)

    def test_multiplas_nfs_saldo_camara_e_virada_ciclo(self) -> None:
        state = reng.get_default_state()
        # Zera pesagens antigas da PA_MASTERBOI e inicia novo ciclo com 2 NFs de custos diferentes
        peca = state["desossas"]["PA_MASTERBOI"]
        for c in peca["cortes"]:
            c["pesagens"] = ""
        peca["perda_apontada_str"] = ""
        peca["nfs_ciclo"] = []

        reng.adicionar_nf_ciclo_pa(state, "PA_MASTERBOI", "140001", 400.0, 20.98)
        reng.adicionar_nf_ciclo_pa(state, "PA_MASTERBOI", "140002", 200.0, 21.60)
        self.assertEqual(len(peca["nfs_ciclo"]), 2)
        self.assertEqual(peca["lote_status"], "em_andamento")

        # Informa 60 kg de caixas intactas na câmara (540 kg efetivamente processados = 90%)
        peca["saldo_camara_intacto_kg"] = 60.0
        for c in peca["cortes"]:
            if c["codigo"] == 3366:
                c["pesagens"] = "420"  # Um pouco menos que os ~429.27 kg previstos
            elif c["codigo"] == 6030:
                c["pesagens"] = "51"   # Um pouco mais que os ~47.41 kg previstos
            elif c["codigo"] == 6032:
                c["pesagens"] = "4.14"
        peca["perda_apontada_str"] = "50"

        rec = reng.calcular_reconciliacao_pa(state, "PA_MASTERBOI")
        self.assertAlmostEqual(rec["peso_bruto_total_kg"], 600.0, places=3)
        self.assertAlmostEqual(rec["peso_processado_kg"], 540.0, places=3)
        self.assertGreater(rec["quebra_extra_kg"], 0.0)
        self.assertTrue(any(cv["codigo_entrada"] == 6030 for cv in rec["conversoes_caixaria"]))

        # Fecha ciclo e verifica virada automática dos 60 kg marcados como já pré-lançados
        ok, _, _ = reng.fechar_ciclo_pa_e_virar_camara(state, "PA_MASTERBOI", "Ciclo Teste Virada", operador="Admin")
        self.assertTrue(ok)
        self.assertEqual(len(peca["nfs_ciclo"]), 1)
        self.assertEqual(peca["nfs_ciclo"][0]["origem_tipo"], "saldo_camara_anterior")
        self.assertTrue(peca["nfs_ciclo"][0]["ja_pre_lancado_erp"])
        self.assertAlmostEqual(peca["nfs_ciclo"][0]["peso_bruto_kg"], 60.0, places=3)
        self.assertAlmostEqual(peca["saldo_camara_intacto_kg"], 0.0, places=3)

    def test_consolidado_bovino_usa_pre_rendimento_em_andamento(self) -> None:
        state = reng.get_default_state()
        peca = state["desossas"]["PA_MASTERBOI"]
        # Simula início de lote: 400 kg pré-lançados, mas apenas 10 kg pesados na banca ainda
        peca["nfs_ciclo"] = []
        for c in peca["cortes"]:
            c["pesagens"] = "10" if c["codigo"] == 6030 else ""
        peca["perda_apontada_str"] = ""
        reng.adicionar_nf_ciclo_pa(state, "PA_MASTERBOI", "150001", 400.0, 20.98)

        bov_aberto = reng.calcular_consolidado_bovino(state)
        self.assertTrue(bov_aberto["pa_mb_em_pre_rendimento"])
        linha_pa = next(l for l in bov_aberto["linhas"] if l["codigo"] == 3366)
        # Sem a proteção, o custo seria distorcido; com Pré-Rendimento ativo, fica estável em ~R$ 23,20
        self.assertAlmostEqual(linha_pa["custo_masterboi"], 23.22, delta=0.10)

        # Ao mudar para fechado, volta a usar estritamente o real da banca
        peca["lote_status"] = "fechado"
        bov_fechado = reng.calcular_consolidado_bovino(state)
        self.assertFalse(bov_fechado["pa_mb_em_pre_rendimento"])

    def test_autocalibragem_media_movel_separada_por_guia(self) -> None:
        state = reng.get_default_state()
        # Arquiva um fechamento com perfil bem distinto apenas em PONTA_AGULHA
        peca_boi = state["desossas"]["PONTA_AGULHA"]
        peca_boi["nfs_ciclo"] = []
        for c in peca_boi["cortes"]:
            if c["codigo"] == 3366:
                c["pesagens"] = "80"
            elif c["codigo"] == 6030:
                c["pesagens"] = "10"
            elif c["codigo"] == 6032:
                c["pesagens"] = "0"
        peca_boi["perda_apontada_str"] = "8"
        reng.adicionar_nf_ciclo_pa(state, "PONTA_AGULHA", "200001", 100.0, 21.00)

        idx_mb_antes = dict(state["pre_rendimento_padrao"]["PA_MASTERBOI"]["indices_pct"])
        ok, _, _ = reng.fechar_ciclo_pa_e_virar_camara(state, "PONTA_AGULHA", "Fechamento Boi Casado", operador="Admin")
        self.assertTrue(ok)

        # PONTA_AGULHA recalibrou para ~80% PA, ~10% Moída, ~8% Perda Apontada e ~2% Perda Verificada; PA_MASTERBOI permaneceu intacta
        idx_boi_depois = state["pre_rendimento_padrao"]["PONTA_AGULHA"]["indices_pct"]
        self.assertAlmostEqual(idx_boi_depois["3366"], 0.80, places=2)
        self.assertAlmostEqual(idx_boi_depois["6030"], 0.10, places=2)
        self.assertAlmostEqual(idx_boi_depois["perda_apontada"], 0.08, places=2)
        self.assertAlmostEqual(idx_boi_depois["perda_verificada"], 0.02, places=2)
        self.assertEqual(state["pre_rendimento_padrao"]["PA_MASTERBOI"]["indices_pct"], idx_mb_antes)

        # Em modo manual, não altera automaticamente
        state["pre_rendimento_padrao"]["PONTA_AGULHA"]["modo_calibragem"] = "manual"
        idx_travado = dict(state["pre_rendimento_padrao"]["PONTA_AGULHA"]["indices_pct"])
        reng.recalibrar_indice_historico_pa(
            state,
            "PONTA_AGULHA",
            amostra_atual={"peso_base": 100.0, "3366": 70.0, "6030": 20.0, "6032": 0.0, "perda_apontada": 7.0, "perda_verificada": 3.0},
        )
        self.assertEqual(state["pre_rendimento_padrao"]["PONTA_AGULHA"]["indices_pct"], idx_travado)

    def test_pre_rendimento_separa_perda_apontada_e_verificada_e_migra_legado(self) -> None:
        state = reng.get_default_state()
        peca = state["desossas"]["PA_MASTERBOI"]
        idx = state["pre_rendimento_padrao"]["PA_MASTERBOI"]["indices_pct"]
        snap = reng.calcular_pre_rendimento_nf(386.82, 22.43, peca["cortes"], idx)

        self.assertAlmostEqual(snap["perda_apontada_est_kg"], 31.518, delta=0.05)
        self.assertAlmostEqual(snap["perda_verificada_est_kg"], 10.873, delta=0.05)
        self.assertAlmostEqual(
            snap["perda_apontada_est_kg"] + snap["perda_verificada_est_kg"],
            snap["quebra_est_kg"],
            places=3,
        )

        # Simula snapshot legado sem perda_apontada_est_kg e valida migração automática
        snap_legado = {k: v for k, v in snap.items() if not k.startswith("perda_")}
        peca["nfs_ciclo"] = [
            {
                "uid": "nf_leg_1",
                "numero_nf": "139263",
                "peso_bruto_kg": 386.82,
                "custo_kg_nf": 22.43,
                "custo_total_nf": 8676.37,
                "origem_tipo": "nf_fornecedor",
                "ja_pre_lancado_erp": True,
                "snapshot_pre_rendimento": snap_legado,
            }
        ]
        reng.ensure_pre_rendimento_schema(state)
        self.assertIn("perda_apontada_est_kg", peca["nfs_ciclo"][0]["snapshot_pre_rendimento"])
        self.assertAlmostEqual(peca["nfs_ciclo"][0]["snapshot_pre_rendimento"]["perda_apontada_est_kg"], 31.518, delta=0.1)

    def test_limpar_banca_na_primeira_nf_e_preservar_na_segunda(self) -> None:
        state = reng.get_default_state()
        peca = state["desossas"]["PA_MASTERBOI"]
        # Estado inicial tem pesagens legadas preenchidas
        self.assertTrue(peca["perda_apontada_str"])

        # 1ª NF com limpar_banca_se_primeira_nf=True zera pesagens antigas
        reng.adicionar_nf_ciclo_pa(state, "PA_MASTERBOI", "139263", 386.82, 22.43, limpar_banca_se_primeira_nf=True)
        self.assertEqual(peca["perda_apontada_str"], "")
        for c in peca["cortes"]:
            self.assertEqual(c["pesagens"], "")

        # Lança pesagem real na banca e adiciona 2ª NF — pesagens da banca devem ser preservadas
        peca["perda_apontada_str"] = "5.5"
        reng.adicionar_nf_ciclo_pa(state, "PA_MASTERBOI", "139264", 200.0, 22.50, limpar_banca_se_primeira_nf=True)
        self.assertEqual(peca["perda_apontada_str"], "5.5")


if __name__ == "__main__":
    unittest.main()
