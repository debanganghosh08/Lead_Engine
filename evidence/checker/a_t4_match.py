def norm(p):
    return re.sub(r'%([0-9a-fA-F]{2})',lambda m:(chr(int(m[1],16)) if re.match(r'[A-Za-z0-9\-._~]',chr(int(m[1],16))) else '%'+m[1].upper()),U.quote(p,safe="%/*$?&=;:@+,!~'()[]#-._|",errors='surrogateescape'))
def rx(p):
    q=norm(p); end=q.endswith('$'); q=q[:-1] if end else q
    return re.compile('.*'.join(re.escape(x) for x in q.split('*'))+('$' if end else ''),re.S)
def ok(rules,url):
    u=U.urlsplit(url); path=norm((u.path or '/')+('?'+u.query if u.query else ''))
    best=(-1,1)
    for a,p in rules:
        if p and rx(p).match(path): best=max(best,(len(norm(p)),1 if a else 0))
    return best[1]==1
