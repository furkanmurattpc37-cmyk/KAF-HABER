import unittest
import sys
from pathlib import Path
import datetime as dt
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import update as u
class SourceTests(unittest.TestCase):
    def test_allowed(self):
        self.assertTrue(u.allowed('https://www.tcmb.gov.tr/news','tcmb.gov.tr'))
        self.assertFalse(u.allowed('https://tcmb.gov.tr.example.org/news','tcmb.gov.tr'))
        self.assertFalse(u.allowed('https://tcmb.gov.tr@evil.example/news','tcmb.gov.tr'))
    def test_record(self):
        s={'host':'tcmb.gov.tr','name':'TCMB','category':'Ekonomi'}
        r=u.record(s,'<b>Örnek duyuru</b>','https://www.tcmb.gov.tr/news',u.NOW.isoformat())
        self.assertEqual(r['title'],'Örnek duyuru')
        self.assertEqual(r['kind'],'link')
        self.assertIsNone(u.record(s,'Eski','https://www.tcmb.gov.tr/old',(u.NOW-dt.timedelta(days=30)).isoformat()))
    def test_shell(self):
        p=u.ROOT/'src'/'shell.html'
        self.assertEqual(p.read_text(encoding='utf-8').count('__KAF_NEWS__'),1)
    def test_js_escape(self):
        self.assertNotIn('</script>',u.js({'title':'</script>'}))
if __name__=='__main__':unittest.main()
