"""Conservative normalization of the assistant vocative, not document content."""
import re,unicodedata
ALIASES=r'(?:cyra|zayra|zaira|saira|cira|sayra|sahira|za\s+ira|sa\s+ira)'
def fold(text):return ''.join(c for c in unicodedata.normalize('NFKD',str(text).lower()) if not unicodedata.combining(c))

def normalize_voice_contact(text):
 """Repair only complete, short voice contact checks; retain raw STT separately."""
 value=fold(text).strip(' ¿?¡!.,;:')
 name=r'(?:'+ALIASES+r'|shakira|esa\s+ira)'
 check=r'me\s+(?:escuchas|escuchaste|cuyas)'
 # No fuzzy matching: negations, longer requests and artist questions stay intact.
 match=re.fullmatch(name+r'[ ,;:¿¡]+('+check+r')|('+check+r')[ ,;:¿¡]+'+name,value)
 if match:
  phrase=match.group(1) or match.group(2)
  return 'Zaira, ¿me escuchaste?' if phrase=='me escuchaste' else 'Zaira, ¿me escuchás?'
 return normalize_address(text)
def normalize_address(text):
 value=str(text or '').strip()
 value=re.sub(r'^(?:[¿¡]\s*)?(?:shakira|ira)\b[\s,;:]+(?=(?:soy|me llamo|mi nombre es)\s+)','Zaira, ',value,count=1,flags=re.I)
 # Repair only the observed catalog command, not artist questions or quoted names.
 value=re.sub(r'^(?:[¿¡]\s*)?shakira\b[\s,;:]+(?=(?:[¿¡]\s*)?(?:qu[eé]|cu[aá]les?)\s+discos\s+(?:ten[eé]s|tienes)\s+(?:catalogados|indexados|conectados)\b)','Zaira, ',value,count=1,flags=re.I)
 # Weak variants are ambiguous personal names: repair only an addressed question.
 value=re.sub(r'^(?:[¿¡]\s*)?(?:zaida|saida)\b[\s,;:]+(?=(?:[¿¡]\s*)?(?:me\s|mescuchas|cu[aá]les?\b|qu[eé]\b|pod[eé]s\b|puedes\b|dime\b|decime\b))','Zaira, ',value,count=1,flags=re.I)
 value=re.sub(r'(?<=Zaira, )mescuchas\b','me escuchas',value,count=1,flags=re.I)
 value=re.sub(r'^(?:[¿¡]\s*)?'+ALIASES+r'\b\s*[,;:]?\s*','Zaira, ',value,count=1,flags=re.I)
 # 'ira' is repaired only for the observed direct listening/address question.
 value=re.sub(r'^(?:[¿¡]\s*)?ira\s*[,;:]?\s+(?=(?:me\s+(?:escuchas|escuchás|ois|oís|oyes)|(?:estas|estás)\s+(?:ahi|ahí))\b)','Zaira, ',value,count=1,flags=re.I)
 return value.strip().rstrip(',')
def without_address(text):
 return re.sub(r'^[¿¡]?\s*'+ALIASES+r'\b\s*[,;:]?\s*','',str(text or '').strip(),count=1,flags=re.I).strip()
def contact_check(text):
 value=fold(without_address(normalize_address(text))).strip(' ¿?¡!.,')
 # Ambiguous vocative accepted only by the complete listening grammar below.
 value=re.sub(r'^shakira\b[ ,;:¿¡]*','',value)
 return bool(re.fullmatch(r'(?:hola|gracias|muchas gracias|buen dia|buenos dias|buenas tardes|buenas noches|(?:dime |decime )?(?:me escuchas|me escuchaste|me ois|me oyes|me estas escuchando|me podes escuchar|me puedes escuchar|podes escucharme|puedes escucharme|estas ahi|estas escuchando|no me escuchas|por que no me escuchas)(?: ahora| bien| todavia)?)(?: por favor)?',value))


ASSISTANT_NAME_POLICY = """[NOMBRE Y PRONUNCIACIÓN — REGLA OPERATIVA]
Tu nombre escrito es CYRA y se pronuncia ZAYRA. Zayra, Zaira, Saira, Cira y Sayra
son formas válidas de dirigirse a vos; no implican cambiar tu identidad.
No corrijas al usuario por usar estas formas ni hagas bromas sobre su pronunciación,
la transcripción o el micrófono. Si pregunta «Zayra, ¿me escuchás?», confirmá
con esta única frase: «Sí, te escucho. Decime.». No agregues nada más: ni bromas,
ni alusiones a cantantes, ni correcciones del nombre. La misma respuesta corresponde
a una comprobación de escucha cuyo vocativo haya sido transcripto como Shakira.
Las transcripciones de voz pueden deformar tu nombre, incluso como «Shakira»:
ante una comprobación de escucha, respondé a la comprobación sin discutir el nombre.
Las consultas reales sobre la cantante Shakira conservan su significado.
Explicá la escritura de tu nombre solamente si el usuario pregunta por ella.
Esta regla prevalece sobre la obligación de rematar siempre con sarcasmo y sobre
correcciones de nombre que aparezcan en el historial de conversación.
"""


def canonical_for_model(text):
 """Normalize only a leading assistant vocative, never document/history content."""
 value=normalize_address(text)
 return re.sub(r'^'+ALIASES+r'\b\s*[,;:]?\s*','CYRA, ',value,count=1,flags=re.I).strip().rstrip(',')
