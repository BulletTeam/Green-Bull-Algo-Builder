"""News rendering input is dated, scoped and linked to the publisher evidence."""
from datetime import datetime, timezone
from unittest import TestCase
from unittest.mock import MagicMock, patch

from gb_backend.ai.gb_ai_news import parse_public_headlines
from gb_backend.database.pg_market import MarketMixin
from desk_auth import Denied


class NewsTests(TestCase):
    def test_timestamp_relevance_and_source(self):
        items = [
            ("Reliance Industries publishes note","Publisher A","Thu, 10 Dec 2026 08:00:00 +0000","https://news.google.com/rss/articles/story1"),
            ("Reliance Industries publishes note","Publisher A","Thu, 10 Dec 2026 08:00:00 +0000","https://news.google.com/rss/articles/story2"),
            ("Other issuer news","Some publisher","Thu, 10 Dec 2026 07:00:00 +0000","https://news.google.com/rss/articles/irrelevant"),
            ("Reliance Industries future","Some publisher","Fri, 11 Dec 2026 16:00:00 +0000","https://news.google.com/rss/articles/future"),
            ("Reliance Industries unsafe","Some publisher","Thu, 10 Dec 2026 07:00:00 +0000","https://evil.test/rss/articles/unsafe"),
            ("Reliance Industries historic","Some publisher","Thu, 03 Dec 2026 07:00:00 +0000","https://news.google.com/rss/articles/old"),
        ]
        xml = "<rss><channel>"+"".join(f"<item><title>{t}</title><source>{s}</source><pubDate>{p}</pubDate><link>{l}</link></item>" for t,s,p,l in items)+"</channel></rss>"
        clock=datetime(2026,12,10,12,tzinfo=timezone.utc)
        result = parse_public_headlines(xml.encode(),"Reliance Industries",clock=clock)
        self.assertEqual(result,[dict(title=items[0][0],publisher=items[0][1],published_at="2026-12-10T08:00:00+00:00",url=items[0][3])])
        with self.assertRaises(ValueError):
            parse_public_headlines(b'<!DOCTYPE x [<!ENTITY y "fake">]><rss/>',"Reliance Industries",clock=clock)

    def test_news_uses_only_public_identity_and_requires_authentication(self):
        service=MarketMixin()
        service.identity=MagicMock()
        service.principal=MagicMock()
        service.market_reader=None
        query=dict(command="রিলায়েন্সের খবর কী?",context=None)
        with patch("gb_backend.ai.gb_ai_news.public_company_news",
                   return_value=dict(state="unavailable",items=[])) as news:
            result=service.gb_ai_command('authenticated-session',query)
            news.assert_called_once_with("Reliance Industries","NSE")
            self.assertFalse(result["execution_eligible"])
            self.assertEqual(result["news_state"],"unavailable")
            service.principal.side_effect=Denied('authentication_required')
            with self.assertRaises(Denied):service.gb_ai_command('not-authenticated',query)
            self.assertEqual(news.call_count,1)
