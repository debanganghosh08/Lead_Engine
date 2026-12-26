# test 6, step 3: is the main phone / main role or brand email really on the live page? Prints the place on the page for my own eyes (private output).
import json,re,html,collections,urllib.parse as U
S=json.load(open('evidence/checker/a_private_t6_sample.json',encoding='utf-8')); T=json.load(open('cache/tmp/checka/t6_pages.json',encoding='utf-8'))
def cf(m):
    h=bytes.fromhex(m[1]); return ' '+bytes(b^h[0] for b in h[1:]).decode('utf-8','replace')+' '
def flat(t):
    t=re.sub(r'data-cfemail="([0-9a-f]+)"',cf,t); t=re.sub(r'/cdn-cgi/l/email-protection#([0-9a-f]+)',cf,t)
    return U.unquote(html.unescape(html.unescape(t)))
def vis(t):
    t=re.sub(r'data-cfemail="([0-9a-f]+)"[^>]*>',lambda m:'>'+cf(m),t)
    t=re.sub(r'<a\b[^>]*href=["\'](?:tel|mailto):([^"\'?]+)[^>]*>',lambda m:' <'+m[1]+'> ',t,flags=re.I)
    t=re.sub(r'(?is)<(script|style|noscript)\b[^>]*>.*?</\1>',' ',t); t=re.sub(r'<(?!\+?[\d])[^<>]*>',' ',t); return re.sub(r'\s+',' ',html.unescape(t))
def phone_at(t,v):
    d=re.sub(r'\D','',v); d=d[2:] if v.startswith('+91') else d; n=d.lstrip('0')
    m=re.search(r'(?<!\d)(?:\+?91[\s\-.()/]*|0{0,2}91[\s\-.()]*|0)?'+r'[\s\-.()/\u00a0\u2010-\u2015\u200b-\u200f\u202a-\u202e\u2060-\u2069]*'.join(n)+r'(?!\d)',t); return m
def mail_at(t,v):
    a,b=v.split('@'); return re.search(re.escape(a)+r'\s*(?:@|\[at\]|\(at\)|\[@\]|\bat\b)\s*'+re.escape(b).replace(r'\.',r'\s*(?:\.|\[dot\]|\(dot\))\s*'),t,re.I)
out=open('evidence/checker/a_private_t6_look.txt','w',encoding='utf-8'); C=collections.Counter()
for i,d in enumerate(S,1):
    p=(d.get('phones') or [None])[0]; e=next((x for x in d.get('emails') or [] if x['type'] in('role','brand')),None)
    print(f"\n#{i} {d['name']} | {d.get('category')} | {d.get('city')} | asked {d['website']} -> {d.get('final_url')} | title: {(d.get('title') or '')[:90]} | match {d.get('match_score')}: {d.get('match_why','')[:120]} | L0 {d.get('l0_phones')} {d.get('l0_emails')}",file=out)
    for nm,x,fn in (('phone',p,phone_at),('email',e,mail_at)):
        if not x: C[nm,'none']+=1; continue
        g=T[x['url']]; t=g['live'] or g['saved']; src='live' if g['live'] else 'saved'
        f,v=flat(t),vis(t); m=fn(v,x['value']); r='visible'
        if not m: m=fn(f,x['value']); r='in code'; v=f
        if not m: r='NOT FOUND'
        if r=='NOT FOUND' and g['saved'] and (fn(vis(g['saved']),x['value']) or fn(flat(g['saved']),x['value'])): r='NOT FOUND LIVE, IN SAVED'
        C[nm,src,r]+=1
        ctx=v[max(0,m.start()-130):m.end()+90].replace('\n',' ') if m else ''
        print(f"   {nm} {x['value']} [{x.get('type')}/{x['how']}] {src} {r} {x['url']}\n       ...{ctx}...",file=out)
    print("   others:",[(q['value'],q.get('type')) for q in (d.get('phones') or [])[1:5]],[(q['value'],q['type']) for q in (d.get('emails') or [])[:5]],file=out)
for k,n in sorted(C.items(),key=str): print(k,n)
