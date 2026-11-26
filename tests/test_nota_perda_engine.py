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


if __name__ == "__main__":
    unittest.main()
