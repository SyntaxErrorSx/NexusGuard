import unittest
from nexus_owner_panel import validate_message

class OwnerFormatValidationTests(unittest.TestCase):
    def test_text_format_is_accepted(self):
        self.assertEqual(validate_message({'mode':'servers','format':'text','title':'Aviso','body':'Hola','image':''}), ('servers','text','Aviso','Hola',''))

    def test_embed_is_default_for_legacy_clients(self):
        self.assertEqual(validate_message({'mode':'owners','title':'Aviso','body':'Hola','image':''})[1], 'embed')

    def test_invalid_format_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_message({'mode':'servers','format':'banner','title':'Aviso','body':'Hola','image':''})

if __name__=='__main__':unittest.main()
