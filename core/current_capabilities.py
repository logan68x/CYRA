"""Answer self-status requests from recorded implementations, not persona notes."""
import json,re,unicodedata
from pathlib import Path

def requested(text):
    value=''.join(c for c in unicodedata.normalize('NFKD',str(text).lower()) if not unicodedata.combining(c))
    if value.lstrip().startswith('/'):
        return False
    changes=re.search(r'\b(?:ultimas|recientes|nuevas)\s+(?:mejoras|funciones|capacidades)\b',value) or re.search(r'\bmejoras\b.*\b(?:incorporaste|implementaste|agregaste)\b',value)
    return bool(changes and re.search(r'\b(?:cyra|tenes|teneis|tienes|sistema|incorporaste|implementaste|agregaste)\b',value))

def response(path=None, root=None):
    from core.vault_knowledge import ROOT
    root=Path(root or ROOT)
    try:
        data=json.loads(Path(path or root/'config/new_features.json').read_text(encoding='utf-8-sig'))
    except (OSError,ValueError):
        return 'No pude leer el registro local de mejoras. No voy a inventar funciones ni dar una auditoría por terminada.'
    features={}
    for item in (data.get('pending') or [])+(data.get('announced') or []):
        if not isinstance(item,dict) or item.get('implementation_verified') is not True:
            continue
        modules=item.get('required_modules') or []
        if not modules or any(not (root/name).is_file() for name in modules):
            continue
        features[item['id']]=item
    if not features:
        return 'No encontré mejoras verificadas en el registro local. No voy a confundir una propuesta con una función implementada.'
    items=sorted(features.values(),key=lambda x:(x.get('date',''),x['id']),reverse=True)[:6]
    lines=['Estas son las mejoras registradas e incorporadas al código fuente local de CYRA:']
    for item in items:
        lines.append('• '+item['title']+': '+item['description'])
    lines.append('Estas mejoras corresponden a la copia local de CYRA. La cuota de voz y el acceso a cada disco pueden limitar su uso.')
    return '\n'.join(lines)
