import unittest
from vigil.yara_externals import DEFAULT_EXTERNALS, file_externals, detect_filetype

try:
    import yara
except ImportError:
    yara = None


class ExternalTests(unittest.TestCase):
    def test_file_values(self):
        self.assertEqual(file_externals("/evidence/Test.DLL"),
                         {"filepath": "/evidence/Test.DLL", "filename": "Test.DLL", "extension": ".dll", "filetype": ""})

    def test_extensionless(self):
        self.assertEqual(file_externals("/evidence/README")["extension"], "")

    @unittest.skipIf(yara is None, "yara-python unavailable")
    def test_runtime_values(self):
        rules = yara.compile(source='rule Example { condition: filename == "Test.DLL" and extension == ".dll" }',
                             externals=DEFAULT_EXTERNALS, includes=False)
        self.assertTrue(rules.match(data=b"test", externals=file_externals("/evidence/Test.DLL")))
        self.assertFalse(rules.match(data=b"test", externals=file_externals("/evidence/Test.txt")))

    def test_binary_formats(self):
        for header, expected in ((b"%PDF-1.7", "PDF"), (b"\x7fELF", "ELF"),
                                 (b"GIF89a", "GIF"), (b"MDMP", "MDMP"),
                                 (b"{\\rtf1", "RTF")):
            self.assertEqual(detect_filetype(header), expected)

    def test_pe_validation(self):
        header = bytearray(128)
        header[:2] = b"MZ"
        header[60:64] = (64).to_bytes(4, "little")
        self.assertEqual(detect_filetype(header), "")
        header[64:68] = b"PE\x00\x00"
        self.assertEqual(detect_filetype(header), "EXE")

    def test_extension_does_not_determine_type(self):
        self.assertEqual(file_externals("fake.exe", b"%PDF-1.7")["filetype"], "PDF")
        self.assertEqual(file_externals("fake.pdf", b"plain text")["filetype"], "")

    @unittest.skipIf(yara is None, "yara-python unavailable")
    def test_filetype_runtime(self):
        rules = yara.compile(source='rule Example { condition: filetype == "PDF" }',
                             externals=DEFAULT_EXTERNALS, includes=False)
        self.assertTrue(rules.match(data=b"%PDF-1.7", externals=file_externals("a.txt", b"%PDF-1.7")))
        self.assertFalse(rules.match(data=b"text", externals=file_externals("a.pdf", b"text")))
