"""HTTP adapter for law; explicit dependencies, extracted DEV7 method bodies."""
from __future__ import annotations
from rk_core.helpers import esc
from urllib.parse import quote

class LawHTTPMixin:
    rk_required_services = ('SMART_RELATION_TYPES', 'add_custom_eli_act', 'db', 'layout', 'search_law', 'update_law_from_eli')

    def law_page(self, qs, code=''):
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        search_law = self.rk_runtime.search_law
        code = (code or (qs.get('code') or [''])[0]).upper().strip()
        q = (qs.get('q') or [''])[0].strip()
        case_id = 0
        try:
            case_id = int((qs.get('case_id') or ['0'])[0] or 0)
        except ValueError:
            pass
        with db() as con:
            acts = con.execute("SELECT a.*,(SELECT COUNT(*) FROM law_articles la WHERE la.act_id=a.id) article_count FROM law_acts a ORDER BY a.code").fetchall()
            results = search_law(con, q, code, 120) if (q or code) else []
        card_parts=[]
        for a in acts:
            count=int(a['article_count'] or 0)
            empty_cls=' needs-download' if count==0 else ''
            status=(f"<span class='law-status'>{count} art. lokalnie</span>" if count else "<span class='law-status empty'>Nie pobrano tekstu</span>")
            open_btn=(f"<a class='btn small' href='/law/{esc(a['code'])}'>Otwórz</a> " if count else '')
            update_label='Pobierz z ELI' if count==0 else 'Aktualizuj z ELI'
            card_parts.append(f"<div class='law-card{empty_cls}'><div><b>{esc(a['code'])}</b><h3>{esc(a['short_title'])}</h3><div>{status}</div><div class='small muted'>{esc(a['display_address'])} · sprawdzono: {esc(a['last_checked_at'] or 'nigdy')}</div></div><div>{open_btn}<form method='post' action='/law/{esc(a['code'])}/update' class='inline'><input type='hidden' name='return_to' value='/law/{esc(a['code'])}'><button class='btn small primary'>{update_label}</button></form></div></div>")
        cards=''.join(card_parts)
        result_parts = []
        for r in results:
            link_form = ''
            if case_id:
                link_form = f"<form method='post' action='/case/{case_id}/law-link' class='inline'><input type='hidden' name='code' value='{esc(r['code'])}'><input type='hidden' name='article_key' value='{esc(r['article_key'])}'><input type='hidden' name='return_to' value='/law/{esc(r['code'])}?q={quote(q)}&case_id={case_id}'><button class='btn small primary'>Przypnij do sprawy</button></form>"
            result_parts.append(f"<article class='law-article'><div class='section-head'><div><span class='smart-tag'>{esc(r['code'])}</span><h3>{esc(r['heading'])}</h3></div>{link_form}</div><pre>{esc(r['body'])}</pre></article>")
        result_html = ''.join(result_parts) or ("<div class='empty'>Brak wyników. Jeśli akt ma 0 artykułów lokalnie, użyj „Aktualizuj z ELI”.</div>" if (q or code) else '')
        body = f"""<div class='topbar'><div><h1>Biblioteka prawa</h1><div class='sub'>Kliknij „Pobierz z ELI”. Program zapisze tekst lokalnie i potem możesz go przeszukiwać bez ponownego pobierania.</div></div></div>
        <div class='notice'><b>Ważne:</b> biblioteka nie ustala sama skutków procesowych ani terminów. Przepisy są materiałem pomocniczym; aktualność i właściwą podstawę prawną weryfikuje użytkownik.</div>
        <div class='law-grid'>{cards}</div>
        <div class='card'><form method='get' action='/law/{esc(code)}' class='form-grid'><input type='hidden' name='case_id' value='{case_id or ''}'><div class='full'><label>Szukaj w {esc(code or 'wszystkich aktach')}</label><input name='q' value='{esc(q)}' placeholder='np. 317 albo rygor natychmiastowej wykonalności'></div><div class='full'><button class='btn primary'>Szukaj</button></div></form></div>{result_html}
        <details class='card'><summary>+ Dodaj inny akt z ELI</summary><form method='post' action='/law/add-eli' class='form-grid'><div><label>Kod roboczy</label><input name='code' placeholder='np. UKSC' required></div><div><label>Rok Dz.U.</label><input type='number' name='year' required></div><div><label>Pozycja</label><input type='number' name='position' required></div><div class='full'><label>Nazwa</label><input name='short_title' required></div><div class='full'><button class='btn primary'>Pobierz z ELI</button></div></form></details>"""
        self.send_html(layout('Prawo', body, 'law'))


    def smart_link_add(self, cid, f):
        SMART_RELATION_TYPES = self.rk_runtime.SMART_RELATION_TYPES
        db = self.rk_runtime.db
        def parse_item(v):
            t, raw = (v or '').split(':', 1)
            return t, int(raw)
        try:
            st, si = parse_item(f.get('source'))
            tt, ti = parse_item(f.get('target'))
        except Exception:
            return self.redirect(f'/case/{cid}#relations')
        if st == tt and si == ti:
            return self.redirect(f'/case/{cid}#relations')
        rel = (f.get('relation_type') or 'powiązane z').strip()
        rel = rel if rel in SMART_RELATION_TYPES else 'powiązane z'
        with db() as con:
            con.execute("INSERT OR IGNORE INTO smart_links(case_id,source_type,source_id,target_type,target_id,relation_type,note,auto_created,created_by) VALUES(?,?,?,?,?,?,?,?,?)", (cid, st, si, tt, ti, rel, (f.get('note') or '').strip(), 0, self.current_author(f)))
        self.redirect(f'/case/{cid}#relations')


    def smart_link_delete(self, lid, f):
        db = self.rk_runtime.db
        with db() as con:
            r = con.execute("SELECT case_id FROM smart_links WHERE id=?", (lid,)).fetchone()
            con.execute("DELETE FROM smart_links WHERE id=?", (lid,))
        self.redirect(f.get('return_to') or (f"/case/{r['case_id']}#relations" if r else '/cases'))


    def law_update(self, code, f):
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        update_law_from_eli = self.rk_runtime.update_law_from_eli
        try:
            with db() as con:
                update_law_from_eli(con, code)
        except Exception as exc:
            return self.send_html(layout('Aktualizacja prawa', f"<div class='card friendly-error'><h1>Nie udało się zaktualizować {esc(code)}</h1><p>{esc(exc)}</p><p>Dotychczasowa lokalna wersja nie została usunięta.</p><a class='btn' href='/law/{esc(code)}'>Wróć</a></div>", 'law'), 502)
        target = (f.get('return_to') or f'/law/{code}').strip()
        self.redirect(target if target.startswith('/') else f'/law/{code}')


    def law_add_eli(self, f):
        add_custom_eli_act = self.rk_runtime.add_custom_eli_act
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        try:
            code = (f.get('code') or '').strip().upper()
            year = int(f.get('year') or 0)
            pos = int(f.get('position') or 0)
            with db() as con:
                add_custom_eli_act(con, code, year, pos, (f.get('short_title') or '').strip(), self.current_author(f))
        except Exception as exc:
            return self.send_html(layout('Dodawanie aktu', f"<div class='card friendly-error'><h1>Nie udało się pobrać aktu</h1><p>{esc(exc)}</p><a class='btn' href='/law'>Wróć</a></div>", 'law'), 502)
        self.redirect(f'/law/{code}')


    def case_law_link_add(self, cid, f):
        db = self.rk_runtime.db
        code = (f.get('code') or '').strip().upper()
        key = (f.get('article_key') or '').strip().replace('art.', '').replace('Art.', '').strip().rstrip('.')
        with db() as con:
            act = con.execute("SELECT id FROM law_acts WHERE code=?", (code,)).fetchone()
            if not act:
                return self.redirect(f'/case/{cid}#law')
            article = con.execute("SELECT id FROM law_articles WHERE act_id=? AND article_key=?", (act['id'], key)).fetchone() if key else None
            con.execute("INSERT OR IGNORE INTO law_case_links(case_id,act_id,article_id,article_key_text,note,created_by) VALUES(?,?,?,?,?,?)", (cid, act['id'], article['id'] if article else None, key, (f.get('note') or '').strip(), self.current_author(f)))
        target = f.get('return_to') or f'/case/{cid}#law'
        self.redirect(target if target.startswith('/') else f'/case/{cid}#law')


    def case_law_link_delete(self, lid, f):
        db = self.rk_runtime.db
        with db() as con:
            r = con.execute("SELECT case_id FROM law_case_links WHERE id=?", (lid,)).fetchone()
            con.execute("DELETE FROM law_case_links WHERE id=?", (lid,))
        self.redirect(f.get('return_to') or (f"/case/{r['case_id']}#law" if r else '/cases'))

