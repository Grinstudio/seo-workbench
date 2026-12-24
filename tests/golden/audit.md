# Audit example 2026-12-22

crawled 25, sitemap 23, html 200 21, sitemap not crawled 1 (PARTIAL: raise --max or re-crawl)
robots (home allowed): GPTBot=NO, OAI-SearchBot=yes, ChatGPT-User=yes, ClaudeBot=yes, Claude-SearchBot=yes, Claude-User=yes, PerplexityBot=yes, Google-Extended=yes, Googlebot=yes, Bingbot=yes, Applebot-Extended=yes, CCBot=NO

| issue | count | first example |
|---|---|---|
| links_to_redirect_or_error | 4 | ['https://example.com/en/blog/winter-hike/', 'https://example.com/en/blog/removed-post/', 404] |
| orphan | 3 | https://example.com/contact/ |
| sitemap_zero_impressions | 3 | https://example.com/about/ |
| sitemap_not_200 | 2 | https://example.com/en/blog/old-post/ |
| non_200 | 2 | ['https://example.com/en/blog/removed-post/', 404, 'https://example.com/en/blog/removed-post/'] |
| h1_not_one | 2 | ['https://example.com/about/', 0] |
| few_body_words | 2 | ['https://example.com/about/', 120] |
| snippet_limited | 2 | ['https://example.com/en/guides/water-filter/', 'max-snippet:50'] |
| title_duplicate | 2 | ['https://example.com/en/guides/map-reading/', 'Hiking guides | NordTrail'] |
| desc_duplicate | 2 | https://example.com/en/tools/pace-calculator/ |
| redirect_chain | 1 | ['https://example.com/en/blog/old-gear/', [301, 301]] |
| jsonld_none | 1 | https://example.com/contact/ |
| faq_not_visible | 1 | ['https://example.com/en/guides/tent-pitching/', 'Can you pitch a tent in the rain?'] |
| data_nosnippet | 1 | ['https://example.com/en/guides/layering/', 2] |
| desc_long | 1 | ['https://example.com/en/guides/layering/', 215] |
| hreflang_no_return | 1 | ['https://example.com/en/guides/layering/', 'de', 'https://example.com/de/guides/schichten/'] |
| desc_missing | 1 | https://example.com/en/guides/knots/ |
| article_author_missing | 1 | ['https://example.com/en/blog/winter-hike/', '[{"@id": "#nobody"}]'] |
| jsonld_invalid | 1 | https://example.com/en/blog/trail-food/ |
| article_author_not_visible | 1 | ['https://example.com/en/blog/trail-food/', 'Mara Field'] |
| title_long | 1 | ['https://example.com/en/blog/gear-list-2026/', 77] |
| article_date_mismatch | 1 | ['https://example.com/en/blog/gear-list-2026/', 'article 2026-11-02, page 2026-12-01'] |
| canonical_elsewhere | 1 | ['https://example.com/en/blog/canonical-dup/', 'https://example.com/en/blog/gear-list-2026/'] |
| article_date_missing | 1 | https://example.com/en/blog/rain-gear/ |
| sitemap_noindex | 1 | https://example.com/de/blog/alt-seite/ |
| near_duplicate | 1 | {'n': 3, 'similarity': 0.77, 'urls': ['https://example.com/en/blog/canonical-dup/', 'https://example.com/en/blog/gear-list-2026/', 'https://example.com/en/tools/packing-list/'], 'clicks': 426, 'impres |
| gsc_page_not_in_sitemap | 1 | ['https://example.com/en/tag/hiking/', 416] |

Near-duplicate groups (>= 50% of common 4-word runs in the body): 1, pages 3

| pages | similarity | clicks / impressions | examples |
|---|---|---|---|
| 3 | 0.77 | 426 / 11970 | https://example.com/en/blog/canonical-dup/ https://example.com/en/blog/gear-list-2026/ https://example.com/en/tools/packing-list/ |

PSI mobile: https://example.com/ lab=91 lcp=2100 inp=140 cls=3 (origin); https://example.com/en/guides/tent-pitching/ lab=78 lcp=None inp=None cls=None (None)

Articles 5; authors in JSON-LD: Mara Field (2), Jon Brook (2), none (1)
Not measured here: JS-rendered content, Core Web Vitals per template beyond psi.json, backlinks.