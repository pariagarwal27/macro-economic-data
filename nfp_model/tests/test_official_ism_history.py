import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from backfill_official_ism_employment import parse_report, parse_annual_revision, eligible_employment

HTML='''<meta name="date" content="2024-02-05T15:00:00Z">
<h1>Services PMI at 53.4%; January 2024 Services ISM Report On Business</h1>
<p>News provided by Institute for Supply Management</p>
<table><tr><td>Employment</td><td>%Higher</td><td>%Same</td><td>%Lower</td><td>Index</td></tr>
<tr><td>Jan 2024</td><td>16.2</td><td>63.3</td><td>20.5</td><td>50.5</td></tr>
<tr><td>Dec 2023</td><td>9.6</td><td>67.2</td><td>23.2</td><td>43.8</td></tr></table>'''

class OfficialHistoryTests(unittest.TestCase):
 def test_exact_employment_table_not_headline(self):
  report=parse_report(HTML,'https://www.prnewswire.com/news-releases/example.html')
  self.assertEqual(report['kind'],'services')
  self.assertEqual(report['reference_month'],'2024-01')
  self.assertEqual(report['readings'],[{'reference_month':'2024-01','value':50.5},{'reference_month':'2023-12','value':43.8}])
 def test_late_report_cannot_enter_earlier_prediction(self):
  r=parse_report(HTML,'https://www.prnewswire.com/news-releases/example.html')
  self.assertIsNone(eligible_employment([r],'services','2024-01','2024-02-02T13:30:00Z'))
  latest,previous=eligible_employment([r],'services','2024-01','2024-02-06T01:00:00Z')
  self.assertAlmostEqual(latest['value']-previous['value'],6.7)
 def test_reject_third_party_and_missing_table(self):
  with self.assertRaises(ValueError):parse_report(HTML,'https://example.com/report')
  with self.assertRaises(ValueError):parse_report(HTML.split('<table>')[0],'https://www.prnewswire.com/news-releases/example.html')
 def test_manufacturing_table_includes_net_column(self):
  html=HTML.replace('Services','Manufacturing').replace('<td>Index</td>','<td>Net</td><td>Index</td>').replace('<td>50.5</td>','<td>-4.3</td><td>50.5</td>').replace('<td>43.8</td>','<td>-13.6</td><td>43.8</td>')
  report=parse_report(html,'https://www.prnewswire.com/news-releases/example.html')
  self.assertEqual(report['kind'],'manufacturing')
  self.assertEqual(report['readings'][0]['value'],50.5)
 def test_later_seasonal_revision_is_not_backdated(self):
  original=parse_report(HTML,'https://www.prnewswire.com/news-releases/example.html')
  revised={**original,'published_at':'2024-03-05T15:00:00Z','readings':[{'reference_month':'2024-01','value':90.0}]}
  latest,_=eligible_employment([original,revised],'services','2024-01','2024-02-06T01:00:00Z')
  self.assertEqual(latest['value'],50.5)
  latest,_=eligible_employment([original,revised],'services','2024-01','2024-03-06T01:00:00Z')
  self.assertEqual(latest['value'],90.0)
 def test_november_cannot_be_parsed_for_research(self):
  with self.assertRaises(ValueError):
   parse_report(HTML.replace('January 2024','November 2026'),'https://www.prnewswire.com/news-releases/example.html')
 def test_annual_revision_indexes_are_not_seasonal_factors(self):
  html='''<meta name="date" content="2014-01-29T15:00:00Z">
<h1>ISM Makes Annual Adjustments to Seasonal Factors</h1><p>News provided by Institute for Supply Management</p>
<table><tr><td>2014 Seasonal Adjustment Factors for ISM Manufacturing Indexes</td></tr>
<tr><td></td><td></td><td>Employment</td></tr><tr><td>Jan</td><td>2014</td><td>0.976</td></tr></table>
<table><tr><td>Revised Manufacturing Seasonally Adjusted Indexes 2010-2013</td></tr>
<tr><td></td><td></td><td>Employment</td></tr><tr><td>Dec</td><td>2013</td><td>53.1</td></tr></table>'''
  result=parse_annual_revision(html,'https://www.prnewswire.com/news-releases/annual.html')
  self.assertEqual(len(result),1)
  self.assertTrue(result[0]['is_revision_only'])
  self.assertEqual(result[0]['readings'],[{'reference_month':'2013-12','value':53.1}])
  self.assertIsNone(eligible_employment(result,'manufacturing','2013-12','2014-01-28T15:00:00Z'))

if __name__=='__main__':unittest.main()
