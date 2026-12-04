import os, tempfile, unittest
from urllib.parse import urlparse

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mktemp(suffix='.sqlite3')
        os.environ['DATABASE_PATH'] = self.tmp

    def tearDown(self):
        for p in (self.tmp, self.tmp+'-wal', self.tmp+'-shm'):
            if os.path.exists(p): os.remove(p)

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
        c.close()

    def test_source_host_allowlist(self):
        from app.ingest import ingest_url
        with self.assertRaises(ValueError):
            ingest_url('https://example.com/a')

if __name__ == '__main__':
    unittest.main()
