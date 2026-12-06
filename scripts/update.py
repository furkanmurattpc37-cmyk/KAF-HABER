"""KAF Haber: bounded public-source collection and static publishing.
No model API, no Cloudflare runtime code. RSS headlines are links, not copied articles.
Only explicitly approved photographs may be downloaded and republished.
"""
import base64
import concurrent.futures as cf
import datetime as dt
import hashlib
import html
import io
import json
import os
import math
import xml.etree.ElementTree as ET
import re
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit, urlencode, quote
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
from xml.sax.saxutils import escape
import feedparser
from rapidfuzz import fuzz
from PIL import Image, ImageOps
import imagehash
from lxml import html as lx
from trafilatura import extract_metadata

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data'
PUBLIC=ROOT/'public'
UTC=dt.timezone.utc
NOW=dt.datetime.now(UTC)
CATS={'Gündem':'gundem','Ekonomi':'ekonomi','Dünya':'dunya','Politika':'politika','Spor':'spor','Teknoloji':'teknoloji','Sağlık':'saglik','Yaşam':'yasam','Kültür Sanat':'kultur-sanat','Magazin':'magazin','Video':'video'}
def load(name, default=None):
    p=DATA/name
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else default
def save(name, value):
    p=DATA/name; p.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def clean(s):
    return ' '.join(html.unescape(re.sub(r'<[^>]*>',' ',str(s or ''))).split())
def allowed(url, host):
    try:
        p=urlsplit(url); h=p.hostname or ''
        return p.scheme=='https' and not p.username and not p.password and p.port in (None,443) and (h==host or h.endswith('.'+host))
    except ValueError:return False
def fetch(url,host,limit=2_000_000):
    if not allowed(url,host):raise ValueError('Unapproved domain')
    class Redirect(HTTPRedirectHandler):
        def redirect_request(self,req,fp,code,msg,headers,newurl):
            if not allowed(newurl,host):raise ValueError('Redirect outside source domain')
            return super().redirect_request(req,fp,code,msg,headers,newurl)
    with build_opener(Redirect()).open(Request(url,headers={'User-Agent':'KAFHaberSourceReader/1.0 (https://github.com/furkanmurattpc37-cmyk/KAF-HABER)','Accept':'*/*'}),timeout=12) as r:
        if not allowed(r.geturl(),host):raise ValueError('Invalid response URL')
        raw=r.read(limit+1)
    if len(raw)>limit:raise ValueError('Response too large')
    return raw
def when(s):
    try:
        d=dt.datetime.fromisoformat(str(s).replace('Z','+00:00'))
        if d.tzinfo is None:
            if re.fullmatch(r'\d{4}-\d{2}-\d{2}',str(s)):return d.replace(tzinfo=UTC)
            return None
        return d.astimezone(UTC)
    except (ValueError,TypeError):
        try:
            d=parsedate_to_datetime(s)
            return d.astimezone(UTC) if d and d.tzinfo else None
        except (ValueError,TypeError,OverflowError):return None
def record(src,title,url,date,candidate='',max_age_days=14):
    title=clean(title); d=when(date)
    if not d or not NOW-dt.timedelta(days=max_age_days)<=d<=NOW+dt.timedelta(minutes=5):return None
    if not title or len(title)>350 or not allowed(url,src['host']):return None
    p=urlsplit(url);url=urlunsplit((p.scheme,p.netloc,p.path,p.query,''))
    row={'id':hashlib.sha256(url.encode()).hexdigest()[:20],'kind':'link','title':title,'date':str(date) if re.fullmatch(r'\d{4}-\d{2}-\d{2}',str(date)) else d.isoformat(timespec='seconds'),'url':url,'source':src['name'],'category':src['category']}
    if src.get('city'):row['city']=src['city']
    if candidate and allowed(candidate,src['host']):row['image_candidate']=candidate
    return row
def rss(src):
    raw=fetch(src['url'],src['host'])
    if re.search(br'<!\s*(DOCTYPE|ENTITY)',raw,re.I):raise ValueError('DTD rejected')
    parsed=feedparser.parse(raw)
    if not parsed.get('version'):raise ValueError('Not a recognized feed')
    out=[]
    for en in parsed.entries[:30]:
        date=en.get('published') or en.get('updated') or en.get('created')
        if not date:continue
        u=urljoin(src['url'],en.get('link',''))
        candidate=''
        for m in en.get('media_thumbnail',[])+en.get('media_content',[])+en.get('enclosures',[]):
            if m.get('url') or m.get('href'):
                candidate=urljoin(u,m.get('url') or m.get('href'));break
        r=record(src,en.get('title'),u,date,candidate)
        if r:
            # Brief, attributed RSS excerpt, not full republication.
            summary=clean(en.get('summary') or en.get('description'))
            sentences=re.split(r'(?<=[.!?])\s+',summary)
            first=sentences[0] if sentences else ''
            if first and first!=r['title'] and 5<=len(first.split())<=24:
                r['excerpt']=first
            out.append(r)
    return out
def page(src,u):
    raw=fetch(u,src['host'])
    tree=lx.fromstring(raw)
    def meta(key):
        for v in tree.xpath('//meta[@property=$k or @name=$k]/@content',k=key):
            if v:return v
        return ''
    date=meta('article:published_time') or meta('datePublished') or meta('date')
    title=meta('og:title')
    candidate=meta('og:image')
    if not date:
        for value in tree.xpath('//script[@type="application/ld+json"]/text()'):
            try: obj=json.loads(value)
            except ValueError:continue
            stack=[obj]
            while stack:
                item=stack.pop()
                if isinstance(item,list):stack.extend(item)
                elif isinstance(item,dict):
                    typ=item.get('@type',[])
                    if isinstance(typ,str):typ=[typ]
                    if any(t in ('NewsArticle','Article','BlogPosting','ReportageNewsArticle') for t in typ) and item.get('datePublished'):
                        date=item['datePublished'];title=title or item.get('headline','');break
                    stack.extend(v for v in item.values() if isinstance(v,(dict,list)))
                if date:break
            if date:break
    if not date:
        try:
            md=extract_metadata(raw.decode('utf-8','replace'))
            if md:date=md.date;title=title or md.title;candidate=candidate or md.image
        except Exception:pass
    if not date:return None
    # Trafilatura is used only for metadata fallback, not copying the article.
    if not title or not candidate:
        try:
            md=extract_metadata(raw.decode('utf-8','replace'))
            if md:title=title or md.title;candidate=candidate or md.image
        except Exception:pass
    if not title:title=' '.join(tree.xpath('//h1[1]//text()'))
    return record(src,title,u,date,urljoin(u,candidate) if candidate else '')
def discover(src):
    tree=lx.fromstring(fetch(src['url'],src['host']))
    urls=[]
    for href in tree.xpath('//a[@href]/@href'):
        u=urljoin(src['url'],href)
        if allowed(u,src['host']) and re.search(src['pattern'],u) and u not in urls:urls.append(u)
        if len(urls)>=6:break
    out=[]
    for u in urls:
        try:
            item=page(src,u)
            if item:out.append(item)
        except Exception as e:print(src['name'],str(e)[:100])
    return out
def press_feed(src):
    """PHA explicitly licenses publication of its feed texts and supplied photos.
    Preserve attribution and content type; never turn releases into original reporting.
    """
    payload=json.loads(fetch(src['url'],src['host'],5_000_000))
    if not isinstance(payload,dict) or not isinstance(payload.get('items'),list):
        raise ValueError('Invalid PHA JSON feed')
    return press_items(src,payload['items'])

def pha_request(params, key):
    # Never send a secret in a URL, redirect it, log it, or save it to public data.
    url='https://www.press.org.tr/api/v1/haberler?'+urlencode(params)
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self,req,fp,code,msg,headers,newurl):
            raise ValueError('PHA API redirect refused')
    request=Request(url,headers={'Authorization':'Bearer '+key,'Accept':'application/json','User-Agent':'KAFHaberSourceReader/1.0'})
    with build_opener(NoRedirect()).open(request,timeout=15) as response:
        raw=response.read(10_000_001)
    if len(raw)>10_000_000:raise ValueError('PHA API response too large')
    payload=json.loads(raw)
    if not isinstance(payload,dict) or not isinstance(payload.get('items'),list):
        raise ValueError('Invalid PHA API response')
    return payload

def pha_api(src):
    key=os.environ.get('PHA_API_KEY','').strip()
    if not key:raise ValueError('PHA_API_KEY not configured')
    cooldown=load('pha-cooldown.json',{}) or {}
    retry_at=when(cooldown.get('retry_after'))
    if retry_at and NOW<retry_at:raise ValueError('PHA API rate limit cooldown')
    # Use a rolling window so missed runs are recovered. Stable IDs prevent duplicates.
    since=(NOW-dt.timedelta(days=14)).strftime('%Y-%m-%dT%H:%M:%SZ')
    all_items=[]
    diagnostic={'filtered_items':0,'archive_items':0,'archive_total':None,'accepted':0,'invalid_id':0,'rejected':{}}
    try:
        for page in (1,2):
            data=pha_request({'since':since,'adet':100,'sayfa':page},key)
            all_items.extend(data['items'])
            diagnostic['filtered_items']+=len(data['items'])
            if page==1 and not data['items']:
                archive=pha_request({'adet':100,'sayfa':1},key)
                diagnostic['archive_items']=len(archive['items'])
                total=archive.get('total')
                diagnostic['archive_total']=total if isinstance(total,int) else None
                all_items.extend(archive['items'])
                break
            if not data.get('next') or not data['items']:break
    except HTTPError as e:
        if e.code==429:
            value=e.headers.get('Retry-After','') if e.headers else ''
            until=NOW+dt.timedelta(seconds=int(value)) if value.isdigit() else (when(value) or NOW+dt.timedelta(minutes=15))
            save('pha-cooldown.json',{'retry_after':max(until,NOW+dt.timedelta(minutes=15)).isoformat()})
        raise ValueError('PHA API HTTP '+str(e.code)) from None
    normalized=[]
    for item in all_items:
        if not isinstance(item,dict):
            diagnostic['invalid_id']+=1;continue
        identifier=item.get('id')
        if not isinstance(identifier,str) or not identifier or len(identifier)>200:
            diagnostic['invalid_id']+=1;continue
        row=dict(item)
        row['provider_id']=identifier
        # The documented API does not guarantee a public article URL.
        # Use the official public agency page for attribution when absent.
        url=item.get('url')
        row['url']=url if isinstance(url,str) and allowed(url,'press.org.tr') else 'https://www.press.org.tr/ajans'
        row['tags']=[str(v.get('name',''))+' '+str(v.get('slug','')).replace('-',' ') for v in (item.get('sectors') or []) if isinstance(v,dict)]
        if not row.get('image'):
            for media in item.get('images') or []:
                if isinstance(media,dict):
                    candidate=media.get('download') or media.get('url')
                    if isinstance(candidate,str) and allowed(candidate,'press.org.tr') and urlsplit(candidate).path.startswith('/gorsel/'):
                        row['image']=candidate
                        break
        normalized.append(row)
    rows=press_items(src,normalized,limit=200,diagnostic=diagnostic['rejected'])
    diagnostic['accepted']=len(rows)
    save('pha-diagnostic.json',diagnostic)
    return rows

def dedup_key(row):
    return ('pha:'+row['provider_id']) if row.get('provider_id') else row['url']

def press_items(src,items,limit=50,diagnostic=None):
    def rejected(reason):
        if diagnostic is not None:diagnostic[reason]=diagnostic.get(reason,0)+1
    out=[]
    for item in items[:limit]:
        if not isinstance(item,dict):continue
        url=item.get('url') or item.get('external_url') or item.get('id') or ''
        if not isinstance(url,str):continue
        url=urljoin(src['url'],url)
        if not allowed(url,src['host']):continue
        tags=item.get('tags') or []
        tagtext=' '.join(str(t) for t in tags).casefold()
        cat='Gündem'
        for category,terms in [
            ('Spor',('spor','futbol','basketbol','voleybol')),
            ('Sağlık',('sağlık','saglik','medikal','hastane','ilaç')),
            ('Kültür Sanat',('kültür','kultur','sanat','sinema','müzik')),
            ('Teknoloji',('teknoloji','yazılım','bilişim','dijital')),
            ('Ekonomi',('finans','ekonomi','bankacılık','sanayi','otomotiv','emlak','enerji','ihracat','ticaret','iş dünyası')),
            ('Yaşam',('turizm','yaşam','gıda','eğitim','çevre','sosyal')),
        ]:
            if any(t in tagtext for t in terms):cat=category;break
        if src.get('category') in CATS and src['category']!='Gündem' and cat=='Gündem':cat=src['category']
        r=record(dict(src,category=cat),item.get('title'),url,item.get('date_published'))
        if not r:
            d=when(item.get('date_published'))
            rejected('invalid_date' if not d else 'outside_date_window' if not NOW-dt.timedelta(days=14)<=d<=NOW+dt.timedelta(minutes=5) else 'invalid_title_or_url')
            continue
        raw=item.get('content_html') or ''
        if not isinstance(raw,str) or len(raw)>200_000:
            rejected('invalid_content');continue
        blocks=[]
        try:
            doc=lx.fragment_fromstring(raw,create_parent='div')
            for node in doc.xpath('.//script|.//style|.//iframe|.//object|.//form'):
                node.drop_tree()
            for node in doc.xpath('.//p|.//h2|.//h3|.//h4|.//li|.//blockquote'):
                line=clean(node.text_content())
                if line and line not in blocks:
                    blocks.append(('## ' if node.tag in ('h2','h3','h4') else '')+line)
            if not blocks:
                blocks=[clean(doc.text_content())]
        except Exception:
            rejected('html_parse_error');continue
        blocks=[p for p in blocks if p]
        if sum(len(p.split()) for p in blocks)<70:
            rejected('under_70_words');continue
        meta=item.get('_press') or {}
        if not isinstance(meta,dict):meta={}
        authors=item.get('authors') or []
        author=next((v.get('name','') for v in authors if isinstance(v,dict) and v.get('name')), '')
        org=clean(item.get('organization') if isinstance(item.get('organization'),str) else meta.get('organization') if isinstance(meta.get('organization'),str) else author)
        summary=clean(item.get('summary'))
        policy=src.get('reuse_policy','https://www.press.org.tr/ajans/entegrasyon')
        name=src.get('publisher','Press Haber Ajansı (PHA)')
        r.update(kind='release',source=name,author=org or name,body=blocks,spot=summary or blocks[0].removeprefix('## '),content_type='Basın bülteni',reuse_policy=policy,word_count=sum(len(p.split()) for p in blocks))
        if src.get('type')=='pha_api' and item.get('provider_id'):
            r['provider_id']=item['provider_id']
            r['id']='pha-'+hashlib.sha256(item['provider_id'].encode()).hexdigest()[:20]
        image=item.get('image') or ''
        if isinstance(image,str) and allowed(image,src['host']):
            path=urlsplit(image).path
            # Use supplied release media only; never arbitrary page banners/logos.
            permitted=(src['host']=='press.org.tr' and path.startswith('/gorsel/')) or (src['host']=='basinbultenleri.com' and not re.search(r'logo|avatar|favicon|placeholder',path,re.I))
            if permitted:
                r.update(image_url=image,image_host=src['host'],image_source=url,image_rights_confirmed=True,image_policy=policy,image_alt=r['title'],image_credit=(org or 'Basın bülteni sağlayıcısı')+' / '+name)
        out.append(r)
    return out


def release_rss(src):
    raw=fetch(src['url'],src['host'],5_000_000)
    if re.search(br'<!\s*(DOCTYPE|ENTITY)',raw,re.I):raise ValueError('DTD rejected')
    parsed=feedparser.parse(raw)
    if not parsed.get('version'):raise ValueError('Not a recognized release RSS')
    items=[]
    for en in parsed.entries[:35]:
        url=urljoin(src['url'],en.get('link',''))
        if not allowed(url,src['host']):continue
        content=next((v.get('value','') for v in en.get('content',[]) if v.get('value')), '')
        image=''
        for m in en.get('media_content',[])+en.get('enclosures',[])+en.get('media_thumbnail',[]):
            u=m.get('url') or m.get('href') or ''
            typ=m.get('type','')
            if u and (not typ or typ.startswith('image/')):
                image=urljoin(url,u);break
        date=en.get('published') or en.get('updated')
        # On this expressly licensed provider, retrieve release body if RSS is excerpt-only.
        if src['host']=='basinbultenleri.com' and len(clean(content).split())<70:
            try:
                from trafilatura import extract
                page_raw=fetch(url,src['host'])
                body=extract(page_raw.decode('utf-8','replace'),include_comments=False,include_tables=False,favor_precision=True)
                if body:
                    content=''.join('<p>'+html.escape(p)+'</p>' for p in body.splitlines() if p.strip())
            except Exception as e:print('release article',str(e)[:100])
        items.append({'url':url,'title':en.get('title'),'date_published':date,'content_html':content,'summary':en.get('summary',''),'tags':[v.get('term','') for v in en.get('tags',[])],'authors':[{'name':en.get('author','')}],'image':image})
    return press_items(src,items)

PIHA_POLICY='https://piha.com.tr/'
PIHA_ARCHIVE_DAYS=60
PIHA_CATEGORIES={'guncel':'Gündem','gundem':'Gündem','basketbol':'Spor','futbol':'Spor','voleybol':'Spor','ekonomi':'Ekonomi','dunya':'Dünya','siyaset':'Politika','politika':'Politika','spor':'Spor','saglik':'Sağlık','teknoloji':'Teknoloji','bilim-teknoloji':'Teknoloji','kultur-sanat':'Kültür Sanat','kultur ve sanat':'Kültür Sanat','magazin':'Magazin','yasam':'Yaşam','egitim':'Gündem','kamu':'Gündem'}
def piha_category(value):
    import unicodedata
    value=''.join(c for c in unicodedata.normalize('NFKD',str(value).lower().replace('ı','i')) if not unicodedata.combining(c)).strip()
    return PIHA_CATEGORIES.get(value) or PIHA_CATEGORIES.get(value.replace(' ','-'))

def piha_editorial_category(row):
    """Refine general agency coverage using conservative headline-based desk rules."""
    if row.get('source')!='PİHA' or row.get('category')!='Gündem':return row
    title=str(row.get('title','')).replace('İ','i').replace('I','ı').lower()
    rules=[
        ('Sağlık',r'\b(?:hpv|aşısı|aşısında|diş sağlığı|erkek sağlığı|kadın sağlığı|sağlıklı yaşam|diyabet|kanser|organ bağışı|ruh sağlığı|sağlık eğitimi|dijital bağımlılık)\b'),
        ('Kültür Sanat',r'\b(?:sergi|sanatsever\w*|tiyatro\w*|sinema|edebiyat|müze\w*|kütüphane\w*|festival\w*)\b'),
        ('Spor',r'\b(?:sportif gelişim|madalya\w*|basketbol\w*|voleybol\w*|futbol\w*|maraton\w*|sporcu\w*)\b'),
        ('Yaşam',r'\b(?:kent yaşamı\w*|yaşam alanı\w*|engelli birey\w*|engelli öğrenci\w*|çocukların gelişimi\w*|okuma yazma|meslek kapıları\w*|eğitim desteği|öğrenci ulaşım kartı\w*|sıfır atık yarışması|iklim bilinci|yeni ağaç|yerel ürünler|yeni yıl coşkusu|tyt deneme sınavı|lgs adayları\w*|sosyal destek|sosyal yaşam|gönüllü\w*|hayvan dostları\w*|sokak hayvanları\w*)\b'),
    ]
    for category,pattern in rules:
        if re.search(pattern,title):
            row['agency_category']='Gündem'
            row['category']=category
            row['piha_category_basis']='editorial'
            break
    return row

def piha_date(value):
    """Interpret timezone-less dates from the Turkish agency as Türkiye local time."""
    value=str(value or '').strip()
    parsed=when(value)
    if parsed:return parsed
    local=dt.timezone(dt.timedelta(hours=3))
    try:
        d=dt.datetime.fromisoformat(value)
        if d.tzinfo is None:return d.replace(tzinfo=local).astimezone(UTC)
    except ValueError:pass
    for fmt in ('%d.%m.%Y %H:%M:%S','%d.%m.%Y %H:%M','%d/%m/%Y %H:%M:%S','%d/%m/%Y %H:%M','%Y-%m-%d %H:%M:%S'):
        try:return dt.datetime.strptime(value,fmt).replace(tzinfo=local).astimezone(UTC)
        except ValueError:pass
    try:
        d=parsedate_to_datetime(value)
        if d:return (d if d.tzinfo else d.replace(tzinfo=local)).astimezone(UTC)
    except (TypeError,ValueError,OverflowError):pass
    return None

def piha_parse(raw,category,secret,private_media=None):
    if re.search(br'<!\s*(DOCTYPE|ENTITY)',raw,re.I):raise ValueError('PIHA XML DTD rejected')
    parsed=feedparser.parse(raw)
    if not parsed.get('version'):raise ValueError('PIHA response not RSS')
    counts={'received':len(parsed.entries),'accepted':0,'short':0,'no_photo':0,'invalid':0,'image_hosts':{},'image_rejections':{},'invalid_reasons':{},'category_labels':{},'https_upgrades':0,'xml_fields':{},'max_body_words':0}
    # Read nonstandard XML tags too. Diagnostics contain field names and sizes only.
    root=ET.fromstring(raw)
    def tagname(node):
        return node.tag.rsplit('}',1)[-1].lower() if isinstance(node.tag,str) else ''
    xml_items=[v for v in root.iter() if tagname(v) in ('item','entry')]
    body_names={'content','encoded','body','detail','details','description','text','fulltext','full_text','articlebody','article_body','newscontent','news_content','haber','icerik','içerik','metin','haber_metni','habericerik','haber_icerik'}
    image_names={'image','img','photo','picture','resim','foto','fotograf','gorsel','imageurl','image_url','photo_url','thumbnail','enclosure','media'}
    rows=[]
    def safe_url(value):
        if not isinstance(value,str) or not value:return ''
        u=urljoin('https://panel.piha.com.tr/',value)
        if secret and (secret in u or secret in str(value)):return ''
        p=urlsplit(u)
        if not allowed(u,'piha.com.tr') or re.search(r'token|secret|api.?key|auth|signature',p.query,re.I):return ''
        if p.path.rstrip('/') in ('/api','/login'):return ''
        return urlunsplit((p.scheme,p.netloc,p.path,p.query,''))
    def invalid(reason):
        counts['invalid']+=1
        counts['invalid_reasons'][reason]=counts['invalid_reasons'].get(reason,0)+1
    for index,entry in enumerate(parsed.entries[:50]):
        try:
            node=xml_items[index] if index<len(xml_items) else None
            fields=list(node) if node is not None else []
            for f in fields:
                key=tagname(f)
                if re.fullmatch(r'[a-z0-9_.-]{1,60}',key):
                    n=len(' '.join(f.itertext()).split())
                    counts['xml_fields'][key]=max(n,counts['xml_fields'].get(key,0))
            title=clean(entry.get('title'))
            raw_date=next((clean(f.text) for f in fields if tagname(f) in ('pubdate','published','date','updated') and f.text),'')
            date=piha_date(raw_date or entry.get('published') or entry.get('updated') or entry.get('created'))
            link=safe_url(entry.get('link'))
            tags=[v.get('term','') for v in entry.get('tags',[]) if isinstance(v,dict)]
            tags += [clean(f.text) for f in fields if tagname(f)=='category' and f.text]
            explicit_category=next((v for t in tags if (v:=piha_category(t))),None)
            cat=explicit_category or PIHA_CATEGORIES.get(category,'Gündem')
            for label in tags:
                if isinstance(label,str) and re.fullmatch(r'[\w -]{1,40}',label) and (not secret or secret not in label):
                    counts['category_labels'][label]=counts['category_labels'].get(label,0)+1
            versions=[v.get('value','') for v in entry.get('content',[]) if isinstance(v,dict)]+[entry.get('summary','')]
            for f in fields:
                if tagname(f) in body_names:
                    versions.append((f.text or '')+''.join(ET.tostring(c,encoding='unicode') for c in f))
            body=[]; words=0; inline_images=[]
            for content in versions:
                if not isinstance(content,str) or not content.strip() or len(content)>250000:continue
                try:doc=lx.fragment_fromstring(html.unescape(content),create_parent='div')
                except (ValueError,TypeError):continue
                for el in doc.xpath('.//script|.//style|.//iframe|.//object|.//form'):el.drop_tree()
                blocks=[]
                for el in doc.xpath('.//p|.//h2|.//h3|.//h4|.//li|.//blockquote'):
                    line=clean(el.text_content())
                    if line and line not in blocks:blocks.append(('## ' if el.tag in ('h2','h3','h4') else '')+line)
                if not blocks:blocks=[clean(doc.text_content())]
                n=sum(len(p.split()) for p in blocks)
                inline_images+=doc.xpath('.//img/@src|.//img/@data-src')
                if n>words:body=blocks;words=n
            counts['max_body_words']=max(words,counts['max_body_words'])
            if words<70:counts['short']+=1;continue
            # Only the authenticated publisher feed's explicit article media is eligible.
            candidates=[]
            for m in entry.get('media_content',[])+entry.get('enclosures',[])+entry.get('media_thumbnail',[]):
                typ=m.get('type','')
                if not typ or typ.startswith('image/'):candidates.append(m.get('url') or m.get('href') or '')
            for f in fields:
                if tagname(f) in image_names:
                    for child in f.iter():
                        candidates.extend(child.get(k,'') for k in ('url','href','src'))
                        value=(child.text or '').strip()
                        if value.startswith(('https://','http://','/')):candidates.append(value)
            # Prefer the RSS item's designated cover to images embedded in the article body.
            explicit_candidates=set(c for c in candidates if isinstance(c,str) and c)
            candidates+=inline_images
            image=''; private_image=''
            def reject(reason):
                counts['image_rejections'][reason]=counts['image_rejections'].get(reason,0)+1
            for candidate in candidates:
                if not isinstance(candidate,str) or not candidate:continue
                host=urlsplit(urljoin('https://panel.piha.com.tr/',candidate)).hostname or ''
                if re.fullmatch(r'[a-zA-Z0-9.-]{1,150}',host):
                    counts['image_hosts'][host]=counts['image_hosts'].get(host,0)+1
                full=urljoin('https://panel.piha.com.tr/',html.unescape(candidate.strip()))
                p=urlsplit(full)
                # Upgrade only the provider's own legacy HTTP media URLs. Never send tokens over HTTP.
                if p.scheme=='http' and p.hostname in ('panel.piha.com.tr','piha.com.tr','www.piha.com.tr') and not p.username and not p.password and p.port in (None,80):
                    full=urlunsplit(('https',p.hostname,p.path,p.query,''))
                    p=urlsplit(full)
                    counts['https_upgrades']+=1
                # A CMS folder such as /default/news/ or /banner-images/ is not a filename.
                # For explicitly supplied cover media, check the actual basename, not its folder.
                filename=p.path.rstrip('/').rsplit('/',1)[-1].lower()
                stem=filename.rsplit('.',1)[0]
                placeholder=re.search(r'(?:^|[-_.])(?:logo|avatar|favicon|placeholder|banner|default|no[-_]?image|no[-_]?photo)(?:$|[-_.])',stem)
                if placeholder or (candidate not in explicit_candidates and re.search(r'logo|avatar|favicon|placeholder|banner|default|no.?image',p.path,re.I)):
                    reject('non_article_filename' if placeholder else 'non_article_inline_path');continue
                u=safe_url(full)
                if u:
                    image=u;break
                # Private provider image URLs stay in memory, never in repository data.
                if private_media is not None and allowed(full,'piha.com.tr') and p.hostname=='panel.piha.com.tr' and p.path not in ('/','/login'):
                    private_image=private_image or full
                else:
                    reject('unapproved_host_or_scheme' if not allowed(full,'piha.com.tr') else 'unsafe_or_unsupported_provider_url')
            if not image and not private_image:counts['no_photo']+=1;continue
            # Reject any record which would persist its private subscription credential.
            if secret and secret in json.dumps([title,body,tags,entry.get('author','')],ensure_ascii=False):invalid('credential_in_content');continue
            if not date:invalid('unrecognized_date');continue
            if not NOW-dt.timedelta(days=PIHA_ARCHIVE_DAYS)<=date<=NOW+dt.timedelta(minutes=5):invalid('date_outside_window');continue
            if not title or len(title)>350:invalid('invalid_title');continue
            r=record({'name':'PİHA','category':cat,'host':'piha.com.tr'},title,link or PIHA_POLICY,date.isoformat(),max_age_days=PIHA_ARCHIVE_DAYS)
            if not r:invalid('record_validation');continue
            raw_guid=next((clean(f.text) for f in fields if tagname(f) in ('guid','id') and f.text),'')
            guid=str(raw_guid or entry.get('id') or (title+'|'+date.isoformat()))
            if secret and secret in guid:guid=title
            provider_id='piha:'+hashlib.sha256(guid.encode()).hexdigest()[:24]
            r.update(id=provider_id.replace(':','-'),provider_id=provider_id,kind='release',source='PİHA',author='PİHA',content_type='Ajans haberi',reuse_policy=PIHA_POLICY,body=body,spot=body[0].removeprefix('## '),word_count=words,image_url=image,image_host=urlsplit(image).hostname,image_source=link or PIHA_POLICY,image_rights_confirmed=True,image_policy=PIHA_POLICY,image_alt=title,image_credit='PİHA / Abone haber akışı')
            if not image and private_image:
                r.pop('image_url',None);r.pop('image_host',None)
                r['piha_cache']=hashlib.sha256(('piha-photo:'+r['id']).encode()).hexdigest()[:20]+'.webp'
                private_media[r['id']]=private_image
            r['piha_category_basis']='source' if explicit_category else ('feed' if category else 'general')
            rows.append(r);counts['accepted']+=1
        except Exception as exc:
            # Log only exception class, never content, credentials, or URLs.
            invalid('exception_'+type(exc).__name__)
    return rows,counts

def piha_private_photos(rows,media,secret):
    directory=PUBLIC/'assets'/'photos'
    directory.mkdir(parents=True,exist_ok=True)
    counts={'cached':0,'downloaded':0,'failed':0,'queued':0}
    prior=load('content-quality.json',{}) or {}
    category_counts=prior.get('published_categories',{})
    attempts=0
    stopped=False
    Image.MAX_IMAGE_PIXELS=32_000_000
    class MediaRedirect(HTTPRedirectHandler):
        def redirect_request(self,req,fp,code,msg,headers,newurl):
            # Never forward private credentials to a third-party domain.
            if not allowed(newurl,'piha.com.tr'):raise ValueError('PIHA media redirect refused')
            return super().redirect_request(req,fp,code,msg,headers,newurl)
    for row in sorted(rows,key=lambda x:category_counts.get(x['category'],0)):
        url=media.get(row['id'],'')
        name=row.get('piha_cache','')
        if not url or not re.fullmatch(r'[a-f0-9]{20}\.webp',name):continue
        p=directory/name
        if p.exists():
            try:
                with Image.open(p) as im:
                    if im.format!='WEBP' or min(im.size)<320:raise ValueError('invalid cache')
                    im.verify()
                counts['cached']+=1;continue
            except Exception:p.unlink(missing_ok=True)
        if stopped or attempts>=24:
            counts['queued']+=1;continue
        if not allowed(url,'piha.com.tr') or urlsplit(url).hostname!='panel.piha.com.tr':continue
        attempts+=1
        try:
            req=Request(url,headers={'User-Agent':'KAFHaberSourceReader/1.0','Accept':'image/*'})
            with build_opener(MediaRedirect()).open(req,timeout=8) as response:
                raw=response.read(10_000_001)
            if len(raw)>10_000_000:raise ValueError('media too large')
            with Image.open(io.BytesIO(raw)) as im:
                if im.format not in ('JPEG','PNG','WEBP') or min(im.size)<320:raise ValueError('invalid media')
                im=ImageOps.exif_transpose(im).convert('RGB')
                im.thumbnail((1600,1600))
                buf=io.BytesIO();im.save(buf,'WEBP',quality=78,method=4)
                if len(buf.getvalue())>1_800_000:raise ValueError('media too large')
                p.write_bytes(buf.getvalue())
            counts['downloaded']+=1
        except HTTPError as exc:
            counts['failed']+=1
            if exc.code in (429,503):stopped=True
        except Exception:
            counts['failed']+=1
    return counts

def piha_feed(src):
    secret=os.environ.get('PIHA_API_TOKEN','').strip()
    if not secret:return []
    state=load('piha-state.json',{}) or {}
    retry=when(state.get('retry_after'))
    if retry and NOW<retry:return []
    # The live diagnostics show yasam returns the generic feed; avoid spending a slot on it.
    categories=['gundem','ekonomi','dunya','siyaset','spor','saglik','teknoloji','kultur-sanat','magazin','egitim','kamu']
    cursor=int(state.get('cursor',0))%len(categories)
    progress=load('edition-progress.json',{}) or {}
    full_counts={k:v.get('full_text_articles',0) for k,v in progress.get('categories',{}).items()}
    # Prioritize desks below their target, and rotate among them instead of
    # repeatedly polling the same two slow or exhausted feeds.
    rotated=[categories[(cursor+i)%len(categories)] for i in range(len(categories))]
    sequence=int(state.get('sequence',0))+1
    last_polled=state.get('last_polled',{}) or {}
    deficit=[c for c in rotated if full_counts.get(PIHA_CATEGORIES[c],0)<30]
    pool=deficit if len(deficit)>=3 else rotated
    priority=sorted(pool,key=lambda c:(last_polled.get(c,0)>=sequence-1 and c in last_polled,full_counts.get(PIHA_CATEGORIES[c],0)>=30,last_polled.get(c,0),full_counts.get(PIHA_CATEGORIES[c],0)))
    selected=['']+priority[:3]
    report={}
    rows={}
    private_media={}
    latest_ids=set()
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self,req,fp,code,msg,headers,newurl):
            raise ValueError('PIHA redirect refused')
    for cat in selected:
        params={'token':secret}
        if cat:params['category']=cat
        try:
            req=Request('https://panel.piha.com.tr/api?'+urlencode(params),headers={'User-Agent':'KAFHaberSourceReader/1.0','Accept':'application/rss+xml, application/xml, text/xml'})
            with build_opener(NoRedirect()).open(req,timeout=15) as response:
                raw=response.read(6_000_001)
            if len(raw)>6_000_000:raise ValueError('PIHA response too large')
            items,counts=piha_parse(raw,cat,secret,private_media)
            report[cat or 'latest']=counts
            if cat:last_polled[cat]=sequence
            ids={item['id'] for item in items}
            if not cat:latest_ids=ids
            overlap=len(ids & latest_ids)/max(1,len(ids))
            counts['latest_overlap_percent']=round(100*overlap) if cat else 100
            # Some unsupported category filters return the generic feed unchanged.
            # Never relabel a generic headline just because a different filter was requested.
            if cat and overlap>=0.5:
                counts['generic_feed_detected']=True
                for item in items:
                    if item.get('piha_category_basis')!='source':
                        item['category']='Gündem'
                        item['piha_category_basis']='general'
            for item in items:
                previous=rows.get(item['id'])
                if not previous or (previous.get('piha_category_basis')!='source' and item.get('piha_category_basis')=='source'):
                    rows[item['id']]=item
        except HTTPError as exc:
            report[cat or 'latest']={'http_status':exc.code}
            if exc.code in (401,403,429,503):
                value=exc.headers.get('Retry-After','') if exc.headers else ''
                until=NOW+dt.timedelta(seconds=max(900,int(value))) if value.isdigit() else (when(value) or NOW+dt.timedelta(hours=2))
                state['retry_after']=max(until,NOW+dt.timedelta(minutes=15)).isoformat()
                break
        except Exception:
            # Never print the request URL or exceptions which might contain the token.
            report[cat or 'latest']={'error':'RSS fetch or parse failed'}
    state['cursor']=(cursor+1)%len(categories)
    state['sequence']=sequence
    state['last_polled']=last_polled
    save('piha-state.json',state)
    media_counts=piha_private_photos(list(rows.values()),private_media,secret)
    save('piha-diagnostic.json',{'checked':NOW.isoformat(),'feeds':report,'unique_accepted':len(rows),'private_media':media_counts})
    return list(rows.values())

def collect():
    old=load('feed.json',[]) or []
    seed=load('seed.json',[]) or []
    known={x['id']:x for x in old}
    health={}
    with cf.ThreadPoolExecutor(max_workers=4) as pool:
        tasks={pool.submit(piha_feed if src['type']=='piha_feed' else pha_api if src['type']=='pha_api' else press_feed if src['type']=='press_json' else release_rss if src['type']=='release_rss' else rss if src['type']=='rss' else discover,src):src for src in load('sources.json',[])}
        for job in cf.as_completed(tasks):
            src=tasks[job]
            try:
                items=job.result();health[src['name']]={'ok':True,'count':len(items)}
                for x in items:
                    prev=known.get(x['id'])
                    if not prev or prev.get('kind')!='release' or (x.get('kind')=='release' and x.get('word_count',0)>=prev.get('word_count',0)):known[x['id']]=x
            except Exception as e:health[src['name']]={'ok':False,'error':str(e)[:180]}
    for row in known.values():piha_editorial_category(row)
    unique=[]; urls={dedup_key(x) for x in seed}; recent={}
    seed_ids={x['id'] for x in seed}
    for x in seed:
        recent.setdefault(x['category'],[]).append(x['title'].casefold())
    for x in sorted(known.values(),key=lambda x:(x.get('kind')=='release',x['date']),reverse=True):
        if x['id'] in seed_ids or dedup_key(x) in urls:continue
        t=x['title'].casefold(); group=recent.setdefault(x['category'],[])
        if any(fuzz.ratio(t,y)>=94 for y in group[:180]):continue
        group.append(t);urls.add(dedup_key(x));unique.append(x)
        if len(unique)>=2500:break
    save('feed.json',unique)
    save('health.json',health)
    print('SOURCE HEALTH',json.dumps(health,ensure_ascii=False))
    return seed+unique
# Explicit subject mapping: archive photos describe a named subject, never an unrelated event.
PHOTO_TOPICS=[
    (r'\b(?:tcmb|merkez bankası|gösterge kurları|döviz kurları)\b','Turkish lira banknotes',('turkish','lira'),'Türk lirası banknotları'),
    (r'\b(?:altın fiyatları|gram altın|altının gramı)\b','gold bullion bars',('gold','bar'),'Altın külçeleri'),
    (r'\b(?:lng|sıvılaştırılmış doğal gaz)\b','LNG tanker',('lng','tanker'),'LNG taşıyan gemi'),
    (r'\b(?:bist 100|borsa istanbul)\b','Borsa Istanbul building',('borsa','istanbul'),'Borsa İstanbul binası'),
    (r'\b(?:tbmm|türkiye büyük millet meclisi)\b','Grand National Assembly Turkey building',('assembly','turkey'),'TBMM binası'),
    (r'\b(?:tff|türkiye futbol federasyonu)\b','TFF Riva facility',('tff','riva'),'TFF Riva tesisleri'),
    (r'\b(?:kemeraltı)\b','Izmir Kemeralti bazaar',('kemeralti',),'İzmir Kemeraltı Çarşısı'),
    (r'\b(?:sgk|sosyal güvenlik kurumu)\b','Sosyal Guvenlik Kurumu building',('guvenlik','kurumu'),'SGK binası'),
    (r'\b(?:fuji dağı|fuji dağı’nda)\b','Mount Fuji photograph',('fuji',),'Fuji Dağı'),
    (r'\b(?:himalayalar|himalaya zirveleri)\b','Himalayas mountain photograph',('himalaya',),'Himalayalar'),
    (r'\b(?:millet kütüphanesi)\b','Presidential National Library Ankara',('library','ankara'),'Millet Kütüphanesi'),
    (r'\b(?:atatürk kültür merkezi)\b','Ataturk Cultural Center Istanbul',('cultural','istanbul'),'Atatürk Kültür Merkezi'),
    (r'\b(?:galatasaray)\b','Galatasaray stadium Rams Park',('stadium','galatasaray'),'Galatasaray stadyumu'),
    (r'\b(?:fenerbahçe)\b','Fenerbahce stadium Sukru Saracoglu',('saracoglu',),'Fenerbahçe stadyumu'),
    (r'\b(?:trabzonspor)\b','Trabzonspor Senol Gunes stadium',('stadium','trabzon'),'Trabzonspor stadyumu'),
    (r'\b(?:beşiktaş)\b','Besiktas Vodafone Park stadium',('vodafone','park'),'Beşiktaş stadyumu'),
    (r'\b(?:ayasofya)\b','Hagia Sophia exterior photograph',('hagia','sophia'),'Ayasofya dış görünümü'),
    (r'\b(?:mevlana|şeb-i arus|şebi arus)\b','Mevlana Museum Konya',('mevlana','konya'),'Konya Mevlana Müzesi'),
    (r'\b(?:perge|pergede)\b','Perge ancient city Antalya',('perge',),'Perge Antik Kenti'),
    (r'\b(?:togg t10x)\b','Togg T10X automobile',('togg','t10x'),'Togg T10X otomobil'),
    (r'\b(?:beyaz eşya|elektrikli ev aletleri)\b','Household washing machines exhibition',('washing','machine'),'Çamaşır makineleri'),
    (r'\b(?:rüzgâr türbinleri|rüzgar türbinleri|rüzgâr enerjisi|rüzgar enerjisi)\b','Wind turbines Turkey',('wind','turkey'),'Türkiye’de rüzgâr türbinleri'),
    (r'\b(?:van gölü)\b','Lake Van Turkey',('lake','van'),'Van Gölü'),
    (r'\b(?:istanbul simidi)\b','Simit Istanbul',('simit',),'Simit'),
    (r'\b(?:kızılelma)\b','Bayraktar Kizilelma aircraft',('kizilelma',),'Bayraktar Kızılelma hava aracı'),
    (r'\b(?:112 acil sağlık|ambulans filosu)\b','Turkey Ministry of Health emergency ambulance',('ambulance','turkey'),'Türkiye’de acil sağlık ambulansı'),
    (r'\b(?:candan erçetin)\b','Candan Ercetin concert',('candan','ercetin'),'Candan Erçetin'),
    (r'\b(?:boğaziçi üniversitesi)\b','Bogazici University campus',('bogazici',),'Boğaziçi Üniversitesi kampüsü'),
    (r'\b(?:süper kupa|süper lig puan durumu)\b','TFF Riva facility',('tff','riva'),'TFF Riva tesisleri'),
]
def archive_topic(row):
    title=row['title'].lower().replace('i\u0307','i')
    # Do not decorate sensitive incidents, criminal allegations or casualties with unrelated archives.
    if re.search(r'öl[üu]m|öldü|yaral|katliam|cinayet|saldırı|tutuk|gözaltı|suç|dolandır|kaza|yangın|deprem|yolsuzluk|istismar|sakatlık|sakatlandı|hastalık|kalp krizi|nakil|boşanma|iddia|soruşturma|itham|istifa|tepki|yasak|ceza|tehdit',title):return None
    for pattern,query,need,label in PHOTO_TOPICS:
        if re.search(pattern,title,re.I):return query,need,label
    return None

def commons_photo(payload,need,label):
    import unicodedata
    def norm(v):
        return ''.join(c for c in unicodedata.normalize('NFKD',clean(v).lower().replace('ı','i')) if not unicodedata.combining(c))
    for page in payload.get('query',{}).get('pages',[]):
        title=page.get('title','')
        if not all(t in norm(title) for t in need):continue
        info=(page.get('imageinfo') or [{}])[0]
        if info.get('mime')!='image/jpeg' or info.get('width',0)<800 or info.get('height',0)<400:continue
        meta=info.get('extmetadata',{})
        val=lambda k:clean(meta.get(k,{}).get('value',''))
        if val('Restrictions'):continue
        license_url=val('LicenseUrl').replace('http://','https://')
        if license_url not in ('https://creativecommons.org/licenses/by/4.0/','https://creativecommons.org/licenses/by-sa/4.0/','https://creativecommons.org/licenses/by/3.0/','https://creativecommons.org/licenses/by-sa/3.0/','https://creativecommons.org/publicdomain/zero/1.0/'):continue
        author=val('Artist')
        url=info.get('url','');source=info.get('descriptionurl','')
        if not author or not allowed(url,'upload.wikimedia.org') or not source.startswith('https://commons.wikimedia.org/wiki/File:'):continue
        return {'image_url':url,'image_host':'upload.wikimedia.org','image_source':source,'image_credit':author+' / Wikimedia Commons (WebP boyutlandırma)','image_alt':label+' – arşiv fotoğrafı','image_policy':license_url,'image_archive':True,'image_rights_confirmed':True,'image_match':'named_subject'}
    return None

# Individually reviewed photos; exact subject only, never an event-specific claim.
REVIEWED_ARCHIVES={
    'Turkish lira banknotes':('TC_Merkez_Bankas%C4%B1_arka_cephe.JPG','f/f5','Vikiçizer','TCMB Ankara binası, 2014','https://creativecommons.org/licenses/by-sa/3.0/'),
    'LNG tanker':('Armada_LNG_Mediterrana_-_front_view.jpg','6/6e','Rios','Armada LNG Mediterrana, Malta, Şubat 2026','https://creativecommons.org/licenses/by-sa/4.0/'),
    'gold bullion bars':('Gold_bullion_1.jpg','5/52','Szaaman','Altın külçesi, 2009','https://commons.wikimedia.org/wiki/Template:PD-self'),
}
def reviewed_archive(query):
    item=REVIEWED_ARCHIVES.get(query)
    if not item:return None
    file,folder,author,alt,license_url=item
    return {'image_url':'https://upload.wikimedia.org/wikipedia/commons/'+folder+'/'+file,'image_host':'upload.wikimedia.org','image_source':'https://commons.wikimedia.org/wiki/File:'+file,'image_credit':author+' / Wikimedia Commons (WebP boyutlandırma)','image_alt':alt+' – arşiv fotoğrafı','image_policy':license_url,'image_archive':True,'image_rights_confirmed':True,'image_match':'reviewed_subject'}

def publishable_photos(rows):
    """Only verified, local, actually decodable photos enter the public edition."""
    ready=[]
    for row in rows:
        path=row.get('image','')
        if not row.get('image_rights_confirmed') or not all(row.get(k) for k in ('image_credit','image_policy','image_alt','image_source')):continue
        if not re.fullmatch(r'/assets/photos/[a-f0-9]{20}\.webp',path):continue
        try:
            with Image.open(PUBLIC/path.lstrip('/')) as im:
                if im.format!='WEBP' or min(im.size)<320:continue
                im.verify()
        except Exception:continue
        ready.append(row)
    return ready

def prune_unpublished_pages(ready):
    # The generated article pages are rebuilt from the filtered public edition.
    keep={r['id'] for r in ready}
    directory=PUBLIC/'haber'
    if not directory.exists():return
    for p in directory.glob('*/index.html'):
        if re.fullmatch(r'[a-z0-9-]{1,100}',p.parent.name) and p.parent.name not in keep:
            p.unlink()
            if not any(p.parent.iterdir()):p.parent.rmdir()

# Individually reviewed archive photographs, matched only to the indicated topics.
EDITOR_PHOTOS=[["^altın fiyatlarında son durum$","Gold bullion bars.jpg","Stevebidmead","Altın külçeleri, 2018","https://creativecommons.org/publicdomain/zero/1.0/","Ekonomi"],["Bakan Bayraktar: Türkiye, LNG","Aristarchos LNG Tanker.jpg","Andrew Bone","Aristarchos LNG tankeri, 9 Nisan 2026","https://creativecommons.org/licenses/by/4.0/","Ekonomi"],["Togg T10X dört aydır","Togg T10X, Istanbul (P1180131).jpg","Matti Blume (MB-one)","Togg T10X, İstanbul, Mart 2024","https://creativecommons.org/licenses/by-sa/4.0/","Ekonomi"],["Bakan Fidan NATO toplantısına","Hakan Fidan (2025).jpg","Kremlin.ru","Hakan Fidan, 26 Mayıs 2025","https://creativecommons.org/licenses/by/4.0/","Politika"],["Boğaziçi Üniversitesi, Vrije","Bogaziçi Üniversitesi - Hisar Kampüsü.jpg","Yashfaahmad123","Boğaziçi Üniversitesi Hisar Kampüsü, 2025","https://creativecommons.org/publicdomain/zero/1.0/","Gündem"],["ODTÜ, Ekrem İmamoğlu","ODTU.jpg","Mistiqueman","ODTÜ Mimarlık Fakültesi, 2012","https://creativecommons.org/licenses/by-sa/3.0/","Gündem"],["Baklava ve keçe yapımı","Baklavas and sarmas.jpg","E4024","Baklava ve sarma tatlıları, 2017","https://creativecommons.org/licenses/by-sa/4.0/","Kültür Sanat"],["Şebi Arus etkinlikleri","Mevlana Museum, Konya 01.jpg","Murat Özsoy 1958","Konya Mevlana Müzesi iç mekânı, 2019","https://creativecommons.org/licenses/by-sa/4.0/","Kültür Sanat"],["Pergede 1800 yıllık","PERGE.jpg","Mehmety11maz","Perge Antik Kenti, 2024; yeni bulunan heykel değildir","https://creativecommons.org/licenses/by-sa/4.0/","Kültür Sanat"],["112 acil sağlık ekipleri son bir yılda","Emergency Ambulance (Sağlık Bakanlığı) (Türkiye).jpg","Zalasem1","Sağlık Bakanlığı ambulansı, Batman, 2023","https://creativecommons.org/licenses/by/4.0/","Sağlık"],["MSG'nin yeni başkanı yeniden Candan","Candan Erçetin 024.JPG","https://plus.google.com/112459355875814011981/posts?banner=pwa","Candan Erçetin konseri, 2012","https://creativecommons.org/licenses/by-sa/3.0/","Magazin"],["Beşiktaş kafilesi yurda döndü","Vodafone Park, Istanbul (from outside).jpg","Olos88","Beşiktaş stadyumu dış görünümü, arşiv","https://creativecommons.org/publicdomain/zero/1.0/","Spor"],["Ayasofya'nın altındaki 1600 yıllık","Exterior of Hagia Sophia-.jpg","Yair-haklai","Ayasofya dış görünümü, arşiv; tünel fotoğrafı değildir","https://creativecommons.org/licenses/by-sa/4.0/","Kültür Sanat"]]
def editorial_photo(row):
    for phrase,file,author,alt,license_url,category in EDITOR_PHOTOS:
        if not re.search(phrase,row['title'],re.I):continue
        name=file.replace(' ','_')
        digest=hashlib.md5(name.encode('utf-8')).hexdigest()
        encoded=quote(name,safe='')
        row['category']=category
        return {'image_url':'https://upload.wikimedia.org/wikipedia/commons/'+digest[0]+'/'+digest[:2]+'/'+encoded,'image_host':'upload.wikimedia.org','image_source':'https://commons.wikimedia.org/wiki/File:'+encoded,'image_credit':author+' / Wikimedia Commons (WebP boyutlandırma)','image_alt':alt+' — arşiv','image_policy':license_url,'image_archive':True,'image_rights_confirmed':True,'image_match':'reviewed_subject'}
    return None

def enrich_photos(rows):
    cache=load('photo-topics.json',{}) or {}
    cooldown=when(cache.get('_cooldown'))
    budget=4
    prior=load('content-quality.json',{}) or {}
    counts={k:v.get('with_photo',0) for k,v in prior.get('categories',{}).items()}
    for row in sorted(rows,key=lambda x:(counts.get(x['category'],0),x.get('kind')=='link')):
        if row.get('source')=='PİHA' and row.get('image_rights_confirmed') is True:continue
        matched=editorial_photo(row)
        if matched:
            row.update(matched)
            continue
        if row.get('image_rights_confirmed'):
            if not row.get('image_source') and row.get('source')=='NASA Earth Observatory' and allowed(row.get('image_url',''),'assets.science.nasa.gov') and allowed(row.get('url',''),'nasa.gov'):
                row['image_source']=row['url']
            continue
        match=archive_topic(row)
        if not match:continue
        query,need,label=match
        curated=reviewed_archive(query)
        if curated and (query!='Turkish lira banknotes' or re.search(r'tcmb|merkez bankası',row['title'],re.I)):
            row.update(curated);continue
        hit=cache.get(query,{})
        if hit.get('photo'):
            row.update(hit['photo']);continue
        last=when(hit.get('checked'))
        if budget<=0 or (cooldown and NOW<cooldown) or (last and NOW-last<dt.timedelta(days=3)):continue
        budget-=1
        params={'action':'query','generator':'search','gsrsearch':query+' filetype:bitmap','gsrnamespace':6,'gsrlimit':8,'prop':'imageinfo','iiprop':'url|size|mime|extmetadata','iiextmetadatafilter':'Artist|LicenseUrl|Restrictions','format':'json','formatversion':2}
        try:
            data=json.loads(fetch('https://commons.wikimedia.org/w/api.php?'+urlencode(params),'commons.wikimedia.org',1_500_000))
            photo=commons_photo(data,need,label)
            cache[query]={'checked':NOW.isoformat(),'photo':photo}
            if photo:row.update(photo)
        except HTTPError as exc:
            if exc.code in (429,503):
                retry=exc.headers.get('Retry-After','') if exc.headers else ''
                until=NOW+dt.timedelta(seconds=max(3600,int(retry))) if retry.isdigit() else (when(retry) or NOW+dt.timedelta(hours=6))
                cooldown=max(until,NOW+dt.timedelta(hours=1));cache['_cooldown']=cooldown.isoformat()
                break
            cache[query]={'checked':NOW.isoformat(),'photo':None}
        except Exception as exc:
            print('ARCHIVE PHOTO',query,str(exc)[:100])
            cache[query]={'checked':NOW.isoformat(),'photo':None}
    save('photo-topics.json',cache)

def photos(rows):
    directory=PUBLIC/'assets'/'photos';directory.mkdir(parents=True,exist_ok=True)
    Image.MAX_IMAGE_PIXELS=32_000_000
    health={}
    cooldown=load('media-cooldown.json',{}) or {}
    prior=load('content-quality.json',{}) or {}
    edition=load('edition-progress.json',{}) or {}
    counts={k:v.get('full_text_articles',0) for k,v in edition.get('categories',{}).items()}
    # Serve cached photos first, then spend a small request budget on underfilled categories.
    def priority(row):
        url=row.get('image_url','')
        name=hashlib.sha256(url.encode()).hexdigest()+'.webp'
        return (not (directory/(name[:20]+'.webp')).exists(),counts.get(row['category'],0),row.get('kind')=='link',-((when(row['date']) or NOW).timestamp()))
    new_requests=0
    piha_requests=0
    old_health=load('media-health.json',{}) or {}
    for x in sorted(rows,key=priority):
        x.pop('image',None)
        if not (x.get('image_rights_confirmed') is True and x.get('image_credit') and x.get('image_policy') and x.get('image_alt')):continue
        if x.get('source')=='PİHA' and x.get('kind')=='release' and x.get('reuse_policy')==PIHA_POLICY and x.get('image_policy')==PIHA_POLICY and x.get('piha_cache'):
            name=x['piha_cache']
            if re.fullmatch(r'[a-f0-9]{20}\.webp',name):
                p=directory/name
                try:
                    with Image.open(p) as im:
                        if im.format!='WEBP' or min(im.size)<320:raise ValueError('Invalid PIHA cache')
                        im.verify()
                    x['image']='/assets/photos/'+name
                    health[x['id']]={'status':'cached','bytes':p.stat().st_size}
                except Exception:health[x['id']]={'status':'piha_photo_pending'}
            continue
        url=x.get('image_url','');host=x.get('image_host','assets.science.nasa.gov')
        if not allowed(url,host):continue
        is_piha=allowed(url,'piha.com.tr') and x.get('kind')=='release' and x.get('source')=='PİHA' and x.get('reuse_policy')==PIHA_POLICY and x.get('image_policy')==PIHA_POLICY
        if host not in ('assets.science.nasa.gov','upload.wikimedia.org','press.org.tr','basinbultenleri.com') and not is_piha:continue
        if host=='upload.wikimedia.org' and not (x.get('image_archive') and x.get('image_source','').startswith('https://commons.wikimedia.org/wiki/File:') and x.get('image_policy') in ('https://creativecommons.org/licenses/by/4.0/','https://creativecommons.org/licenses/by-sa/4.0/','https://creativecommons.org/licenses/by/3.0/','https://creativecommons.org/licenses/by-sa/3.0/','https://creativecommons.org/publicdomain/zero/1.0/','https://commons.wikimedia.org/wiki/Template:PD-self','https://creativecommons.org/publicdomain/mark/1.0/')):continue
        if host=='press.org.tr' and not (x.get('kind')=='release' and x.get('reuse_policy')=='https://www.press.org.tr/ajans/entegrasyon' and urlsplit(url).path.startswith('/gorsel/')):continue
        if host=='basinbultenleri.com' and not (x.get('kind')=='release' and x.get('reuse_policy')=='https://basinbultenleri.com/ozellikler/yayincilar'):continue
        name=hashlib.sha256(url.encode()).hexdigest()[:20]+'.webp';p=directory/name
        try:
            if not p.exists():
                previous=old_health.get(x['id'],{})
                checked=when(previous.get('checked'))
                if previous.get('status')=='download_failed' and previous.get('url')==url and checked and NOW-checked<dt.timedelta(hours=12):
                    health[x['id']]=previous
                    continue
                retry_at=when(cooldown.get(host,''))
                if retry_at and NOW<retry_at:
                    health[x['id']]={'status':'rate_limit_cooldown','retry_after':retry_at.isoformat()}
                    continue
                if host=='upload.wikimedia.org':
                    if new_requests>=4:
                        health[x['id']]={'status':'queued_for_next_run'}
                        continue
                    new_requests+=1
                if is_piha:
                    if piha_requests>=45:
                        health[x['id']]={'status':'queued_for_next_run'}
                        continue
                    piha_requests+=1
                raw=fetch(url,host,10_000_000)
                with Image.open(io.BytesIO(raw)) as im:
                    if im.format not in ('JPEG','PNG','WEBP') or min(im.size)<320:raise ValueError('Invalid or tiny source image')
                    im=ImageOps.exif_transpose(im).convert('RGB');im.thumbnail((1600,1600))
                    ph=str(imagehash.phash(im))
                    b=io.BytesIO();im.save(b,'WEBP',quality=80,method=4)
                    if len(b.getvalue())>350_000:
                        im.thumbnail((1280,1280));b=io.BytesIO();im.save(b,'WEBP',quality=76,method=4)
                    if len(b.getvalue())>1_800_000:raise ValueError('Image size limit')
                    p.write_bytes(b.getvalue())
            with Image.open(p) as im:im.verify()
            x['image']='/assets/photos/'+name
            with Image.open(p) as im:health[x['id']]={'status':'cached','bytes':p.stat().st_size,'phash':str(imagehash.phash(im))}
        except HTTPError as e:
            if e.code in (429,503):
                value=e.headers.get('Retry-After','') if e.headers else ''
                retry_at=NOW+dt.timedelta(seconds=max(900,int(value))) if value.isdigit() else (when(value) or NOW+dt.timedelta(hours=6))
                cooldown[host]=max(retry_at,NOW+dt.timedelta(minutes=15)).isoformat()
                health[x['id']]={'status':'rate_limit_cooldown','retry_after':cooldown[host]}
            else:
                health[x['id']]={'status':'download_failed','error':str(e)[:160],'url':url,'checked':NOW.isoformat()}
        except Exception as e:
            health[x['id']]={'status':'download_failed','error':str(e)[:160],'url':url,'checked':NOW.isoformat()}
            # Only successfully validated local images are published.
    save('media-cooldown.json',cooldown)
    save('media-health.json',health)
    print('MEDIA HEALTH',json.dumps(health,ensure_ascii=False))
def js(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
def parse_rates(raw):
    if re.search(br'<!\s*(DOCTYPE|ENTITY)',raw,re.I):raise ValueError('DTD rejected')
    root=ET.fromstring(raw)
    day=dt.datetime.strptime(root.attrib['Tarih'],'%d.%m.%Y').date()
    if not (NOW.date()-dt.timedelta(days=14)<=day<=NOW.date()+dt.timedelta(days=1)):raise ValueError('Unexpected FX date')
    rates={}
    for cur in root.findall('Currency'):
        key=cur.get('CurrencyCode') or cur.get('Kod')
        if key not in ('USD','EUR','GBP'):continue
        val=float(cur.findtext('ForexSelling') or 'nan')
        unit=int(cur.findtext('Unit') or '1')
        if math.isfinite(val) and val>0 and unit>0:rates[key]=val/unit
    if not {'USD','EUR'}<=rates.keys():raise ValueError('Missing FX rates')
    return {'date':day.isoformat(),'rates':rates,'source':'TCMB gösterge niteliğindeki döviz satış kurları'}

def market_data():
    previous=load('market.json',{}) or {}
    try:
        value=parse_rates(fetch('https://www.tcmb.gov.tr/kurlar/today.xml','tcmb.gov.tr',500_000))
        if not previous.get('date') or value['date']>=previous['date']:
            save('market.json',value)
            return value
    except Exception as e:print('MARKET',str(e)[:150])
    return previous

def trnum(value, digits=2):
    return f'{value:,.{digits}f}'.replace(',','_').replace('.',',').replace('_','.')

def economy_report(current,previous=None):
    """Original Turkish data report; never republishes a news outlet's prose."""
    if not current or not current.get('date'):return None
    day=dt.date.fromisoformat(current['date'])
    if not NOW.date()-dt.timedelta(days=3)<=day<=NOW.date():return None
    rates=current.get('rates',{})
    if not all(isinstance(rates.get(k),(float,int)) and math.isfinite(rates[k]) and rates[k]>0 for k in ('USD','EUR')):return None
    names={'USD':'ABD doları','EUR':'Euro','GBP':'İngiliz sterlini'}
    label=day.strftime('%d.%m.%Y')
    spot=f'TCMB tarafından {label} tarihli gösterge döviz satış kurları yayımlandı. ABD doları {trnum(rates["USD"],4)} TL, euro {trnum(rates["EUR"],4)} TL olarak açıklandı.'
    paragraphs=['## Gösterge satış kurları']
    for key,name in names.items():
        val=rates.get(key)
        if not isinstance(val,(float,int)) or not math.isfinite(val) or val<=0:continue
        paragraphs.append(f'{name} için bir birim yabancı paranın gösterge satış karşılığı {trnum(val,4)} TL oldu. Bu kur üzerinden 100 {name} için hesaplanan karşılık {trnum(100*val)} TL.')
    if previous and previous.get('date','')<current['date'] and previous.get('date'):
        compare=[]
        for key,name in names.items():
            val=rates.get(key); old=previous.get('rates',{}).get(key)
            if isinstance(val,(int,float)) and isinstance(old,(int,float)) and math.isfinite(val) and math.isfinite(old) and old>0:
                change=(val/old-1)*100
                compare.append(f'{name} satış kuru {previous["date"]} tarihli {trnum(old,4)} TL seviyesinden {trnum(val,4)} TL seviyesine geldi. İki veri arasındaki değişim yüzde {trnum(change)} olarak hesaplandı.')
        if compare:paragraphs+=['## Önceki kayıtla karşılaştırma']+compare
    paragraphs+=['## Kur verisi nasıl okunmalı?','Bu veriler TCMB tarafından ilan edilen gösterge niteliğindeki satış kurlarıdır. Bankaların ve döviz bürolarının fiilen uyguladığı alış ve satış fiyatları farklı olabilir. Gösterge kurundan yapılan hesaplamalarda komisyon, vergi ve diğer işlem giderleri dikkate alınmamıştır.','## Veri kaynağı ve yöntem','Bu haber KAF Haber veri servisi tarafından TCMB’nin tarihli XML bültenindeki sayısal alanlar kullanılarak otomatik hazırlanmıştır. Başka bir yayın kuruluşunun haber metni kullanılmamıştır. Veriler canlı piyasa kotasyonu değil, açıklama tarihine ait resmi göstergelerdir.']
    return {'id':'tcmb-kur-'+day.isoformat(),'kind':'original','title':f'Dolar ve euroda TCMB’nin {label} tarihli gösterge kurları','date':day.isoformat(),'source':'TCMB','author':'KAF Haber Veri Servisi','category':'Ekonomi','url':f'https://www.tcmb.gov.tr/kurlar/{day:%Y%m}/{day:%d%m%Y}.xml','spot':spot,'body':paragraphs,'content_type':'Otomatik veri haberi','word_count':sum(len(p.split()) for p in [spot]+paragraphs)}

def quake_reports(payload):
    rows=[]
    if not isinstance(payload,dict) or not isinstance(payload.get('features'),list):raise ValueError('Invalid USGS response')
    for item in payload['features'][:30]:
        try:
            p=item['properties']; coords=item['geometry']['coordinates']
            if p.get('type')!='earthquake' or p.get('status')!='reviewed':continue
            identifier=item['id']; mag=float(p['mag']); lng,lat,depth=map(float,coords[:3])
            date=dt.datetime.fromtimestamp(p['time']/1000,UTC)
            url=p['url']
            if not (isinstance(identifier,str) and 0<len(identifier)<=100 and allowed(url,'earthquake.usgs.gov') and all(math.isfinite(v) for v in (mag,lng,lat,depth)) and 4.5<=mag<=10 and -180<=lng<=180 and -90<=lat<=90 and 0<=depth<=800 and NOW-dt.timedelta(days=3)<=date<=NOW):continue
            local=date+dt.timedelta(hours=3)
            when_tr=local.strftime('%d.%m.%Y %H:%M')
            title=f'USGS deprem kaydı: {trnum(mag,1)} büyüklüğünde deprem ({trnum(lat)}°, {trnum(lng)}°)'
            spot=f'ABD Jeoloji Araştırmaları Kurumu (USGS), Türkiye saatiyle {when_tr} itibarıyla {trnum(mag,1)} büyüklüğünde bir deprem kaydetti. Merkez üssü koordinatları {trnum(lat,3)}° enlem, {trnum(lng,3)}° boylam olarak bildirildi.'
            body=['## Depremin ölçüm bilgileri',f'USGS kataloğunda hesaplanan odak derinliği {trnum(depth,1)} kilometre. Olayın büyüklüğü {trnum(mag,1)} olarak kayıtlara geçti. Konum bilgisi enlem ve boylam değerleriyle verilmiştir; bu değerler ülke veya il sınırları hakkında tek başına kesin bir açıklama değildir.','## Kaydın kapsamı','Büyüklük ve derinlik verileri sismolojik ölçümleri ifade eder. Bir depremin hissedilme düzeyi ve meydana getirebileceği etkiler yerel koşullara göre değişebilir. Bu otomatik kayıt, hasar veya can kaybı bildirimi değildir.','## Resmî kaynaklar','USGS olay sayfası güncellenebilir; ölçümler sonraki incelemelerde değişebilir. Türkiye’deki olaylar için AFAD’ın resmi açıklamaları da takip edilmelidir. Bu metin USGS sayısal kayıtlarından KAF Haber veri servisi tarafından hazırlanmıştır.']
            rows.append({'id':'usgs-'+hashlib.sha256(identifier.encode()).hexdigest()[:20],'kind':'original','title':title,'date':date.isoformat(timespec='seconds'),'source':'USGS','author':'KAF Haber Veri Servisi','category':'Gündem','url':url,'spot':spot,'body':body,'content_type':'Otomatik veri haberi','word_count':sum(len(v.split()) for v in [spot]+body)})
        except (KeyError,TypeError,ValueError,OverflowError):continue
    return rows

def gazette_html(raw):
    # Gazette pages may be UTF-8 or legacy Turkish Windows-1254.
    # Decode first: lxml otherwise defaults to Latin-1 on pages without charset metadata.
    if isinstance(raw,bytes):
        try: raw=raw.decode('utf-8-sig')
        except UnicodeDecodeError: raw=raw.decode('cp1254',errors='replace')
    return lx.fromstring(raw)

def gazette_entries(raw,day):
    """Only official regulations and communiques."""
    base=f'https://www.resmigazete.gov.tr/eskiler/{day:%Y/%m}/{day:%Y%m%d}.htm'
    tree=gazette_html(raw)
    entries={}
    for a in tree.xpath('//a[@href]'):
        title=clean(a.text_content())
        url=urljoin(base,a.get('href'))
        if not allowed(url,'resmigazete.gov.tr'):continue
        if not re.fullmatch(r'/eskiler/'+day.strftime('%Y/%m/%Y%m%d')+r'-\d+\.htm',urlsplit(url).path,re.I):continue
        label=re.sub(r'\s*\([^)]*\)\s*','',title).strip().casefold().replace('\u0307','')
        if not 25<=len(title)<=300 or not label.endswith(('yönetmelik','yönetmeliği','tebliğ','tebliği')):continue
        entries[url]=title
    return list(entries.items())[:10]

def gazette_report(raw,url,title,day):
    tree=gazette_html(raw)
    for node in tree.xpath('//script|//style|//iframe|//object|//nav|//form'):
        node.drop_tree()
    paragraphs=[]
    for node in tree.xpath('//p'):
        line=clean(node.text_content())
        if line and line not in paragraphs:
            paragraphs.append(line)
    start=next((i for i,p in enumerate(paragraphs) if re.match(r'^(?:MADDE\s+1\b|Amaç\b|Kapsam\b)',p,re.I)),None)
    if start is None:return None
    # Preserve the official wording rather than mechanically changing legal clauses.
    official=paragraphs[start:]
    if not any(re.search(r'\bMADDE\s+1\b',p,re.I) for p in official):return None
    if not 70<=sum(len(p.split()) for p in official)<=6000:return None
    if not any(re.search(r'\bMADDE\s+\d+\b',p,re.I) for p in official):return None
    date=day.strftime('%d.%m.%Y')
    spot=f'{title}, {date} tarihli Resmî Gazete’de yayımlandı. Düzenlemenin resmî metni ve kaynak bağlantısı aşağıda yer alıyor.'
    body=['## Resmî metin']+official+['## Kaynak ve yayın bilgisi','Bu içerik Resmî Gazete’de yayımlanan düzenlemenin metninden otomatik hazırlanmıştır. KAF Haber tarafından yapılmış bir hukuk yorumu değildir. Yürürlük ve uygulama koşulları için düzenlemenin aslı ve varsa ekleri esas alınmalıdır.']
    return {'id':'rg-'+hashlib.sha256(url.encode()).hexdigest()[:20],'kind':'official','title':title,'date':day.isoformat(),'source':'Resmî Gazete','author':'KAF Haber Veri Servisi','category':'Gündem','url':url,'spot':spot,'body':body,'content_type':'Resmî mevzuat metni','word_count':sum(len(p.split()) for p in [spot]+body)}

def gazette_reports(known):
    day=(NOW+dt.timedelta(hours=3)).date()
    base=f'https://www.resmigazete.gov.tr/eskiler/{day:%Y/%m}/{day:%Y%m%d}.htm'
    entries=gazette_entries(fetch(base,'resmigazete.gov.tr',1_000_000),day)
    known_urls={row['url'] for row in known.values()}
    out=[]
    for url,title in [(url,title) for url,title in entries if url not in known_urls][:3]:
        try:
            row=gazette_report(fetch(url,'resmigazete.gov.tr',2_000_000),url,title,day)
            if row:out.append(row)
        except Exception as e:print('GAZETTE DOCUMENT',str(e)[:100])
    return out

def league_report(portal,previous_reports):
    sport=portal.get('sport',{})
    checked=when(sport.get('checked'))
    table=sport.get('standings',[])
    if not checked or not NOW-dt.timedelta(hours=24)<=checked<=NOW+dt.timedelta(minutes=5):return None
    if not isinstance(table,list) or len(table)!=18:return None
    if any(not isinstance(r,list) or len(r)!=4 or not isinstance(r[0],int) or not isinstance(r[1],str) or not isinstance(r[2],int) or not isinstance(r[3],int) for r in table):return None
    if [r[0] for r in table]!=list(range(1,19)):return None
    if any(not 0<=r[2]<=38 or not -20<=r[3]<=114 for r in table):return None
    digest=hashlib.sha256(json.dumps(table,ensure_ascii=False).encode()).hexdigest()[:20]
    identifier='tff-puan-'+digest
    if identifier in previous_reports:return None
    photo=next((r for r in load('seed.json',[]) if r.get('id')=='tff-disiplin-sevkleri-20261201' and r.get('image_rights_confirmed') is True),None)
    if not photo:return None
    day=(checked+dt.timedelta(hours=3)).strftime('%d.%m.%Y')
    leader,second=table[:2]
    spot=f'TFF’nin {day} tarihinde kontrol edilen resmî Süper Lig puan cetvelinde {leader[1]} {leader[3]} puanla birinci, {second[1]} {second[3]} puanla ikinci sırada bulunuyor.'
    body=['## Süper Lig’de üst sıralar',f'İlk iki sıra arasındaki puan farkı {leader[3]-second[3]}. Bu karşılaştırma, takımların resmî cetveldeki mevcut puanlarına dayanıyor. Oynanan maç sayıları farklı olabileceği için puan farkı tek başına sezon sonu sıralamasını göstermez.']
    for lo,hi,label in [(0,6,'İlk altı sıra'),(6,12,'Orta sıralar'),(12,18,'Son altı sıra')]:
        body.append('## '+label)
        body.append('; '.join(f'{rank}. {team}: {played} maç, {points} puan' for rank,team,played,points in table[lo:hi])+'.')
    body+=['## Veri kaynağı','Bu haber TFF’nin güncel puan cetvelindeki sayısal bilgilerden otomatik hazırlanmıştır. Tabloda daha sonra yapılan değişiklikler için federasyonun resmî sayfası esas alınmalıdır. Görsel federasyonun Riva tesislerine ait arşiv fotoğrafıdır; bir maç görüntüsü değildir.']
    row={'id':identifier,'kind':'original','title':f'Süper Lig puan durumu: {leader[1]} {leader[3]} puanla ilk sırada','date':checked.isoformat(timespec='seconds'),'category':'Spor','source':'TFF','author':'KAF Haber Veri Servisi','url':'https://www.tff.org/?pageID=198','spot':spot,'body':body,'word_count':sum(len(p.split()) for p in [spot]+body),'content_type':'Otomatik veri haberi'}
    row.update({k:v for k,v in photo.items() if k.startswith('image_')})
    return row

def eeas_releases():
    """Read official Turkish press texts, not third-party photographs."""
    host='eeas.europa.eu'
    index='https://www.eeas.europa.eu/turkey_tr?s=230'
    tree=lx.fromstring(fetch(index,host,3_000_000))
    urls=[]
    for href in tree.xpath('//a[@href]/@href'):
        u=urljoin(index,href)
        parts=urlsplit(u)
        if not allowed(u,host) or not re.fullmatch(r'/delegations/(?:turkiye|t%C3%BCrkiye)/[a-zA-Z0-9_%.-]+_tr',parts.path,re.I):continue
        u=urlunsplit((parts.scheme,parts.netloc,parts.path,'',''))
        if u not in urls:urls.append(u)
        if len(urls)>=8:break
    out=[]
    for u in urls:
        try:
            raw=fetch(u,host,2_000_000)
            tree=lx.fromstring(raw)
            title=clean(' '.join(tree.xpath('//h1[1]//text()')))
            if not title or re.search(r'ihale|iş ilanı|staj|biz kimiz|ekibimiz|iletişim ekibi',title,re.I):continue
            main=tree.xpath('//main') or tree.xpath('//article')
            if not main:continue
            context=clean(main[0].text_content())
            if not re.search(r'Basın ve İletişim Ekibi|PRESS AND INFORMATION TEAM OF THE DELEGATION TO TÜRKİYE',context,re.I):continue
            dates=re.findall(r'\b\d{2}\.\d{2}\.\d{4}\b',context)
            if not dates:continue
            date=dt.datetime.strptime(dates[0],'%d.%m.%Y').date().isoformat()
            r=record({'name':'AB Türkiye Delegasyonu','host':host,'category':'Dünya'},title,u,date)
            if not r:continue
            content=main[0].xpath('.//*[contains(concat(" ",normalize-space(@class)," ")," field--name-body ")]')
            if not content:continue
            body=[]
            for p in content[0].xpath('.//p|.//h2|.//h3'):
                line=clean(p.text_content())
                if line and line not in body:body.append(('## ' if p.tag in ('h2','h3') else '')+line)
            if not 100<=sum(len(p.split()) for p in body)<=3000:continue
            if re.search(r'©|tüm hakları saklıdır|all rights reserved|reproduced with permission', ' '.join(body),re.I):continue
            if re.search(r'film|sinema|festival|sergi|kültür|sanat',title,re.I):r['category']='Kültür Sanat'
            elif re.search(r'ticaret|ekonomi|yatırım|enerji|finans',title,re.I):r['category']='Ekonomi'
            elif re.search(r'diplomasi|dışişleri|siyasi|ortak açıklama',title,re.I):r['category']='Politika'
            r.update(kind='release',author='AB Türkiye Delegasyonu – Basın ve İletişim Ekibi',content_type='Kaynak gösterilerek yayımlanan resmî açıklama',reuse_policy='https://www.eeas.europa.eu/eeas/legal-notice_en?s=176',spot=body[0],body=body,word_count=sum(len(p.split()) for p in body))
            out.append(r)
        except Exception as exc:print('EEAS',str(exc)[:120])
    return out

def own_reports(current,previous):
    known={r['id']:r for r in (load('own-reports.json',[]) or [])}
    league=league_report(load('portal.json',{}) or {},known)
    if league:known[league['id']]=league
    state=load('eeas-state.json',{}) or {}
    checked=when(state.get('checked'))
    if not checked or NOW-checked>dt.timedelta(hours=3):
        try:
            for row in eeas_releases():known[row['id']]=row
        except Exception as exc:print('EEAS INDEX',str(exc)[:120])
        save('eeas-state.json',{'checked':NOW.isoformat()})
    fx=economy_report(current,previous)
    if fx and (fx['id'] not in known or previous.get('date')!=current.get('date')):
        known[fx['id']]=fx
    try:
        params={'format':'geojson','eventtype':'earthquake','minmagnitude':4.5,'starttime':(NOW-dt.timedelta(days=3)).strftime('%Y-%m-%dT%H:%M:%S'),'minlatitude':33,'maxlatitude':43,'minlongitude':24,'maxlongitude':46,'orderby':'time','limit':30}
        raw=fetch('https://earthquake.usgs.gov/fdsnws/event/1/query?'+urlencode(params),'earthquake.usgs.gov',1_500_000)
        for row in quake_reports(json.loads(raw)):known[row['id']]=row
    except Exception as e:print('USGS',str(e)[:140])
    try:
        for row in gazette_reports(known):known[row['id']]=row
    except Exception as e:print('GAZETTE',str(e)[:140])
    rows=sorted(known.values(),key=lambda r:r['date'],reverse=True)[:365]
    save('own-reports.json',rows)
    return rows

def site_base():
    base=os.environ.get('KAF_SITE_URL','').strip().rstrip('/')
    p=urlsplit(base)
    if p.scheme=='https' and p.hostname and not p.username and not p.password and not p.path and not p.query and not p.fragment:
        return base
    return ''

def article_metadata(article,base,path):
    title=article['title']
    desc=clean(article.get('spot') or article.get('excerpt') or (article.get('body') or [title])[0])[:160]
    def m(k,v):
        return '<meta property="'+k+'" content="'+html.escape(str(v),quote=True)+'">'
    tags=m('og:title',title)+m('og:description',desc)+m('og:type','article')+m('og:site_name','KAF Haber')
    if base:
        url=base+'/'+path.removesuffix('index.html')
        tags+='<link rel="canonical" href="'+html.escape(url,quote=True)+'">'+m('og:url',url)
        if article.get('image','').startswith('/assets/'):tags+=m('og:image',base+article['image'])
        if article.get('kind')!='link':
            obj={'@context':'https://schema.org','@type':'NewsArticle','headline':title,'description':desc,'datePublished':article['date'],'mainEntityOfPage':url,'author':{'@type':'Organization','name':article.get('author') or article.get('source')},'publisher':{'@type':'Organization','name':'KAF Haber'},'articleSection':article['category'],'isBasedOn':article['url'],'inLanguage':'tr'}
            if article.get('image','').startswith('/assets/'):obj['image']=[base+article['image']]
            tags+='<script type="application/ld+json">'+js(obj)+'</script>'
    return tags

def write_sitemaps(rows,base):
    if not base:return
    valid=[x for x in rows if x.get('kind')!='link' and re.fullmatch(r'[a-z0-9-]{1,100}',x['id'])]
    routes=['/','/burclar/','/yazarlar/']+['/kategori/'+k+'/' for label,k in CATS.items() if any(x['category']==label for x in rows)]+['/haber/'+x['id']+'/' for x in valid]
    head='<?xml version="1.0" encoding="UTF-8"?>'
    (PUBLIC/'sitemap.xml').write_text(head+'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+''.join('<url><loc>'+escape(base+p)+'</loc></url>' for p in routes)+'</urlset>',encoding='utf-8')
    fresh=[x for x in valid if when(x['date']) and NOW-dt.timedelta(days=2)<=when(x['date'])<=NOW]
    entries=[]
    for x in fresh[:1000]:
        entries.append('<url><loc>'+escape(base+'/haber/'+x['id']+'/')+'</loc><news:news><news:publication><news:name>KAF Haber</news:name><news:language>tr</news:language></news:publication><news:publication_date>'+escape(x['date'])+'</news:publication_date><news:title>'+escape(x['title'])+'</news:title></news:news></url>')
    (PUBLIC/'news-sitemap.xml').write_text(head+'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">'+''.join(entries)+'</urlset>',encoding='utf-8')

ZODIAC_NAMES={'aries':'Koç','taurus':'Boğa','gemini':'İkizler','cancer':'Yengeç','leo':'Aslan','virgo':'Başak','libra':'Terazi','scorpio':'Akrep','sagittarius':'Yay','capricorn':'Oğlak','aquarius':'Kova','pisces':'Balık'}
def horoscope_data(state,today):
    cached=state.get('horoscope',{})
    if cached.get('date')==today and len(cached.get('items',[]))==12:return
    attempt=when(cached.get('attempt'))
    if attempt and cached.get('provider_version')==2 and NOW-attempt<dt.timedelta(minutes=30):return
    try:
        # Sigastra's documented teaser syndication, with visible credit; no full-text copying.
        request=Request('https://sigastra.tr/api/v1/daily?lang=tr',headers={'User-Agent':'KAFHaber/1.0','Accept':'application/json','Referer':site_base()+'/burclar/'})
        class NoRedirect(HTTPRedirectHandler):
            def redirect_request(self,req,fp,code,msg,headers,newurl):
                raise ValueError('Horoscope redirect refused')
        with build_opener(NoRedirect()).open(request,timeout=12) as response:
            raw=response.read(350001)
        if len(raw)>350000:raise ValueError('Horoscope size')
        payload=json.loads(raw)
        items=payload.get('items',[])
        if not isinstance(items,list) or len(items)!=12:raise ValueError('Expected twelve signs')
        declared=payload.get('date') or payload.get('periodKey')
        if not isinstance(declared,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',declared) or declared!=today:raise ValueError('Horoscope date missing or mismatch')
        out=[]
        for i,item in enumerate(items):
            if not isinstance(item,dict):raise ValueError('Horoscope item')
            sign=item.get('sign')
            if isinstance(sign,dict):sign=sign.get('key') or sign.get('slug') or sign.get('name')
            key=str(sign or item.get('key') or item.get('slug') or '').lower()
            names=list(ZODIAC_NAMES.values())
            name=ZODIAC_NAMES.get(key) or next((v for v in names if v.casefold()==key.casefold()),None)
            if not name:
                # The provider may localize sign names in name/signName.
                label=item.get('name') or item.get('signName')
                name=next((v for v in names if v.casefold()==str(label).casefold()),None)
            value=clean(item.get('text'))
            if not name or len(value)<25 or len(value)>1800:raise ValueError('Invalid sign or text')
            out.append({'name':name,'text':value})
        if len({x['name'] for x in out})!=12:raise ValueError('Duplicate zodiac signs')
        state['horoscope']={'date':today,'items':out,'source':'Sigastra','attempt':NOW.isoformat(),'provider_version':2}
    except Exception as exc:
        reason='HTTP '+str(exc.code) if isinstance(exc,HTTPError) else (str(exc)[:120] if isinstance(exc,ValueError) else type(exc).__name__)
        print('HOROSCOPE',reason)
        state['horoscope']=dict(cached,attempt=NOW.isoformat(),provider_version=2,error=reason)

def portal_data():
    """Cache public service data; no API keys or paid fallback."""
    state=load('portal.json',{}) or {}
    today=(NOW+dt.timedelta(hours=3)).date().isoformat()
    coords={'İstanbul':(41.0082,28.9784),'Ankara':(39.9334,32.8597),'İzmir':(38.4237,27.1428)}
    weather=state.setdefault('weather',{})
    prayers=state.setdefault('prayer',{})
    for city,(lat,lon) in coords.items():
        cached=weather.get(city,{})
        expiry=when(cached.get('expires'))
        if not expiry or expiry<=NOW:
            try:
                url='https://api.met.no/weatherapi/locationforecast/2.0/compact?'+urlencode({'lat':lat,'lon':lon})
                req=Request(url,headers={'User-Agent':'KAFHaber/1.0 github.com/furkanmurattpc37-cmyk/KAF-HABER','Accept':'application/json'})
                with build_opener().open(req,timeout=10) as response:
                    if not allowed(response.geturl(),'api.met.no'):raise ValueError('Unexpected weather domain')
                    raw=response.read(2_000_001)
                    expires=when(response.headers.get('Expires')) or NOW+dt.timedelta(hours=2)
                if len(raw)>2_000_000:raise ValueError('Weather size')
                data=json.loads(raw)['properties']['timeseries'][0]
                temp=float(data['data']['instant']['details']['air_temperature'])
                if not math.isfinite(temp) or not -60<=temp<=65:raise ValueError('Temperature range')
                symbol=data['data'].get('next_1_hours',{}).get('summary',{}).get('symbol_code','')
                weather[city]={'temp':round(temp),'symbol':symbol,'time':data['time'],'expires':max(expires,NOW+dt.timedelta(hours=1)).isoformat()}
            except Exception as exc:print('WEATHER',city,str(exc)[:100])
        if prayers.get(city,{}).get('date')!=today:
            try:
                day=dt.date.fromisoformat(today)
                url='https://api.aladhan.com/v1/timings/'+day.strftime('%d-%m-%Y')+'?'+urlencode({'latitude':lat,'longitude':lon,'method':13,'school':1,'timezonestring':'Europe/Istanbul'})
                value=json.loads(fetch(url,'api.aladhan.com',300_000))['data']
                if value['date']['gregorian']['date']!=day.strftime('%d-%m-%Y'):raise ValueError('Prayer date')
                times={}
                for name,key in [('İmsak','Fajr'),('Güneş','Sunrise'),('Öğle','Dhuhr'),('İkindi','Asr'),('Akşam','Maghrib'),('Yatsı','Isha')]:
                    t=value['timings'][key].split()[0]
                    if not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',t):raise ValueError('Prayer time')
                    times[name]=t
                prayers[city]={'date':today,'times':times}
            except Exception as exc:print('PRAYER',city,str(exc)[:100])
    sport=state.get('sport',{})
    checked=when(sport.get('checked'))
    if not checked or NOW-checked>dt.timedelta(hours=3):
        try:
            raw=fetch('https://www.tff.org/?pageID=198','tff.org',5_000_000)
            tree=lx.fromstring(raw)
            candidates=[]
            for table in tree.xpath('//table'):
                rows=[]
                for tr in table.xpath('./tr|./tbody/tr'):
                    cells=[' '.join(td.text_content().split()) for td in tr.xpath('./td|./th')]
                    if len(cells)<9:continue
                    tail=cells[-8:]
                    if not all(re.fullmatch(r'-?\d+',x) for x in tail):continue
                    rank_team=' '.join(cells[:-8]).strip()
                    match=re.match(r'^(\d{1,2})\s*\.?\s*(.+)$',rank_team)
                    if not match:continue
                    rank=int(match[1]); team=match[2].strip(); nums=list(map(int,tail))
                    if not (1<=rank<=20 and 0<=nums[0]<=38 and nums[1]+nums[2]+nums[3]==nums[0] and len(team)>2):continue
                    rows.append([rank,team,nums[0],nums[-1]])
                if len(rows)==18 and [x[0] for x in rows]==list(range(1,19)):candidates.append(rows)
            if candidates:
                sport={'checked':NOW.isoformat(),'standings':candidates[0]}
                state['sport']=sport
        except Exception as exc:print('TFF DATA',str(exc)[:100])
    horoscope_data(state,today)
    save('portal.json',state)
    return state

def write_rss(rows,base):
    if not base:return
    rss=ET.Element('rss',version='2.0')
    channel=ET.SubElement(rss,'channel')
    for name,value in [('title','KAF Haber'),('link',base),('description','KAF Haber güncel haber akışı'),('language','tr')]:ET.SubElement(channel,name).text=value
    from email.utils import format_datetime
    for row in rows[:50]:
        item=ET.SubElement(channel,'item')
        link=base+'/haber/'+row['id']+'/'
        for name,value in [('title',row['title']),('link',link),('guid',link),('description',row.get('spot') or row.get('excerpt') or (row.get('body') or [row['title']])[0])]:ET.SubElement(item,name).text=value
        date=when(row.get('date'))
        if date:ET.SubElement(item,'pubDate').text=format_datetime(date)
    ET.ElementTree(rss).write(PUBLIC/'rss.xml',encoding='utf-8',xml_declaration=True)

def static_article(article):
    """Initial HTML contains the same editorial content as the interactive article."""
    def esc(v):return html.escape(str(v or ''),quote=True)
    title=esc(article['title'])
    spot=esc(article.get('spot') or article.get('excerpt') or (article.get('body') or [article['title']])[0])
    category=article['category']
    catpath=CATS.get(category,'gundem')
    image=article.get('image','')
    picture=('<img src="'+esc(image)+'" alt="'+esc(article.get('image_alt') or article['title'])+'" style="width:100%;height:auto" decoding="async">'+
             '<p class="m">'+('Arşiv fotoğrafı · ' if article.get('image_archive') else '')+esc(article.get('image_credit'))+'</p>') if image.startswith('/assets/') else ''
    paragraphs=[]
    for p in (article.get('body') or [])[0 if article.get('spot') else 1:]:
        if not isinstance(p,str):continue
        paragraphs.append('<h2>'+esc(p[3:])+'</h2>' if p.startswith('## ') else '<p>'+esc(p)+'</p>')
    if article.get('kind')=='link':paragraphs.insert(0,'<p>'+esc(article.get('source'))+' tarafından yayımlanan haber kaydı.</p>')
    return ('<article class="art" style="padding-top:20px"><div class="bc"><a href="/">Ana Sayfa</a> › <a href="/kategori/'+catpath+'/">'+esc(category)+'</a></div>'+
            '<h1>'+title+'</h1><p class="spot">'+spot+'</p><div class="meta"><b>'+esc(article.get('author') or article.get('source'))+'</b><time datetime="'+esc(article['date'])+'">'+esc(article['date'])+'</time></div>'+
            picture+'<div class="txt">'+''.join(paragraphs)+'<p><a href="'+esc(article.get('url'))+'" rel="noopener noreferrer">Kaynak: '+esc(article.get('source'))+'</a></p></div></article>')

def distinct_headlines(rows):
    seen=set()
    result=[]
    for x in rows:
        key=' '.join(x['title'].casefold().split())
        if key in seen:continue
        seen.add(key)
        result.append(x)
    return result

def static_news_links(rows,limit=30):
    out=[]
    for x in distinct_headlines(rows)[:limit]:
        if not re.fullmatch(r'[a-z0-9-]{1,100}',x.get('id','')):continue
        out.append('<li><a href="/haber/'+x['id']+'/">'+html.escape(x['title'])+'</a></li>')
    return '<ul>'+''.join(out)+'</ul>'

def shared_shell_assets(prefix,assets):
    """Deduplicate the embedded logo and stylesheet across every static page."""
    def logo(match):
        raw=base64.b64decode(match.group(1),validate=True)
        if not raw.startswith(b'\x89PNG\r\n\x1a\n'):raise ValueError('Invalid embedded PNG')
        name='kaf-logo.png'
        (assets/name).write_bytes(raw)
        version=hashlib.sha256(raw).hexdigest()[:12]
        return '/assets/'+name+'?v='+version
    prefix=re.sub(r'data:image/png;base64,([A-Za-z0-9+/=]+)',logo,prefix)
    def stylesheet(match):
        css=match.group(1)
        (assets/'site.css').write_text(css,encoding='utf-8')
        version=hashlib.sha256(css.encode()).hexdigest()[:12]
        return '<link rel="stylesheet" href="/assets/site.css?v='+version+'">'
    return re.sub(r'<style>(.*?)</style>',stylesheet,prefix,count=1,flags=re.S)

# Editorially reviewed external reading links, not KAF staff or syndicated articles.
# Only complete, expressly authorized articles. No summaries or unauthorized staff roster.
MAHFI_HOME='https://www.mahfiegilmez.com/'
MAHFI_POLICY=MAHFI_HOME+'p/uyar.html'
MAHFI_TERMS=MAHFI_HOME+'2019/04/yazlarmn-alntlanmas-hakknda.html'
MAHFI_SEED=MAHFI_HOME+'2026/12/dusuk-buyume-dusuk-pmi-yuksek-issizlik.html'
MAHFI_PHOTO='https://upload.wikimedia.org/wikipedia/commons/8/89/Alt%C4%B1nba%C5%9F_%C3%9Cniversitesi_%C3%87ar%C5%9Famba_Bulu%C5%9Fmalar%C4%B1_Ekonomi_S%C3%B6yle%C5%9Fileri_%26_Deneyim_Konu%C5%9Fuyor_BloombergHT_-_Prof._Dr._I%C5%9F%C4%B1n_%C3%87elebi%2C_Dr._Mahfi_E%C4%9Filmez_ve_Didem_Arslano%C4%9Flu.jpg'
MAHFI_PHOTO_SOURCE='https://commons.wikimedia.org/wiki/File:Alt%C4%B1nba%C5%9F_%C3%9Cniversitesi_%C3%87ar%C5%9Famba_Bulu%C5%9Fmalar%C4%B1_Ekonomi_S%C3%B6yle%C5%9Fileri_%26_Deneyim_Konu%C5%9Fuyor_BloombergHT_-_Prof._Dr._I%C5%9F%C4%B1n_%C3%87elebi%2C_Dr._Mahfi_E%C4%9Filmez_ve_Didem_Arslano%C4%9Flu.jpg'
COLUMN_ALLOWED_TAGS={'div','p','span','br','b','strong','i','em','u','s','strike','sup','sub','hr','a','h1','h2','h3','h4','h5','ul','ol','li','blockquote','font','o:p','table','thead','tbody','tfoot','tr','td','th','caption','colgroup','col','pre','code','center','small'}
def column_url(value):
    p=urlsplit(str(value or ''))
    if p.scheme!='https' or p.netloc!='www.mahfiegilmez.com' or not re.fullmatch(r'/\d{4}/\d{2}/[a-z0-9-]+\.html',p.path):return None
    return MAHFI_HOME.rstrip('/')+p.path

def column_text(node):
    return ' '.join(node.text_content().split())

def column_body(node):
    """Keep all text and safe formatting; reject unsupported media instead of truncating."""
    if node.xpath('.//img|.//picture|.//iframe|.//video|.//audio|.//script|.//style|.//object|.//embed|.//svg|.//form'):raise ValueError('Embedded media or unsafe markup requires review')
    before=column_text(node)
    if len(before.split())<100:raise ValueError('Article too short or incomplete')
    # Blogger embeds invisible HTML comments (including Word formatting markers).
    # Remove comments only, preserving their trailing visible text.
    for comment in node.xpath('.//comment()'):
        comment.drop_tree()
    anchors={v for el in node.iter() if isinstance(el.tag,str) for v in (el.get('id'),el.get('name')) if v and re.fullmatch(r'[\w.-]{1,100}',v)}
    for el in list(node.iter()):
        if not isinstance(el.tag,str):raise ValueError('Unexpected markup')
        if el.tag.lower() not in COLUMN_ALLOWED_TAGS:raise ValueError('Unsupported markup: '+el.tag[:30])
        href=el.get('href','') if el.tag.lower()=='a' else ''
        anchor=el.get('id') or el.get('name')
        spans={k:el.get(k) for k in ('colspan','rowspan') if el.tag in ('td','th') and re.fullmatch(r'[1-9]\d?',el.get(k,''))}
        el.attrib.clear()
        if anchor and re.fullmatch(r'[\w.-]{1,100}',anchor):el.set('id',anchor)
        for k,v in spans.items():el.set(k,v)
        if href:
            target=urlsplit(href)
            if href.startswith('#'):el.set('href',href)
            elif target.scheme in ('https','http') and target.hostname and not target.username and not target.password:el.set('href',href)
            elif target.scheme=='file' and re.fullmatch(r'_(?:ftn|edn)(?:ref)?\d+',target.fragment or ''):
                # Word's local file reference is not usable online. Retain the
                # original note text; connect only to an existing in-page anchor.
                if target.fragment in anchors:el.set('href','#'+target.fragment)
            else:raise ValueError('Unreviewed link')
    if column_text(node)!=before:raise ValueError('Article text changed')
    return lx.tostring(node,encoding='unicode',method='html')

def mahfi_archive_photo():
    """Independently licensed event image, explicitly not a headshot."""
    path=PUBLIC/'assets'/'writers'/'mahfi-egilmez-etkinlik.webp'
    if not path.exists():
        raw=fetch(MAHFI_PHOTO,'upload.wikimedia.org',3_500_000)
        with Image.open(io.BytesIO(raw)) as im:
            im=ImageOps.exif_transpose(im).convert('RGB')
            if min(im.size)<320:raise ValueError('Archive photo too small')
            im.thumbnail((1000,750))
            path.parent.mkdir(parents=True,exist_ok=True)
            im.save(path,'WEBP',quality=82)
    with Image.open(path) as im:im.verify()
    return {'portrait':'/assets/writers/mahfi-egilmez-etkinlik.webp','portrait_credit':'Bjelica / Wikimedia Commons, CC BY-SA 4.0 · 11.10.2023 etkinlik arşivi · boyut/format değiştirildi','portrait_source':MAHFI_PHOTO_SOURCE,'portrait_license':'https://creativecommons.org/licenses/by-sa/4.0/','photo_alt':'11 Ekim 2023 Altınbaş Üniversitesi ekonomi söyleşisi arşiv fotoğrafı'}

def mahfi_article(url,title,date,feed_body=None):
    doc=lx.fromstring(fetch(url,'www.mahfiegilmez.com'),parser=lx.HTMLParser(encoding='utf-8'))
    nodes=doc.xpath('//*[contains(concat(" ",normalize-space(@class)," ")," post-body ")]')
    titles=doc.xpath('//*[contains(concat(" ",normalize-space(@class)," ")," post-title ")]')
    if len(nodes)!=1 or not any(column_text(t)==title for t in titles):raise ValueError('Article title/body not verified')
    if feed_body:
        feed_node=lx.fragment_fromstring(feed_body,create_parent='div')
        if column_text(feed_node)!=column_text(nodes[0]):raise ValueError('Feed and original full text differ')
    raw=column_text(nodes[0])
    if re.search(r'\b(?:konuk yazar|misafir yazar|guest author|alıntı yazı)\b',raw[:500],re.I):raise ValueError('Guest article requires separate permission')
    return {'id':hashlib.sha256(url.encode()).hexdigest()[:16],'author':'Mahfi Eğilmez','date':date,'title':title,'url':url,'source':'Kendime Yazılar','topic':'Ekonomi','mode':'licensed','policy':MAHFI_POLICY,'body_html':column_body(nodes[0])}

def column_catalog():
    registry=load('column-sources.json',{}) or {}
    profiles=[x for x in registry.get('sources',[]) if isinstance(x,dict) and x.get('id')]
    diagnostics={'checked':NOW.isoformat(),'accepted':0,'rejected':{},'source':'Kendime Yazılar','policy_verified':False,
                 'registered_writers':len(profiles),
                 'enabled_writers':sum(x.get('enabled') is True and x.get('adapter')=='mahfi' and x.get('text_rights')=='verified' and x.get('photo_rights') in ('verified','verified_archive') for x in profiles),
                 'pending_writers':[{'id':x['id'],'name':x.get('name'),'text_rights':x.get('text_rights'),'photo_rights':x.get('photo_rights')} for x in profiles if x.get('enabled') is not True]}
    def reject(reason):
        diagnostics['rejected'][reason]=diagnostics['rejected'].get(reason,0)+1
    cache=load('columns-full.json',{}) or {}
    cached={x['url']:x for x in cache.get('items',[]) if isinstance(x,dict) and column_url(x.get('url')) and x.get('mode')=='licensed' and x.get('body_html')}
    try:
        policy=column_text(lx.fromstring(fetch(MAHFI_POLICY,'www.mahfiegilmez.com'),parser=lx.HTMLParser(encoding='utf-8')))
        if 'başlığı ve içeriği hiç değiştirilmeden yayınlanabilir' not in policy or 'yazar adı belirtilerek' not in policy or 'bu bloga link' not in policy:
            raise ValueError('Current permission could not be confirmed')
        diagnostics['policy_verified']=True
    except Exception as exc:
        reject('policy_'+type(exc).__name__)
        save('columns-diagnostic.json',diagnostics)
        return []
    # Fetch each newly published post from the author's own full Atom feed.
    candidates=[]
    try:
        feed=feedparser.parse(fetch(MAHFI_HOME+'feeds/posts/default?alt=atom&max-results=15','www.mahfiegilmez.com'),sanitize_html=False,resolve_relative_uris=False)
        diagnostics['feed_entries']=len(feed.entries)
        for x in feed.entries:
            url=column_url(x.get('link'))
            date=when(x.get('published'))
            title=str(x.get('title','')).strip()
            detail=x.get('author_detail') or {}
            author=str(detail.get('name') or x.get('author','')).strip()
            content=x.get('content') or []
            body=content[0].get('value','') if content else ''
            if not url:reject('feed_url');continue
            if not date:reject('feed_date');continue
            if not title:reject('feed_title');continue
            if author.casefold()!='mahfi eğilmez'.casefold():reject('feed_author');continue
            if not body:reject('feed_body');continue
            if not NOW-dt.timedelta(days=90)<=date<=NOW+dt.timedelta(minutes=5):continue
            candidates.append((url,title,date.isoformat(timespec='seconds'),body))
        diagnostics['feed_candidates']=len(candidates)
    except Exception as exc:reject('feed_'+type(exc).__name__)
    # This one article was independently reviewed; fallback if feed is unavailable.
    if not any(x[0]==MAHFI_SEED for x in candidates):
        candidates.append((MAHFI_SEED,'Düşük Büyüme, Düşük PMI, Yüksek İşsizlik ve Yüksek Enflasyon','2026-12-02',None))
    # New/unpublished entries take priority; keep retrying older eligible articles
    # in rotation rather than fetching the same five items on every build.
    tried=cache.get('attempted',{}) or {}
    candidates.sort(key=lambda x:x[2],reverse=True)
    candidates.sort(key=lambda x:(x[0] in cached,tried.get(x[0],'')))
    for url,title,date,body in candidates[:5]:
        tried[url]=NOW.isoformat()
        try:
            cached[url]=mahfi_article(url,title,date,body)
        except Exception as exc:
            reject(str(exc)[:100] if isinstance(exc,ValueError) else type(exc).__name__)
            # A changed or unverifiable source article cannot silently become a summary.
            if isinstance(exc,ValueError):cached.pop(url,None)
    items=sorted(cached.values(),key=lambda x:x['date'],reverse=True)[:80]
    save('columns-full.json',{'items':items,'attempted':{k:v for k,v in tried.items() if column_url(k) and isinstance(v,str) and (when(v) or NOW)>=NOW-dt.timedelta(days=100)}})
    try:
        photo=mahfi_archive_photo()
        for x in items:x.update(photo)
        diagnostics['photo_verified']=True
    except Exception as exc:
        diagnostics['photo_verified']=False
        reject('photo_'+type(exc).__name__)
        items=[]
    diagnostics['accepted']=len(items)
    save('columns-diagnostic.json',diagnostics)
    return items

def group_columns(columns):
    groups={}
    for x in sorted(columns,key=lambda r:r['date'],reverse=True):
        key=x['author'].strip().casefold()
        group=groups.setdefault(key,[])
        if not any(r['id']==x['id'] for r in group):group.append(x)
    return list(groups.values())

def column_profile(group,limit=None):
    def esc(v):return html.escape(str(v),quote=True)
    x=group[0]
    pic='<img class="writer-portrait" src="'+esc(x['portrait'])+'" alt="'+esc(x['photo_alt'])+'" loading="lazy"><small class="portrait-credit"><a href="'+esc(x['portrait_source'])+'">'+esc(x['portrait_credit'])+'</a> · <a href="'+esc(x['portrait_license'])+'">Lisans</a></small>'
    links=[]
    for row in group[:limit]:
        links.append('<li><a href="/yazi/'+esc(row['id'])+'/"><strong>'+esc(row['title'])+'</strong></a><span class="m">'+esc(row['date'][:10])+' · Tam metin</span></li>')
    return '<article class="writer-card writer-profile"><div class="writer-profile-head"><div class="writer-photo">'+pic+'</div><div><span class="k">İzinli dış analiz</span><h2>'+esc(x['author'])+'</h2><p class="m">'+esc(x['source'])+' · '+str(len(group))+' yazı</p></div></div><ul class="writer-articles">'+''.join(links)+'</ul></article>'

def static_columns(columns):
    return '<h1 class="ch">Yazarlar ve dış analizler</h1><p class="m">Yalnızca tam metin yeniden yayın izni bulunan yazılar. Dış analizler KAF Haber yazar kadrosuna ait değildir.</p><div class="writer-grid">'+''.join(column_profile(g) for g in group_columns(columns))+'</div>'+('' if columns else '<p>İzin ve görsel kontrolünden geçen yazılar burada yayımlanacaktır.</p>')

def static_column_detail(x):
    def esc(v):return html.escape(str(v),quote=True)
    pic='<figure class="column-photo"><img class="writer-portrait" src="'+esc(x['portrait'])+'" alt="'+esc(x['photo_alt'])+'"><figcaption class="m"><a href="'+esc(x['portrait_source'])+'">'+esc(x['portrait_credit'])+'</a> · <a href="'+esc(x['portrait_license'])+'">Lisans</a></figcaption></figure>'
    return '<article class="art column-detail"><div class="bc"><a href="/">Ana Sayfa</a> › <a href="/yazarlar/">Dış analizler</a></div><span class="k">İzinli dış analiz · '+esc(x['topic'])+'</span><h1>'+esc(x['title'])+'</h1>'+pic+'<div class="meta">'+esc(x['author'])+' · '+esc(x['source'])+' · '+esc(x['date'])+'</div><p class="column-disclosure">Yazarın açık izni kapsamında özgün başlık ve tam metin değiştirilmeden yayımlanmaktadır. Yazar KAF Haber kadrosunda değildir. Kaynak: <a href="'+MAHFI_HOME+'">www.mahfiegilmez.com</a></p><div class="txt">'+x['body_html']+'</div><p><a class="writer-license" href="'+esc(x['url'])+'" rel="noopener noreferrer">Özgün yazı</a> · <a href="'+esc(x['policy'])+'">Yeniden yayın koşulları</a></p></article>'

def prune_column_pages(columns):
    root=PUBLIC/'yazi'
    if not root.exists():return
    active={x['id'] for x in columns}
    for folder in root.iterdir():
        if folder.is_dir() and re.fullmatch(r'[a-f0-9]{16}',folder.name) and folder.name not in active:
            p=folder/'index.html'
            if p.is_file():p.unlink()
            if not any(folder.iterdir()):folder.rmdir()

def publication_status(rows):
    """Track successful builds separately from the dates of the published articles."""
    today=(NOW+dt.timedelta(hours=3)).date()
    dates=[d for x in rows if (d:=when(x.get('date'))) and d<=NOW+dt.timedelta(minutes=5)]
    today_rows=[x for x in rows if (d:=when(x.get('date'))) and d<=NOW+dt.timedelta(minutes=5) and (d+dt.timedelta(hours=3)).date()==today]
    return {'checked':NOW.isoformat(timespec='seconds'),'latest_article':max(dates).isoformat(timespec='seconds') if dates else None,'today_published':len(today_rows),'today_full_text':sum(x.get('kind')!='link' and sum(len(p.split()) for p in x.get('body',[]) if isinstance(p,str))>=70 for x in today_rows),'published':len(rows)}

def render(rows):
    shell=(ROOT/'src'/'shell.html').read_text(encoding='utf-8')
    if shell.count('__KAF_NEWS__')!=1:raise ValueError('Template marker mismatch')
    prefix,ui=shell.split('__KAF_NEWS__')
    base=site_base()
    market=load('market.json',{}) or {}
    portal=load('portal.json',{}) or {}
    columns=column_catalog()
    prune_column_pages(columns)
    status=publication_status(rows)
    (PUBLIC/'publication-status.json').write_text(js(status),encoding='utf-8')
    # Same original CSS, logo and UI; only data and route change.
    script=ui.rsplit('</script>',1)[0]+'''
;(()=>{const el=document.getElementById('publication-status');if(!el)return;
const fmt=d=>new Date(d).toLocaleString('tr-TR',{timeZone:'Europe/Istanbul',day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit'});
function show(s){const age=Date.now()-Date.parse(s.checked),latest=Date.parse(s.latest_article);
const stale=!Number.isFinite(age)||age>90*60000||age< -300000;
el.textContent='Son yayın kontrolü: '+fmt(s.checked)+' · Son haber: '+(Number.isFinite(latest)?fmt(s.latest_article):'Henüz yok')+(stale?' · Yayın akışı gecikmiş olabilir':'');
el.style.borderLeftColor=stale?'#b45309':'#1b2548';}
fetch('/publication-status.json',{cache:'no-store'}).then(r=>{if(!r.ok)throw Error('status');return r.json()}).then(show).catch(()=>{el.textContent+=' · Güncel durum doğrulanamadı';});
})();
'''
    assets=PUBLIC/'assets';assets.mkdir(parents=True,exist_ok=True)
    (assets/'ui.js').write_text(script,encoding='utf-8')
    news_script='const KAF_ROWS='+js(rows)+';'
    (assets/'news.js').write_text(news_script,encoding='utf-8')
    ui_version=hashlib.sha256(script.encode()).hexdigest()[:12]
    news_version=hashlib.sha256(news_script.encode()).hexdigest()[:12]
    # First script tag already belongs to the original shell.
    prefix=shared_shell_assets(prefix.rsplit('<script>',1)[0],assets)
    def emit(path,route,title,article=None,column=None):
        head=re.sub(r'<title>.*?</title>',lambda _: '<title>'+html.escape(title)+'</title>',prefix,count=1,flags=re.S)
        if article:
            desc=clean(article.get('spot') or article.get('excerpt') or (article.get('body') or [article['title']])[0])[:160]
            head=head.replace('</head>',article_metadata(article,base,path)+'</head>',1)
            if article.get('kind')=='link':
                head=head.replace('</head>','<meta name="robots" content="noindex,follow"></head>',1)
            head=re.sub(r'<meta name="description"[^>]*>',lambda _: '<meta name="description" content="'+html.escape(desc,quote=True)+'">',head,count=1)
        nav='<a href="/">Ana Sayfa</a>'+''.join('<a href="/kategori/'+slug+'/">'+html.escape(label)+'</a>' for label,slug in CATS.items() if slug!='video')+'<a href="/yazarlar/">Yazarlar</a><a href="/burclar/">Burçlar</a>'
        head=head.replace('<div class="w" id="nv"></div>','<div class="w" id="nv">'+nav+'</div>',1)
        if article or column or route.startswith('kategori-') or route=='yazarlar':
            if column:
                initial=static_column_detail(column)
                head=head.replace('</head>','<meta name="robots" content="noindex,follow"></head>',1)
            elif route=='yazarlar':
                initial=static_columns(columns)
            elif article:
                initial=static_article(article)
            else:
                label=next((k for k,v in CATS.items() if v==route.removeprefix('kategori-')),'Haberler')
                initial='<h1 class="ch">'+html.escape(label)+'</h1>'+static_news_links([x for x in rows if x['category']==label],300)
            head=head.replace('<div id="home">','<div id="home" hidden>',1)
            head=head.replace('<main class="w" id="pg" hidden></main>','<main class="w" id="pg">'+initial+'</main>',1)
        elif not route:
            head=head.replace('<div class="g5" id="ed"></div>','<div class="g5" id="ed">'+static_news_links(rows,30)+'</div>',1)
            if path=='index.html':
                checked=(NOW+dt.timedelta(hours=3)).strftime('%d.%m.%Y %H:%M')
                bar='<div id="publication-status" role="status" style="margin:12px 0;padding:8px 12px;background:#f5f6f8;border-left:3px solid #1b2548;color:#465066;font-size:12px">Son yayın kontrolü: '+checked+'</div>'
                head=head.replace('<div id="home"><main class="w">','<div id="home"><main class="w">'+bar,1)
        if not article and base and path!='404.html':
            url=base+'/'+path.removesuffix('index.html')
            description='KAF Haber – '+title+'. Güncel haberler ve fotoğraflı haber arşivi.'
            head=re.sub(r'<meta name="description"[^>]*>','<meta name="description" content="'+html.escape(description,quote=True)+'">',head,count=1)
            head=head.replace('</head>','<link rel="canonical" href="'+html.escape(url,quote=True)+'"></head>',1)
        data='const NEWS={rows:KAF_ROWS,market:'+js(market)+',portal:'+js(portal)+',columns:'+js([{k:v for k,v in x.items() if k!='body_html'} for x in columns])+',online:true,route:'+js(route)+'};'
        p=PUBLIC/path;p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(head+'<script src="/assets/news.js?v='+news_version+'"></script><script>'+data+'</script><script src="/assets/ui.js?v='+ui_version+'"></script></body></html>',encoding='utf-8')
    emit('index.html','','KAF Haber')
    for label,k in CATS.items():emit('kategori/'+k+'/index.html','kategori-'+k,label+' | KAF Haber')
    for x in rows:
        if re.fullmatch(r'[a-z0-9-]{1,100}',x['id']):emit('haber/'+x['id']+'/index.html','haber-'+x['id'],x['title']+' | KAF Haber',x)
    emit('yazarlar/index.html','yazarlar','Yazarlar ve analiz | KAF Haber')
    for column in columns:emit('yazi/'+column['id']+'/index.html','yazi-'+column['id'],column['title']+' | KAF Haber',column=column)
    emit('burclar/index.html','burclar','Günlük burç yorumları | KAF Haber')
    emit('404.html','','KAF Haber')
    write_sitemaps(rows,base)
    write_rss(rows,base)
    robots='User-agent: *\nAllow: /\n'
    if base:robots+='Sitemap: '+base+'/sitemap.xml\nSitemap: '+base+'/news-sitemap.xml\n'
    (PUBLIC/'robots.txt').write_text(robots,encoding='utf-8')
    if sum(1 for p in PUBLIC.rglob('*') if p.is_file())>19000:raise RuntimeError('Static file cap reached; publishing aborted')
def content_quality(rows):
    report={'generated_at':NOW.isoformat(timespec='seconds'),'total':len(rows),'categories':{},'fresh_48h':0,'complete':0,'original':0,'with_photo':0,'long_400_words':0,'short_source_record':0}
    for row in rows:
        d=when(row.get('date'))
        fresh=bool(d and NOW-dt.timedelta(hours=48)<=d<=NOW+dt.timedelta(minutes=5))
        body=row.get('body') or []
        words=sum(len(p.split()) for p in body if isinstance(p,str))
        complete=row.get('kind')!='link' and words>=70
        values={'total':1,'fresh_48h':int(fresh),'complete':int(complete),'original':int(row.get('kind')=='original'),'with_photo':int(bool(row.get('image'))),'long_400_words':int(complete and words>=400),'short_source_record':int(row.get('kind')=='link')}
        cat=report['categories'].setdefault(row['category'],{k:0 for k in values})
        for k,v in values.items():
            cat[k]+=v
            if k!='total':report[k]+=v
    return report

def retain_published_archive(rows):
    """Keep previous locally published records, with original dates and credits."""
    p=PUBLIC/'assets'/'news.js'
    if not p.exists():return rows
    try:
        raw=p.read_text(encoding='utf-8').strip()
        prefix='const KAF_ROWS='
        if not raw.startswith(prefix) or not raw.endswith(';'):return rows
        old=json.loads(raw[len(prefix):-1])
        if not isinstance(old,list):return rows
    except (OSError,ValueError):return rows
    seen={r['id'] for r in rows}
    urls={dedup_key(r) for r in rows}
    retained=[]
    for r in old:
        if not isinstance(r,dict) or not all(isinstance(r.get(k),str) and r[k] for k in ('id','title','category','date','url','source')):continue
        if r['category'] not in CATS or r['id'] in seen or dedup_key(r) in urls:continue
        if r.get('image_rights_confirmed') is not True:continue
        if not when(r['date']):continue
        retained.append(r);seen.add(r['id']);urls.add(dedup_key(r))
        if len(retained)>=3000:break
    return rows+retained

def edition_progress(rows,ready):
    goals={k:30 for k in CATS if k!='Video'}
    counts={}
    for name,goal in goals.items():
        group=[r for r in ready if r.get('category')==name]
        full=sum(r.get('kind')!='link' and sum(len(p.split()) for p in r.get('body',[]) if isinstance(p,str))>=70 for r in group)
        counts[name]={'photo_articles':len(group),'full_text_articles':full,'target':goal,'missing_full_text':max(0,goal-full)}
    return {'checked':NOW.isoformat(),'target':sum(goals.values()),'photo_articles':sum(v['photo_articles'] for v in counts.values()),'full_text_articles':sum(v['full_text_articles'] for v in counts.values()),'balanced_full_text_articles':sum(min(v['full_text_articles'],v['target']) for v in counts.values()),'remaining_full_text':sum(v['missing_full_text'] for v in counts.values()),'categories':counts}

def main():
    rows=collect()
    previous=load('market.json',{}) or {}
    current=market_data()
    portal_data()
    rows.extend(own_reports(current,previous))
    rows=retain_published_archive(rows)
    for row in rows:piha_editorial_category(row)
    rows.sort(key=lambda x:x['date'],reverse=True)
    enrich_photos(rows)
    photos(rows)
    save('photo-review.json',[{'id':x['id'],'title':x['title'],'source':x['source'],'url':x['url'],'candidate':x.get('image_candidate','')} for x in rows if not x.get('image')])
    ready=publishable_photos(rows)
    if not ready:raise RuntimeError('No verified photos; preserve last published edition')
    quality=content_quality(rows)
    quality['published']=len(ready)
    quality['pending_photo']=len(rows)-len(ready)
    quality['public_photo_coverage']=100
    quality['published_categories']={k:sum(r['category']==k for r in ready) for k in CATS}
    quality['published_full_text']=sum(r.get('kind')!='link' and sum(len(p.split()) for p in r.get('body',[]) if isinstance(p,str))>=70 for r in ready)
    save('content-quality.json',quality)
    save('edition-progress.json',edition_progress(rows,ready))
    print('CONTENT QUALITY',json.dumps(quality,ensure_ascii=False))
    prune_unpublished_pages(ready)
    render(ready)
    print('PUBLISHED DATA',len(ready),'photo-verified items; pending',len(rows)-len(ready))
if __name__=='__main__':main()
