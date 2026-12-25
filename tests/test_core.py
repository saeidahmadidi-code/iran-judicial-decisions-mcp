import os, sqlite3, tempfile, unittest
from unittest.mock import patch

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mktemp(suffix='.sqlite3')
        os.environ['DATABASE_PATH'] = self.tmp

    def tearDown(self):
        for p in (self.tmp, self.tmp+'-wal', self.tmp+'-shm'):
            if os.path.exists(p): os.remove(p)
        os.environ.pop('DATABASE_PATH', None)

    def test_classification(self):
        from app.ingest import classify
        self.assertEqual(classify('رأی وحدت رویه هیأت عمومی دیوان عالی کشور'), 'unified_supreme')
        self.assertEqual(classify('رأی وحدت رویه هیأت عمومی دیوان عدالت اداری'), 'unified_administrative')
        self.assertEqual(classify('هیأت عمومی دیوان عدالت اداری'), 'administrative_general')

    def test_public_links(self):
        from app.sync import public_decision_links
        html='''<a href="/Judge/Text/123">رأی</a><a href="https://evil.example/Judge/Text/2">bad</a><a href="/Judge/Text/not-number">bad</a>'''
        self.assertEqual(public_decision_links(html,'https://ara.jri.ac.ir/Judge/Index'), {'https://ara.jri.ac.ir/Judge/Text/123'})

    def test_ingest_and_fts(self):
        from app.db import connect
        from app.ingest import parse_decision, save
        html='<html><head><title>رأی نمونه</title></head><body><main>شماره دادنامه: 140512340000123456 تاریخ: 1405/09/01 شعبه: شعبه ۲ موضوع: حقوقی متن کامل رأی آزمایشی برای جست‌وجو.</main></body></html>'
        rec=parse_decision(html,'https://ara.jri.ac.ir/Judge/Text/123')
        self.assertEqual(rec['decision_number'],'140512340000123456')
        rid=save(rec)
        c=connect()
        self.assertEqual(c.execute('SELECT COUNT(*) FROM decisions').fetchone()[0],1)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM decisions_fts WHERE decisions_fts MATCH 'آزمایشی'").fetchone()[0],1)
        row=c.execute("SELECT authenticity_status,legal_status,binding_effect FROM decisions WHERE id=?",(rid,)).fetchone()
        self.assertEqual(tuple(row),('unverified','unknown','unknown'))
        c.close()

    def test_review_is_preserved_only_for_same_source_fingerprint(self):
        from app.db import connect
        from app.ingest import parse_decision, save
        html='<html><body><main>متن رأی آزمایشی دارای محتوای کافی برای ذخیره و بررسی.</main></body></html>'
        url='https://ara.jri.ac.ir/Judge/Text/124'
        rec=parse_decision(html,url)
        rid=save(rec)
        c=connect()
        c.execute("""UPDATE decisions SET authenticity_status='verified',legal_status='valid',
                     binding_effect='persuasive',legal_basis='مبنای نمونه',verification_status='verified',
                     reviewed_fingerprint=source_fingerprint WHERE id=?""",(rid,))
        c.commit()
        c.close()
        save(rec)
        c=connect()
        row=c.execute("SELECT authenticity_status,legal_status,binding_effect,legal_basis,verification_status FROM decisions WHERE id=?",(rid,)).fetchone()
        self.assertEqual(tuple(row),('verified','valid','persuasive','مبنای نمونه','verified'))
        c.close()
        changed=parse_decision('<html><body><main>متن تغییر یافته رأی با اطلاعات تازه و متفاوت.</main></body></html>',url)
        save(changed)
        c=connect()
        row=c.execute("SELECT authenticity_status,legal_status,binding_effect,legal_basis,reviewed_fingerprint,verification_status FROM decisions WHERE id=?",(rid,)).fetchone()
        self.assertEqual(tuple(row),('unverified','unknown','unknown','',None,'unverified'))
        c.close()

    def test_legacy_database_is_migrated_without_data_loss(self):
        c=sqlite3.connect(self.tmp)
        c.execute("""CREATE TABLE decisions (
          id INTEGER PRIMARY KEY AUTOINCREMENT, source_url TEXT NOT NULL UNIQUE,
          source_site TEXT NOT NULL, source_record_id TEXT, title TEXT, decision_number TEXT,
          case_number TEXT, decision_date TEXT, authority TEXT, branch TEXT, judge TEXT,
          subject TEXT, group_name TEXT, decision_type TEXT NOT NULL DEFAULT 'unknown',
          legal_citations TEXT, keywords TEXT, full_text TEXT NOT NULL, content_hash TEXT NOT NULL,
          retrieved_at TEXT NOT NULL, verification_status TEXT NOT NULL DEFAULT 'unverified',
          created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        c.execute("""INSERT INTO decisions(source_url,source_site,full_text,content_hash,retrieved_at)
                     VALUES('https://ara.jri.ac.ir/Judge/Text/9','ara.jri.ac.ir','متن قدیمی','hash','2026-12-25')""")
        c.commit()
        c.close()
        from app.db import connect
        c=connect()
        row=c.execute("SELECT full_text,authenticity_status,legal_status,binding_effect,source_fingerprint FROM decisions WHERE id=1").fetchone()
        self.assertEqual(tuple(row),('متن قدیمی','unverified','unknown','unknown',''))
        c.close()


    def test_review_api_requires_basis_and_records_review_fingerprint(self):
        from fastapi.testclient import TestClient
        from app.db import connect
        from app.ingest import parse_decision, save
        from app.main import app, require_ingest_key
        rec=parse_decision('<html><body><main>رأی نمونه برای بررسی انسانی و ثبت اعتبار قانونی.</main></body></html>',
                           'https://ara.jri.ac.ir/Judge/Text/125')
        rid=save(rec)
        app.dependency_overrides[require_ingest_key]=lambda: None
        try:
            with TestClient(app) as client:
                bad=client.put(f'/decisions/{rid}/review',json={
                    'authenticity_status':'verified','legal_status':'valid',
                    'binding_effect':'generally_binding','legal_basis':''
                })
                self.assertEqual(bad.status_code,422)
                good=client.put(f'/decisions/{rid}/review',json={
                    'authenticity_status':'verified','legal_status':'valid',
                    'binding_effect':'generally_binding','legal_basis':'مستند قانونی نمونه'
                })
                self.assertEqual(good.status_code,200)
        finally:
            app.dependency_overrides.clear()
        c=connect()
        row=c.execute("SELECT authenticity_status,legal_status,binding_effect,legal_basis,reviewed_fingerprint,source_fingerprint FROM decisions WHERE id=?",(rid,)).fetchone()
        self.assertEqual(tuple(row[:4]),('verified','valid','generally_binding','مستند قانونی نمونه'))
        self.assertEqual(row['reviewed_fingerprint'],row['source_fingerprint'])
        c.close()


    def test_crawler_rejects_redirects_and_external_form_actions(self):
        from app.sync import collect_index, request_official
        class Response:
            status_code=302
            text=''
            def raise_for_status(self): pass
        class Session:
            def __init__(self, response):
                self.response=response
                self.calls=[]
            def request(self, method, url, **kwargs):
                self.calls.append((method,url,kwargs))
                return self.response
        session=Session(Response())
        with self.assertRaisesRegex(ValueError,'تغییرمسیر'):
            request_official(session,'GET','https://ara.jri.ac.ir/Judge/Index')
        self.assertFalse(session.calls[0][2]['allow_redirects'])

        class Page:
            status_code=200
            text='<form id="frmSearch" action="https://evil.example/collect"><input name="q" value="x"></form>'
            apparent_encoding='utf-8'
            def raise_for_status(self): pass
        session=Session(Page())
        with self.assertRaisesRegex(ValueError,'خارج از دامنه رسمی'):
            collect_index(session,query='آزمایش')
        self.assertEqual(len(session.calls),1)

    def test_crawler_link_filter_rejects_non_https_credentials_and_nonstandard_ports(self):
        from app.sync import public_decision_links
        html='''<a href="https://ara.jri.ac.ir/Judge/Text/1">ok</a>
        <a href="http://ara.jri.ac.ir/Judge/Text/2">http</a>
        <a href="https://user@ara.jri.ac.ir/Judge/Text/3">credentials</a>
        <a href="https://ara.jri.ac.ir:8443/Judge/Text/4">port</a>'''
        self.assertEqual(public_decision_links(html,'https://ara.jri.ac.ir/Judge/Index'),
                         {'https://ara.jri.ac.ir/Judge/Text/1'})

    def test_ingest_rejects_non_decision_paths_and_nonstandard_ports(self):
        from app.ingest import ingest_url
        for url in ('https://ara.jri.ac.ir/admin','https://ara.jri.ac.ir:8443/Judge/Text/1',
                    'https://user@ara.jri.ac.ir/Judge/Text/1'):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    ingest_url(url)

    def test_parse_rejects_non_official_host(self):
        from app.ingest import parse_decision
        with self.assertRaises(ValueError):
            parse_decision('<p>sample</p>','https://evil.example/Judge/Text/1')


    def test_ingest_does_not_follow_unvalidated_redirects(self):
        from app.ingest import ingest_url
        class Redirect:
            status_code=302
        with patch('app.ingest.requests.get',return_value=Redirect()) as mocked:
            with self.assertRaisesRegex(ValueError,'تغییرمسیر'):
                ingest_url('https://ara.jri.ac.ir/Judge/Text/126')
        self.assertFalse(mocked.call_args.kwargs['allow_redirects'])


    def test_persian_normalization_and_legal_reference_extraction(self):
        from app.legal_text import normalize_persian, extract_legal_references
        self.assertEqual(normalize_persian('ماده ۱۰ قانون مدني و كليات'), 'ماده 10 قانون مدنی و کلیات')
        refs=extract_legal_references('به موجب ماده ۱۰ قانون مدنی. همچنین تبصره ۲ قانون آیین دادرسی مدنی.')
        self.assertEqual([(x['reference_type'],x['reference_number']) for x in refs],
                         [('ماده','10'),('تبصره','2')])
        self.assertIn('قانون مدنی',refs[0]['law_name'])
        self.assertIn('قانون آیین دادرسی مدنی',refs[1]['law_name'])
        from app.legal_catalog import resolve_law_title
        resolved=resolve_law_title(refs[0]['law_name'])
        self.assertEqual(resolved['canonical_law_title'],'قانون مدنی')
        self.assertEqual(resolved['law_match_status'],'matched_catalog')
        self.assertEqual(resolved['law_source_status'],'not_verified')
        alias=resolve_law_title('قانون آیین دادرسی مدنی')
        self.assertEqual(alias['canonical_law_title'],'قانون آیین دادرسی دادگاه‌های عمومی و انقلاب در امور مدنی')
        unknown=resolve_law_title('قانون فرضی نمونه')
        self.assertEqual(unknown['law_match_status'],'unresolved')
        multi=extract_legal_references('مطابق مواد ۱۰ و ۱۱ قانون مدنی عمل می‌شود.')
        self.assertEqual([(x['reference_type'],x['reference_number']) for x in multi],
                         [('مواد','10'),('مواد','11')])

    def test_ingestion_persists_structured_references_and_search_index(self):
        from app.db import connect
        from app.ingest import parse_decision, save
        html='<html><body><main>به موجب ماده ۱۰ قانون مدنی، رأی حاضر صادر می‌شود. تبصره ۲ قانون آیین دادرسی مدنی نیز مورد توجه است.</main></body></html>'
        rec=parse_decision(html,'https://ara.jri.ac.ir/Judge/Text/127')
        self.assertIn('ماده 10',rec['legal_citations'])
        rid=save(rec)
        c=connect()
        rows=c.execute('SELECT reference_type,reference_number,law_name,canonical_law_title,law_match_status,law_source_status FROM decision_references WHERE decision_id=? ORDER BY id',(rid,)).fetchall()
        self.assertEqual([(x['reference_type'],x['reference_number']) for x in rows],
                         [('ماده','10'),('تبصره','2')])
        self.assertEqual(rows[0]['canonical_law_title'],'قانون مدنی')
        self.assertEqual(rows[0]['law_match_status'],'matched_catalog')
        self.assertEqual(rows[0]['law_source_status'],'not_verified')
        self.assertEqual(c.execute("SELECT COUNT(*) FROM decisions_fts WHERE decisions_fts MATCH '10'").fetchone()[0],1)
        c.close()
        from app.mcp_server import find_decisions_by_reference
        found=find_decisions_by_reference('۱۰')
        self.assertEqual(len(found['results']),1)
        self.assertEqual(found['results'][0]['decision_number'],'')
        by_law=find_decisions_by_reference('۱۰',law_title='قانون مدنی')
        self.assertEqual(len(by_law['results']),1)
        self.assertEqual(by_law['results'][0]['canonical_law_title'],'قانون مدنی')
        unresolved=find_decisions_by_reference('۱۰',law_title='قانون ناشناخته')
        self.assertIn('error',unresolved)
        plural=parse_decision('<html><body><main>مطابق مواد ۱۰ و ۱۱ قانون مدنی، این رأی صادر شد.</main></body></html>',
                              'https://ara.jri.ac.ir/Judge/Text/128')
        save(plural)
        plural_found=find_decisions_by_reference('۱۱',reference_type='ماده',law_title='قانون مدنی')
        self.assertEqual(len(plural_found['results']),1)
        self.assertEqual(plural_found['results'][0]['reference_type'],'مواد')


    def test_existing_reference_table_gets_additive_migration(self):
        from app.db import connect
        c=sqlite3.connect(self.tmp)
        c.execute("""CREATE TABLE decision_references (
            id INTEGER PRIMARY KEY AUTOINCREMENT, decision_id INTEGER NOT NULL,
            reference_type TEXT NOT NULL, reference_number TEXT NOT NULL,
            reference_suffix TEXT NOT NULL DEFAULT '', law_name TEXT NOT NULL DEFAULT '',
            citation_text TEXT NOT NULL, context TEXT NOT NULL DEFAULT '',
            UNIQUE(decision_id,reference_type,reference_number,reference_suffix,law_name))""")
        c.execute("""INSERT INTO decision_references
            (decision_id,reference_type,reference_number,law_name,citation_text)
            VALUES(1,'ماده','10','قانون مدنی','ماده 10 قانون مدنی')""")
        c.commit()
        c.close()
        c=connect()
        columns={x['name'] for x in c.execute('PRAGMA table_info(decision_references)')}
        self.assertTrue({'canonical_law_title','law_match_status','law_match_method',
                         'law_source_status','law_catalog_version'}.issubset(columns))
        old=c.execute('SELECT law_match_status,law_source_status FROM decision_references').fetchone()
        self.assertEqual(tuple(old),('unresolved','not_verified'))
        c.close()

    def test_source_host_allowlist(self):
        from app.ingest import ingest_url
        with self.assertRaises(ValueError):
            ingest_url('https://example.com/a')


    def test_temporal_law_resolver_requires_verified_source_and_dates(self):
        from app.db import connect
        from app.legal_instruments import resolve_applicable_law, get_legal_provision
        c=connect()
        cur=c.execute("""INSERT INTO legal_instruments(canonical_title,official_title,instrument_type)
                         VALUES('قانون نمونه','قانون نمونه','law')""")
        instrument_id=cur.lastrowid
        cur=c.execute("""INSERT INTO legal_instrument_versions
            (instrument_id,version_label,full_text,effective_from,source_url,
             authenticity_status,temporal_evidence_status)
            VALUES(?,?,?,?,?,?,?)""",
            (instrument_id,'نسخه اول','متن ماده ۱','1400-01-01',
             'https://official.example/law/1','unverified','unknown'))
        version_id=cur.lastrowid
        c.execute("""INSERT INTO legal_provisions
            (version_id,provision_type,provision_number,provision_text)
            VALUES(?,?,?,?)""",(version_id,'ماده','1','متن ماده یک'))
        c.commit()
        c.close()
        unresolved=resolve_applicable_law(instrument_id,'1402-01-01')
        self.assertEqual(unresolved['status'],'insufficient_temporal_evidence')
        c=connect()
        c.execute("""UPDATE legal_instrument_versions SET authenticity_status='verified',
                     temporal_evidence_status='verified',source_verified_at='2026-12-25T00:00:00Z'
                     WHERE id=?""",(version_id,))
        c.commit()
        c.close()
        resolved=resolve_applicable_law(instrument_id,'1402-01-01')
        self.assertEqual(resolved['status'],'resolved')
        self.assertEqual(resolved['version']['id'],version_id)
        provision=get_legal_provision(instrument_id,'1')
        self.assertEqual(provision['count'],1)
        self.assertEqual(provision['items'][0]['provision_text'],'متن ماده یک')

    def test_temporal_resolver_rejects_overlapping_verified_versions(self):
        from app.db import connect
        from app.legal_instruments import resolve_applicable_law
        c=connect()
        instrument_id=c.execute("""INSERT INTO legal_instruments(canonical_title)
                                   VALUES('قانون هم‌پوشان')""").lastrowid
        for label,start,end in [('الف','1400-01-01','1405-01-01'),
                                ('ب','1403-01-01',None)]:
            c.execute("""INSERT INTO legal_instrument_versions
                (instrument_id,version_label,effective_from,valid_to,source_url,
                 source_verified_at,authenticity_status,temporal_evidence_status)
                VALUES(?,?,?,?,?,?,?,?)""",
                (instrument_id,label,start,end,'https://official.example/x',
                 '2026-12-25T00:00:00Z','verified','verified'))
        c.commit()
        c.close()
        result=resolve_applicable_law(instrument_id,'1404-01-01')
        self.assertEqual(result['status'],'ambiguous_temporal_evidence')
        self.assertEqual(result['candidate_versions'],2)

    def test_jalali_date_normalization_preserves_source_and_converts_digits(self):
        from app.legal_dates import normalize_legal_date
        result = normalize_legal_date("۱۴۰۳/۰۱/۰۱", "jalali")
        self.assertEqual(result["source_date_original"], "۱۴۰۳/۰۱/۰۱")
        self.assertEqual(result["source_calendar"], "jalali")
        self.assertEqual(result["normalized_gregorian"], "2024-03-20")

    def test_gregorian_date_normalization_is_explicit(self):
        from app.legal_dates import normalize_legal_date
        result = normalize_legal_date("2024-03-20", "gregorian")
        self.assertEqual(result["normalized_gregorian"], "2024-03-20")
        with self.assertRaises(ValueError):
            normalize_legal_date("2024-02-30", "gregorian")

    def test_legal_date_metadata_columns_are_migrated(self):
        from app.db import connect
        c = connect()
        legal = {x["name"] for x in c.execute("PRAGMA table_info(legal_instruments)")}
        versions = {x["name"] for x in c.execute("PRAGMA table_info(legal_instrument_versions)")}
        self.assertTrue({"date_calendar", "adopted_date_original", "published_date_original",
                         "effective_date_original"}.issubset(legal))
        self.assertTrue({"date_calendar", "valid_from_original", "valid_to_original",
                         "effective_from_original", "published_at_original"}.issubset(versions))
        c.close()

    def test_amendment_event_preserves_provenance_and_unverified_default(self):
        from app.db import connect
        from app.legal_amendments import record_amendment_event, review_amendment_event, list_amendment_events
        db = connect()
        cur = db.execute("INSERT INTO legal_instruments(canonical_title,official_title) VALUES(?,?)",
                         ("قانون نمونه", "قانون نمونه"))
        iid = cur.lastrowid
        db.commit(); db.close()
        event = record_amendment_event(iid,"amendment","modified",
            "https://example.gov/law/amendment","مرجع رسمی نمونه","۱۴۰۲/۰۷/۰۱","jalali",
            description="اصلاح ماده نمونه")
        self.assertEqual(event["status"],"recorded_unverified")
        events = list_amendment_events(iid)
        self.assertEqual(events["count"],1)
        self.assertEqual(events["events"][0]["authenticity_status"],"unverified")
        reviewed = review_amendment_event(event["event_id"],"verified","verified","بررسی اصل مصوبه و تاریخ انتشار")
        self.assertEqual(reviewed["status"],"reviewed")
        self.assertIsNotNone(reviewed["source_verified_at"])
        self.assertEqual(list_amendment_events(iid,False)["count"],1)

    def test_amendment_event_requires_provenance_and_valid_instrument(self):
        from app.legal_amendments import record_amendment_event
        self.assertEqual(record_amendment_event(999,"amendment","modified","","","")["status"],
                         "missing_source_provenance")

    def test_provision_comparison_returns_text_diff_not_legal_conclusion(self):
        from app.db import connect
        from app.legal_amendments import compare_legal_provisions
        db = connect()
        iid = db.execute("INSERT INTO legal_instruments(canonical_title) VALUES(?)",("قانون نمونه",)).lastrowid
        v1 = db.execute("""INSERT INTO legal_instrument_versions(instrument_id,version_label,full_text)
                          VALUES(?,?,?)""",(iid,"نسخه نخست","")).lastrowid
        v2 = db.execute("""INSERT INTO legal_instrument_versions(instrument_id,version_label,full_text)
                          VALUES(?,?,?)""",(iid,"نسخه اصلاحی","")).lastrowid
        p1 = db.execute("""INSERT INTO legal_provisions(version_id,provision_type,provision_number,provision_text)
                          VALUES(?,?,?,?)""",(v1,"ماده","۱","متن سابق ماده")).lastrowid
        p2 = db.execute("""INSERT INTO legal_provisions(version_id,provision_type,provision_number,provision_text)
                          VALUES(?,?,?,?)""",(v2,"ماده","۱","متن اصلاح‌شده ماده")).lastrowid
        db.commit(); db.close()
        result = compare_legal_provisions(p1,p2)
        self.assertEqual(result["status"],"compared")
        self.assertTrue(result["text_changed"])
        self.assertFalse(result["both_versions_verified"])
        self.assertIn("متن سابق ماده", "\n".join(result["unified_diff"]))
        self.assertIn("اثر حقوقی",result["notice"])

    def test_temporal_review_requires_effective_date(self):
        from app.db import connect
        from app.legal_amendments import record_amendment_event, review_amendment_event
        db = connect()
        iid = db.execute("INSERT INTO legal_instruments(canonical_title) VALUES(?)",("قانون بدون تاریخ",)).lastrowid
        db.commit(); db.close()
        event = record_amendment_event(iid,"amendment","modified",
            "https://example.gov/amendment","مرجع نمونه",description="رویداد فاقد تاریخ")
        result = review_amendment_event(event["event_id"],"verified","verified","بررسی اصل سند")
        self.assertEqual(result["status"],"effective_date_evidence_required")

    def test_conflict_screening_never_auto_selects_governing_law(self):
        from app.db import connect
        from app.legal_conflicts import assess_conflict_candidates
        db = connect()
        a = db.execute("INSERT INTO legal_instruments(canonical_title,instrument_type,issuer) VALUES(?,?,?)",
                       ("قانون عام نمونه","law","مجلس")).lastrowid
        b = db.execute("INSERT INTO legal_instruments(canonical_title,instrument_type,issuer) VALUES(?,?,?)",
                       ("آیین‌نامه خاص نمونه","regulation","هیأت وزیران")).lastrowid
        va = db.execute("INSERT INTO legal_instrument_versions(instrument_id,version_label,full_text) VALUES(?,?,?)",
                        (a,"نسخه اول","متن الف")).lastrowid
        vb = db.execute("INSERT INTO legal_instrument_versions(instrument_id,version_label,full_text) VALUES(?,?,?)",
                        (b,"نسخه اول","متن ب")).lastrowid
        db.commit(); db.close()
        result = assess_conflict_candidates(va,vb)
        self.assertEqual(result["status"],"screened_not_decided")
        self.assertIsNone(result["conclusion"])
        self.assertFalse(result["both_versions_verified"])
        self.assertIn("hierarchy",[x["principle"] for x in result["principle_flags"]])

    def test_conflict_review_requires_reasoned_legal_basis(self):
        from app.db import connect
        from app.legal_conflicts import record_conflict_review
        db = connect()
        iid = db.execute("INSERT INTO legal_instruments(canonical_title) VALUES(?)",("قانون الف",)).lastrowid
        va = db.execute("INSERT INTO legal_instrument_versions(instrument_id,version_label) VALUES(?,?)",(iid,"الف")).lastrowid
        vb = db.execute("INSERT INTO legal_instrument_versions(instrument_id,version_label) VALUES(?,?)",(iid,"ب")).lastrowid
        db.commit(); db.close()
        self.assertEqual(record_conflict_review(va,vb,"a_preferred","","استدلال")["status"],
                         "legal_basis_and_reasoning_required")
        saved = record_conflict_review(va,vb,"unresolved","اصل ۱۷۰ قانون اساسی","تعارض نیازمند بررسی بیشتر است")
        self.assertEqual(saved["status"],"review_recorded")

    def test_conflict_screening_rejects_missing_versions(self):
        from app.legal_conflicts import assess_conflict_candidates
        self.assertEqual(assess_conflict_candidates(1001,1002)["status"],"version_not_found")

    def test_decision_authority_review_is_provisional_by_default_and_auditable(self):
        from app.db import connect
        from app.ingest import parse_decision, save
        from app.decision_authority import record_decision_authority_review, get_decision_authority_assessment
        rec=parse_decision("<html><body><main>متن رأی برای آزمون طبقه‌بندی اثر الزام‌آور و مرجع قضایی.</main></body></html>",
                           "https://ara.jri.ac.ir/Judge/Text/880")
        decision_id=save(rec)
        result=record_decision_authority_review(
            decision_id,"ordinary_branch","persuasive","persuasive_only",
            "ماده ۳ قانون آیین دادرسی مدنی","بررسی متن رأی و مرجع صادرکننده")
        self.assertEqual(result["status"],"review_recorded")
        self.assertEqual(result["assessment_status"],"provisional")
        assessment=get_decision_authority_assessment(decision_id)
        self.assertEqual(assessment["current_assessment"]["authority_class"],"ordinary_branch")
        self.assertEqual(len(assessment["history"]),1)

    def test_verified_authority_review_requires_verified_decision_and_official_effect_source(self):
        from app.db import connect
        from app.ingest import parse_decision, save
        from app.decision_authority import record_decision_authority_review
        rec=parse_decision("<html><body><main>متن رأی وحدت رویه فرضی برای آزمون.</main></body></html>",
                           "https://ara.jri.ac.ir/Judge/Text/881")
        decision_id=save(rec)
        args=(decision_id,"supreme_unity","generally_binding","general",
              "ماده ۴۷۱ قانون آیین دادرسی کیفری","بررسی اصل رأی و مستند قانونی")
        blocked=record_decision_authority_review(*args,assessment_status="verified",
                                                  official_effect_source="https://example.gov/source")
        self.assertEqual(blocked["status"],"decision_authenticity_not_verified")
        db=connect()
        db.execute("UPDATE decisions SET authenticity_status='verified' WHERE id=?",(decision_id,))
        db.commit(); db.close()
        missing=record_decision_authority_review(*args,assessment_status="verified")
        self.assertEqual(missing["status"],"official_effect_source_required")
        accepted=record_decision_authority_review(*args,assessment_status="verified",
                                                   official_effect_source="https://example.gov/source")
        self.assertEqual(accepted["status"],"review_recorded")

    def test_authority_review_rejects_inconsistent_binding_scope_and_dates(self):
        from app.db import connect
        from app.ingest import parse_decision, save
        from app.decision_authority import record_decision_authority_review
        rec=parse_decision("<html><body><main>متن رأی برای آزمون کنترل قلمرو الزام.</main></body></html>",
                           "https://ara.jri.ac.ir/Judge/Text/882")
        decision_id=save(rec)
        base=(decision_id,"ordinary_branch","persuasive","general","مبنای قانونی","مبنای بررسی")
        self.assertEqual(record_decision_authority_review(*base)["status"],"inconsistent_binding_scope")
        bad_date=record_decision_authority_review(
            decision_id,"ordinary_branch","persuasive","persuasive_only","مبنای قانونی","مبنای بررسی",
            effective_from="۱۴۰۲/۰۱/۰۱")
        self.assertEqual(bad_date["status"],"invalid_effective_date")

    def test_authority_assessment_becomes_stale_when_decision_source_changes(self):
        from app.ingest import parse_decision, save
        from app.decision_authority import record_decision_authority_review, get_decision_authority_assessment
        url="https://ara.jri.ac.ir/Judge/Text/883"
        rec=parse_decision("<html><body><main>متن اولیه رأی برای ثبت ارزیابی حقوقی.</main></body></html>",url)
        decision_id=save(rec)
        record_decision_authority_review(decision_id,"ordinary_branch","persuasive","persuasive_only",
                                         "مبنای قانونی","بررسی اولیه")
        changed=parse_decision("<html><body><main>متن اصلاح‌شده و متفاوت رأی برای آزمون بی‌اعتبار شدن ارزیابی قبلی.</main></body></html>",url)
        save(changed)
        assessment=get_decision_authority_assessment(decision_id)
        self.assertIsNone(assessment["current_assessment"])
        self.assertEqual(len(assessment["history"]),1)

    def test_verified_authority_review_rejects_insecure_effect_source(self):
        from app.db import connect
        from app.ingest import parse_decision, save
        from app.decision_authority import record_decision_authority_review
        rec=parse_decision("<html><body><main>متن رأی برای کنترل منبع رسمی اثر.</main></body></html>",
                           "https://ara.jri.ac.ir/Judge/Text/884")
        decision_id=save(rec)
        db=connect()
        db.execute("UPDATE decisions SET authenticity_status='verified' WHERE id=?",(decision_id,))
        db.commit(); db.close()
        result=record_decision_authority_review(
            decision_id,"supreme_unity","generally_binding","general",
            "ماده قانونی نمونه","بررسی سند رسمی",assessment_status="verified",
            official_effect_source="http://example.gov/source")
        self.assertEqual(result["status"],"invalid_official_effect_source")

    def test_authority_effect_requires_exact_binding_scope_mapping(self):
        from app.db import connect
        from app.ingest import parse_decision, save
        from app.decision_authority import record_decision_authority_review
        rec=parse_decision("<html><body><main>متن رأی برای آزمون قلمرو اثر حقوقی.</main></body></html>",
                           "https://ara.jri.ac.ir/Judge/Text/885")
        decision_id=save(rec)
        result=record_decision_authority_review(
            decision_id,"ordinary_branch","case_specific","general",
            "مبنای قانونی","بررسی قلمرو رأی")
        self.assertEqual(result["status"],"inconsistent_binding_scope")
        self.assertEqual(result["expected_scope"],"case_parties")

    def test_decision_relationship_requires_review_evidence_and_tracks_direction(self):
        from app.ingest import parse_decision, save
        from app.decision_relationships import record_decision_relationship, list_decision_relationships
        cited=save(parse_decision("<html><body><main>رأی قدیمی که در رأی بعدی مورد استناد قرار می‌گیرد.</main></body></html>",
                                  "https://ara.jri.ac.ir/Judge/Text/890"))
        citing=save(parse_decision("<html><body><main>رأی لاحق که رأی پیشین را در استدلال خود اعمال می‌کند.</main></body></html>",
                                   "https://ara.jri.ac.ir/Judge/Text/891"))
        result=record_decision_relationship(
            citing,cited,"applied","عبارت صریح رأی درباره اعمال رأی سابق",
            "مبنای قانونی استناد","بررسی متن کامل هر دو رأی")
        self.assertEqual(result["status"],"relationship_recorded")
        listed=list_decision_relationships(cited,"cited")
        self.assertEqual(listed["count"],1)
        self.assertEqual(listed["relationships"][0]["citing_decision_id"],citing)
        self.assertTrue(listed["relationships"][0]["current_for_both_sources"])

    def test_verified_decision_relationship_requires_both_authentic_sources(self):
        from app.db import connect
        from app.ingest import parse_decision, save
        from app.decision_relationships import record_decision_relationship
        cited=save(parse_decision("<html><body><main>رأی مستند الف برای آزمون رابطه.</main></body></html>",
                                  "https://ara.jri.ac.ir/Judge/Text/892"))
        citing=save(parse_decision("<html><body><main>رأی مستند ب برای آزمون رابطه.</main></body></html>",
                                   "https://ara.jri.ac.ir/Judge/Text/893"))
        args=(citing,cited,"followed","نقل و پیروی صریح","مبنای قانونی","بررسی مستند")
        blocked=record_decision_relationship(*args,assessment_status="verified",
                                             official_source_url="https://example.gov/decision")
        self.assertEqual(blocked["status"],"both_decisions_must_be_authenticity_verified")
        db=connect()
        db.execute("UPDATE decisions SET authenticity_status='verified' WHERE id IN (?,?)",(citing,cited))
        db.commit(); db.close()
        accepted=record_decision_relationship(*args,assessment_status="verified",
                                              official_source_url="https://example.gov/decision")
        self.assertEqual(accepted["status"],"relationship_recorded")

    def test_decision_relationship_becomes_stale_if_either_source_changes(self):
        from app.ingest import parse_decision, save
        from app.decision_relationships import record_decision_relationship, list_decision_relationships
        cited_url="https://ara.jri.ac.ir/Judge/Text/894"
        citing_url="https://ara.jri.ac.ir/Judge/Text/895"
        cited=save(parse_decision("<html><body><main>متن رأی مستند برای رابطه.</main></body></html>",cited_url))
        citing=save(parse_decision("<html><body><main>متن رأی لاحق برای رابطه مستند.</main></body></html>",citing_url))
        record_decision_relationship(citing,cited,"distinguished","تمایز موضوعی اعلام‌شده",
                                     "مبنای قانونی","بررسی رأی لاحق")
        save(parse_decision("<html><body><main>متن اصلاح‌شده رأی مستند که fingerprint آن تغییر می‌کند.</main></body></html>",cited_url))
        listed=list_decision_relationships(citing)
        self.assertFalse(listed["relationships"][0]["current_for_both_sources"])

    def test_decision_relationship_rejects_self_reference_and_missing_excerpt(self):
        from app.ingest import parse_decision, save
        from app.decision_relationships import record_decision_relationship
        decision_id=save(parse_decision("<html><body><main>رأی نمونه برای کنترل رابطه.</main></body></html>",
                                        "https://ara.jri.ac.ir/Judge/Text/896"))
        self.assertEqual(record_decision_relationship(decision_id,decision_id,"applied","نقل","مبنا","بررسی")["status"],
                         "self_reference_not_allowed")
        other_id=save(parse_decision("<html><body><main>رأی دوم برای آزمون فقدان گزیده متن.</main></body></html>",
                                         "https://ara.jri.ac.ir/Judge/Text/897"))
        self.assertEqual(record_decision_relationship(decision_id,other_id,"applied","","مبنا","بررسی")["status"],
                         "excerpt_legal_basis_and_review_basis_required")


    def test_case_dossier_links_facts_to_supporting_and_contradicting_evidence(self):
        from app.case_dossier import (create_case,add_case_fact,add_case_evidence,
            link_fact_evidence,get_case_dossier)
        case=create_case("پرونده نمونه","حقوقی","بدوی","اثبات مالکیت")
        cid=case["case_id"]
        fact=add_case_fact(cid,"خوانده در تاریخ معین ملک را تحویل گرفته است.",
                           "disputed","party_assertion","۱۴۰۲/۰۲/۱۰")
        self.assertEqual(fact["event_date"],"2023-04-30")
        evidence=add_case_evidence(cid,"document","صورتجلسه تحویل","سند پیوست ۱","verified")
        link=link_fact_evidence(fact["fact_id"],evidence["evidence_id"],"supports","امضای خوانده ذیل صورتجلسه")
        self.assertEqual(link["status"],"link_recorded")
        dossier=get_case_dossier(cid)
        self.assertEqual(dossier["facts"][0]["fact_status"],"disputed")
        self.assertEqual(dossier["facts"][0]["evidence"][0]["relation"],"supports")
        self.assertEqual(dossier["evidence"][0]["authenticity_status"],"verified")

    def test_case_dossier_keeps_party_assertion_distinct_from_established_fact(self):
        from app.case_dossier import create_case,add_case_fact,get_case_dossier
        cid=create_case("پرونده ادعا","مدنی")["case_id"]
        add_case_fact(cid,"خواهان مدعی پرداخت ثمن است.","alleged","party_assertion")
        dossier=get_case_dossier(cid)
        self.assertEqual(dossier["facts"][0]["fact_status"],"alleged")
        self.assertEqual(dossier["facts"][0]["source_type"],"party_assertion")
        self.assertIn("به معنی امر اثبات‌شده نیست",dossier["notice"])

    def test_case_evidence_cannot_be_linked_across_different_cases(self):
        from app.case_dossier import create_case,add_case_fact,add_case_evidence,link_fact_evidence
        first=create_case("پرونده اول")["case_id"]
        second=create_case("پرونده دوم")["case_id"]
        fact=add_case_fact(first,"واقعه اول")
        evidence=add_case_evidence(second,"document","سند پرونده دوم")
        result=link_fact_evidence(fact["fact_id"],evidence["evidence_id"],"supports")
        self.assertEqual(result["status"],"cross_case_link_not_allowed")

    def test_case_issue_and_burden_assessment_require_legal_basis_and_review_basis(self):
        from app.case_dossier import create_case,add_case_issue,record_burden_assessment,get_case_dossier
        cid=create_case("پرونده بار اثبات")["case_id"]
        rejected=add_case_issue(cid,"مالکیت","آیا مالکیت منتقل شده؟","verified","")
        self.assertEqual(rejected["status"],"verified_rule_requires_legal_basis")
        issue=add_case_issue(cid,"مالکیت","آیا مالکیت منتقل شده؟","candidate","مواد قانونی نیازمند احراز")
        self.assertEqual(issue["status"],"issue_recorded")
        missing=record_burden_assessment(cid,"خواهان","اثبات پرداخت ثمن","مبنای قانونی",
                                         issue["issue_id"],"فقدان رسید","reviewed","")
        self.assertEqual(missing["status"],"review_basis_required")
        saved=record_burden_assessment(cid,"خواهان","اثبات پرداخت ثمن","مبنای قانونی",
                                       issue["issue_id"],"فقدان رسید","provisional")
        self.assertEqual(saved["status"],"burden_assessment_recorded")
        self.assertEqual(len(get_case_dossier(cid)["burden_assessments"]),1)

    def test_case_event_date_requires_explicit_valid_calendar(self):
        from app.case_dossier import create_case,add_case_fact
        cid=create_case("پرونده تاریخ")["case_id"]
        bad=add_case_fact(cid,"واقعه","alleged","party_assertion","۱۴۰۲/۱۳/۴۰")
        self.assertEqual(bad["status"],"invalid_event_date")
        good=add_case_fact(cid,"واقعه","alleged","party_assertion","2024-01-15","gregorian")
        self.assertEqual(good["event_date"],"2024-01-15")

    def test_case_burden_assessment_rejects_cross_case_issue(self):
        from app.case_dossier import create_case,add_case_issue,record_burden_assessment
        a=create_case("پرونده الف")["case_id"]
        b=create_case("پرونده ب")["case_id"]
        issue=add_case_issue(a,"ایراد","سؤال حقوقی")["issue_id"]
        result=record_burden_assessment(b,"خوانده","اثبات دفاع","مبنای قانونی",issue)
        self.assertEqual(result["status"],"cross_case_issue_not_allowed")


    def test_issue_element_maps_supporting_and_contradicting_facts_without_deciding_sufficiency(self):
        from app.case_dossier import (create_case,add_case_issue,add_case_fact,
            add_case_evidence,link_fact_evidence,add_issue_element,link_fact_to_element,
            assess_issue_elements)
        cid=create_case("پرونده ارکان")["case_id"]
        issue=add_case_issue(cid,"مطالبه ثمن","آیا ارکان استحقاق ثمن فراهم است؟","candidate","مبنای قانونی نیازمند تطبیق")
        f1=add_case_fact(cid,"خوانده دریافت کالا را تأیید کرده است.","admitted","admission")
        f2=add_case_fact(cid,"خوانده مدعی فسخ پیش از تحویل است.","disputed","party_assertion")
        ev=add_case_evidence(cid,"document","رسید تحویل")
        link_fact_evidence(f1["fact_id"],ev["evidence_id"],"supports","رسید مؤید تحویل است")
        element=add_issue_element(issue["issue_id"],"تحویل موضوع قرارداد","constituent","مبنای قانونی")
        link_fact_to_element(element["element_id"],f1["fact_id"],"supports","اقرار به دریافت")
        link_fact_to_element(element["element_id"],f2["fact_id"],"contradicts","ادعای دفاعی")
        result=assess_issue_elements(issue["issue_id"])
        item=result["elements"][0]
        self.assertEqual(item["supporting_fact_count"],1)
        self.assertEqual(item["contradicting_fact_count"],1)
        self.assertEqual(item["admitted_or_established_support_count"],1)
        self.assertIn("کفایت دلیل",item["evidentiary_warning"])
        self.assertIn("به معنی اثبات قضایی عنصر نیست",result["notice"])

    def test_issue_element_review_requires_basis_and_rejects_unfounded_verified_state(self):
        from app.case_dossier import create_case,add_case_issue,add_issue_element
        cid=create_case("پرونده بازبینی رکن")["case_id"]
        issue=add_case_issue(cid,"دفاع","آیا دفاع وارد است؟")
        missing=add_issue_element(issue["issue_id"],"وجود شرط قراردادی",
                                  assessment_status="reviewed_met",legal_basis="مبنای قانونی")
        self.assertEqual(missing["status"],"review_basis_required")
        no_law=add_issue_element(issue["issue_id"],"وجود شرط قراردادی",
                                 assessment_status="provisionally_met")
        self.assertEqual(no_law["status"],"element_assessment_requires_legal_basis")

    def test_issue_element_cannot_link_fact_from_another_case(self):
        from app.case_dossier import create_case,add_case_issue,add_case_fact,add_issue_element,link_fact_to_element
        first=create_case("پرونده نخست")["case_id"]
        second=create_case("پرونده دوم")["case_id"]
        issue=add_case_issue(first,"خواسته","پرسش حقوقی")
        element=add_issue_element(issue["issue_id"],"رکن")
        fact=add_case_fact(second,"واقعه پرونده دیگر")
        result=link_fact_to_element(element["element_id"],fact["fact_id"],"supports")
        self.assertEqual(result["status"],"cross_case_element_link_not_allowed")

    def test_issue_element_assessment_flags_unmapped_elements(self):
        from app.case_dossier import create_case,add_case_issue,add_issue_element,assess_issue_elements
        cid=create_case("پرونده رکن مفقود")["case_id"]
        issue=add_case_issue(cid,"خواسته","سؤال")
        add_issue_element(issue["issue_id"],"رکن نخست")
        add_issue_element(issue["issue_id"],"رکن دوم")
        result=assess_issue_elements(issue["issue_id"])
        self.assertEqual(result["element_count"],2)
        self.assertEqual(result["unmapped_element_count"],2)


    def test_evidence_conflict_analysis_finds_explicit_support_and_contradiction_pair(self):
        from app.case_dossier import (create_case,add_case_fact,add_case_evidence,
            link_fact_evidence,assess_case_evidence_conflicts)
        cid=create_case("پرونده تعارض ادله")["case_id"]
        fact=add_case_fact(cid,"تحویل مبیع در تاریخ معین انجام شده است.","disputed")
        supporting=add_case_evidence(cid,"document","صورتجلسه تحویل","پیوست ۱","verified")
        contradicting=add_case_evidence(cid,"document","گزارش عدم تحویل","پیوست ۲","unverified")
        link_fact_evidence(fact["fact_id"],supporting["evidence_id"],"supports")
        link_fact_evidence(fact["fact_id"],contradicting["evidence_id"],"contradicts")
        result=assess_case_evidence_conflicts(cid)
        self.assertEqual(result["conflict_pair_count"],1)
        pair=result["pairs"][0]
        self.assertEqual(pair["review_status"],"pending_review")
        self.assertEqual(pair["supporting_authenticity"],"verified")
        self.assertEqual(pair["contradicting_authenticity"],"unverified")
        self.assertIn("درباره صدق واقعه",pair["warning"])

    def test_evidence_conflict_review_requires_reasoning_and_review_basis(self):
        from app.case_dossier import (create_case,add_case_fact,add_case_evidence,
            link_fact_evidence,review_case_evidence_conflict)
        cid=create_case("پرونده بازبینی تعارض")["case_id"]
        fact=add_case_fact(cid,"پرداخت انجام شده است.")
        a=add_case_evidence(cid,"receipt","رسید پرداخت")
        b=add_case_evidence(cid,"bank_record","گردش حساب")
        link_fact_evidence(fact["fact_id"],a["evidence_id"],"supports")
        link_fact_evidence(fact["fact_id"],b["evidence_id"],"contradicts")
        missing=review_case_evidence_conflict(cid,fact["fact_id"],a["evidence_id"],b["evidence_id"],
                                              "reconciled","استدلال","","")
        self.assertEqual(missing["status"],"reasoning_and_review_basis_required")
        saved=review_case_evidence_conflict(cid,fact["fact_id"],a["evidence_id"],b["evidence_id"],
                                            "reconciled","تفاوت تاریخ ثبت و تاریخ پرداخت بررسی شد.",
                                            "مقایسه اصل اسناد و گردش حساب","مبنای کارشناسی و سند بانکی")
        self.assertEqual(saved["status"],"conflict_review_recorded")

    def test_evidence_conflict_analysis_reflects_human_review_and_rejects_unlinked_pair(self):
        from app.case_dossier import (create_case,add_case_fact,add_case_evidence,
            link_fact_evidence,review_case_evidence_conflict,assess_case_evidence_conflicts)
        cid=create_case("پرونده نتیجه بازبینی")["case_id"]
        fact=add_case_fact(cid,"ابلاغ انجام شده است.")
        a=add_case_evidence(cid,"official_record","گزارش ابلاغ")
        b=add_case_evidence(cid,"document","اظهارنامه مخاطب")
        link_fact_evidence(fact["fact_id"],a["evidence_id"],"supports")
        link_fact_evidence(fact["fact_id"],b["evidence_id"],"contradicts")
        review_case_evidence_conflict(cid,fact["fact_id"],a["evidence_id"],b["evidence_id"],
                                      "inconclusive","داده کافی برای جمع‌بندی وجود ندارد.",
                                      "بررسی اصل ابلاغیه","مبنای بررسی")
        result=assess_case_evidence_conflicts(cid)
        self.assertEqual(result["pairs"][0]["review_status"],"reviewed")
        self.assertEqual(result["pairs"][0]["review"]["outcome"],"inconclusive")
        other=add_case_evidence(cid,"document","سند بدون رابطه")
        rejected=review_case_evidence_conflict(cid,fact["fact_id"],a["evidence_id"],other["evidence_id"],
                                               "apparent_conflict","استدلال","بررسی")
        self.assertEqual(rejected["status"],"evidence_pair_not_recorded_as_support_and_contradiction")


    def test_two_sided_argument_map_links_claimant_and_respondent_to_case_material(self):
        from app.case_dossier import (create_case,add_case_issue,add_case_fact,
            add_case_evidence,add_issue_element,add_case_argument,link_case_argument,get_case_argument_map)
        cid=create_case("پرونده استدلال دوطرفه")["case_id"]
        issue=add_case_issue(cid,"اعتبار قرارداد","آیا قرارداد معتبر است؟")
        fact=add_case_fact(cid,"امضای قرارداد از سوی خوانده احراز نشده است.","disputed")
        evidence=add_case_evidence(cid,"expert_opinion","نظریه کارشناسی خط")
        element=add_issue_element(issue["issue_id"],"انتساب امضا","constituent","مبنای قانونی")
        claim=add_case_argument(issue["issue_id"],"claimant","legal","قرارداد به امضای خوانده رسیده است.")
        defense=add_case_argument(issue["issue_id"],"respondent","evidentiary","امضا منتسب به خوانده نیست.")
        self.assertEqual(claim["status"],"argument_recorded")
        self.assertEqual(link_case_argument(claim["argument_id"],"supports",fact_id=fact["fact_id"])["status"],"argument_link_recorded")
        self.assertEqual(link_case_argument(defense["argument_id"],"undermines",element_id=element["element_id"])["status"],"argument_link_recorded")
        self.assertEqual(link_case_argument(defense["argument_id"],"supports",evidence_id=evidence["evidence_id"])["status"],"argument_link_recorded")
        result=get_case_argument_map(issue["issue_id"])
        self.assertEqual(result["argument_count"],2)
        self.assertEqual(len(result["by_side"]["claimant"]),1)
        self.assertEqual(len(result["by_side"]["respondent"]),1)
        self.assertEqual(result["unreviewed_argument_count"],2)
        self.assertIn("تعیین نتیجه دعوا",result["notice"])

    def test_argument_link_requires_exactly_one_target_and_same_case(self):
        from app.case_dossier import (create_case,add_case_issue,add_case_fact,add_case_argument,
            link_case_argument)
        first=create_case("پرونده اول")["case_id"]
        second=create_case("پرونده دوم")["case_id"]
        issue=add_case_issue(first,"خواسته","سؤال")
        arg=add_case_argument(issue["issue_id"],"claimant","factual","واقعه ادعایی")
        other_fact=add_case_fact(second,"واقعه پرونده دیگر")
        self.assertEqual(link_case_argument(arg["argument_id"],"supports")["status"],
                         "exactly_one_argument_link_target_required")
        self.assertEqual(link_case_argument(arg["argument_id"],"supports",fact_id=other_fact["fact_id"])["status"],
                         "cross_case_argument_link_not_allowed")

    def test_adversarial_argument_review_requires_challenge_and_basis_and_is_auditable(self):
        from app.case_dossier import (create_case,add_case_issue,add_case_argument,
            review_case_argument,get_case_argument_map)
        cid=create_case("پرونده بازبینی خصمانه")["case_id"]
        issue=add_case_issue(cid,"مرور زمان","آیا ایراد وارد است؟")
        arg=add_case_argument(issue["issue_id"],"respondent","procedural","دعوا مشمول مرور زمان است.")
        missing=review_case_argument(arg["argument_id"],"adversarial","blocker","",
                                     "unresolved","")
        self.assertEqual(missing["status"],"challenge_and_review_basis_required")
        saved=review_case_argument(arg["argument_id"],"adversarial","material",
                                   "مبدأ محاسبه مهلت و مقررات حاکم احراز نشده است.",
                                   "unresolved","بررسی تاریخ ابلاغ و متن قانون حاکم")
        self.assertEqual(saved["status"],"argument_review_recorded")
        result=get_case_argument_map(issue["issue_id"])
        self.assertEqual(result["arguments"][0]["latest_review"]["review_type"],"adversarial")
        self.assertEqual(result["arguments"][0]["latest_review"]["severity"],"material")

    def test_supported_argument_requires_reasoning_and_legal_basis(self):
        from app.case_dossier import create_case,add_case_issue,add_case_argument
        cid=create_case("پرونده استدلال مستند")["case_id"]
        issue=add_case_issue(cid,"مسئله","پرسش")
        result=add_case_argument(issue["issue_id"],"claimant","legal","استدلال قطعی",
                                 status="supported")
        self.assertEqual(result["status"],"supported_argument_requires_reasoning_and_basis")


    def test_analysis_report_items_require_status_and_source_references(self):
        from app.case_dossier import create_case,create_case_analysis_report
        cid=create_case("پرونده برچسب‌گذاری گزارش")["case_id"]
        payload={key:[] for key in ("facts","issues","governing_rules","evidence","burdens",
            "arguments","counterarguments","unresolved_issues","strategic_options","risks","missing_evidence")}
        payload["facts"]=[{"proposition":"واقعه ادعایی"}]
        missing_status=create_case_analysis_report(cid,payload)
        self.assertEqual(missing_status["status"],"report_item_status_required")
        payload["facts"]=[{"proposition":"واقعه ادعایی","status":"candidate"}]
        missing_refs=create_case_analysis_report(cid,payload)
        self.assertEqual(missing_refs["status"],"report_item_source_refs_required")
        payload["facts"]=[{"proposition":"واقعه ادعایی","status":"candidate","source_refs":[]}]
        empty_refs=create_case_analysis_report(cid,payload)
        self.assertEqual(empty_refs["status"],"report_item_source_refs_required")
        payload["facts"]=[{"proposition":"واقعه ادعایی","status":"candidate","source_refs":["سند شماره ۱"]}]
        saved=create_case_analysis_report(cid,payload)
        self.assertEqual(saved["status"],"analysis_report_created")


    def test_strategy_quality_audit_flags_structural_and_evidentiary_gaps_without_deciding_merits(self):
        from app.case_dossier import (create_case,add_case_fact,add_case_issue,add_case_argument,
            create_case_analysis_report,audit_case_analysis_report,get_case_analysis_report)
        cid=create_case("پرونده ممیزی کیفیت راهبرد")["case_id"]
        add_case_fact(cid,"خواهان مدعی پرداخت وجه است.","alleged")
        issue=add_case_issue(cid,"استحقاق مطالبه وجه","آیا پرداخت اثبات شده است؟","unresolved")
        add_case_argument(issue["issue_id"],"claimant","factual","وجه پرداخت شده است.")
        payload={key:[] for key in ("facts","issues","governing_rules","evidence","burdens",
            "arguments","counterarguments","unresolved_issues","strategic_options","risks","missing_evidence")}
        payload["facts"]=[{"proposition":"پرداخت وجه ادعا شده است.","status":"candidate","source_refs":["دادخواست"]}]
        created=create_case_analysis_report(cid,payload)
        result=audit_case_analysis_report(created["report_id"])
        self.assertEqual(result["status"],"audit_completed")
        self.assertEqual(result["gate"],"blocked")
        codes={x["code"] for x in result["findings"]}
        self.assertIn("governing_rule_not_verified",codes)
        self.assertIn("fact_without_linked_evidence",codes)
        self.assertIn("two_sided_argument_gap",codes)
        self.assertIn("argument_not_reviewed",codes)
        self.assertIn("argument_without_case_link",codes)
        self.assertNotIn("merits_conclusion",codes)
        self.assertEqual(get_case_analysis_report(created["report_id"])["report"]["status"],"draft")

    def test_strategy_quality_audit_refuses_stale_report(self):
        from app.case_dossier import (create_case,create_case_analysis_report,add_case_fact,
            audit_case_analysis_report)
        cid=create_case("پرونده ممیزی stale")["case_id"]
        payload={key:[] for key in ("facts","issues","governing_rules","evidence","burdens",
            "arguments","counterarguments","unresolved_issues","strategic_options","risks","missing_evidence")}
        created=create_case_analysis_report(cid,payload)
        add_case_fact(cid,"تغییر پس از گزارش")
        result=audit_case_analysis_report(created["report_id"])
        self.assertEqual(result["status"],"stale_report")


    def test_case_analysis_rest_endpoints_create_fetch_audit_and_review_report(self):
        from fastapi.testclient import TestClient
        from app.main import app,require_ingest_key
        app.dependency_overrides[require_ingest_key]=lambda: None
        payload={key:[] for key in ("facts","issues","governing_rules","evidence","burdens",
            "arguments","counterarguments","unresolved_issues","strategic_options","risks","missing_evidence")}
        try:
            with TestClient(app) as client:
                created_case=client.post("/cases",json={"title":"پرونده API تحلیل"})
                self.assertEqual(created_case.status_code,200)
                cid=created_case.json()["case_id"]
                context=client.get(f"/cases/{cid}/analysis-context")
                self.assertEqual(context.status_code,200)
                created=client.post(f"/cases/{cid}/analysis-reports",json={"report_payload":payload})
                self.assertEqual(created.status_code,200)
                rid=created.json()["report_id"]
                fetched=client.get(f"/cases/analysis-reports/{rid}")
                self.assertEqual(fetched.status_code,200)
                audit=client.get(f"/cases/analysis-reports/{rid}/quality-audit")
                self.assertEqual(audit.status_code,200)
                reviewed=client.post(f"/cases/analysis-reports/{rid}/review",
                                     json={"status":"reviewed","review_basis":"بازبینی آزمایشی"})
                self.assertEqual(reviewed.status_code,200)
        finally:
            app.dependency_overrides.clear()


    def test_strategy_quality_audit_flags_unreviewed_evidence_conflict(self):
        from app.case_dossier import (create_case,add_case_fact,add_case_issue,add_case_evidence,
            link_fact_evidence,create_case_analysis_report,audit_case_analysis_report)
        cid=create_case("پرونده تعارض ادله در ممیزی")["case_id"]
        fact=add_case_fact(cid,"واقعه مورد اختلاف","disputed")
        issue=add_case_issue(cid,"اثبات واقعه","آیا واقعه ثابت است؟")
        first=add_case_evidence(cid,"official_record","گزارش رسمی","سند الف")
        second=add_case_evidence(cid,"document","سند معارض","سند ب")
        link_fact_evidence(fact["fact_id"],first["evidence_id"],"supports")
        link_fact_evidence(fact["fact_id"],second["evidence_id"],"contradicts")
        payload={key:[] for key in ("facts","issues","governing_rules","evidence","burdens",
            "arguments","counterarguments","unresolved_issues","strategic_options","risks","missing_evidence")}
        created=create_case_analysis_report(cid,payload)
        result=audit_case_analysis_report(created["report_id"])
        self.assertIn("evidence_conflict_not_reviewed",{x["code"] for x in result["findings"]})


    def test_issue_authority_link_requires_exact_target_and_provenance(self):
        from app.case_dossier import create_case,add_case_issue
        from app.case_authorities import link_issue_authority
        cid=create_case("پرونده پیوند منبع")[ "case_id" ]
        issue=add_case_issue(cid,"مسئله","پرسش")
        self.assertEqual(link_issue_authority(issue["issue_id"],"provision","direct","ارتباط","مبنا",
                         provision_id=1)["status"],"valid_as_of_date_required")
        self.assertEqual(link_issue_authority(issue["issue_id"],"decision","direct","ارتباط","مبنا",
                         provision_id=1,decision_id=1)["status"],"exactly_one_matching_authority_required")
        self.assertEqual(link_issue_authority(issue["issue_id"],"decision","direct","ارتباط","مبنا",
                         "reviewed",decision_id=1)["status"],"review_basis_required")

    def test_issue_authority_decision_review_requires_verified_source_and_stale_detection(self):
        from app.db import connect
        from app.case_dossier import create_case,add_case_issue
        from app.case_authorities import link_issue_authority,list_issue_authorities
        from app.ingest import parse_decision,save
        cid=create_case("پرونده رأی مرتبط")[ "case_id" ]
        issue=add_case_issue(cid,"مسئله","پرسش")
        html="<html><body><main>متن رأی نمونه با محتوای کافی برای آزمون پیوند و اثر انگشت.</main></body></html>"
        decision_id=save(parse_decision(html,"https://ara.jri.ac.ir/Judge/Text/9001"))
        candidate=link_issue_authority(issue["issue_id"],"decision","analogous","شباهت موضوعی","مبنای بررسی",
                                       decision_id=decision_id)
        self.assertEqual(candidate["status"],"issue_authority_linked")
        self.assertEqual(candidate["source_status"],"unverified")
        self.assertEqual(list_issue_authorities(issue["issue_id"])["items"][0]["effective_status"],"candidate")
        changed=parse_decision("<html><body><main>متن جدید و تغییر یافته رأی برای آزمون اثر انگشت.</main></body></html>",
                               "https://ara.jri.ac.ir/Judge/Text/9001")
        save(changed)
        self.assertEqual(list_issue_authorities(issue["issue_id"])["items"][0]["effective_status"],"stale")

    def test_issue_authority_cannot_mark_decision_reviewed_without_verified_authority(self):
        from app.case_dossier import create_case,add_case_issue
        from app.case_authorities import link_issue_authority
        from app.ingest import parse_decision,save
        cid=create_case("پرونده عدم احراز رأی")[ "case_id" ]
        issue=add_case_issue(cid,"مسئله","پرسش")
        decision_id=save(parse_decision("<html><body><main>متن رأی آزمایشی با محتوای کافی.</main></body></html>",
                                        "https://ara.jri.ac.ir/Judge/Text/9002"))
        result=link_issue_authority(issue["issue_id"],"decision","direct","ارتباط","مبنای حقوقی",
                                    "reviewed",decision_id=decision_id,review_basis="آزمون احراز اصالت و اثر")
        self.assertEqual(result["status"],"decision_authenticity_or_effect_not_verified")

    def test_issue_authority_rest_api_round_trip(self):
        from fastapi.testclient import TestClient
        from app.main import app,require_ingest_key
        from app.case_dossier import create_case,add_case_issue
        app.dependency_overrides[require_ingest_key]=lambda: None
        try:
            cid=create_case("پرونده API پیوند")[ "case_id" ]
            issue=add_case_issue(cid,"مسئله","پرسش")
            with TestClient(app) as client:
                body={"authority_kind":"decision","relation":"direct","relevance_basis":"ارتباط",
                      "legal_basis":"مبنای بررسی","decision_id":99999}
                response=client.post(f"/cases/issues/{issue['issue_id']}/authorities",json=body)
                self.assertEqual(response.status_code,404)
                listed=client.get(f"/cases/issues/{issue['issue_id']}/authorities")
                self.assertEqual(listed.status_code,200)
                self.assertEqual(listed.json()["count"],0)
        finally:
            app.dependency_overrides.clear()


    def test_precedent_landscape_separates_later_treatment_and_provisional_status(self):
        from app.case_dossier import create_case,add_case_issue
        from app.case_authorities import link_issue_authority
        from app.decision_relationships import record_decision_relationship
        from app.precedent_landscape import assess_issue_precedent_landscape
        from app.ingest import parse_decision,save
        cid=create_case("پرونده نقشه رویه")[ "case_id" ]
        issue=add_case_issue(cid,"مسئله حقوقی","آیا رأی سابق قابل استناد است؟")
        first=save(parse_decision("<html><body><main>رأی سابق با متن کافی برای ساخت رکورد و آزمون رابطه.</main></body></html>",
                                  "https://ara.jri.ac.ir/Judge/Text/9101"))
        later=save(parse_decision("<html><body><main>رأی لاحق با متن کافی برای ساخت رکورد و آزمون رابطه.</main></body></html>",
                                  "https://ara.jri.ac.ir/Judge/Text/9102"))
        linked=link_issue_authority(issue["issue_id"],"decision","analogous","ارتباط موضوعی","مبنای بررسی",
                                    decision_id=first)
        self.assertEqual(linked["status"],"issue_authority_linked")
        rel=record_decision_relationship(later,first,"followed","گزیده متن رأی لاحق",
                                         "مبنای بررسی رابطه","بازبینی آزمایشی","provisional")
        self.assertEqual(rel["status"],"relationship_recorded")
        result=assess_issue_precedent_landscape(issue["issue_id"])
        self.assertEqual(result["candidate_count"],1)
        candidate=result["candidates"][0]
        self.assertEqual(candidate["relationships"][0]["signal"],"later_application_or_following")
        self.assertEqual(candidate["relationships"][0]["assessment_status"],"provisional")
        self.assertEqual(candidate["verified_relationship_count"],0)
        self.assertIn("نه تعیین اعتبار نهایی رأی",result["notice"])

    def test_precedent_landscape_marks_candidate_stale_after_decision_text_changes(self):
        from app.case_dossier import create_case,add_case_issue
        from app.case_authorities import link_issue_authority
        from app.precedent_landscape import assess_issue_precedent_landscape
        from app.ingest import parse_decision,save
        cid=create_case("پرونده رویه کهنه")[ "case_id" ]
        issue=add_case_issue(cid,"مسئله","پرسش")
        decision=save(parse_decision("<html><body><main>متن اولیه رأی با محتوای کافی برای آزمون.</main></body></html>",
                                     "https://ara.jri.ac.ir/Judge/Text/9201"))
        link_issue_authority(issue["issue_id"],"decision","direct","ارتباط","مبنای بررسی",decision_id=decision)
        changed=parse_decision("<html><body><main>متن اصلاح‌شده رأی که اثرانگشت آن متفاوت است.</main></body></html>",
                                "https://ara.jri.ac.ir/Judge/Text/9201")
        save(changed)
        result=assess_issue_precedent_landscape(issue["issue_id"])
        self.assertEqual(result["candidates"][0]["effective_link_status"],"stale")



    def test_argument_precedent_requires_issue_link_and_comparability_review(self):
        from app.case_dossier import create_case,add_case_issue,add_case_argument
        from app.ingest import parse_decision,save
        from app.argument_precedents import assess_argument_precedent,list_argument_precedents
        cid=create_case("پرونده قیاس رأی")[ "case_id" ]
        issue=add_case_issue(cid,"مسئله اصلی","آیا سبب و مبنای دو دعوا یکی است؟")
        arg=add_case_argument(issue["issue_id"],"claimant","legal","رأی مؤید است")
        decision=save(parse_decision("<html><body><main>رأی آزمایشی برای بررسی قیاس حقوقی و عناصر آن.</main></body></html>",
                                     "https://ara.jri.ac.ir/Judge/Text/9301"))
        missing=assess_argument_precedent(arg["argument_id"],decision,"supports")
        self.assertEqual(missing["status"],"decision_not_linked_to_argument_issue")
        from app.case_authorities import link_issue_authority
        link_issue_authority(issue["issue_id"],"decision","analogous","ارتباط اولیه","مبنای بررسی",
                             decision_id=decision)
        fields={key:"بررسی مستند "+key for key in ("subject_comparison","cause_comparison",
            "legal_issue_comparison","rule_comparison","issuing_body_comparison","temporal_comparison",
            "material_distinctions","holding_summary","application_analysis")}
        incomplete=assess_argument_precedent(arg["argument_id"],decision,"supports",
                                             assessment_status="reviewed",review_basis="بازبینی",**fields)
        self.assertEqual(incomplete["status"],"decision_authenticity_not_verified")
        candidate=assess_argument_precedent(arg["argument_id"],decision,"supports",
                                            subject_comparison="موضوع مشابه")
        self.assertEqual(candidate["status"],"argument_precedent_assessed")
        self.assertEqual(list_argument_precedents(arg["argument_id"])["count"],1)

    def test_argument_precedent_review_requires_complete_matrix_and_verified_current_authority(self):
        from app.case_dossier import create_case,add_case_issue,add_case_argument
        from app.ingest import parse_decision,save
        from app.argument_precedents import assess_argument_precedent,list_argument_precedents
        from app.case_authorities import link_issue_authority
        from app.decision_authority import record_decision_authority_review
        cid=create_case("پرونده قیاس احرازشده")[ "case_id" ]
        issue=add_case_issue(cid,"مسئله","پرسش")
        arg=add_case_argument(issue["issue_id"],"respondent","legal","رأی قابل تمایز است")
        decision=save(parse_decision("<html><body><main>متن رأی کافی برای آزمون اصالت و اثر.</main></body></html>",
                                     "https://ara.jri.ac.ir/Judge/Text/9302"))
        link_issue_authority(issue["issue_id"],"decision","direct","ارتباط","مبنای حقوقی",decision_id=decision)
        incomplete=assess_argument_precedent(arg["argument_id"],decision,"distinguishes",
                                             assessment_status="reviewed",review_basis="مبنا")
        self.assertEqual(incomplete["status"],"comparability_matrix_incomplete")
        fields={key:"بررسی مستند "+key for key in ("subject_comparison","cause_comparison",
            "legal_issue_comparison","rule_comparison","issuing_body_comparison","temporal_comparison",
            "material_distinctions","holding_summary","application_analysis")}
        denied=assess_argument_precedent(arg["argument_id"],decision,"distinguishes",
                                         assessment_status="reviewed",review_basis="مبنا",**fields)
        self.assertEqual(denied["status"],"decision_authenticity_not_verified")
        from app.db import connect
        c=connect()
        c.execute("UPDATE decisions SET authenticity_status='verified' WHERE id=?",(decision,))
        c.commit(); c.close()
        record_decision_authority_review(decision,"ordinary_branch","persuasive","persuasive_only",
                                         "مبنای اثر","بررسی منبع","verified",
                                         "https://ara.jri.ac.ir/Judge/Text/9302")
        approved=assess_argument_precedent(arg["argument_id"],decision,"distinguishes",
                                           assessment_status="reviewed",review_basis="بازبینی کامل",**fields)
        self.assertEqual(approved["status"],"argument_precedent_assessed")
        c=connect()
        c.execute("UPDATE decisions SET authenticity_status='unverified' WHERE id=?",(decision,))
        c.commit(); c.close()
        authenticity_changed=list_argument_precedents(arg["argument_id"])
        self.assertEqual(authenticity_changed["items"][0]["effective_status"],"re_review_required")
        c=connect()
        c.execute("UPDATE decisions SET authenticity_status='verified' WHERE id=?",(decision,))
        c.commit(); c.close()
        from app.ingest import parse_decision as parse_again
        save(parse_again("<html><body><main>متن تازه و متفاوت رأی برای تشخیص کهنگی.</main></body></html>",
                         "https://ara.jri.ac.ir/Judge/Text/9302"))
        listed=list_argument_precedents(arg["argument_id"])
        self.assertEqual(listed["items"][0]["effective_status"],"stale")


    def test_integrated_strategy_packet_includes_authorities_precedents_and_invalidates_stale_reports(self):
        from app.case_dossier import (create_case,add_case_issue,add_case_argument,
            build_case_strategy_packet,create_case_analysis_report,get_case_analysis_report)
        from app.case_authorities import link_issue_authority
        from app.argument_precedents import assess_argument_precedent
        from app.ingest import parse_decision,save
        cid=create_case("پرونده بسته یکپارچه").get("case_id")
        issue=add_case_issue(cid,"مسئله اصلی","آیا رأی سابق قابل اعمال است؟")
        argument=add_case_argument(issue["issue_id"],"claimant","legal","رأی مؤید موضع خواهان است")
        decision=save(parse_decision("<html><body><main>متن رأی برای آزمون بسته یکپارچه و تغییر منبع.</main></body></html>",
                                     "https://ara.jri.ac.ir/Judge/Text/9401"))
        linked=link_issue_authority(issue["issue_id"],"decision","analogous","ارتباط موضوعی","مبنای بررسی",
                                    decision_id=decision)
        self.assertEqual(linked["status"],"issue_authority_linked")
        compared=assess_argument_precedent(argument["argument_id"],decision,"supports",
                                           subject_comparison="موضوع مشابه")
        self.assertEqual(compared["status"],"argument_precedent_assessed")
        packet=build_case_strategy_packet(cid)
        self.assertEqual(packet["status"],"found")
        self.assertEqual(packet["packet_type"],"integrated_case_strategy_context")
        self.assertEqual(packet["source_coverage"]["issue_authority_link_count"],1)
        self.assertEqual(packet["source_coverage"]["argument_precedent_assessment_count"],1)
        self.assertIn(str(issue["issue_id"]),packet["context"]["authorities_by_issue"])
        self.assertIn(str(issue["issue_id"]),packet["context"]["precedent_landscape_by_issue"])
        self.assertIn(str(argument["argument_id"]),packet["context"]["precedent_comparisons_by_argument"])
        payload={key:[] for key in ("facts","issues","governing_rules","evidence","burdens",
            "arguments","counterarguments","unresolved_issues","strategic_options","risks","missing_evidence")}
        report=create_case_analysis_report(cid,payload)
        self.assertEqual(report["status"],"analysis_report_created")
        changed=save(parse_decision("<html><body><main>متن جدید رأی که اثرانگشت منبع را تغییر می‌دهد.</main></body></html>",
                                    "https://ara.jri.ac.ir/Judge/Text/9401"))
        self.assertEqual(changed,decision)
        current=build_case_strategy_packet(cid)
        self.assertNotEqual(packet["input_fingerprint"],current["input_fingerprint"])
        self.assertTrue(get_case_analysis_report(report["report_id"])["report"]["stale"])

    def test_two_pass_analysis_workflow_creates_draft_with_source_traceability(self):
        from app.case_dossier import create_case,add_case_fact,add_case_issue
        from app.two_pass_analysis import (start_two_pass_analysis,submit_primary_analysis,
            submit_adversarial_review,complete_two_pass_analysis,get_two_pass_session)
        cid=create_case("پرونده تحلیل دوگذر")["case_id"]
        fact=add_case_fact(cid,"خوانده دریافت وجه را انکار کرده است.","disputed")
        issue=add_case_issue(cid,"اثبات پرداخت","آیا پرداخت با ادله موجود ثابت است؟")
        started=start_two_pass_analysis(cid,issue["issue_id"])
        self.assertEqual(started["status"],"two_pass_session_started")
        self.assertIn(f"fact:{fact['fact_id']}",started["source_reference_manifest"])
        self.assertIn(f"issue:{issue['issue_id']}",started["source_reference_manifest"])
        payload={key:[] for key in ("facts","issues","governing_rules","evidence","burdens",
            "arguments","counterarguments","unresolved_issues","strategic_options","risks","missing_evidence")}
        payload["facts"]=[{"status":"candidate","proposition":"پرداخت محل اختلاف است.",
                           "source_refs":[f"fact:{fact['fact_id']}"]}]
        primary=submit_primary_analysis(started["session_id"],payload)
        self.assertEqual(primary["status"],"primary_analysis_saved")
        review=submit_adversarial_review(started["session_id"],{"summary":"بازبینی مستقل",
            "findings":[{"severity":"material","challenge":"دلیل مثبت پرداخت باید بررسی شود.",
                         "source_refs":[f"fact:{fact['fact_id']}"],"primary_item_ref":"facts:0",
                         "required_action":"بررسی اسناد پرداخت"}]})
        self.assertEqual(review["status"],"adversarial_review_saved")
        completed=complete_two_pass_analysis(started["session_id"],payload,
            [{"finding_id":"F1","disposition":"addressed","reasoning":"خلأ در missing_evidence درج شد."}])
        self.assertEqual(completed["status"],"two_pass_analysis_completed")
        self.assertEqual(completed["report_status"],"draft")
        session=get_two_pass_session(started["session_id"])["session"]
        self.assertEqual(session["effective_status"],"report_created")
        self.assertEqual(session["report_id"],completed["report_id"])

    def test_two_pass_analysis_rejects_unregistered_source_references(self):
        from app.case_dossier import create_case
        from app.two_pass_analysis import start_two_pass_analysis,submit_primary_analysis
        cid=create_case("پرونده ارجاع نامعتبر")["case_id"]
        started=start_two_pass_analysis(cid)
        payload={key:[] for key in ("facts","issues","governing_rules","evidence","burdens",
            "arguments","counterarguments","unresolved_issues","strategic_options","risks","missing_evidence")}
        payload["facts"]=[{"status":"candidate","proposition":"گزاره بدون منبع معتبر",
                           "source_refs":["decision:999999"]}]
        result=submit_primary_analysis(started["session_id"],payload)
        self.assertEqual(result["status"],"unknown_source_reference")

    def test_two_pass_analysis_stops_when_source_packet_becomes_stale(self):
        from app.case_dossier import create_case,add_case_fact
        from app.two_pass_analysis import start_two_pass_analysis,submit_primary_analysis
        cid=create_case("پرونده stale جلسه")["case_id"]
        started=start_two_pass_analysis(cid)
        add_case_fact(cid,"واقعه جدید پس از شروع تحلیل")
        payload={key:[] for key in ("facts","issues","governing_rules","evidence","burdens",
            "arguments","counterarguments","unresolved_issues","strategic_options","risks","missing_evidence")}
        result=submit_primary_analysis(started["session_id"],payload)
        self.assertEqual(result["status"],"stale_session_restart_required")

    def test_two_pass_analysis_blocks_unresolved_blocker(self):
        from app.case_dossier import create_case
        from app.two_pass_analysis import (start_two_pass_analysis,submit_primary_analysis,
            submit_adversarial_review,complete_two_pass_analysis)
        cid=create_case("پرونده مانع اساسی")["case_id"]
        started=start_two_pass_analysis(cid)
        payload={key:[] for key in ("facts","issues","governing_rules","evidence","burdens",
            "arguments","counterarguments","unresolved_issues","strategic_options","risks","missing_evidence")}
        submit_primary_analysis(started["session_id"],payload)
        submit_adversarial_review(started["session_id"],{"findings":[
            {"severity":"blocker","challenge":"قاعده حاکم احراز نشده است.","source_refs":[]} ]})
        result=complete_two_pass_analysis(started["session_id"],payload,
            [{"finding_id":"F1","disposition":"unresolved","reasoning":"نیازمند احراز متن قانون است."}])
        self.assertEqual(result["status"],"unresolved_blocker_prevents_report_creation")

    def test_two_pass_analysis_rejects_nonexistent_primary_item_reference(self):
        from app.case_dossier import create_case,add_case_fact
        from app.two_pass_analysis import start_two_pass_analysis,submit_primary_analysis,submit_adversarial_review
        cid=create_case("پرونده ارجاع به بند ناموجود")["case_id"]
        fact=add_case_fact(cid,"واقعه مورد بررسی")
        started=start_two_pass_analysis(cid)
        payload={key:[] for key in ("facts","issues","governing_rules","evidence","burdens",
            "arguments","counterarguments","unresolved_issues","strategic_options","risks","missing_evidence")}
        payload["facts"]=[{"status":"candidate","proposition":"واقعه","source_refs":[f"fact:{fact['fact_id']}"]}]
        submit_primary_analysis(started["session_id"],payload)
        result=submit_adversarial_review(started["session_id"],{"findings":[
            {"severity":"material","challenge":"ارجاع به بند ناموجود","source_refs":[],
             "primary_item_ref":"facts:9"}]})
        self.assertEqual(result["status"],"primary_item_reference_not_found")

    def test_completed_two_pass_session_becomes_stale_after_source_change(self):
        from app.case_dossier import create_case,add_case_fact
        from app.two_pass_analysis import (start_two_pass_analysis,submit_primary_analysis,
            submit_adversarial_review,complete_two_pass_analysis,get_two_pass_session)
        cid=create_case("پرونده تغییر منبع پس از گزارش")["case_id"]
        started=start_two_pass_analysis(cid)
        payload={key:[] for key in ("facts","issues","governing_rules","evidence","burdens",
            "arguments","counterarguments","unresolved_issues","strategic_options","risks","missing_evidence")}
        submit_primary_analysis(started["session_id"],payload)
        submit_adversarial_review(started["session_id"],{"findings":[]})
        completed=complete_two_pass_analysis(started["session_id"],payload,[])
        self.assertEqual(completed["status"],"two_pass_analysis_completed")
        add_case_fact(cid,"تغییر پس از گزارش")
        session=get_two_pass_session(started["session_id"])["session"]
        self.assertTrue(session["stale"])
        self.assertEqual(session["effective_status"],"stale")

    def test_case_analysis_context_is_structured_and_does_not_decide_the_case(self):
        from app.case_dossier import (create_case,add_case_fact,add_case_issue,
            build_case_analysis_context)
        cid=create_case("پرونده زمینه تحلیل")["case_id"]
        add_case_fact(cid,"خواهان مدعی پرداخت ثمن است.","alleged")
        add_case_issue(cid,"استحقاق مطالبه","آیا پرداخت اثبات شده است؟",
                       governing_rule_status="unresolved")
        result=build_case_analysis_context(cid)
        self.assertEqual(result["status"],"found")
        self.assertEqual(result["source_coverage"]["alleged_or_inferred_fact_count"],1)
        self.assertEqual(result["source_coverage"]["unresolved_rule_issue_count"],1)
        self.assertIn("هیچ واقعه",result["notice"])
        self.assertNotIn("conclusion",result["context"])

    def test_case_analysis_report_requires_sections_and_starts_as_draft(self):
        from app.case_dossier import create_case,create_case_analysis_report,get_case_analysis_report
        cid=create_case("پرونده گزارش")["case_id"]
        incomplete=create_case_analysis_report(cid,{"facts":[]})
        self.assertEqual(incomplete["status"],"required_report_sections_missing")
        payload={key:[] for key in ("facts","issues","governing_rules","evidence","burdens",
            "arguments","counterarguments","unresolved_issues","strategic_options","risks","missing_evidence")}
        created=create_case_analysis_report(cid,payload)
        self.assertEqual(created["status"],"analysis_report_created")
        report=get_case_analysis_report(created["report_id"])["report"]
        self.assertEqual(report["status"],"draft")
        self.assertFalse(report["stale"])

    def test_case_analysis_report_requires_review_basis_and_stale_inputs_cannot_be_finalized(self):
        from app.case_dossier import (create_case,add_case_fact,create_case_analysis_report,
            review_case_analysis_report,get_case_analysis_report)
        cid=create_case("پرونده گزارش متغیر")["case_id"]
        fact=add_case_fact(cid,"ادعای اولیه")
        payload={key:[] for key in ("facts","issues","governing_rules","evidence","burdens",
            "arguments","counterarguments","unresolved_issues","strategic_options","risks","missing_evidence")}
        created=create_case_analysis_report(cid,payload)
        rid=created["report_id"]
        missing=review_case_analysis_report(rid,"final","")
        self.assertEqual(missing["status"],"review_basis_required")
        changed=add_case_fact(cid,"واقعه جدید پس از گزارش")
        stale=get_case_analysis_report(rid)["report"]
        self.assertTrue(stale["stale"])
        self.assertEqual(stale["effective_status"],"stale")
        denied=review_case_analysis_report(rid,"final","بررسی مجدد")
        self.assertEqual(denied["status"],"stale_report_cannot_be_reviewed")

    def test_case_analysis_reports_are_isolated_by_case(self):
        from app.case_dossier import (create_case,add_case_fact,build_case_analysis_context)
        a=create_case("پرونده الف")["case_id"]
        b=create_case("پرونده ب")["case_id"]
        add_case_fact(a,"واقعه فقط در پرونده الف")
        context=build_case_analysis_context(b)
        self.assertEqual(context["context"]["facts"],[])
        self.assertEqual(context["source_coverage"]["fact_count"],0)


    def test_mcp_oauth_jwt_verifier_accepts_valid_token_and_required_scope(self):
        import asyncio, json, time
        from unittest.mock import AsyncMock
        import jwt
        from cryptography.hazmat.primitives.asymmetric import rsa
        from app.mcp_auth import JWKSJWTTokenVerifier
        private_key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        jwk=json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key()))
        jwk.update({"kid":"test-key","alg":"RS256","use":"sig"})
        verifier=JWKSJWTTokenVerifier(issuer="https://issuer.example",audience="legal-mcp",
            jwks_url="https://issuer.example/jwks",resource_url="https://mcp.example/mcp",
            required_scopes=["mcp:access","cases:read"])
        verifier._get_jwks=AsyncMock(return_value={"keys":[jwk]})
        token=jwt.encode({"iss":"https://issuer.example","aud":"legal-mcp",
            "exp":int(time.time())+600,"sub":"user-1","client_id":"chatgpt-client",
            "resource":"https://mcp.example/mcp","scope":"mcp:access cases:read"},private_key,algorithm="RS256",headers={"kid":"test-key"})
        result=asyncio.run(verifier.verify_token(token))
        self.assertIsNotNone(result)
        self.assertEqual(result.client_id,"chatgpt-client")
        self.assertEqual(result.resource,"https://mcp.example/mcp")
        self.assertEqual(set(result.scopes),{"mcp:access","cases:read"})

    def test_mcp_oauth_jwt_verifier_accepts_auth0_permissions_claim(self):
        import asyncio, json, time
        from unittest.mock import AsyncMock
        import jwt
        from cryptography.hazmat.primitives.asymmetric import rsa
        from app.mcp_auth import JWKSJWTTokenVerifier
        private_key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        jwk=json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key()))
        jwk.update({"kid":"auth0-key","alg":"RS256","use":"sig"})
        verifier=JWKSJWTTokenVerifier(issuer="https://tenant.example.auth0.com/",
            audience="https://mcp.example/mcp",jwks_url="https://tenant.example.auth0.com/.well-known/jwks.json",
            resource_url="https://mcp.example/mcp",required_scopes=["mcp:access"])
        verifier._get_jwks=AsyncMock(return_value={"keys":[jwk]})
        token=jwt.encode({"iss":"https://tenant.example.auth0.com/",
            "aud":"https://mcp.example/mcp","exp":int(time.time())+600,
            "sub":"auth0|user-1","client_id":"chatgpt-cimd-client",
            "scope":"openid profile","permissions":["mcp:access"]},private_key,algorithm="RS256",headers={"kid":"auth0-key"})
        result=asyncio.run(verifier.verify_token(token))
        self.assertIsNotNone(result)
        self.assertEqual(set(result.scopes),{"openid","profile","mcp:access"})

    def test_mcp_oauth_jwt_verifier_rejects_wrong_audience_missing_scope_and_expired_token(self):
        import asyncio, json, time
        from unittest.mock import AsyncMock
        import jwt
        from cryptography.hazmat.primitives.asymmetric import rsa
        from app.mcp_auth import JWKSJWTTokenVerifier
        private_key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        jwk=json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key()))
        jwk.update({"kid":"test-key","alg":"RS256","use":"sig"})
        verifier=JWKSJWTTokenVerifier(issuer="https://issuer.example",audience="legal-mcp",
            jwks_url="https://issuer.example/jwks",resource_url="https://mcp.example/mcp",
            required_scopes=["mcp:access","cases:read"])
        verifier._get_jwks=AsyncMock(return_value={"keys":[jwk]})
        base={"iss":"https://issuer.example","aud":"legal-mcp","exp":int(time.time())+600,
              "sub":"user-1","resource":"https://mcp.example/mcp","scope":"mcp:access"}
        wrong_aud=jwt.encode({**base,"aud":"other"},private_key,algorithm="RS256",headers={"kid":"test-key"})
        missing_scope=jwt.encode(base,private_key,algorithm="RS256",headers={"kid":"test-key"})
        expired=jwt.encode({**base,"exp":int(time.time())-600,"scope":"mcp:access cases:read"},
            private_key,algorithm="RS256",headers={"kid":"test-key"})
        missing_resource=jwt.encode({k:v for k,v in {**base,"scope":"mcp:access cases:read"}.items()
            if k!="resource"},private_key,algorithm="RS256",headers={"kid":"test-key"})
        for token in (wrong_aud,missing_scope,expired,missing_resource):
            self.assertIsNone(asyncio.run(verifier.verify_token(token)))

    def test_mcp_oauth_configuration_requires_complete_https_resource_settings(self):
        from app.mcp_auth import build_mcp_oauth_config
        with self.assertRaises(ValueError):
            build_mcp_oauth_config({"MCP_OAUTH_ISSUER_URL":"https://issuer.example"})
        verifier,settings=build_mcp_oauth_config({
            "MCP_OAUTH_ISSUER_URL":"https://issuer.example",
            "MCP_OAUTH_AUDIENCE":"legal-mcp",
            "MCP_OAUTH_JWKS_URL":"https://issuer.example/.well-known/jwks.json",
            "MCP_OAUTH_RESOURCE_URL":"https://mcp.example/mcp",
            "MCP_OAUTH_REQUIRED_SCOPES":"mcp:access cases:read"})
        self.assertIsNotNone(verifier)
        self.assertEqual(settings.required_scopes,["mcp:access","cases:read"])
        self.assertFalse(settings.validate_token_resource)

if __name__ == '__main__':
    unittest.main()
