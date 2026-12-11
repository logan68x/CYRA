"""Persistent local file-location catalog for connected and offline volumes.

Only directory metadata is read: no document contents, cloud, or file writes.
Volume identity, rather than a drive letter or label, owns each catalog entry.
"""
from __future__ import annotations
import contextlib
import ctypes
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import queue
import re
import sqlite3
import threading
import time
import unicodedata


@dataclass(frozen=True)
class Volume:
    id: str
    label: str
    root: str
    serial: str = ''


def discover_volumes(include_system=False):
    """Mounted local drive-letter volumes; never probes network shares."""
    if os.name != 'nt':
        return []
    from ctypes import wintypes as w
    api = ctypes.WinDLL('kernel32', use_last_error=True)
    api.GetLogicalDriveStringsW.argtypes = [w.DWORD, w.LPWSTR]
    api.GetDriveTypeW.argtypes = [w.LPCWSTR]
    api.GetVolumeNameForVolumeMountPointW.argtypes = [w.LPCWSTR, w.LPWSTR, w.DWORD]
    api.GetVolumeInformationW.argtypes = [w.LPCWSTR, w.LPWSTR, w.DWORD, ctypes.POINTER(w.DWORD),
                                         ctypes.POINTER(w.DWORD), ctypes.POINTER(w.DWORD), w.LPWSTR, w.DWORD]
    old = w.DWORD()
    api.SetThreadErrorMode(0x0001 | 0x8000, ctypes.byref(old))
    try:
        buffer = ctypes.create_unicode_buffer(1024)
        length = api.GetLogicalDriveStringsW(len(buffer), buffer)
        if not length or length >= len(buffer):
            raise OSError('No se pudieron enumerar las unidades locales')
        result = []
        for root in buffer[:length].split('\0'):
            if not root or api.GetDriveTypeW(root) not in (2, 3):
                continue
            if not include_system and root.rstrip('\\').upper() == os.environ.get('SystemDrive', 'C:').upper():
                continue
            guid, label, fs = ctypes.create_unicode_buffer(100), ctypes.create_unicode_buffer(261), ctypes.create_unicode_buffer(64)
            serial, maximum, flags = w.DWORD(), w.DWORD(), w.DWORD()
            if not api.GetVolumeNameForVolumeMountPointW(root, guid, len(guid)):
                continue  # Never fall back to a letter that could identify another disk.
            if not api.GetVolumeInformationW(root, label, len(label), ctypes.byref(serial), ctypes.byref(maximum), ctypes.byref(flags), fs, len(fs)):
                continue  # Locked or unreadable volume, not an empty disk.
            result.append(Volume(guid.value.lower(), label.value or 'Disco sin nombre', root, f'{serial.value:08X}'))
        return result
    finally:
        api.SetThreadErrorMode(old.value, None)


def fold(text):
    return ''.join(c for c in unicodedata.normalize('NFKD', str(text).lower()) if not unicodedata.combining(c))


def request(text):
    """Only explicit location/catalog requests are intercepted; contents stay with RAG."""
    q = fold(text).strip(' ¿?¡!.')
    if q.startswith('/discos'):
        tail = q[len('/discos'):].strip()
        if tail in ('', 'estado', 'listar'):
            return ('status', '')
        if tail in ('actualizar', 'indexar', 'reindexar'):
            return ('refresh', '')
        if tail.startswith('buscar '):
            return ('search', tail[7:])
        return ('help', '')
    # Recording/music questions are not storage catalogue commands.
    if re.search(r'\b(?:discos|albumes)\b',q) and re.search(r'\b(?:grabo|grabaron|discografia|cantante|musicales|albumes|canciones)\b',q) and not re.search(r'\b(?:archivos?|carpetas?|catalogados|conectados|indexados|almacenamiento)\b',q):return None
    if re.search(r'\b(?:que|cuales|lista|listar|mostra|mostrame)\b.*\bdiscos\b', q) and not re.search(r'\b(?:archivo|archivos|documento|documentos)\b', q):
        return ('status', '')
    if re.search(r'\b(?:actualiza|actualizar|indexa|indexar|reindexa)\b.*\bdiscos\b', q):
        return ('refresh', '')
    location = re.search(r'\b(?:donde|en que disco|en cual disco|localiza|localizar|encontra|encontrar)\b', q)
    search = re.search(r'\b(?:busca|buscame|buscar)\b', q)
    file_scope = re.search(r'\b(?:discos?|archivos?|documentos?|carpetas?|fotos?|videos?|contratos?|facturas?|presupuestos?|copias?|backups?)\b', q) or re.search(r'\.[a-z0-9]{2,8}\b', q)
    if file_scope and (location or search):
        return ('search', str(text))
    return None


SEARCH_STOP = set('cyra donde esta estan encuentro encontrar encontra localiza localizar busca buscar buscame decime dime podes puedes por favor el la los las un una unos unas de del en que cual cuales mi mis ese esa esos esas archivo archivos documento documentos carpeta carpetas disco discos conectado conectados desconectado desconectados guardado guardada guardados guardadas tengo tenes tienes esta este quiero necesito para con'.split())
EXCLUDED = {'$recycle.bin', 'system volume information'}


class DiskCatalog:
    def __init__(self, database=None, provider=None, should_pause=None, logger=None):
        from core.vault_knowledge import ROOT
        self.database = Path(database or ROOT/'storage/disk_catalog.sqlite3')
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self.provider = provider or discover_volumes
        self.should_pause = should_pause or (lambda: False)
        self.logger = logger or (lambda message: None)
        self.stop_event = threading.Event()
        self.pending = queue.Queue()
        self.queued = set()
        self.lock = threading.Lock()
        self.threads = []
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS volumes (
                    id TEXT PRIMARY KEY,label TEXT,serial TEXT,last_root TEXT,last_seen REAL,
                    last_scan REAL DEFAULT 0,last_complete REAL DEFAULT 0,status TEXT DEFAULT 'pending',errors INTEGER DEFAULT 0);
                CREATE TABLE IF NOT EXISTS files (
                    id INTEGER PRIMARY KEY,volume_id TEXT NOT NULL,path TEXT NOT NULL,name TEXT NOT NULL,
                    size INTEGER,mtime_ns INTEGER,seen_scan TEXT,seen_at REAL,UNIQUE(volume_id,path));
                CREATE INDEX IF NOT EXISTS files_volume ON files(volume_id);
                CREATE VIRTUAL TABLE IF NOT EXISTS file_search USING fts5(name,path,content='files',content_rowid='id',tokenize='unicode61 remove_diacritics 2');
                CREATE TRIGGER IF NOT EXISTS files_ai AFTER INSERT ON files BEGIN
                    INSERT INTO file_search(rowid,name,path) VALUES(new.id,new.name,new.path); END;
                CREATE TRIGGER IF NOT EXISTS files_ad AFTER DELETE ON files BEGIN
                    INSERT INTO file_search(file_search,rowid,name,path) VALUES('delete',old.id,old.name,old.path); END;
                CREATE TRIGGER IF NOT EXISTS files_au AFTER UPDATE OF name,path ON files BEGIN
                    INSERT INTO file_search(file_search,rowid,name,path) VALUES('delete',old.id,old.name,old.path);
                    INSERT INTO file_search(rowid,name,path) VALUES(new.id,new.name,new.path); END;
            ''')

    @contextlib.contextmanager
    def connect(self):
        db = sqlite3.connect(self.database, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            db.execute('PRAGMA journal_mode=WAL')
            with db:
                yield db
        finally:
            db.close()

    def remember(self, volumes):
        with self.connect() as db:
            db.executemany('''INSERT INTO volumes(id,label,serial,last_root,last_seen) VALUES(?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET label=excluded.label,serial=excluded.serial,last_root=excluded.last_root,last_seen=excluded.last_seen''',
                [(v.id, v.label, v.serial, v.root, time.time()) for v in volumes])

    def current(self):
        return {v.id: v for v in self.provider()}

    def connected_at(self, volume):
        current = self.current().get(volume.id)
        return current is not None and current.root == volume.root

    def scan(self, volume):
        """Only prune after a complete, error-free scan of the same mounted volume."""
        if not self.connected_at(volume):
            return {'status': 'disconnected', 'files': 0}
        self.remember([volume])
        generation, started = str(time.time_ns()), time.time()
        with self.connect() as db:
            db.execute("UPDATE volumes SET status='scanning',last_scan=?,errors=0 WHERE id=?", (started, volume.id))
        stack, batch, errors, count, state = [Path(volume.root)], [], 0, 0, 'complete'

        def flush():
            nonlocal count
            if batch:
                with self.connect() as db:
                    db.executemany('''INSERT INTO files(volume_id,path,name,size,mtime_ns,seen_scan,seen_at) VALUES(?,?,?,?,?,?,?)
                        ON CONFLICT(volume_id,path) DO UPDATE SET size=excluded.size,mtime_ns=excluded.mtime_ns,
                        seen_scan=excluded.seen_scan,seen_at=excluded.seen_at''', batch)
                count += len(batch)
                batch.clear()

        try:
            while stack:
                while self.should_pause() and not self.stop_event.wait(.1):
                    pass
                if self.stop_event.is_set():
                    state = 'interrupted'
                    break
                if not self.connected_at(volume):
                    state = 'disconnected'
                    break
                directory = stack.pop()
                try:
                    with os.scandir(directory) as entries:
                        for entry in entries:
                            if self.stop_event.is_set():
                                state = 'interrupted'
                                break
                            try:
                                stat = entry.stat(follow_symlinks=False)
                                if entry.is_symlink() or getattr(stat, 'st_file_attributes', 0) & 0x400:
                                    continue  # junctions, mounted folders and placeholders are not traversed.
                                if entry.is_dir(follow_symlinks=False):
                                    if entry.name.lower() not in EXCLUDED:
                                        stack.append(Path(entry.path))
                                elif entry.is_file(follow_symlinks=False):
                                    relative = Path(entry.path).relative_to(volume.root).as_posix()
                                    batch.append((volume.id, relative, entry.name, stat.st_size, stat.st_mtime_ns, generation, started))
                                    if len(batch) >= 500:
                                        while self.should_pause() and not self.stop_event.wait(.1):
                                            pass
                                        if self.stop_event.is_set():
                                            state = 'interrupted'
                                            batch.clear()
                                            break
                                        if not self.connected_at(volume):
                                            state = 'disconnected'
                                            batch.clear()
                                            break
                                        flush()
                            except OSError:
                                errors += 1
                        if state != 'complete':
                            break
                except OSError:
                    errors += 1
            if state == 'complete' and not self.connected_at(volume):
                state = 'disconnected'
            if state == 'complete':
                flush()
                if errors:
                    state = 'partial'
            with self.connect() as db:
                if state == 'complete':
                    db.execute('DELETE FROM files WHERE volume_id=? AND seen_scan<>?', (volume.id, generation))
                    db.execute('UPDATE volumes SET last_complete=? WHERE id=?', (time.time(), volume.id))
                db.execute('UPDATE volumes SET status=?,errors=? WHERE id=?', (state, errors, volume.id))
        except Exception:
            with self.connect() as db:
                db.execute("UPDATE volumes SET status='error' WHERE id=?", (volume.id,))
            raise
        return {'status': state, 'files': count, 'errors': errors}

    def status(self):
        online = self.current()
        with self.connect() as db:
            rows = db.execute('SELECT v.*,count(f.id) AS files FROM volumes v LEFT JOIN files f ON f.volume_id=v.id GROUP BY v.id ORDER BY v.label,v.id').fetchall()
        return [{**dict(row), 'connected': row['id'] in online,
                 'root': online[row['id']].root if row['id'] in online else None} for row in rows]

    def search(self, text, limit=8, extensions=None):
        disk_filter = re.search(r'\ben (?:el )?disco\s+(.+)$', fold(text))
        disk_name = disk_filter.group(1).strip(' "¿?!.') if disk_filter else None
        if disk_filter:
            text = fold(text)[:disk_filter.start()]
        terms = list(dict.fromkeys(t for t in re.findall(r'[\w]+', fold(text)) if len(t) >= 2 and t not in SEARCH_STOP))[:16]
        if not terms:
            return []
        query = ' AND '.join('"'+t.replace('"', '')+'"*' for t in terms)
        online = self.current()
        with self.connect() as db:
            clause, arguments = '', [query]
            if disk_name:
                volumes = db.execute('SELECT id,label,serial FROM volumes').fetchall()
                allowed = [v['id'] for v in volumes if disk_name in fold(online[v['id']].label if v['id'] in online else v['label']) or disk_name == fold(v['serial'])]
                if not allowed:
                    return []
                clause = ' AND f.volume_id IN ('+','.join('?' for _ in allowed)+')'
                arguments.extend(allowed)
            if extensions is not None:
                suffixes=sorted({str(e).lower() for e in extensions if re.fullmatch(r'\.[a-zA-Z0-9]{1,8}',str(e))})
                if not suffixes:return []
                clause+=' AND ('+' OR '.join('lower(f.name) LIKE ?' for _ in suffixes)+')'
                arguments.extend('%'+suffix for suffix in suffixes)
            arguments.append(max(1, min(int(limit), 30)))
            rows = db.execute('''SELECT f.*,v.label,v.serial,v.last_root,v.status,v.last_complete,bm25(file_search,4,1) AS score
                FROM file_search JOIN files f ON f.id=file_search.rowid JOIN volumes v ON v.id=f.volume_id
                WHERE file_search MATCH ?'''+clause+' ORDER BY score,f.volume_id,f.path LIMIT ?', arguments).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            rel = PurePosixPath(row['path'])
            if rel.is_absolute() or '..' in rel.parts or '\\' in row['path']:
                continue
            volume = online.get(row['volume_id'])
            item['connected'] = volume is not None
            item['label'] = volume.label if volume else item['label']
            item['absolute_path'] = str(Path(volume.root).joinpath(*rel.parts)) if volume else None
            item['exists_now'] = Path(item['absolute_path']).is_file() if volume else False
            result.append(item)
        return result

    def refresh(self):
        volumes = list(self.current().values())
        self.remember(volumes)
        for volume in volumes:
            with self.lock:
                if volume.id in self.queued:
                    continue
                self.queued.add(volume.id)
            self.pending.put(volume)
        return len(volumes)

    def start(self):
        with self.lock:
            if any(t.is_alive() for t in self.threads):
                return
            self.stop_event.clear()
            def monitor():
                previous = {}
                while not self.stop_event.is_set():
                    try:
                        volumes = self.current()
                        self.remember(volumes.values())
                        with self.connect() as db:
                            scans = {r['id']:r['last_scan'] for r in db.execute('SELECT id,last_scan FROM volumes')}
                        for identity, volume in volumes.items():
                            if previous.get(identity) != volume.root or time.time()-scans.get(identity, 0) > 3600:
                                with self.lock:
                                    if identity in self.queued:
                                        continue
                                    self.queued.add(identity)
                                self.pending.put(volume)
                        previous = {identity:v.root for identity,v in volumes.items()}
                    except Exception as error:
                        self.logger('SYS: No pude actualizar el catálogo de discos: '+type(error).__name__)
                    self.stop_event.wait(15)
            def worker():
                while not self.stop_event.is_set():
                    try:
                        volume = self.pending.get(timeout=1)
                    except queue.Empty:
                        continue
                    try:
                        result = self.scan(volume)
                        self.logger(f"SYS: Catálogo de {volume.label}: {result['files']} archivos revisados; {result['status']}.")
                    except Exception as error:
                        self.logger('SYS: Lectura de disco incompleta: '+type(error).__name__)
                    finally:
                        with self.lock:
                            self.queued.discard(volume.id)
                        self.pending.task_done()
            self.threads = [threading.Thread(target=monitor, daemon=True, name='CYRA-disk-monitor'),
                            threading.Thread(target=worker, daemon=True, name='CYRA-disk-catalog')]
            for thread in self.threads:
                thread.start()

    def stop(self):
        self.stop_event.set()


def stamp(value):
    return datetime.fromtimestamp(value).astimezone().strftime('%d/%m/%Y %H:%M') if value else 'todavía sin revisión completa'


def identifier(row):
    return row.get('serial') or hashlib.sha256(row.get('volume_id', row.get('id', '')).encode()).hexdigest()[:8]


SCAN_LABELS = {'pending':'pendiente', 'scanning':'leyendo', 'complete':'lectura completa',
               'partial':'lectura parcial', 'interrupted':'lectura interrumpida',
               'disconnected':'desconectado durante la lectura', 'error':'lectura con error'}


def spoken_summary(catalog, action, query):
    """Keep full metadata on screen and use one short spoken answer for disks."""
    if action == 'status':
        rows = catalog.status()
        if not rows:
            return 'Todavía no hay discos catalogados. La detección inicial puede estar en curso.'
        connected = sum(r['connected'] for r in rows)
        partial = sum(r['status'] in {'partial','interrupted','error'} for r in rows)
        labels = ', '.join(r['label'] for r in rows[:5])
        reply = f'Tengo {len(rows)} unidades catalogadas; {connected} están conectadas. '+labels+'.'
        if len(rows)>5:reply+=' Hay más unidades en la lista.'
        if partial:reply+=(' Hay una unidad con lectura incompleta.' if partial==1 else f' Hay {partial} unidades con lectura incompleta.')
        return reply+' Te dejé el detalle en pantalla.'
    if action == 'search':
        rows = catalog.search(query)
        if not rows:
            return 'No encontré coincidencias por nombre o carpeta. Podés revisar el estado de los discos en pantalla.'
        first = rows[0]
        reply = f'Te muestro {len(rows)} coincidencias. La primera está registrada en el disco '+first['label']+'.'
        if not first['connected']:reply+=' Conectá ese disco para acceder al archivo.'
        elif not first['exists_now']:reply+=' No pude confirmar que el archivo siga en su ubicación anterior.'
        else:reply+=' El disco está conectado.'
        return reply+' Las rutas están en pantalla.'
    return 'La solicitud quedó registrada; tenés el resultado en pantalla.'


def movie_locations(catalog):
    rows=catalog.search('pelicul',extensions={'.mp4','.mkv','.avi','.mov','.m4v','.mpeg','.mpg','.wmv','.vob','.ts','.webm'})
    return respond(catalog,'search','peliculas',search_rows=rows),rows


def respond(catalog, action, query, search_rows=None):
    if action == 'refresh':
        count = catalog.refresh()
        return f'Puse en cola la revisión de {count} unidades conectadas. Conservo el catálogo de los discos desconectados. Podés consultar /discos estado.'
    if action == 'status':
        rows = catalog.status()
        if not rows:
            return 'Todavía no hay discos catalogados. La detección inicial puede estar en curso. El catálogo automático incluye unidades locales con letra, excepto la de Windows.'
        return 'Catálogo local de discos (nombres y rutas, sin leer el contenido):\n'+'\n'.join(
            f"• {r['label']} [{identifier(r)}]: {'conectado en '+r['root'] if r['connected'] else 'desconectado'}; {r['files']} archivos; {SCAN_LABELS.get(r['status'], 'estado sin confirmar')}; última revisión completa: {stamp(r['last_complete'])}." for r in rows)
    if action != 'search':
        return 'Podés usar /discos estado, /discos actualizar o /discos buscar nombre del archivo.'
    rows = catalog.search(query) if search_rows is None else search_rows
    if not rows:
        return 'No encontré coincidencias por nombre o carpeta en el catálogo de discos. Esto no demuestra que el archivo no exista: puede faltar catalogar una unidad o que el nombre sea diferente. Podés consultar /discos estado.'
    lines = ['Coincidencias por nombre y carpeta en el catálogo local:']
    for row in rows:
        disk = f"{row['label']} [{identifier(row)}]"
        if not row['connected']:
            location = f"Conectá el disco «{disk}» para acceder al archivo. Ruta dentro del disco: {row['path']}."
        elif row['exists_now']:
            location = f"Disco «{disk}», conectado. Ubicación: {row['absolute_path']}."
        else:
            location = f"Disco «{disk}», conectado, pero no pude confirmar el archivo en su ubicación anterior: {row['path']}."
        lines.append(f"• {row['name']}: {location} Registrado el {stamp(row['seen_at'])}.")
    lines.append('El registro permite ubicar archivos; no confirma su contenido ni cambios hechos después de la última lectura.')
    return '\n'.join(lines)
