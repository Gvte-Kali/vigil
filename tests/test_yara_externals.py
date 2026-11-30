import unittest
from vigil.yara_externals import DEFAULT_EXTERNALS, file_externals

try:
    import yara
except ImportError:
    yara = None


class ExternalTests(unittest.TestCase):
    def test_file_values(self):
        self.assertEqual(file_externals("/evidence/Test.DLL"),
                         {"filepath": "/evidence/Test.DLL", "filename": "Test.DLL", "extension": "dll"})

    def test_extensionless(self):
        self.assertEqual(file_externals("/evidence/README")["extension"], "")

    @unittest.skipIf(yara is None, "yara-python unavailable")
    def test_runtime_values(self):
        rules = yara.compile(source='rule Example { condition: filename == "Test.DLL" and extension == "dll" }',
                             externals=DEFAULT_EXTERNALS, includes=False)
        self.assertTrue(rules.match(data=b"test", externals=file_externals("/evidence/Test.DLL")))
        self.assertFalse(rules.match(data=b"test", externals=file_externals("/evidence/Test.txt")))
