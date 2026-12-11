"""Incremental semantic retrieval. Document text only goes to loopback Ollama.

No vector extension is needed for the small desktop index. Cached vectors are
bound to their model and exact chunk content; stale records cannot be retrieved.
"""
from __future__ import annotations
import hashlib
import json
import math
import time
import urllib.request


def fingerprint(path, location, content):
    return hashlib.sha256(json.dumps([path, location, content], ensure_ascii=False).encode()).hexdigest()


def normalized(vector):
    if not isinstance(vector, list) or not vector or len(vector) > 8192:
        raise ValueError('Invalid embedding dimensions')
    if any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) for x in vector):
        raise ValueError('Invalid embedding values')
    norm = math.sqrt(sum(x*x for x in vector))
    if not norm or not math.isfinite(norm):
        raise ValueError('Empty embedding')
    return [x/norm for x in vector]


class SemanticIndex:
    def __init__(self, index, config):
        self.index = index
        self.config = config
        self.model = str(config.get('embedding_model') or 'embeddinggemma:latest')
        self.failed_until = 0
        self.error = None
        self.cache_model = self.model+'|retrieval-v1'
        with index.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS semantic_chunks (model TEXT, key TEXT, vector TEXT NOT NULL, PRIMARY KEY(model,key))')

    def embed(self, texts, timeout=15):
        from core.vault_knowledge import local_url, NoRedirect
        base = local_url(self.config.get('ollama_url'))
        # A separate CPU embedding model avoids replacing the conversational GPU model.
        payload = {'model': self.model, 'input': texts, 'truncate': False,
                   'options': {'num_gpu': self.config.get('embedding_num_gpu', 0)}, 'keep_alive': '5m'}
        request = urllib.request.Request(base+'/api/embed', data=json.dumps(payload).encode(),
                                        headers={'Content-Type': 'application/json'}, method='POST')
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        with opener.open(request, timeout=timeout) as response:
            data = json.load(response)
        vectors = data.get('embeddings', [])
        if len(vectors) != len(texts):
            raise ValueError('Incomplete embedding response')
        result = [normalized(v) for v in vectors]
        if len({len(v) for v in result}) != 1:
            raise ValueError('Inconsistent embedding dimensions')
        return result

    def snapshot(self):
        with self.index.connect() as db:
            rows = db.execute("SELECT path,title,location,content FROM chunks WHERE location<>'estado de cobertura' ORDER BY path,location").fetchall()
            cached = dict(db.execute('SELECT key,vector FROM semantic_chunks WHERE model=?', (self.cache_model,)))
        return [(fingerprint(r[0], r[2], r[3]), r) for r in rows], cached

    def status(self):
        rows, cached = self.snapshot()
        ready = sum(key in cached for key, _ in rows)
        return {'model': self.model, 'ready': ready, 'total': len(rows),
                'pending': len(rows)-ready, 'error': self.error}

    def sync(self, max_chunks=64, should_pause=None):
        rows, cached = self.snapshot()
        pending = [(k, r) for k, r in rows if k not in cached][:max_chunks]
        # Purge embeddings for deleted/replaced chunks of this model.
        live = {key for key, _ in rows}
        with self.index.connect() as db:
            for key in cached.keys()-live:
                db.execute('DELETE FROM semantic_chunks WHERE model=? AND key=?', (self.cache_model, key))
        completed = 0
        for offset in range(0, len(pending), 8):
            if should_pause and should_pause():
                break
            batch = pending[offset:offset+8]
            try:
                vectors = self.embed([('title: '+r[1]+' | text: '+r[3]) if 'embeddinggemma' in self.model else r[1]+'\n'+r[3] for _, r in batch], timeout=60)
                with self.index.connect() as db:
                    db.executemany('INSERT OR REPLACE INTO semantic_chunks VALUES(?,?,?)',
                                   [(self.cache_model, key, json.dumps(vector)) for (key, _), vector in zip(batch, vectors)])
                completed += len(batch)
                self.error = None
            except Exception as error:
                self.error = type(error).__name__
                break
        return completed

    def search(self, question, limit=40):
        if time.monotonic() < self.failed_until:
            return []
        rows, cached = self.snapshot()
        candidates = [(key, row) for key, row in rows if key in cached]
        if not candidates:
            return []
        try:
            query_text = 'task: search result | query: '+str(question) if 'embeddinggemma' in self.model else str(question)
            query = self.embed([query_text], timeout=4)[0]
            ranked = []
            for key, row in candidates:
                vector = normalized(json.loads(cached[key]))
                if len(vector) != len(query):
                    continue
                score = sum(a*b for a, b in zip(query, vector))
                if score >= float(self.config.get('semantic_min_score', .35)):
                    ranked.append((*row, score))
            self.error = None
            return sorted(ranked, key=lambda r: r[4], reverse=True)[:limit]
        except Exception as error:
            self.error = type(error).__name__
            self.failed_until = time.monotonic()+30
            return []


def fuse(lexical, semantic):
    """Reciprocal rank fusion preserves exact retrieval and rewards agreement."""
    scores, rows, methods = {}, {}, {}
    for method, results in [('textual', lexical), ('semantica', semantic)]:
        seen = set()
        for rank, row in enumerate(results, 1):
            key = fingerprint(row[0], row[2], row[3])
            if key in seen:
                continue
            seen.add(key)
            rows[key] = row
            scores[key] = scores.get(key, 0)+1/(60+rank)
            methods.setdefault(key, []).append(method)
    ranked = sorted(scores, key=lambda k: -scores[k])
    # Preserve complementary semantic evidence: lexical overlap with common
    # project names must not crowd all of the strongest semantic-only matches out.
    priority = ranked[:2]+[fingerprint(r[0], r[2], r[3]) for r in semantic[:3]]+ranked[2:]
    unique = list(dict.fromkeys(priority))
    return [(rows[key], '+'.join(methods[key])) for key in unique]
