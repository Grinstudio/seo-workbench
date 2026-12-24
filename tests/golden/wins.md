# Wins example 2026-12-22 (period 2026-09-21..2026-12-19)

totals {'clicks': 5567, 'impressions': 89095, 'ctr': 0.06248, 'position': 5.99} prev {'clicks': 7265, 'impressions': 97027, 'ctr': 0.07488, 'position': 5.85} | query coverage {'clicks': 0.849, 'impressions': 0.769} | brand share 0.041 | min impressions 100

| # | kind | object | page | impr | ctr | pos | +clicks/mo | time |
|---|---|---|---|---|---|---|---|---|
| 1 | decay | https://example.com/en/tools/pace-calculator/ |  | 5037 | 0.167 | 3.09 | 224.0 | half day |
| 2 | page_low_ctr | https://example.com/en/guides/knots/ |  | 5301 | 0.017 | 4.37 | 95.3 | 15 min |
| 3 | decay | https://example.com/en/guides/knots/ |  | 5301 | 0.017 | 4.37 | 73.7 | half day |
| 4 | decay | https://example.com/en/blog/winter-hike/ |  | 4213 | 0.047 | 6.03 | 66.3 | half day |
| 5 | decay | https://example.com/en/guides/first-aid-kit/ |  | 3495 | 0.048 | 5.69 | 60.7 | half day |
| 6 | striking | best rain jacket hiking | https://example.com/en/blog/rain-gear/ | 2215 | 0.011 | 12.38 | 42.2 | 1 h |
| 7 | low_ctr | taut line hitch | https://example.com/en/guides/knots/ | 1162 | 0.021 | 3.07 | 36.7 | 15 min |
| 8 | decay | https://example.com/en/guides/water-filter/ |  | 7286 | 0.026 | 7.99 | 36.3 | half day |
| 9 | striking | what to wear hiking in winter | https://example.com/en/guides/layering/ | 1560 | 0.012 | 9.05 | 29.3 | 1 h |
| 10 | striking | kleidung wandern winter | https://example.com/de/guides/schichten/ | 1566 | 0.013 | 9.84 | 28.8 | 1 h |

## cannibal

- winter hiking tips: https://example.com/en/blog/winter-hike/ (1156), https://example.com/en/guides/layering/ (989)
- tent setup tips: https://example.com/en/guides/tent-pitching/ (692), https://example.com/en/blog/gear-list-2026/ (550), https://example.com/ (230)
- packing list hiking: https://example.com/en/tools/packing-list/ (656), https://example.com/en/blog/gear-list-2026/ (414)

## dropped

- https://example.com/en/guides/lost-page/: lost (Crawled - currently not indexed), prev impressions 1180
- https://example.com/en/blog/removed-post/: removed (404), prev impressions 450
- https://example.com/de/blog/alt-seite/: noindex (BLOCKED_BY_META_TAG), prev impressions 380
- https://example.com/en/blog/unchecked/: unclassified (run: python tools/gsc.py inspect <site> --dropped), prev impressions 260
- https://example.com/en/blog/canonical-dup/: canonical (Google canonical https://example.com/en/blog/gear-list-2026/), prev impressions 640
- https://example.com/en/blog/old-post/: moved ([301] -> https://example.com/en/blog/trail-food/), prev impressions 820

Counts: decay=5, page_low_ctr=1, striking=19, low_ctr=4, dropped=6, question=20, cannibal=3
Full list with extra fields: wins.json