"""Testes de segurança: hash PBKDF2, remoção de fallback hardcoded, rate-limit e timeout."""

from __future__ import annotations

import os
import time
import unittest
from unittest.mock import patch

from core import auth


class TestAuthSecurity(unittest.TestCase):
    def test_hash_e_verify_password(self) -> None:
        h = auth.hash_password("SenhaForte#2026", iterations=50_000)
        self.assertTrue(h.startswith("pbkdf2_sha256$50000$"))
        self.assertTrue(auth.verify_password("SenhaForte#2026", h))
        self.assertFalse(auth.verify_password("SenhaErrada", h))

    def test_sem_credenciais_nao_aceita_senha_legada_hardcoded(self) -> None:
        with patch.object(auth, "_read_secret", return_value=""):
            ok, msg = auth.authenticate("admin", "jean2026")
            self.assertFalse(ok)
            self.assertIn("não configurada", msg)

    def test_autenticacao_admin_e_operador_via_env(self) -> None:
        h_adm = auth.hash_password("Adm@999", iterations=20_000)
        h_op = auth.hash_password("Bal@123", iterations=20_000)
        env = {
            "ADMIN_PASSWORD_HASH": h_adm,
            "OPERADOR_PASSWORD_HASH": h_op,
            "ADMIN_PASSWORD": "",
            "APP_PASSWORD": "",
            "OPERADOR_PASSWORD": "",
        }
        with patch.dict(os.environ, env, clear=False):
            ok_a, _ = auth.authenticate("admin", "Adm@999")
            ok_o, _ = auth.authenticate("operador", "Bal@123")
            err_cross, _ = auth.authenticate("admin", "Bal@123")
            self.assertTrue(ok_a)
            self.assertTrue(ok_o)
            self.assertFalse(err_cross)

    def test_lockout_apos_5_tentativas(self) -> None:
        sess: dict = {}
        now = 1000.0
        for i in range(4):
            locked, _, rem = auth.record_failed_attempt(sess, now_ts=now + i)
            self.assertFalse(locked)
            self.assertEqual(rem, 4 - i)

        locked, wait_s, _ = auth.record_failed_attempt(sess, now_ts=now + 4)
        self.assertTrue(locked)
        self.assertEqual(wait_s, auth.LOCKOUT_SECONDS)

        is_locked, _ = auth.check_lockout(sess, now_ts=now + 10)
        self.assertTrue(is_locked)
        is_locked_after, _ = auth.check_lockout(sess, now_ts=now + 100)
        self.assertFalse(is_locked_after)

        auth.reset_failed_attempts(sess)
        self.assertEqual(sess["_auth_failed_attempts"], 0)


if __name__ == "__main__":
    unittest.main()
