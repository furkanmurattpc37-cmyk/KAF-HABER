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
            with patch.object(u,'PUBLIC',root), patch.object(u,'column_catalog',return_value=[]):
                u.render([row])
            article=root/'haber'/'test-link-123'/'index.html'
            self.assertTrue(article.is_file())
            self.assertIn('noindex,follow',article.read_text(encoding='utf-8'))
            self.assertIn('haber-test-link-123',article.read_text(encoding='utf-8'))
            ui=(root/'assets'/'ui.js').read_text(encoding='utf-8')
            self.assertNotIn("x.kind==='link'?x.url",ui)
            self.assertIn("const link=x=>online?'/haber/'",ui)
            self.assertIn('RSS alıntısı',ui)
    def test_rates(self):
        date=u.NOW.strftime('%d.%m.%Y')
        raw=('<Tarih_Date Tarih="'+date+'"><Currency CurrencyCode="USD"><Unit>1</Unit><ForexSelling>40.1</ForexSelling></Currency><Currency CurrencyCode="EUR"><Unit>1</Unit><ForexSelling>45.2</ForexSelling></Currency></Tarih_Date>').encode()
        result=u.parse_rates(raw)
        self.assertEqual(result['rates']['USD'],40.1)
        self.assertEqual(result['rates']['EUR'],45.2)
    def test_metadata_and_sitemap(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        row={'id':'test-release','title':'Test bülteni','date':u.NOW.isoformat(),'source':'Test kurum','category':'Gündem','kind':'release','url':'https://example.org/news','body':['Test metni']}
        with TemporaryDirectory() as tmp, patch.object(u,'PUBLIC',Path(tmp)), patch.dict('os.environ',{'KAF_SITE_URL':'https://example.org'}), patch.object(u,'column_catalog',return_value=[]):
            u.render([row])
            page=(Path(tmp)/'haber/test-release/index.html').read_text(encoding='utf-8')
            self.assertIn('application/ld+json',page)
            self.assertIn('https://example.org/haber/test-release/',page)
            self.assertIn('test-release',(Path(tmp)/'news-sitemap.xml').read_text(encoding='utf-8'))
    def test_release_rss(self):
        from unittest.mock import patch
        from email.utils import format_datetime
        date=format_datetime(u.NOW)
        text=' '.join(['Bülten']*90)
        src={'host':'press.org.tr','name':'PHA RSS','category':'Gündem','url':'https://www.press.org.tr/ajans/rss.xml'}
        raw=('<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><title>Test</title><item><title>Test bülteni</title><link>https://www.press.org.tr/test</link><pubDate>'+date+'</pubDate><content:encoded><![CDATA[<p>'+text+'</p>]]></content:encoded><enclosure url="https://www.press.org.tr/gorsel/test/buyuk" type="image/jpeg" length="1000"/></item></channel></rss>').encode()
        with patch.object(u,'fetch',return_value=raw):
            result=u.release_rss(src)
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]['kind'],'release')
        self.assertTrue(result[0]['image_rights_confirmed'])
    def test_pha_api_adapter(self):
        from unittest.mock import patch
        src={'host':'press.org.tr','name':'PHA API','category':'Gündem','url':'https://www.press.org.tr/api/v1/haberler','type':'pha_api'}
        item={'id':'press-test-1','slug':'test','title':'Test bülteni','summary':'Test spotu','date_published':u.NOW.isoformat(),'content_html':'<p>'+' '.join(['örnek']*90)+'</p>','organization':'Test Kurumu','sectors':[{'slug':'finans','name':'Finans'}],'images':[{'download':'https://www.press.org.tr/gorsel/test/buyuk.jpg'}]}
        with patch.dict('os.environ',{'PHA_API_KEY':'test-placeholder'}), patch.object(u,'load',return_value={}), patch.object(u,'pha_request',return_value={'items':[item],'next':None}) as call:
            rows=u.pha_api(src)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['provider_id'],'press-test-1')
        self.assertEqual(rows[0]['category'],'Ekonomi')
        self.assertEqual(rows[0]['author'],'Test Kurumu')
        self.assertTrue(rows[0]['image_rights_confirmed'])
        self.assertEqual(call.call_count,1)
        self.assertNotIn('test-placeholder',str(rows))
    def test_original_economy_report(self):
        today=u.NOW.date().isoformat()
        yesterday=(u.NOW.date()-dt.timedelta(days=1)).isoformat()
        report=u.economy_report({'date':today,'rates':{'USD':40.0,'EUR':45.0}},{'date':yesterday,'rates':{'USD':39.0,'EUR':44.0}})
        self.assertEqual(report['kind'],'original')
        self.assertEqual(report['author'],'KAF Haber Veri Servisi')
        self.assertIn('40,0000',report['spot'])
        self.assertIn('## Önceki kayıtla karşılaştırma',report['body'])
        self.assertTrue(report['url'].startswith('https://www.tcmb.gov.tr/kurlar/'))
    def test_original_earthquake_report(self):
        item={'id':'example-quake','properties':{'type':'earthquake','status':'reviewed','mag':4.7,'time':int(u.NOW.timestamp()*1000),'url':'https://earthquake.usgs.gov/earthquakes/eventpage/example-quake'},'geometry':{'coordinates':[32.0,39.0,10.0]}}
        rows=u.quake_reports({'features':[item]})
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['kind'],'original')
        self.assertEqual(rows[0]['source'],'USGS')
        item['properties']['status']='automatic'
        self.assertEqual(u.quake_reports({'features':[item]}),[])
    def test_gazette_official_text(self):
        day=u.NOW.date()
        path='/eskiler/'+day.strftime('%Y/%m/%Y%m%d')+'-1.htm'
        title='Örnek Kurumun Eğitim ve Öğretim Yönetmeliği'
        raw=('<html><a href="'+path+'">'+title+'</a><a href="'+path.replace('-1','-2')+'">Kişisel Atama Kararı</a></html>').encode()
        entries=u.gazette_entries(raw,day)
        self.assertEqual(len(entries),1)
        body=('<html><p>Örnek başlık</p><p>MADDE 1 – '+' '.join(['örnek']*90)+'</p><p>MADDE 2 – Yürürlük</p></html>').encode()
        row=u.gazette_report(body,entries[0][0],entries[0][1],day)
        self.assertEqual(row['kind'],'official')
        self.assertEqual(row['source'],'Resmî Gazete')
        self.assertGreater(row['word_count'],90)
        self.assertIn('## Resmî metin',row['body'])
    def test_photo_publication_gate(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from PIL import Image
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            directory=root/'assets'/'photos'
            directory.mkdir(parents=True)
            name='a'*20+'.webp'
            Image.new('RGB',(640,480),'white').save(directory/name,'WEBP')
            row={'id':'test-photo','image':'/assets/photos/'+name,'image_rights_confirmed':True,'image_credit':'Test','image_policy':'https://example.org/license','image_alt':'Test','image_source':'https://example.org/photo'}
            with patch.object(u,'PUBLIC',root):
                self.assertEqual(u.publishable_photos([row]),[row])
                self.assertEqual(u.publishable_photos([dict(row,image=''),dict(row,image_rights_confirmed=False),dict(row,image='/assets/photos/'+'b'*20+'.webp')]),[])
    def test_reviewed_archive(self):
        photo=u.reviewed_archive('LNG tanker')
        self.assertTrue(photo['image_archive'])
        self.assertTrue(photo['image_rights_confirmed'])
        self.assertTrue(photo['image_source'].startswith('https://commons.wikimedia.org/wiki/File:'))
        self.assertIsNone(u.reviewed_archive('unknown'))
    def test_league_report_deduplicates_table(self):
        from unittest.mock import patch
        table=[[i,'Test takım '+str(i),13,40-i] for i in range(1,19)]
        portal={'sport':{'checked':u.NOW.isoformat(),'standings':table}}
        photo={'id':'tff-disiplin-sevkleri-20261201','image_rights_confirmed':True,'image_alt':'TFF arşiv'}
        with patch.object(u,'load',return_value=[photo]):
            row=u.league_report(portal,{})
            self.assertEqual(row['category'],'Spor')
            self.assertEqual(row['kind'],'original')
            self.assertTrue(row['image_rights_confirmed'])
            self.assertIsNone(u.league_report(portal,{row['id']:row}))
            self.assertIsNone(u.league_report({'sport':{'checked':u.NOW.isoformat(),'standings':table[:3]}},{}))
    def test_retain_published_archive(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        import json
        row={'id':'archive-one','title':'Arşiv','category':'Spor','date':'2026-01-01','url':'https://example.org/archive','source':'Test','image_rights_confirmed':True}
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'assets').mkdir()
            (root/'assets'/'news.js').write_text('const KAF_ROWS='+json.dumps([row,dict(row,id='invalid',url='https://example.org/invalid',image_rights_confirmed=False)])+';',encoding='utf-8')
            with patch.object(u,'PUBLIC',root):
                self.assertEqual(u.retain_published_archive([]),[row])
                self.assertEqual(u.retain_published_archive([row]),[row])
    def test_edition_progress_counts_actual_full_text(self):
        rows=[{'category':'Spor','kind':'link','body':[]},{'category':'Spor','kind':'editorial','body':['örnek '*80]}]
        result=u.edition_progress(rows,rows)
        self.assertEqual(result['target'],300)
        self.assertEqual(result['categories']['Spor']['photo_articles'],2)
        self.assertEqual(result['categories']['Spor']['full_text_articles'],1)
        self.assertEqual(result['categories']['Spor']['missing_full_text'],29)
    def test_piha_private_feed(self):
        from email.utils import format_datetime
        secret='private-fixture-token'
        date=format_datetime(u.NOW)
        content='<p>'+'Örnek açıklama metni. '*40+'</p>'
        raw=f'''<rss version="2.0"><channel><title>Fixture</title><link>https://piha.com.tr/</link><description>Test</description><item><title>Örnek ekonomi haberi</title><link>https://panel.piha.com.tr/api?token={secret}</link><guid isPermaLink="false">fixture-one</guid><pubDate>{date}</pubDate><category>Ekonomi</category><description><![CDATA[{content}]]></description><enclosure url="https://panel.piha.com.tr/uploads/photo.jpg" type="image/jpeg" length="100000"/></item></channel></rss>'''.encode()
        rows,diag=u.piha_parse(raw,'',secret)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['category'],'Ekonomi')
        self.assertEqual(rows[0]['url'],'https://piha.com.tr/')
        self.assertTrue(rows[0]['image_rights_confirmed'])
        self.assertNotIn(secret,str(rows))
        no_photo=raw.replace(b'/uploads/photo.jpg',b'/uploads/logo.jpg')
        self.assertEqual(u.piha_parse(no_photo,'',secret)[0],[])
        self.assertEqual(diag['accepted'],1)
    def test_piha_authenticated_photo_never_serialized(self):
        from email.utils import format_datetime
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from PIL import Image
        secret='private-fixture-token'
        date=format_datetime(u.NOW)
        content='<p>'+'Örnek haber metni. '*40+'</p>'
        raw=f'''<rss version="2.0"><channel><title>Fixture</title><link>https://piha.com.tr/</link><description>Test</description><item><title>Örnek spor haberi</title><guid isPermaLink="false">fixture-private</guid><pubDate>{date}</pubDate><category>Spor</category><description>Kısa özet</description><detail><![CDATA[{content}]]></detail><image>https://panel.piha.com.tr/api?token={secret}&amp;image=42</image></item></channel></rss>'''.encode()
        media={}
        rows,diag=u.piha_parse(raw,'spor',secret,media)
        self.assertEqual(len(rows),1)
        row=rows[0]
        self.assertNotIn(secret,str(rows))
        self.assertIn(secret,media[row['id']])
        self.assertNotIn('image_url',row)
        self.assertGreaterEqual(row['word_count'],70)
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            directory=root/'assets'/'photos'
            directory.mkdir(parents=True)
            Image.new('RGB',(640,480),'white').save(directory/row['piha_cache'],'WEBP')
            with patch.object(u,'PUBLIC',root),patch.object(u,'load',return_value={}):
                self.assertEqual(u.piha_private_photos(rows,media,secret)['cached'],1)
                row['image']='/assets/photos/'+row['piha_cache']
                self.assertEqual(u.publishable_photos(rows),rows)
    def test_piha_legacy_http_provider_media(self):
        from email.utils import format_datetime
        secret='private-fixture-token'
        date=format_datetime(u.NOW)
        content='<p>'+'Örnek haber metni. '*40+'</p>'
        def fixture(url):
            return f'''<rss version="2.0"><channel><title>Fixture</title><link>https://piha.com.tr/</link><description>Test</description><item><title>Örnek teknoloji haberi</title><guid isPermaLink="false">fixture-legacy</guid><pubDate>{date}</pubDate><category>Teknoloji</category><detail><![CDATA[{content}]]></detail><image><![CDATA[{url}]]></image></item></channel></rss>'''.encode()
        rows,diag=u.piha_parse(fixture('http://panel.piha.com.tr:80/uploads/photo.jpg'),'teknoloji',secret,{})
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['image_url'],'https://panel.piha.com.tr/uploads/photo.jpg')
        self.assertGreaterEqual(diag['https_upgrades'],1)
        media={}
        rows,diag=u.piha_parse(fixture('http://panel.piha.com.tr/api?token='+secret+'&image=42'),'teknoloji',secret,media)
        self.assertEqual(len(rows),1)
        self.assertNotIn(secret,str(rows))
        self.assertTrue(media[rows[0]['id']].startswith('https://'))
        self.assertEqual(u.piha_parse(fixture('http://panel.piha.com.tr.example.org/photo.jpg'),'teknoloji',secret,{})[0],[])
        rows,diag=u.piha_parse(fixture('https://panel.piha.com.tr/uploads/logo.jpg'),'teknoloji',secret,{})
        self.assertEqual(rows,[])
        self.assertGreaterEqual(diag['image_rejections']['non_article_filename'],1)
        rows,diag=u.piha_parse(fixture('https://panel.piha.com.tr/default/news/2026/abc123.jpg'),'teknoloji',secret,{})
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['image_url'],'https://panel.piha.com.tr/default/news/2026/abc123.jpg')
        rows,diag=u.piha_parse(fixture('https://panel.piha.com.tr/default/news/no-image.png'),'teknoloji',secret,{})
        self.assertEqual(rows,[])
        self.assertGreaterEqual(diag['image_rejections']['non_article_filename'],1)
    def test_column_url_allowlist(self):
        self.assertEqual(u.column_url('https://www.mahfiegilmez.com/2026/12/ornek.html?m=1'), 'https://www.mahfiegilmez.com/2026/12/ornek.html')
        for value in ['https://www.mahfiegilmez.com.evil.example/2026/12/ornek.html','https://www.mahfiegilmez.com@evil.example/2026/12/ornek.html','http://www.mahfiegilmez.com/2026/12/ornek.html','https://www.mahfiegilmez.com/p/uyar.html']:
            self.assertIsNone(u.column_url(value))
    def test_column_body_preserves_text_and_tables(self):
        node=u.lx.fragment_fromstring('<div onclick="alert(1)"><p>'+'Özgün metin. '*120+'</p><table><tr><td colspan="2">Veri</td></tr></table><p>Son paragraf.</p></div>')
        before=u.column_text(node)
        out=u.column_body(node)
        self.assertEqual(u.column_text(u.lx.fromstring(out)),before)
        self.assertIn('colspan="2"',out)
        self.assertNotIn('onclick',out)
        self.assertIn('Son paragraf.',out)
    def test_column_ignores_invisible_blogger_comments(self):
        node=u.lx.fragment_fromstring('<div><p>'+'Özgün metin. '*120+'<!-- Word formatting --> Son cümle.</p></div>')
        before=u.column_text(node)
        out=u.column_body(node)
        self.assertEqual(u.column_text(u.lx.fromstring(out)),before)
        self.assertIn('Son cümle.',out)
        self.assertNotIn('Word formatting',out)
    def test_column_word_footnotes_preserve_text(self):
        node=u.lx.fragment_fromstring('<div><p>'+'Özgün metin. '*120+'<a name="_ednref1" href="file:///C:/draft.docx#_edn1">[1]</a></p><p><a name="_edn1" href="file:///C:/draft.docx#_ednref1">[1]</a> Dipnot.</p></div>')
        before=u.column_text(node)
        out=u.column_body(node)
        self.assertEqual(u.column_text(u.lx.fromstring(out)),before)
        self.assertIn('href="#_edn1"',out)
        self.assertNotIn('file:',out)
    def test_distinct_headlines_preserves_first_record(self):
        rows=[{'id':'new','title':'Süper Lig puan durumu'},{'id':'old','title':'Süper Lig puan durumu'},{'id':'different','title':'Yeni haber'}]
        self.assertEqual([x['id'] for x in u.distinct_headlines(rows)],['new','different'])
    def test_column_rejects_missing_or_unlicensed_content(self):
        for markup in ['<p>Kısa özet</p>','<div><p>'+'Özgün metin. '*120+'</p><img src="https://example.org/image.jpg"></div>','<div><p>'+'Özgün metin. '*120+'</p><a href="javascript:alert(1)">Bağlantı</a></div>']:
            with self.assertRaises(ValueError):
                u.column_body(u.lx.fragment_fromstring(markup))
    def test_column_rejects_incomplete_feed(self):
        from unittest.mock import patch
        title='Özgün başlık'
        full='Özgün yazı. '*120
        raw=('<h3 class="post-title">'+title+'</h3><div class="post-body"><p>'+full+'</p></div>').encode()
        with patch.object(u,'fetch',return_value=raw):
            with self.assertRaises(ValueError):
                u.mahfi_article('https://www.mahfiegilmez.com/2026/12/ornek.html',title,'2026-12-02','<p>Eksik metin</p>')
            row=u.mahfi_article('https://www.mahfiegilmez.com/2026/12/ornek.html',title,'2026-12-02','<p>'+full+'</p>')
        self.assertEqual(row['mode'],'licensed')
        self.assertEqual(row['title'],title)
        self.assertEqual(u.column_text(u.lx.fromstring(row['body_html'])),full.strip())
    def test_old_summary_pages_removed(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            old=root/'yazi'/'0123456789abcdef'/'index.html'
            old.parent.mkdir(parents=True)
            old.write_text('Eski özet')
            with patch.object(u,'PUBLIC',root):
                u.prune_column_pages([])
            self.assertFalse(old.exists())
if __name__=='__main__':unittest.main()
