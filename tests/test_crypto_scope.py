"""A Taiwan access code must not decrypt the China bundle."""

import base64
import json
import unittest

import publish


class ScopeCryptoTest(unittest.TestCase):
    def test_taiwan_code_cannot_decrypt_china(self):
        full = {
            "exportLabel": "2026/12/2",
            "exportTime": "",
            "exportDay": 20789,
            "firstDay": 20225,
            "snapDates": ["2026-12-02"],
            "pairs": [["Jackie", "一部", ""], ["张鸿仲", "深圳", ""]],
            "nw": [[20700, 0, 3], [20700, 1, 9]],
            "nc": [],
            "md": [],
            "cl": [],
            "al": [],
            "cases": [
                {"id": "tw", "name": "台灣案件", "customer": "甲", "grade": "", "stage": "", "createdDay": 20700, "modifiedDay": 20700, "followDay": None, "nextStep": "", "owner": "Jackie", "unit": "一部", "ex": "", "originalOwner": "", "suggestedOwner": "", "suggestedUnit": "", "modifiedListed": False, "importExcluded": False, "batchEdit": False},
                {"id": "cn", "name": "深圳案件", "customer": "乙", "grade": "", "stage": "", "createdDay": 20700, "modifiedDay": 20700, "followDay": None, "nextStep": "", "owner": "张鸿仲", "unit": "深圳", "ex": "", "originalOwner": "", "suggestedOwner": "", "suggestedUnit": "", "modifiedListed": False, "importExcluded": False, "batchEdit": False},
            ],
            "alerts": [],
            "newCustomers": [],
            "reassignment": {"byOwner": [], "byUnit": []},
            "casesComplete": True,
        }
        tw_key = b"t" * 32
        cn_key = b"c" * 32
        tw_blob = publish.gzip.compress(json.dumps(publish.scope_payload(full, publish.TW), ensure_ascii=False).encode(), mtime=0)
        cn_blob = publish.gzip.compress(json.dumps(publish.scope_payload(full, publish.CN), ensure_ascii=False).encode(), mtime=0)
        tw_nonce, tw_ct = publish.aes_encrypt(tw_key, tw_blob, b"tw")
        cn_nonce, cn_ct = publish.aes_encrypt(cn_key, cn_blob, b"cn")
        salt = b"s" * 16
        code = "Taiwan-code-1"
        email = "jackie@tdk-winhouse.com.tw"
        wrapping = publish.derive_key(email, code, salt)
        secret = json.dumps({"scope": "tw", "name": "Jackie", "role": "user", "key": publish.b64(tw_key)}).encode()
        env_nonce, env_ct = publish.aes_encrypt(wrapping, secret, b"")
        opened = json.loads(publish.aes_decrypt(wrapping, env_nonce, env_ct, b""))
        self.assertEqual(opened["scope"], "tw")
        recovered = base64.b64decode(opened["key"])
        plain = publish.gzip.decompress(publish.aes_decrypt(recovered, tw_nonce, tw_ct, b"tw"))
        self.assertIn("台灣案件", plain.decode())
        with self.assertRaises(Exception):
            publish.aes_decrypt(recovered, cn_nonce, cn_ct, b"cn")
        self.assertNotIn(email, publish.envelope_id(email))
        self.assertEqual(len(publish.envelope_id(email)), 64)


if __name__ == "__main__":
    unittest.main()
