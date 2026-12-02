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
    def test_press_feed(self):
        from unittest.mock import patch
        import json
        src={'host':'press.org.tr','name':'PHA','category':'Gündem','url':'https://www.press.org.tr/ajans/feed.json'}
        paragraph=' '.join(['örnek']*90)
        item={'title':'Test bülteni','url':'https://www.press.org.tr/test','date_published':u.NOW.isoformat(),'content_html':'<p>'+paragraph+'</p><script>test</script><h2>Başlık</h2><p>Son paragraf</p>','summary':'Spot','tags':['Finans'],'image':'https://www.press.org.tr/gorsel/test/buyuk','_press':{'organization':'Test kurumu'}}
        with patch.object(u,'fetch',return_value=json.dumps({'items':[item]}).encode()):
            rows=u.press_feed(src)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['kind'],'release')
        self.assertEqual(rows[0]['category'],'Ekonomi')
        self.assertIn('## Başlık',rows[0]['body'])
        self.assertTrue(rows[0]['image_rights_confirmed'])
        self.assertNotIn('test',rows[0]['body'])
    def test_every_record_has_internal_page(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        row={'id':'test-link-123','title':'Test haber','date':u.NOW.isoformat(),'source':'Test kaynak','category':'Gündem','kind':'link','url':'https://example.org/news','excerpt':'Kaynağın kısa haber özeti burada.'}
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            with patch.object(u,'PUBLIC',root):
                u.render([row])
            article=root/'haber'/'test-link-123'/'index.html'
            self.assertTrue(article.is_file())
            self.assertIn('noindex,follow',article.read_text(encoding='utf-8'))
            self.assertIn('haber-test-link-123',article.read_text(encoding='utf-8'))
            ui=(root/'assets'/'ui.js').read_text(encoding='utf-8')
            self.assertNotIn("x.kind==='link'?x.url",ui)
            self.assertIn("const link=x=>online?'/haber/'",ui)
            self.assertIn('RSS alıntısı',ui)
if __name__=='__main__':unittest.main()
