# newznab-parity

A pytest suite that checks a Newznab indexer's API against one or more
reference indexers, to find where its responses differ from what Sonarr and
Radarr expect.

You configure one **target** (the indexer under test) and any number of
**references** (established Newznab indexers you have accounts on). Every check
runs against the live APIs. Most checks apply to all indexers, so a failure on
a reference too usually means the expectation is wrong, not the target.

## What it checks

| Area | Tests | What a failure means |
|---|---|---|
| Caps (`t=caps`) | `<server>`, `<limits>`, `<searching>` with search/tv-search/movie-search available, target advertises `q,tvdbid,season,ep` and `q,imdbid`, categories 2000/5000 and HD subcats 2040/5040 | Sonarr/Radarr read caps when you add the indexer; missing params mean they fall back to text search or skip ID search |
| TV search (`t=tvsearch&tvdbid=`) | 12 popular shows: valid RSS 2.0, newznab namespace, `<channel>`, `<newznab:response offset total>`, items with title/guid/pubDate/NZB enclosure, `category` attr in 5xxx, `size` attr > 0 and equal to enclosure length, target returns results for ≥ 5 shows | This is what Sonarr sends for an automatic or interactive search |
| Movie search (`t=movie&imdbid=`) | 12 popular movies: the same structure checks, 2xxx categories, target returns results for ≥ 3 | This is what Radarr sends |
| Text search (`t=search&q=`) | results, and every item has a title, enclosure and `size` attr | Used by RSS sync, manual search and the fallback when IDs are missing |
| Structure | RSS 2.0, channel title, pagination element on every indexer; target emits `size`, RFC 2822 `pubDate` and `usenetdate` | Parsing errors in the *arr apps |
| Pagination | `offset=0` and `offset=5` give different pages with the same `total`; `limit=2` caps items; response `offset` echoes the request | Sonarr/Radarr page through results using `total` and `offset`; a `total` that changes per page breaks paging |
| Errors | unknown `t=` returns an error 202, 203 or 300; *(opt-in)* missing or wrong API key returns an error | Clean errors let the apps report the problem instead of failing to parse |
| Attribute report | a table of the `newznab:attr` names each indexer emits | Informational |

### Optional attributes

`password`, `group`, `files`, `poster`, quality attrs (`resolution`, `source`,
`video`) and dual parent+child categories are **optional**: well-known indexers
differ on them and Sonarr/Radarr cope without them. By default the suite only
warns when the target lacks them. Pass `--strict-attrs` to make them failures.

### Choosing references

Use indexers that serve their own Newznab API directly. A proxy such as
Prowlarr rewrites the feed (for example RSS 1.0, no `offset`, no
`newznab:attr size`), so it is a fair reference for *search behaviour* but not
for *feed shape*.

## Setup

Python 3.9 or later.

```sh
git clone https://github.com/TheDancingDeveloper-org/newznab-parity
cd newznab-parity
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
```

## Configuration

Nothing is hard-coded. Configure with environment variables:

```sh
export NEWZNAB_TARGET_URL=https://indexer.example/api
export NEWZNAB_TARGET_KEY=...           # your API key for the target
export NEWZNAB_TARGET_NAME=MyIndexer    # optional, used in messages
export NEWZNAB_REF_1_URL=https://reference-one.example/api
export NEWZNAB_REF_1_KEY=...
export NEWZNAB_REF_1_NAME=ReferenceOne  # optional
# NEWZNAB_REF_2_* ... NEWZNAB_REF_9_*; NEWZNAB_*_EXTENDED=1 adds extended=1
```

or with a YAML file (see [`config.example.yaml`](config.example.yaml)), passed
as `--parity-config=config.yaml` or `NEWZNAB_PARITY_CONFIG=config.yaml`. Values like
`${VAR}` in the file are read from the environment, so keys need not be stored
in it. `config.yaml` is git-ignored.

With nothing configured, every test is skipped.

## Usage

```sh
pytest                       # whole suite
pytest -v                    # one line per test
pytest -k tv                 # TV tests only (also: movie, caps, pagination, text)
pytest --parity-config=config.yaml   # use "=": a separate path argument changes pytest's rootdir
pytest --request-delay 3     # seconds between requests (default 1)
pytest --strict-attrs        # optional attributes become failures
pytest --run-auth-tests      # add the bad-API-key tests (read the warning below)
```

A full run makes roughly 30 requests per indexer, plus the pagination and
error checks against the target. Mind each indexer's daily API limit.

## ⚠ API key lockout

The missing-key and invalid-key tests send requests with no key or a wrong key.
Some indexers count these as failed logins and **lock out your key or IP**
(one reference returned error 102 for several minutes after them). They are
therefore **off by default**. With `--run-auth-tests` they run, and always run
last, so a lockout cannot spoil the rest of the run. Prefer a spare key or an
indexer you control.

## Licence

MIT. See [LICENSE](LICENSE).
