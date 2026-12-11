"""Bounded local agenda and invitation ledger. No network recruitment or tool grants."""
from __future__ import annotations
import json,uuid
from datetime import datetime,timedelta,timezone

INVITATION=('Sala de debate de CYRA: sos parte de un solo equipo. Presentá ideas concretas para hacer CYRA más útil y confiable. '
 'Las ideas se comparan y evalúan con evidencia; podés discrepar y proponer otros participantes indicando qué aportarían. '
 'Una recomendación no les concede acceso ni activa proveedores externos. Compartí hallazgos, no repitas por ocupar un turno. '
 'La espera por recursos o atención humana es trabajo coordinado. Ningún debate autoriza gastos, publicaciones o cambios de código.')
FACTS=('Hechos comprobados: el catálogo recuerda nombres y rutas de discos ausentes; no recupera ni abre sus archivos sin conectar la unidad. '
 'La memoria de tareas persiste, pero sus comprobaciones reales siguen pendientes. El Vault conserva fuentes; no garantiza precisión universal. '
 'Solo el consejo es local sin facturación: Kore y Live conservan sus servicios configurados. No afirmar que toda CYRA es offline ni la mejor sin comparación.')
RUBRIC=('Dirección de la campaña solicitada por Marcelo; agenda y criterios preparados por Codex, ejecución local de CYRA. '
 'Comparar dos alternativas independientes. Identificar público, problema, beneficio verificable, esfuerzo, riesgo y evidencia faltante. '
 'La crítica debe señalar un supuesto o contraejemplo y una prueba con entrada, salida esperada y criterio de rechazo. '
 'La síntesis puede rechazar ambas alternativas. Repetir una idea no confirma consenso. No declarar pruebas ejecutadas ni decisiones humanas inexistentes.')
SESSIONS=(
 ('publico-caso','Presentación de CYRA: ¿qué público y qué problema concreto mostrar primero?',
  'Comparar una demostración de localización de archivos por disco con una de memoria de tareas. Elegir un público y definir qué beneficio debe entender. No construir retroalimentación genérica.',('marketing','strategist','analyst','researcher','designer')),
 ('demo-segura','Demostración de CYRA: guion breve con límites y datos de prueba',
  'Comparar dos guiones. No prometer recuperar archivos de discos desconectados. Preparar requisitos y fallo visible; no publicar ni desconectar discos de trabajo.',('designer','writer','storyteller','marketing','engineer')),
 ('piloto','Evaluación de CYRA: ¿cómo saber si una demostración se entiende?',
  'Diseñar un piloto exploratorio con tarea, entrada, resultado observable y criterio de rechazo. Proponer tamaño y justificarlo como hipótesis. No contactar personas.',('researcher','scientist','analyst','support','teacher')),
 ('materiales','Presentación de CYRA: materiales y canales sin gasto',
  'Comparar una demostración grabada y una guía interactiva. Usar datos ficticios, declarar límites y distinguir propuesta de implementación. No publicar nada.',('marketing','writer','designer','strategist','journalist')),
 ('revision','Revisión del consejo: qué ideas merecen pasar a una tarea',
  'Comparar propuestas de la campaña según utilidad, esfuerzo, riesgos y evidencia. Registrar desacuerdos y próximos pasos; no dar por aprobadas las hipótesis previas.',('analyst','engineer','researcher','strategist','curator'))
)

IMPROVEMENTS=(
 ('mejora-resultados','Mejora de CYRA: no anunciar éxito sin verificar el resultado',
  'Evidencia disponible: la revisión del 10/11 detectó que 24 opiniones con JSON válido no acreditan pruebas ejecutadas; core/agent_hub.py conserva status y error y tests/test_agent_hub.py verifica fallos sin éxito ficticio. Researcher: identificar qué demuestra esa evidencia y qué NO demuestra, sin inventar lectura ni fuentes. Strategist: proponer un cambio acotado de comunicación del resultado con responsable coder, esfuerzo estimado y condición de descarte. Tester: entrada de éxito y fallo, salida esperada y criterio de rechazo. Orchestrator: comparar, aceptar para planificar, corregir o descartar con motivo y próximo responsable. No ejecutar ni afirmar implementación.',('researcher','strategist')),
 ('mejora-voz','Mejora de CYRA: distinguir escuchando, procesando y error de voz',
  'Problema por investigar, no fallo confirmado: un rótulo disponible no prueba audio de extremo a extremo. Researcher debe pedir evidencia reproducible faltante; Strategist delimitar un ensayo con audio ficticio. Tester definir éxito, silencio y fallo con salida esperada y rechazo. Síntesis con responsable, esfuerzo, riesgo y rollback concreto. No cambiar Kore ni proveedores.',('researcher','strategist')),
 ('mejora-memoria','Mejora de CYRA: conservar objetivo y próximo paso sin falsos cierres',
  'Evidencia: tests/test_work_memory.py verificó persistencia tras nueva instancia y bloqueo del cierre sin uso real. Falta ensayo de interfaz. Researcher separar prueba de componente de uso real; Strategist proponer tarea sintética recuperable sin reiniciar la sesión humana. Tester especificar entrada, esperado y rechazo; síntesis con responsable coder y reversión que conserve tareas originales.',('researcher','strategist')),
 ('mejora-fuentes','Mejora de CYRA: responder con fuentes y reconocer evidencia insuficiente',
  'Hipótesis a evaluar: respuestas ante dos notas ficticias contradictorias o una pregunta sin fuente. No afirmar que el fallo ya ocurrió. Researcher definir evidencia necesaria; Strategist comparar respuesta con incertidumbre frente a pedir aclaración. Tester: entrada, esperado, rechazo y caso sin respuesta. Síntesis con responsable, esfuerzo, privacidad y rollback. Sin búsqueda web ni instalar herramientas.',('researcher','strategist')),
 ('mejora-recursos','Mejora de CYRA: priorizar atención humana frente al consejo',
  'Evidencia: tests/test_agent_hub.py verifica espera durante atención humana y pausa entre turnos. No demuestra latencia de interfaz. Researcher definir medición faltante; Strategist proponer un ensayo acotado; Tester incluir éxito y presión de recursos con entrada, esperado y rechazo. Síntesis: responsable coder, coste local, riesgo y rollback.',('researcher','strategist')),
)
IMPROVEMENT_RUBRIC=('Agenda de mejora funcional, separada de presentación. Las referencias del objetivo son evidencia suministrada por la supervisión, no archivos que hayas leído. No tenés herramientas ni acceso web en este turno. No inventes investigaciones. Cada propuesta debe nombrar problema, evidencia o hipótesis, cambio acotado, responsable siguiente y esfuerzo estimado; prueba con entrada, salida esperada y criterio de rechazo; riesgo, coste y rollback que revierta el cambio. La síntesis debe elegir aceptable para planificar, corregir o descartar con motivos. Su decisión sigue pendiente de revisión final de Codex y no implementa cambios.')

def day_window():
    # Client timezone: Buenos Aires (UTC-03). No clock/network side effects.
    local=datetime.now(timezone(timedelta(hours=-3)))
    start=local.replace(hour=0,minute=0,second=0,microsecond=0).astimezone(timezone.utc)
    return start.isoformat(),(start+timedelta(days=1)).isoformat()

class Campaign:
    def __init__(self,hub):
        self.hub=hub
        with hub.connect() as db:db.executescript('''
          CREATE TABLE IF NOT EXISTS council_agenda(id TEXT PRIMARY KEY,position INTEGER,topic TEXT,objective TEXT,roles TEXT,run_id TEXT UNIQUE,created TEXT);
          CREATE TABLE IF NOT EXISTS council_invites(agent_id TEXT PRIMARY KEY,status TEXT,created TEXT,responded TEXT);
          CREATE TABLE IF NOT EXISTS council_nominees(id TEXT PRIMARY KEY,name TEXT,role TEXT,origin TEXT,source TEXT,status TEXT,created TEXT,UNIQUE(name,role,origin));
          CREATE TABLE IF NOT EXISTS council_reviews(run_id TEXT PRIMARY KEY,deputy TEXT,summary TEXT,checks TEXT,status TEXT,verdict TEXT,review_notes TEXT,reference TEXT,reviewed TEXT);
          CREATE TABLE IF NOT EXISTS council_review_history(id INTEGER PRIMARY KEY AUTOINCREMENT,run_id TEXT,verdict TEXT,note TEXT,reference TEXT,created TEXT);
        ''')
    def active(self):
        with self.hub.connect() as db:row=db.execute("SELECT value FROM settings WHERE key='campaign_active'").fetchone()
        return bool(row and row[0]=='true')
    def track(self):
        with self.hub.connect() as db:row=db.execute("SELECT value FROM settings WHERE key='council_track'").fetchone()
        return row[0] if row and row[0]=='mejoras' else 'presentacion'
    def activate(self,track='presentacion'):
        if track not in ('mejoras','presentacion'):raise ValueError('Agenda desconocida.')
        from core.agent_hub import now
        with self.hub.lock,self.hub.connect() as db:
            for position,(identity,topic,objective,roles) in enumerate(IMPROVEMENTS if track=='mejoras' else SESSIONS):
                db.execute('INSERT OR IGNORE INTO council_agenda VALUES (?,?,?,?,?,?,?)',(identity,position,topic,objective,json.dumps(roles),None,now()))
            db.execute("INSERT OR REPLACE INTO settings VALUES ('campaign_active','true')")
            db.execute("INSERT OR REPLACE INTO settings VALUES ('council_track',?)",(track,))
        self.invite(self.hub.members());self.hub.export()
    def invite(self,members):
        from core.agent_hub import now
        with self.hub.connect() as db:
            for m in members:
                local=m['provider']=='cyra' and m['can_review']
                row=db.execute('SELECT responded FROM council_invites WHERE agent_id=?',(m['id'],)).fetchone()
                status='respondio' if row and row[0] else 'convocatoria_registrada' if local else 'pendiente_ruta_local'
                db.execute('INSERT INTO council_invites VALUES (?,?,?,?) ON CONFLICT(agent_id) DO UPDATE SET status=excluded.status',(m['id'],status,now(),None))
    def answered(self,agent_id):
        from core.agent_hub import now
        with self.hub.connect() as db:db.execute("UPDATE council_invites SET status='respondio',responded=? WHERE agent_id=?",(now(),agent_id))
    def entries(self,all_tracks=False):
        with self.hub.connect() as db:
            result=[dict(r) for r in db.execute('SELECT a.*,r.state run_state FROM council_agenda a LEFT JOIN runs r ON r.id=a.run_id ORDER BY position')]
        if not all_tracks:
            result=[r for r in result if r['id'].startswith('mejora-')==(self.track()=='mejoras')]
        for r in result:
            r['roles']=json.loads(r['roles']);r['state']='planificado' if not r['run_id'] else 'en_turnos' if r['run_state'] in ('queued','running') else 'por_evaluar'
        return result
    def get(self,identity):
        row=next((r for r in self.entries() if r['id']==identity),None)
        if not row:raise ValueError('Tema de agenda no encontrado.')
        return row
    def for_run(self,identity):return next((r for r in self.entries(all_tracks=True) if r['run_id']==identity),None)
    def select(self,members,identity):
        entry=self.get(identity);by_id={m['id']:m for m in members}
        eligible={'cyra:'+r for r in entry['roles']}
        selected=([by_id['cyra:'+r] for r in entry['roles'] if 'cyra:'+r in by_id] if identity.startswith('mejora-') else [m for m in members if m['id'] in eligible])[:2]
        if len(selected)<2:raise ValueError('Faltan dos proponentes locales pertinentes para este tema de campaña.')
        for role in ('tester','constitution-guard','orchestrator'):
            item=by_id.get('cyra:'+role)
            if item and item not in selected and (len(selected)<3 or role=='orchestrator'):selected.append(item)
        if len(selected)!=4 or selected[-1]['id']!='cyra:orchestrator':raise ValueError('La campaña necesita dos proponentes pertinentes, un crítico/probador y el coordinador locales disponibles.')
        return selected
    def directive(self,entry):
        context=INVITATION+'\n'+(IMPROVEMENT_RUBRIC if entry['id'].startswith('mejora-') else RUBRIC)+'\n'+FACTS+'\nObjetivo: '+entry['objective']
        with self.hub.connect() as db:
            prior=db.execute("SELECT a.topic,p.content FROM council_agenda a JOIN proposals p ON p.run_id=a.run_id WHERE a.position<? AND (a.id LIKE 'mejora-%')=? ORDER BY a.position DESC LIMIT 1",(entry['position'],int(entry['id'].startswith('mejora-')))).fetchone()
        if prior:
            value=json.loads(prior['content']);context+='\nAntecedente de agenda SIN VALIDAR: '+prior['topic']+' — '+value.get('idea','')[:700]
        return context
    def record_summary(self,identity):
        import re
        from core.work_memory import fold
        if not self.for_run(identity):return
        run,turns=self.hub.room(identity)
        if run['state'] in ('queued','running'):return
        good=[t for t in turns if t['status']=='ok'];checks=[]
        alternatives=[t for t in good if t['stance'] in ('alternativa A','alternativa B')]
        if len(alternatives)<2:checks.append('Faltan dos alternativas válidas para comparar.')
        elif fold(alternatives[0]['content']['idea'])==fold(alternatives[1]['content']['idea']):checks.append('Alternativas idénticas: falta contraste; no se infiere consenso.')
        final=next((t for t in reversed(good) if t['agent_id']=='cyra:orchestrator' and t['stance']=='síntesis'),None)
        if not final:checks.append('No hay síntesis válida del coordinador suplente.')
        for turn in good:
            body=fold(' '.join(turn['content'].values()))
            if re.search(r'recuper\w*.{0,100}archiv\w*.{0,100}disco\w* desconectad',body):
                checks.append('Revisar mención de recuperar archivos de discos desconectados: el catálogo solo localiza nombres y rutas.')
        test=next((t for t in good if t['stance']=='crítica y pruebas'),None)
        if test and not all(s in fold(test['content']['prueba']) for s in ('entrada','esperad','rechaz')):
            checks.append('La prueba no explicita entrada, resultado esperado y criterio de rechazo; requiere lectura humana.')
        with self.hub.connect() as db:
            db.execute('INSERT OR IGNORE INTO council_reviews VALUES (?,?,?,?,?,?,?,?,?)',(identity,'cyra:orchestrator',json.dumps(final['content'] if final else {},ensure_ascii=False),json.dumps(list(dict.fromkeys(checks)),ensure_ascii=False),'pending_codex',None,None,None,None))
    def reviews(self):
        with self.hub.connect() as db:result=[dict(r) for r in db.execute('SELECT * FROM council_reviews ORDER BY rowid DESC LIMIT 100')]
        for r in result:r['summary']=json.loads(r['summary']);r['checks']=json.loads(r['checks'])
        return result
    def record_final_review(self,identity,verdict,note,reference):
        """Trusted local reviewer only. Not exposed as an agent tool or UI approval."""
        from core.agent_hub import now
        from core.agent_hub_adapters import public_text
        if verdict not in ('revisar','aceptable_para_planificar','descartar'):raise ValueError('Resultado de revisión inválido.')
        note=public_text(note);reference=public_text(reference,500)
        with self.hub.connect() as db:
            changed=db.execute("UPDATE council_reviews SET status='reviewed_codex',verdict=?,review_notes=?,reference=?,reviewed=? WHERE run_id=?",(verdict,note,reference,now(),identity)).rowcount
            if not changed:raise ValueError('No hay un resumen del suplente para revisar.')
            db.execute('INSERT INTO council_review_history(run_id,verdict,note,reference,created) VALUES (?,?,?,?,?)',(identity,verdict,note,reference,now()))
        # Review is a planning opinion, never code application or publishing.
        self.hub.export()
    def run_next(self,automatic=True):
        if not self.active():raise ValueError('La campaña no está activa. Usá /agentes campana iniciar.')
        entry=next((r for r in self.entries() if not r['run_id']),None)
        if not entry:raise ValueError('La agenda ya tiene todas sus salas registradas. Falta evaluar sus resultados.')
        try:identity=self.hub.request(entry['topic'],automatic=automatic,campaign_id=entry['id'])
        except ValueError as exc:
            with self.hub.connect() as db:db.execute("INSERT OR REPLACE INTO settings VALUES ('campaign_wait',?)",(str(exc),))
            self.hub.export()
            raise
        with self.hub.connect() as db:db.execute("DELETE FROM settings WHERE key='campaign_wait'")
        self.hub.export()
        return identity
    def nominate(self,name,role,origin,source='usuario'):
        from core.agent_hub import now
        from core.agent_hub_adapters import public_text
        values=[public_text(v,200) for v in (name,role,origin)]
        with self.hub.connect() as db:
            if db.execute('SELECT count(*) FROM council_nominees').fetchone()[0]>=100:raise ValueError('Ya hay cien candidatos registrados; revisalos antes de ampliar la convocatoria.')
            db.execute('INSERT OR IGNORE INTO council_nominees VALUES (?,?,?,?,?,?,?)',('candidato-'+uuid.uuid4().hex[:8],*values,str(source)[:120],'pendiente_revision_local',now()))
        self.hub.export()
    def summary(self):
        with self.hub.connect() as db:
            invites=[dict(r) for r in db.execute('SELECT * FROM council_invites ORDER BY agent_id')]
            nominees=[dict(r) for r in db.execute('SELECT * FROM council_nominees ORDER BY created DESC LIMIT 100')]
            wait=db.execute("SELECT value FROM settings WHERE key='campaign_wait'").fetchone()
        return {'active':self.active(),'direction':('Agenda de mejoras funcionales' if self.track()=='mejoras' else 'Agenda de presentación')+'; criterios de Codex, ejecución local de CYRA, sin conexión permanente de Codex','deputy':{'id':'cyra:orchestrator','title':'Coordinador suplente local','authority':'Resume y recomienda; pendiente de revisión final de Codex. No aprueba cambios ni publicaciones.','availability':'Funciona cuando CYRA está abierta y hay modelo y recursos locales; no detecta si Codex está en línea.'},'agenda':self.entries(),'invites':invites,'nominees':nominees,'reviews':self.reviews(),'wait':wait[0] if wait else ''}
