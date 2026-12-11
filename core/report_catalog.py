"""Read-only catalog of reports; opaque IDs never accept arbitrary file paths."""
from __future__ import annotations
import hashlib,os,re,time,unicodedata,zipfile
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
from xml.etree import ElementTree

EXTENSIONS={'.md','.txt','.jsonl','.pdf','.docx'}
_cache={}

def fold(value):return ''.join(c for c in unicodedata.normalize('NFKD',str(value).lower()) if not unicodedata.combining(c))

def _roots():
    from actions.obsidian_brain import get_vault_dir
    root=Path(__file__).resolve().parents[1]
    return [Path(get_vault_dir()),root/'reports',root/'Informes']

def _kind(relative):
    s=fold(relative)
    if any(x in s for x in ('conversaciones/','whatsapp/','.obsidian/','plantilla','template')):return None
    if 'kanban' in s:return 'Seguimiento'
    if 'alerta' in s:return 'Alerta'
    if s.endswith('.jsonl') and ('reports/' in s or 'reports-locales/' in s):return 'Registro de actividad'
    if 'auditor' in s or 'supervision' in s:return 'Auditoría'
    if 'propuesta' in s or 'innovacion' in s:return 'Propuesta'
    if '/consejo-' in '/'+s:return 'Debate del consejo'
    if any(x in s for x in ('informe','reporte','reports/','investigaciones/','caso_','remediacion/')):return 'Informe'
    if 'central de agentes/' in s:return 'Seguimiento'
    return None

def _topic(relative,head):
    metadata=head.split('---',2)[1] if head.startswith('---') and head.count('---')>=2 else ''
    explicit=re.search(r'^(?:tema|topic|categoria):\s*["\']?([^\n"\']+)',metadata,re.M|re.I)
    if explicit:return explicit[1].strip()[:80]
    if 'central de agentes/' in fold(relative):return 'Agentes y mejoras'
    s=fold(relative+' '+head[:1000])
    for terms,label in [(['herrera'],'Caso Herrera'),(['ciberseguridad','seguridad','fraud','osint'],'Seguridad e investigaciones'),(['trading','inversion','finanzas'],'Finanzas'),(['voz','audio','kore'],'Voz y audio'),(['whatsapp','telegram','correo'],'Comunicaciones'),(['consejo','agentes','agents'],'Agentes y mejoras'),(['memoria','vault','obsidian'],'Memoria y conocimiento'),(['remediacion','tecnico','cyra_docs'],'Desarrollo de CYRA')]:
        if any(t in s for t in terms):return label
    return 'General'

def catalog(roots=None,refresh=False):
    roots=[Path(p).resolve() for p in (roots if roots is not None else _roots())]
    key=tuple(map(str,roots));cached=_cache.get(key)
    if cached and not refresh and time.monotonic()-cached[0]<20:return cached[1]
    entries=[];seen=set();warnings=[]
    for index,root in enumerate(roots):
        if not root.is_dir():continue
        for folder,dirs,files in os.walk(root,followlinks=False):
            dirs[:]=[d for d in dirs if d not in {'.obsidian','.git','node_modules','backups','Conversaciones','WhatsApp','01-Sources'} and not (Path(folder)/d).is_symlink()]
            for name in files:
                p=Path(folder)/name
                if p.suffix.lower() not in EXTENSIONS or p.is_symlink():continue
                try:
                    resolved=p.resolve()
                    if not resolved.is_relative_to(root) or resolved in seen:continue
                    rel=p.relative_to(root).as_posix();kind=_kind(rel if index==0 else 'reports-locales/'+rel)
                    if not kind:continue
                    seen.add(resolved);stat=p.stat();head=''
                    if p.suffix.lower() in {'.md','.txt'}:
                        with p.open(encoding='utf-8-sig',errors='replace') as f:head=f.read(8192)
                    title_match=re.search(r'^#\s+(.+)',head,re.M)
                    author=re.search(r'^(?:author|autor|agente|responsable):\s*(.+)',head,re.M|re.I)
                    status=re.search(r'^(?:estado|status):\s*(.+)',head,re.M|re.I)
                    identity=hashlib.sha256((str(root)+'/'+rel).encode()).hexdigest()[:24]
                    entries.append({'id':identity,'title':title_match[1][:180] if title_match else p.stem.replace('_',' '),'topic':_topic(rel,head),'kind':kind,'author':author[1].strip()[:120] if author else 'Autor no indicado','status':status[1].strip()[:80] if status else 'Sin validar en el catálogo','modified':datetime.fromtimestamp(stat.st_mtime,timezone.utc).isoformat(),'relative_path':rel,'extension':p.suffix.lower(),'size':stat.st_size,'_path':str(resolved),'_root':str(root)})
                except OSError:warnings.append('No se pudo leer algún archivo; actualizá el catálogo para reintentar.')
    entries.sort(key=lambda e:e['modified'],reverse=True)
    result={'entries':entries,'warnings':list(set(warnings))};_cache[key]=(time.monotonic(),result);return result

def list_reports(query='',topic='',kind='',roots=None,refresh=False):
    data=catalog(roots,refresh);all_rows=data['entries'];q=fold(query)
    rows=[r for r in all_rows if (not topic or r['topic']==topic) and (not kind or r['kind']==kind) and (not q or q in fold(' '.join(str(r[k]) for k in ('title','relative_path','topic','author','kind'))))]
    return {'ok':True,'reports':[{k:v for k,v in r.items() if not k.startswith('_')} for r in rows],'total':len(rows),'topics':dict(sorted(Counter(r['topic'] for r in all_rows).items())),'kinds':dict(sorted(Counter(r['kind'] for r in all_rows).items())),'warnings':data['warnings']}

def resolve_report(identity,roots=None):
    if not re.fullmatch(r'[a-f0-9]{24}',str(identity)):raise ValueError('Identificador de informe inválido.')
    row=next((r for r in catalog(roots)['entries'] if r['id']==identity),None)
    if not row:raise ValueError('Informe no encontrado. Actualizá el catálogo.')
    p=Path(row['_path']);root=Path(row['_root'])
    if p.is_symlink() or not p.resolve().is_relative_to(root) or not p.is_file():raise ValueError('El informe ya no está disponible en su ubicación autorizada.')
    return p,row

def read_report(identity,roots=None):
    try:
        p,row=resolve_report(identity,roots)
        if p.stat().st_size>15000000:return {'ok':True,'content':'Archivo demasiado grande para la vista de lectura. Abrilo con su aplicación.','truncated':True}
        if p.suffix.lower()=='.pdf':
            try:
                from pypdf import PdfReader
                content='\n\n'.join(page.extract_text() or '' for page in PdfReader(p).pages[:100])
            except ImportError:content='La lectura de PDF no está disponible en esta instalación. Usá Abrir archivo.'
        elif p.suffix.lower()=='.docx':
            with zipfile.ZipFile(p) as z:
                if z.getinfo('word/document.xml').file_size>10000000:raise ValueError('Documento demasiado grande.')
                tree=ElementTree.fromstring(z.read('word/document.xml'))
                content='\n'.join(''.join(n.itertext()) for n in tree.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p'))
        else:content=p.read_text(encoding='utf-8-sig',errors='replace')
        return {'ok':True,'title':row['title'],'content':content[:250000],'truncated':len(content)>250000}
    except Exception:return {'ok':False,'error':'No se pudo leer el informe. Puede haberse movido o tener un formato no compatible.'}
