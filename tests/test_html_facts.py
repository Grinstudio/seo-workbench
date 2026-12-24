import json

from seo_workbench.html_facts import jsonld_types, page_facts

URL = "https://example.com/en/blog/post/"
HOST = "example.com"


def ld(data) -> str:
    return f'<script type="application/ld+json">{json.dumps(data)}</script>'


def facts(body: str, head: str = "") -> dict:
    return page_facts(f"<html><head>{head}</head><body>{body}</body></html>", URL, HOST)


def article(author) -> dict:
    return {"@context": "https://schema.org", "@type": "BlogPosting", "author": author}


def test_svg_title_is_not_the_page_title():
    page = facts("<svg><title>Logo</title></svg>", head="<title>Real title</title>")
    assert page["title"] == "Real title"
    page = facts("<header><svg><title>Logo</title></svg></header>")
    assert page["title"] == ""


def test_second_title_is_ignored():
    assert facts("", head="<title>First</title><title>Second</title>")["title"] == "First"


def test_byline_in_article_header_is_visible():
    body = (
        "<header><nav>Home</nav><a href='/team/'>Jane Roe</a></header>"
        "<article><header><h1>Packing</h1><p>By Jane Roe</p></header><p>Text</p></article>"
        + ld(article({"@type": "Person", "name": "Jane Roe"}))
    )
    page = facts(body)
    assert page["article"]["author"] == ["Jane Roe"]
    assert page["article"]["author_visible"] is True
    assert page["h1"] == ["Packing"]


def test_name_only_in_site_header_is_not_visible():
    body = "<header><a href='/team/'>Jane Roe</a></header><h1>Packing</h1><p>Text</p>" + ld(
        article({"@type": "Person", "name": "Jane Roe"})
    )
    assert facts(body)["article"]["author_visible"] is False


def test_author_by_id_reference():
    graph = {
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "Article", "author": {"@id": "#jane"}},
            {"@type": "Person", "@id": "#jane", "name": "Jane Roe"},
        ],
    }
    page = facts("<p>Jane Roe</p>" + ld(graph))
    assert page["article"]["author"] == ["Jane Roe"]
    assert page["article"]["author_visible"] is True


def test_unresolved_author_reference_gives_no_name():
    page = facts(ld(article({"@id": "#nobody"})))
    assert page["article"]["author"] == []
    assert "#nobody" in page["article"]["author_ref"]


def test_hidden_faq_questions():
    faq = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "How heavy is the tent?"},
            {"@type": "Question", "name": "Is it waterproof?"},
            {"@type": "Question", "name": "Does it fit two?"},
        ],
    }
    body = (
        "<h2>How heavy is the tent?</h2>"
        "<nav>Is it waterproof?</nav>" + ld(faq)  # in navigation only: not part of the content
    )
    assert facts(body)["faq_hidden"] == ["Is it waterproof?", "Does it fit two?"]


def test_invalid_and_untyped_jsonld():
    assert jsonld_types(["{not json", '{"name": "x"}', '[{"@type": "Organization"}]', "3"]) == [
        "INVALID",
        "NO_TYPE",
        "Organization",
        "NO_TYPE",
    ]
    page = facts('<script type="application/ld+json">{oops</script>')
    assert page["jsonld"] == ["INVALID"]
    assert page["article"] is None


def test_robots_and_googlebot_are_merged():
    head = '<meta name="robots" content="index"><meta name="googlebot" content="NOSNIPPET">'
    assert facts("", head=head)["robots"] == "index,nosnippet"


def test_stray_closing_header_does_not_hide_the_rest():
    page = facts("</header><p>one two three four five</p>")
    assert page["words_body"] == 5


def test_boilerplate_is_not_body_text():
    page = facts("<nav>a b</nav><footer>c</footer><aside>d</aside><p>e f g</p>")
    assert page["words_body"] == 3


def test_internal_links():
    body = (
        '<a href="/en/tools/">Tools</a>'
        '<a href="https://www.example.com#top">Home</a>'
        '<a href="https://other.org/x">Out</a>'
        '<a href="mailto:hi@example.com">Mail</a>'
        '<a href="../" rel="nofollow ugc">Up</a>'
    )
    assert facts(body)["links"] == [
        {"to": "https://example.com/en/tools/", "anchor": "Tools", "nofollow": False},
        {"to": "https://www.example.com/", "anchor": "Home", "nofollow": False},
        {"to": "https://example.com/en/blog/", "anchor": "Up", "nofollow": True},
    ]


def test_canonical_is_made_absolute():
    head = '<link rel="canonical" href="/en/blog/post/">'
    assert facts("", head=head)["canonical"] == URL
