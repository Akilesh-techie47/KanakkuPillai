"""Check app-owned compiled Java direct platform member references against installed Android SDK API DB.
Does not cover third-party libraries, reflection, runtime crypto providers or D8-generated members.
"""
import re,sys,xml.etree.ElementTree as ET
from pathlib import Path
api=ET.parse(sys.argv[1]).getroot()
classes={x.attrib['name']:x for x in api.findall('class')}
def since(x,default=1):
    val=x.get('since',str(default)); return int(val.split('.')[0])
def resolve(owner, kind, key, seen=frozenset()):
    if owner in seen or owner not in classes:return None
    seen=seen|{owner}; c=classes[owner]; level=since(c)
    for n in c.findall(kind):
        if n.get('name')==key:return max(level,since(n,level))
    if key.startswith('<init>'):return None
    choices=[]
    for parent in list(c.findall('extends'))+list(c.findall('implements')):
        v=resolve(parent.get('name'),kind,key,seen)
        if v is not None: choices.append(max(level,since(parent,level),v))
    return min(choices) if choices else None
refs=set(); skipped=set()
for line in Path(sys.argv[2]).read_text(encoding='utf-8-sig').splitlines():
    m=re.match(r'\s*#\d+ = (Methodref|InterfaceMethodref|Fieldref)\s+.*?//\s+([^\s]+)\.([^.:]+):([^\s]+)',line)
    if not m:continue
    typ,owner,name,desc=m.groups();name=name.strip('"')
    if not owner.startswith(('android/','java/','javax/','org/json/')):continue
    if owner.startswith('java/lang/invoke/'):
        skipped.add((owner,name,desc));continue # javac bootstrap, D8 handles lambda/string concat; not an app runtime call
    kind='field' if typ=='Fieldref' else 'method';key=name if kind=='field' else name+desc
    refs.add((owner,kind,key))
new=[];unknown=[];hits=[]
for ref in sorted(refs):
    level=resolve(*ref)
    if level is None:unknown.append(ref)
    elif level>26:new.append((level,*ref))
    else:hits.append((level,*ref))
print(f'Direct platform references: {len(refs)}; SDK API <=26 resolved: {len(hits)}; above26: {len(new)}; unresolved: {len(unknown)}')
for x in new:print('NEWER',*x)
for x in unknown:print('UNRESOLVED',*x)
for x in sorted(skipped):print('JAVAC BOOTSTRAP (D8 not checked)',*x)
print('Original crash API:',resolve('java/math/BigInteger','method','longValueExact()J'))
assert resolve('java/math/BigInteger','method','longValueExact()J')==31
assert not new, 'Newer API direct references'
