"""
Newznab XML API parity suite.

Checks a target Newznab indexer's API responses against one or more reference
indexers, for structural compatibility with what Sonarr and Radarr expect.

Searches 12 TV shows (by TVDB id) and 12 movies (by IMDb id) on every
configured indexer. See README.md for configuration.
"""

import dataclasses
import warnings
from email.utils import parsedate_to_datetime

import pytest

from newznab_parity.client import (
    ParsedResponse,
    error_response,
    fetch_api,
    get_attr,
    get_attrs,
    http_get,
    parse_response,
)

# ── Test data ───────────────────────────────────────────────────────────────

# TV shows with TVDB IDs: popular, well-indexed titles
TV_SHOWS = [
    {"tvdbid": 121361, "name": "Game of Thrones"},
    {"tvdbid": 81189, "name": "Breaking Bad"},
    {"tvdbid": 305288, "name": "Stranger Things"},
    {"tvdbid": 392256, "name": "The Last of Us"},
    {"tvdbid": 371572, "name": "House of the Dragon"},
    {"tvdbid": 361753, "name": "The Mandalorian"},
    {"tvdbid": 371980, "name": "Severance"},
    {"tvdbid": 340898, "name": "Yellowstone"},
    {"tvdbid": 396112, "name": "The Bear"},
    {"tvdbid": 355567, "name": "The Boys"},
    {"tvdbid": 403753, "name": "Fallout"},
    {"tvdbid": 392785, "name": "Shogun"},
]

# Movies with IMDb IDs (numeric, no tt prefix)
MOVIES = [
    {"imdbid": "0111161", "name": "The Shawshank Redemption"},
    {"imdbid": "0468569", "name": "The Dark Knight"},
    {"imdbid": "1375666", "name": "Inception"},
    {"imdbid": "0816692", "name": "Interstellar"},
    {"imdbid": "1160419", "name": "Dune (2021)"},
    {"imdbid": "15398776", "name": "Oppenheimer"},
    {"imdbid": "1877830", "name": "The Batman (2022)"},
    {"imdbid": "1745960", "name": "Top Gun: Maverick"},
    {"imdbid": "10366206", "name": "John Wick: Chapter 4"},
    {"imdbid": "1517268", "name": "Barbie (2023)"},
    {"imdbid": "6710474", "name": "Everything Everywhere All at Once"},
    {"imdbid": "9218128", "name": "Gladiator II"},
]

# Error codes accepted for an unknown t= function. The spec says 202 ("No such
# function"); real indexers answer 202 or 203, and some implementations use 300.
UNKNOWN_FUNCTION_CODES = (202, 203, 300)


def soft_check(ok: bool, message: str, strict: bool) -> None:
    """Assert under --strict-attrs; otherwise only warn.

    Used for attributes Sonarr/Radarr can live without and that well-known
    indexers do not all emit (password, group, quality attrs, dual category).
    """
    if ok:
        return
    if strict:
        pytest.fail(message)
    warnings.warn(message, UserWarning, stacklevel=2)


def fetch_all(indexers, params_list):
    """{indexer name: {label: ParsedResponse}} for each (label, params)."""
    results = {}
    for indexer in indexers:
        per = {}
        for label, params in params_list:
            try:
                per[label] = fetch_api(indexer, params)
            except Exception as e:
                per[label] = error_response(e)
        results[indexer.name] = per
    return results


# ── Caps ────────────────────────────────────────────────────────────────────


class TestCaps:
    """t=caps parity across indexers."""

    @pytest.fixture(scope="class")
    def caps_responses(self, cfg):
        results = {}
        for indexer in cfg.all_indexers:
            # Some indexers require apikey even for caps
            try:
                resp = http_get(indexer.api_url({"t": "caps"}))
                results[indexer.name] = parse_response(resp.text).root
            except Exception:
                results[indexer.name] = None
        return results

    def _skip_if_error(self, root, name):
        """Skip if the caps response is an error (e.g. rate limit) or unparseable."""
        if root is None:
            pytest.skip(f"{name}: caps request failed or was not XML")
        if root.tag == "error":
            code = root.get("code", "?")
            desc = root.get("description", "")
            pytest.skip(f"{name}: caps returned error {code}: {desc}")

    def test_caps_has_server_element(self, caps_responses):
        for name, root in caps_responses.items():
            self._skip_if_error(root, name)
            server = root.find("server")
            assert server is not None, f"{name}: missing <server> element"
            assert server.get("title"), f"{name}: <server> missing title"

    def test_caps_has_limits(self, caps_responses):
        for name, root in caps_responses.items():
            self._skip_if_error(root, name)
            limits = root.find("limits")
            assert limits is not None, f"{name}: missing <limits> element"
            assert limits.get("max"), f"{name}: <limits> missing max"
            assert limits.get("default"), f"{name}: <limits> missing default"

    def test_caps_has_searching(self, caps_responses):
        for name, root in caps_responses.items():
            self._skip_if_error(root, name)
            searching = root.find("searching")
            assert searching is not None, f"{name}: missing <searching>"

            for tag in ("search", "tv-search", "movie-search"):
                el = searching.find(tag)
                assert el is not None, f"{name}: missing <{tag}>"
                assert el.get("available") == "yes", f"{name}: {tag} not available"

    def test_caps_searching_supported_params(self, cfg, caps_responses):
        """The target advertises the id params Sonarr/Radarr search with."""
        name = cfg.target.name
        root = caps_responses[name]
        self._skip_if_error(root, name)
        searching = root.find("searching")
        assert searching is not None, f"{name}: missing <searching>"

        tv = searching.find("tv-search")
        tv_params = set(tv.get("supportedParams", "").split(","))
        for required in ["q", "tvdbid", "season", "ep"]:
            assert required in tv_params, (
                f"{name} tv-search missing '{required}' in supportedParams"
            )

        movie = searching.find("movie-search")
        movie_params = set(movie.get("supportedParams", "").split(","))
        for required in ["q", "imdbid"]:
            assert required in movie_params, (
                f"{name} movie-search missing '{required}' in supportedParams"
            )

    def test_caps_has_categories(self, caps_responses):
        for name, root in caps_responses.items():
            self._skip_if_error(root, name)
            cats = root.find("categories")
            assert cats is not None, f"{name}: missing <categories>"
            assert len(cats.findall("category")) > 0, f"{name}: no categories defined"

    def test_caps_has_standard_categories(self, caps_responses):
        """Movies (2000) and TV (5000) parent categories."""
        for name, root in caps_responses.items():
            self._skip_if_error(root, name)
            cats = root.find("categories")
            if cats is None:
                pytest.skip(f"{name}: no categories element")
            cat_ids = {c.get("id") for c in cats.findall("category")}
            assert "2000" in cat_ids, f"{name}: missing Movies (2000) category"
            assert "5000" in cat_ids, f"{name}: missing TV (5000) category"

    def test_caps_has_hd_subcategories(self, caps_responses):
        """HD subcategories (2040, 5040)."""
        for name, root in caps_responses.items():
            self._skip_if_error(root, name)
            cats = root.find("categories")
            if cats is None:
                pytest.skip(f"{name}: no categories element")
            subcat_ids = {
                sub.get("id")
                for cat in cats.findall("category")
                for sub in cat.findall("subcat")
            }
            assert "2040" in subcat_ids, f"{name}: missing Movies HD (2040)"
            assert "5040" in subcat_ids, f"{name}: missing TV HD (5040)"


# ── TV search ───────────────────────────────────────────────────────────────


class TestTVSearch:
    """t=tvsearch parity across indexers."""

    @pytest.fixture(scope="class")
    def tv_responses(self, cfg):
        return fetch_all(
            cfg.all_indexers,
            [
                (s["name"], {"t": "tvsearch", "tvdbid": s["tvdbid"], "limit": 5})
                for s in TV_SHOWS
            ],
        )

    def test_tv_response_is_valid_rss(self, tv_responses):
        for indexer_name, shows in tv_responses.items():
            for show_name, resp in shows.items():
                if resp.is_error and resp.error_code == 100:
                    pytest.skip(f"{indexer_name}: auth error")
                assert resp.root is not None, (
                    f"{indexer_name}/{show_name}: failed to fetch or parse XML"
                )
                if resp.root.tag == "error":
                    continue  # auth/parameter errors are valid XML
                assert resp.root.tag == "rss", (
                    f"{indexer_name}/{show_name}: root is <{resp.root.tag}>, expected <rss>"
                )
                assert resp.root.get("version") == "2.0", (
                    f"{indexer_name}/{show_name}: RSS version not 2.0"
                )

    def test_tv_response_has_newznab_namespace(self, tv_responses):
        for indexer_name, shows in tv_responses.items():
            for show_name, resp in shows.items():
                if resp.root is None or resp.root.tag == "error":
                    continue
                # ElementTree inlines namespaces, so check the raw XML
                assert "newznab" in resp.raw_xml, (
                    f"{indexer_name}/{show_name}: newznab namespace not declared"
                )

    def test_tv_response_has_channel(self, tv_responses):
        for indexer_name, shows in tv_responses.items():
            for show_name, resp in shows.items():
                if resp.root is None or resp.root.tag == "error":
                    continue
                assert resp.root.find("channel") is not None, (
                    f"{indexer_name}/{show_name}: missing <channel>"
                )

    def test_tv_response_has_newznab_response_element(self, tv_responses):
        """Must have <newznab:response offset="N" total="N"/>."""
        for indexer_name, shows in tv_responses.items():
            for show_name, resp in shows.items():
                if resp.root is None or resp.root.tag == "error":
                    continue
                assert resp.offset is not None, (
                    f"{indexer_name}/{show_name}: missing newznab:response offset"
                )
                assert resp.total is not None, (
                    f"{indexer_name}/{show_name}: missing newznab:response total"
                )

    def test_tv_items_have_required_elements(self, tv_responses):
        """Each item must have title, guid, pubDate and an NZB enclosure."""
        for indexer_name, shows in tv_responses.items():
            for show_name, resp in shows.items():
                for item in resp.items:
                    where = f"{indexer_name}/{show_name}"
                    assert item.title, f"{where}: item missing <title>"
                    assert item.guid, f"{where}: '{item.title}' missing <guid>"
                    assert item.pub_date, f"{where}: '{item.title}' missing <pubDate>"
                    assert item.enclosure_url, f"{where}: '{item.title}' missing <enclosure>"
                    assert item.enclosure_type == "application/x-nzb", (
                        f"{where}: enclosure type is '{item.enclosure_type}', "
                        f"expected 'application/x-nzb'"
                    )

    def test_tv_items_have_category_attr(self, cfg, tv_responses):
        """Items need newznab:attr name='category'; without it Sonarr/Radarr misparse."""
        missing_cat = []
        wrong_cat = []
        for indexer_name, shows in tv_responses.items():
            for show_name, resp in shows.items():
                for item in resp.items:
                    cats = get_attrs(item, "category")
                    if not cats:
                        missing_cat.append((indexer_name, f"{show_name}: '{item.title}'"))
                    elif not any(c.startswith("5") for c in cats):
                        wrong_cat.append(f"{indexer_name}/{show_name}: '{item.title}' {cats}")

        if missing_cat:
            print(f"\n  {len(missing_cat)} items MISSING category attribute:")
            for idx, m in missing_cat[:10]:
                print(f"  {idx}/{m}")
        if wrong_cat:
            print(f"\n  WARNING: {len(wrong_cat)} tvsearch results with non-TV categories:")
            for m in wrong_cat[:10]:
                print(f"  {m}")

        # Hard-fail only for the target
        target_missing = [m for idx, m in missing_cat if idx == cfg.target.name]
        assert not target_missing, (
            f"{cfg.target.name} has {len(target_missing)} items with no category "
            f"attribute; this breaks Sonarr/Radarr"
        )

    def test_tv_items_have_size_attr(self, tv_responses):
        """Items must have newznab:attr name='size'."""
        for indexer_name, shows in tv_responses.items():
            for show_name, resp in shows.items():
                for item in resp.items:
                    size = get_attr(item, "size")
                    assert size is not None, (
                        f"{indexer_name}/{show_name}: '{item.title}' missing size attribute"
                    )
                    assert int(size) > 0, (
                        f"{indexer_name}/{show_name}: '{item.title}' has zero/negative size"
                    )

    def test_tv_items_enclosure_length_matches_size(self, tv_responses):
        for indexer_name, shows in tv_responses.items():
            for show_name, resp in shows.items():
                for item in resp.items:
                    size = get_attr(item, "size")
                    if size and item.enclosure_length:
                        assert item.enclosure_length == int(size), (
                            f"{indexer_name}/{show_name}: '{item.title}' enclosure "
                            f"length ({item.enclosure_length}) != size attr ({size})"
                        )

    def test_tv_target_returns_results(self, cfg, tv_responses):
        """The target returns results for most of the popular shows."""
        target = tv_responses.get(cfg.target.name, {})
        with_results = sum(1 for r in target.values() if r.items)
        assert with_results >= 5, (
            f"{cfg.target.name} returned results for only {with_results}/"
            f"{len(TV_SHOWS)} TV shows; expected at least 5"
        )

    def test_tv_target_quality_attrs(self, cfg, strict_attrs, tv_responses):
        """Optional: resolution/source/video attrs (most indexers omit them)."""
        target = tv_responses.get(cfg.target.name, {})
        items = [i for r in target.values() for i in r.items]
        with_quality = [
            i for i in items
            if get_attr(i, "resolution") or get_attr(i, "source") or get_attr(i, "video")
        ]
        if items:
            soft_check(
                len(with_quality) / len(items) > 0.5,
                f"{cfg.target.name}: {len(with_quality)}/{len(items)} TV items "
                f"have quality attrs",
                strict_attrs,
            )

    def test_tv_target_dual_category(self, cfg, strict_attrs, tv_responses):
        """Optional: both parent and child category ids on items."""
        target = tv_responses.get(cfg.target.name, {})
        items = [i for r in target.values() for i in r.items]
        if items:
            soft_check(
                any(len(get_attrs(i, "category")) >= 2 for i in items),
                f"{cfg.target.name}: no TV items carry parent+child categories",
                strict_attrs,
            )

    def test_tv_reference_indexers_return_results(self, cfg, tv_responses):
        """Informational: warn when no reference has results for a show."""
        for show in TV_SHOWS:
            if not any(
                (r := tv_responses.get(ref.name, {}).get(show["name"]))
                and not r.is_error
                and r.items
                for ref in cfg.references
            ):
                print(f"  WARNING: no reference indexer has results for '{show['name']}'")


# ── Movie search ────────────────────────────────────────────────────────────


class TestMovieSearch:
    """t=movie parity across indexers."""

    @pytest.fixture(scope="class")
    def movie_responses(self, cfg):
        return fetch_all(
            cfg.all_indexers,
            [
                (m["name"], {"t": "movie", "imdbid": m["imdbid"], "limit": 5})
                for m in MOVIES
            ],
        )

    def test_movie_response_is_valid_rss(self, movie_responses):
        for indexer_name, movies in movie_responses.items():
            for movie_name, resp in movies.items():
                if resp.is_error and resp.error_code == 100:
                    pytest.skip(f"{indexer_name}: auth error")
                assert resp.root is not None, (
                    f"{indexer_name}/{movie_name}: failed to fetch or parse XML"
                )
                if resp.root.tag == "error":
                    continue
                assert resp.root.tag == "rss", (
                    f"{indexer_name}/{movie_name}: root is <{resp.root.tag}>"
                )

    def test_movie_response_has_newznab_response(self, movie_responses):
        for indexer_name, movies in movie_responses.items():
            for movie_name, resp in movies.items():
                if resp.root is None or resp.root.tag == "error":
                    continue
                assert resp.total is not None, (
                    f"{indexer_name}/{movie_name}: missing newznab:response total"
                )

    def test_movie_items_have_required_elements(self, movie_responses):
        for indexer_name, movies in movie_responses.items():
            for movie_name, resp in movies.items():
                for item in resp.items:
                    where = f"{indexer_name}/{movie_name}"
                    assert item.title, f"{where}: item missing <title>"
                    assert item.guid, f"{where}: '{item.title}' missing <guid>"
                    assert item.enclosure_url, f"{where}: '{item.title}' missing <enclosure>"
                    assert item.enclosure_type == "application/x-nzb", (
                        f"{where}: enclosure type '{item.enclosure_type}'"
                    )

    def test_movie_items_have_category_attr(self, movie_responses):
        for indexer_name, movies in movie_responses.items():
            for movie_name, resp in movies.items():
                for item in resp.items:
                    cats = get_attrs(item, "category")
                    assert cats, f"{indexer_name}/{movie_name}: '{item.title}' missing category"
                    assert any(c.startswith("2") for c in cats), (
                        f"{indexer_name}/{movie_name}: '{item.title}' no movie "
                        f"category (2xxx), got: {cats}"
                    )

    def test_movie_items_have_size(self, movie_responses):
        zero_sizes = []
        for indexer_name, movies in movie_responses.items():
            for movie_name, resp in movies.items():
                for item in resp.items:
                    size = get_attr(item, "size")
                    assert size is not None, (
                        f"{indexer_name}/{movie_name}: '{item.title}' missing size"
                    )
                    if int(size) == 0:
                        zero_sizes.append(f"{indexer_name}/{movie_name}: '{item.title}'")
        if zero_sizes:
            print(f"\n  WARNING: {len(zero_sizes)} items with size=0:")
            for z in zero_sizes[:5]:
                print(f"    {z}")

    def test_movie_target_returns_results(self, cfg, movie_responses):
        target = movie_responses.get(cfg.target.name, {})
        without = [
            m["name"] for m in MOVIES if not (target.get(m["name"]) or ParsedResponse("")).items
        ]
        if without:
            print(f"\n  {cfg.target.name} has no results for: {', '.join(without)}")
        with_results = len(MOVIES) - len(without)
        assert with_results >= 3, (
            f"{cfg.target.name} returned results for only {with_results}/"
            f"{len(MOVIES)} movies; expected at least 3"
        )

    def test_movie_target_quality_attrs(self, cfg, strict_attrs, movie_responses):
        """Optional: resolution/source attrs (most indexers omit them)."""
        target = movie_responses.get(cfg.target.name, {})
        items = [i for r in target.values() for i in r.items]
        with_quality = [i for i in items if get_attr(i, "resolution") or get_attr(i, "source")]
        if items:
            soft_check(
                len(with_quality) / len(items) > 0.5,
                f"{cfg.target.name}: {len(with_quality)}/{len(items)} movie items "
                f"have quality attrs",
                strict_attrs,
            )

    def test_movie_target_dual_category(self, cfg, strict_attrs, movie_responses):
        """Optional: both parent and child category ids on items."""
        target = movie_responses.get(cfg.target.name, {})
        items = [i for r in target.values() for i in r.items]
        if items:
            soft_check(
                any(len(get_attrs(i, "category")) >= 2 for i in items),
                f"{cfg.target.name}: no movie items carry parent+child categories",
                strict_attrs,
            )


# ── Structural parity ───────────────────────────────────────────────────────


class TestStructuralParity:
    """Cross-indexer structural checks on one sample feed per indexer."""

    @pytest.fixture(scope="class")
    def sample_tv(self, cfg):
        """One tvsearch per indexer, trying shows until one returns results."""
        results = {}
        candidates = [121361, 81189, 305288, 392256, 371572, 355567]
        for indexer in cfg.all_indexers:
            for tvdbid in candidates:
                try:
                    resp = fetch_api(indexer, {"t": "tvsearch", "tvdbid": tvdbid, "limit": 5})
                except Exception as e:
                    resp = error_response(e)
                results[indexer.name] = resp
                if resp.items:
                    break
        return results

    @pytest.fixture
    def target_sample(self, cfg, sample_tv):
        resp = sample_tv.get(cfg.target.name)
        if not resp or not resp.items:
            pytest.skip(f"{cfg.target.name} returned no results")
        return resp

    def test_all_indexers_use_rss_20(self, sample_tv):
        for name, resp in sample_tv.items():
            if resp.root is None or resp.root.tag == "error":
                continue
            assert resp.root.get("version") == "2.0", f"{name}: not RSS 2.0"

    def test_all_indexers_have_channel_title(self, sample_tv):
        for name, resp in sample_tv.items():
            if resp.root is None or resp.root.tag == "error":
                continue
            assert resp.channel_title, f"{name}: missing channel title"

    def test_all_indexers_have_pagination(self, sample_tv):
        for name, resp in sample_tv.items():
            if resp.root is None or resp.root.tag == "error":
                continue
            assert resp.total is not None, f"{name}: missing total in response"
            assert resp.offset is not None, f"{name}: missing offset in response"

    def test_target_emits_core_attrs(self, cfg, target_sample):
        """size (and category) on every item."""
        missing = []
        for item in target_sample.items:
            if "size" not in item.attrs:
                missing.append(f"'{item.title}' missing 'size'")
            if "category" not in item.attrs:
                print(f"\n  {cfg.target.name}: '{item.title}' missing category attr")
        assert not missing, f"{cfg.target.name} core attr issues: {missing}"

    def test_target_password_attr(self, cfg, strict_attrs, target_sample):
        """Optional: password attr ('0', '1' or a password); Sonarr/Radarr default it."""
        for item in target_sample.items:
            pw = get_attr(item, "password")
            soft_check(
                pw is not None and len(pw) > 0,
                f"{cfg.target.name}: '{item.title}' has no usable password attr",
                strict_attrs,
            )

    def test_target_extra_attrs(self, cfg, strict_attrs, target_sample):
        """Optional: files, poster, group, usenetdate."""
        for item in target_sample.items:
            missing = [a for a in ("files", "poster", "group", "usenetdate") if a not in item.attrs]
            soft_check(
                not missing,
                f"{cfg.target.name}: '{item.title}' lacks optional attrs {missing}",
                strict_attrs,
            )

    def test_target_pub_date_format(self, cfg, target_sample):
        """pubDate is RFC 2822."""
        for item in target_sample.items:
            assert item.pub_date, f"'{item.title}' missing pubDate"
            try:
                parsedate_to_datetime(item.pub_date)
            except Exception:
                pytest.fail(
                    f"{cfg.target.name}: '{item.title}' pubDate '{item.pub_date}' "
                    f"is not valid RFC 2822"
                )

    def test_target_usenetdate_format(self, cfg, target_sample):
        """usenetdate attr, where present, is RFC 2822."""
        for item in target_sample.items:
            usenet_date = get_attr(item, "usenetdate")
            if usenet_date:
                try:
                    parsedate_to_datetime(usenet_date)
                except Exception:
                    pytest.fail(
                        f"{cfg.target.name}: '{item.title}' usenetdate "
                        f"'{usenet_date}' is not valid RFC 2822"
                    )


# ── Error handling ──────────────────────────────────────────────────────────


class TestErrorHandling:
    """Error response parity."""

    def test_unknown_function_returns_error(self, cfg):
        """An unknown t= function returns an error (202, 203 or 300)."""
        resp = http_get(cfg.target.api_url({"t": "nonexistent_function"}))
        parsed = parse_response(resp.text)
        assert parsed.is_error, f"{cfg.target.name}: no error for unknown function"
        assert parsed.error_code in UNKNOWN_FUNCTION_CODES, (
            f"{cfg.target.name}: error code {parsed.error_code}, "
            f"expected one of {UNKNOWN_FUNCTION_CODES}"
        )

    @pytest.mark.auth
    def test_missing_apikey_returns_error(self, cfg):
        """A request with no API key returns an error (100, 102 or 403)."""
        for indexer in cfg.all_indexers:
            resp = http_get(f"{indexer.base_url}?t=search&q=test")
            parsed = parse_response(resp.text)
            assert parsed.is_error, f"{indexer.name}: no error for missing apikey"
            assert parsed.error_code in (100, 102, 403), (
                f"{indexer.name}: error code {parsed.error_code}, "
                f"expected 100, 102, or 403. Desc: {parsed.error_desc}"
            )

    @pytest.mark.auth
    def test_invalid_apikey_returns_error(self, cfg):
        """A request with a wrong API key returns an error."""
        for indexer in cfg.all_indexers:
            wrong = dataclasses.replace(indexer, api_key="wrong")
            resp = http_get(wrong.api_url({"t": "search", "q": "test"}))
            parsed = parse_response(resp.text)
            assert parsed.is_error, f"{indexer.name}: no error for invalid apikey"


# ── Text search ─────────────────────────────────────────────────────────────


class TestTextSearch:
    """t=search text query parity."""

    @pytest.fixture(scope="class")
    def text_search_responses(self, cfg):
        results = fetch_all(
            cfg.all_indexers, [("q", {"t": "search", "q": "1080p bluray", "limit": 5})]
        )
        return {name: per["q"] for name, per in results.items()}

    def test_text_search_returns_results(self, text_search_responses):
        for name, resp in text_search_responses.items():
            if resp.is_error:
                continue
            assert resp.total is not None and resp.total > 0, (
                f"{name}: text search returned no results for '1080p bluray'"
            )

    def test_text_search_items_valid(self, text_search_responses):
        for name, resp in text_search_responses.items():
            for item in resp.items:
                assert item.title, f"{name}: item missing title"
                assert item.enclosure_url, f"{name}: '{item.title}' missing enclosure"
                size = get_attr(item, "size")
                assert size and int(size) > 0, f"{name}: '{item.title}' missing/zero size"


# ── Pagination ──────────────────────────────────────────────────────────────


class TestPagination:
    """Pagination behaviour of the target."""

    def test_offset_parameter_works(self, cfg):
        """offset=0 and offset=5 return different pages with the same total."""
        page1 = fetch_api(cfg.target, {"t": "search", "q": "1080p", "limit": 5, "offset": 0})
        page2 = fetch_api(cfg.target, {"t": "search", "q": "1080p", "limit": 5, "offset": 5})
        if page1.is_error or page2.is_error:
            pytest.skip(f"{cfg.target.name} search returned errors")

        # total is the full match count, so both pages report the same value
        assert page1.total == page2.total, (
            f"Total mismatch: page1={page1.total}, page2={page2.total}"
        )
        if page1.total and page1.total > 5:
            assert {i.title for i in page1.items} != {i.title for i in page2.items}, (
                "Offset pagination returned identical results"
            )

    def test_limit_parameter_works(self, cfg):
        resp = fetch_api(cfg.target, {"t": "search", "q": "1080p", "limit": 2})
        if resp.is_error:
            pytest.skip(f"{cfg.target.name} search returned error")
        assert len(resp.items) <= 2, f"Requested limit=2 but got {len(resp.items)} items"

    def test_offset_reflected_in_response(self, cfg):
        resp = fetch_api(cfg.target, {"t": "search", "q": "1080p", "limit": 5, "offset": 10})
        if resp.is_error:
            pytest.skip(f"{cfg.target.name} search returned error")
        assert resp.offset == 10, f"Response offset is {resp.offset}, expected 10"


# ── Attribute report ────────────────────────────────────────────────────────


class TestAttributeReport:
    """Which newznab attributes each indexer emits (informational)."""

    def test_attribute_coverage_report(self, cfg, capsys):
        results = fetch_all(
            cfg.all_indexers, [("got", {"t": "tvsearch", "tvdbid": 121361, "limit": 3})]
        )
        indexer_attrs = {
            name: {a for item in per["got"].items for a in item.attrs}
            for name, per in results.items()
        }
        all_attrs = set().union(*indexer_attrs.values())

        with capsys.disabled():
            print("\n\n=== Newznab attribute coverage (Game of Thrones tvsearch) ===")
            print(f"{'Attribute':<20} " + "".join(f"{n:<15} " for n in indexer_attrs))
            print("-" * (21 + 16 * len(indexer_attrs)))
            for attr in sorted(all_attrs):
                row = "".join(
                    f"{'YES' if attr in a else '---':<15} " for a in indexer_attrs.values()
                )
                print(f"{attr:<20} {row}")
            print()
