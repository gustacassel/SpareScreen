"""signing.py: Ed25519 against RFC 8032's own test vectors, and real minisign signatures."""

import unittest

from sparescreen import signing

# RFC 8032, section 7.1: (name, public key, message, signature). The secret keys are left out.
RFC8032 = [
    ("1",
     "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a",
     "",
     (
      "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46b"
      "d25bf5f0595bbe24655141438e7a100b")),
    ("2",
     "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c",
     "72",
     (
      "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c"
      "387b2eaeb4302aeeb00d291612bb0c00")),
    ("3",
     "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025",
     "af82",
     (
      "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc659"
      "4a7c15e9716ed28dc027beceea1ec40a")),
    ("1024",
     "278117fc144c72340f67d0f2316e8386ceffbf2b2428c9c51fef7c597f1d426e",
     (
      "08b8b2b733424243760fe426a4b54908632110a66c2f6591eabd3345e3e4eb98fa6e264bf09efe12ee50f8f54e9f77b1"
      "e355f6c50544e23fb1433ddf73be84d879de7c0046dc4996d9e773f4bc9efe5738829adb26c81b37c93a1b270b20329d"
      "658675fc6ea534e0810a4432826bf58c941efb65d57a338bbd2e26640f89ffbc1a858efcb8550ee3a5e1998bd177e93a"
      "7363c344fe6b199ee5d02e82d522c4feba15452f80288a821a579116ec6dad2b3b310da903401aa62100ab5d1a36553e"
      "06203b33890cc9b832f79ef80560ccb9a39ce767967ed628c6ad573cb116dbefefd75499da96bd68a8a97b928a8bbc10"
      "3b6621fcde2beca1231d206be6cd9ec7aff6f6c94fcd7204ed3455c68c83f4a41da4af2b74ef5c53f1d8ac70bdcb7ed1"
      "85ce81bd84359d44254d95629e9855a94a7c1958d1f8ada5d0532ed8a5aa3fb2d17ba70eb6248e594e1a2297acbbb39d"
      "502f1a8c6eb6f1ce22b3de1a1f40cc24554119a831a9aad6079cad88425de6bde1a9187ebb6092cf67bf2b13fd65f270"
      "88d78b7e883c8759d2c4f5c65adb7553878ad575f9fad878e80a0c9ba63bcbcc2732e69485bbc9c90bfbd62481d9089b"
      "eccf80cfe2df16a2cf65bd92dd597b0707e0917af48bbb75fed413d238f5555a7a569d80c3414a8d0859dc65a46128ba"
      "b27af87a71314f318c782b23ebfe808b82b0ce26401d2e22f04d83d1255dc51addd3b75a2b1ae0784504df543af8969b"
      "e3ea7082ff7fc9888c144da2af58429ec96031dbcad3dad9af0dcbaaaf268cb8fcffead94f3c7ca495e056a9b47acdb7"
      "51fb73e666c6c655ade8297297d07ad1ba5e43f1bca32301651339e22904cc8c42f58c30c04aafdb038dda0847dd988d"
      "cda6f3bfd15c4b4c4525004aa06eeff8ca61783aacec57fb3d1f92b0fe2fd1a85f6724517b65e614ad6808d6f6ee34df"
      "f7310fdc82aebfd904b01e1dc54b2927094b2db68d6f903b68401adebf5a7e08d78ff4ef5d63653a65040cf9bfd4aca7"
      "984a74d37145986780fc0b16ac451649de6188a7dbdf191f64b5fc5e2ab47b57f7f7276cd419c17a3ca8e1b939ae49e4"
      "88acba6b965610b5480109c8b17b80e1b7b750dfc7598d5d5011fd2dcc5600a32ef5b52a1ecc820e308aa342721aac09"
      "43bf6686b64b2579376504ccc493d97e6aed3fb0f9cd71a43dd497f01f17c0e2cb3797aa2a2f256656168e6c496afc5f"
      "b93246f6b1116398a346f1a641f3b041e989f7914f90cc2c7fff357876e506b50d334ba77c225bc307ba537152f3f161"
      "0e4eafe595f6d9d90d11faa933a15ef1369546868a7f3a45a96768d40fd9d03412c091c6315cf4fde7cb68606937380d"
      "b2eaaa707b4c4185c32eddcdd306705e4dc1ffc872eeee475a64dfac86aba41c0618983f8741c5ef68d3a101e8a3b8ca"
      "c60c905c15fc910840b94c00a0b9d0"),
     (
      "0aab4c900501b3e24d7cdf4663326a3a87df5e4843b2cbdb67cbf6e460fec350aa5371b1508f9f4528ecea23c436d94b"
      "5e8fcd4f681e30a6ac00a9704a188a03")),
    ("SHA(abc)",
     "ec172b93ad5e563bf4932c70e1245034c35467ef2efd4d64ebf819683467e2bf",
     (
      "ddaf35a193617abacc417349ae20413112e6fa4e89a97ea20a9eeee64b55d39a2192992a274fc1a836ba3c23a3feebbd"
      "454d4423643ce80e2a9ac94fa54ca49f"),
     (
      "dc2a4459e7369633a52b1bf277839a00201009a3efbf3ecb69bea2186c26b58909351fc9ac90b3ecfdfbc7c66431e030"
      "3dca179c138ac17ad9bef1177331a704")),
]

# The public example of minisign's author (rust-minisign-verify's tests): both sign b"test".
MINISIGN_KEY = "RWQf6LRCGA9i53mlYecO4IzT51TGPpvWucNSCh1CBM0QTaLn73Y7GFO3"
HASHED = """untrusted comment: signature from minisign secret key
RUQf6LRCGA9i559r3g7V1qNyJDApGip8MfqcadIgT9CuhV3EMhHoN1mGTkUidF/z7SrlQgXdy8ofjb7bNJJylDOocrCo8KLzZwo=
trusted comment: timestamp:1556193335\tfile:test
y/rUw2y8/hOUYjZU71eHp/Wo1KZ40fGy2VJEDl34XMJM+TX48Ss/17u3IvIfbVR1FkZZSNCisQbuQY+bHwhEBg==
"""
LEGACY = """untrusted comment: signature from minisign secret key
RWQf6LRCGA9i59SLOFxz6NxvASXDJeRtuZykwQepbDEGt87ig1BNpWaVWuNrm73YiIiJbq71Wi+dP9eKL8OC351vwIasSSbXxwA=
trusted comment: timestamp:1555779966\tfile:test
QtKMXWyYcwdpZAlPF7tE2ENJkRd1ujvKjlj1m9RtHTBnZPa5WKU5uWRs5GoP5M/VqE81QFuMKI5k/SfNQUaOAA==
"""


class Ed25519Test(unittest.TestCase):
    def test_rfc_8032_vectors(self):
        self.assertEqual(len(RFC8032), 5)
        for name, key, message, signature in RFC8032:
            key, message, signature = (bytes.fromhex(part) for part in (key, message, signature))
            with self.subTest(name):
                self.assertTrue(signing.ed25519_verify(key, message, signature))
                self.assertFalse(signing.ed25519_verify(key, message + b"x", signature))
                for spot in (0, 31, 32, 63):  # both halves of the signature count
                    wrong = bytearray(signature)
                    wrong[spot] ^= 1
                    self.assertFalse(signing.ed25519_verify(key, message, bytes(wrong)))
                other = bytes.fromhex(RFC8032[0 if name != "1" else 1][1])
                self.assertFalse(signing.ed25519_verify(other, message, signature))

    def test_refuses_what_the_rfc_says_to(self):
        _, key, message, signature = RFC8032[1]
        key, message, signature = (bytes.fromhex(part) for part in (key, message, signature))
        # The same signature with s + L: valid arithmetic, but not a canonical signature.
        s = int.from_bytes(signature[32:], "little") + signing.L
        self.assertFalse(signing.ed25519_verify(key, message, signature[:32] + s.to_bytes(32, "little")))
        self.assertFalse(signing.ed25519_verify(b"\xff" * 32, message, signature))  # y outside the field
        self.assertFalse(signing.ed25519_verify(b"\x02" + bytes(31), message, signature))  # not on the curve
        self.assertFalse(signing.ed25519_verify(key[:31], message, signature))
        self.assertFalse(signing.ed25519_verify(key, message, signature[:63]))
        self.assertFalse(signing.ed25519_verify(key, message, b""))


class MinisignTest(unittest.TestCase):
    def test_real_signatures(self):
        for signature in (HASHED, LEGACY, HASHED.replace("\n", "\r\n")):
            self.assertTrue(signing.minisign_verify(MINISIGN_KEY, b"test", signature))
            self.assertFalse(signing.minisign_verify(MINISIGN_KEY, b"Test", signature))

    def test_changed_or_malformed(self):
        lines = HASHED.splitlines()
        self.assertTrue(signing.minisign_verify(MINISIGN_KEY, b"test", "\n".join(lines)))
        other_id = "RWQf6LRCGA9i6" + MINISIGN_KEY[13:]
        for key, signature in (
            (MINISIGN_KEY, HASHED.replace("file:test", "file:other")),  # the trusted comment is signed too
            (MINISIGN_KEY, "\n".join([lines[0], LEGACY.splitlines()[1]] + lines[2:])),  # halves of two signatures
            (MINISIGN_KEY, "\n".join(lines[:2])),
            (MINISIGN_KEY, "\n".join([lines[0], "not base64!"] + lines[2:])),
            (MINISIGN_KEY, "\n".join([lines[0], "RUQf"] + lines[2:])),
            (MINISIGN_KEY, ""),
            (MINISIGN_KEY, "<html>Not found</html>"),
            (other_id, HASHED),
            ("", HASHED),
            ("nonsense", HASHED),
            ("\u00e9", HASHED),
        ):
            with self.subTest(key=key, signature=signature[:80]):
                self.assertFalse(signing.minisign_verify(key, b"test", signature))


if __name__ == "__main__":
    unittest.main()
