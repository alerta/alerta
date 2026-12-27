## v9.4.0 (2026-12-28)

Security release. Several fixes change behaviour that some deployments rely on: read the breaking changes before upgrading.

### BREAKING CHANGE

- **IDs:** a client-chosen `id` (alert, heartbeat, blackout, API key, user, customer, permission or group, and alerts from custom webhooks) must match `[A-Za-z0-9_.:-]{1,128}` and not be `.` or `..`; otherwise 400. A missing or empty `id` is still generated. Existing records keep their IDs.
- **Short IDs:** an exact ID always wins, and a prefix is tried only for 8-character IDs. PostgreSQL used to match a prefix of any length.
- **Bulk actions:** the Celery task takes a new `customers` argument. Upgrade workers and web servers together.
- **HMAC (Hawk):** signed requests get the new `HMAC_AUTH_SCOPES` setting, by default `['admin:alerts']`, instead of full admin, and replayed requests get 401. If you use HMAC credentials for more than forwarding alerts, set `HMAC_AUTH_SCOPES` accordingly.
- **API keys:** a key's ID no longer authenticates, and only `admin:keys` can choose a key's value.
- **Delegated admins** (`admin:users`, `admin:groups`, `admin:perms`): cannot give anyone, through roles, login, e-mail, `ADMIN_USERS`, group names or permissions, a scope they do not hold themselves, and cannot change or delete a user who has such a scope. An `admin:users` admin now needs every scope that the users they manage hold, e.g. `read` and `write`. `PUT /perm/<id>` caps scopes as `POST /perm` does.
- **`GET /management/properties`** needs `admin` and shows secrets as `********`.
- **Disabled users** get 403 on every authentication method, including existing tokens and API keys. **Deleted users'** tokens get 401, and deleting a user deletes their API keys. Keys for names with no user record, such as service keys from `alertad key --username`, keep working.
- **Customer views:** with `ALLOW_READONLY` and `CUSTOMER_VIEWS`, anonymous callers see no alerts, heartbeats, blackouts, environments or services. `/environments` and `/services` list only the caller's customers' names. `GET /group/<id>/users` needs `admin:groups`, and with `CUSTOMER_VIEWS` so do `GET /groups` and `GET /group/<id>`.
- **SAML:** the token is posted only to the API's own origin, the origin of `DASHBOARD_URL` or an origin in `CORS_ORIGINS` (`'*'` does not count). Deployments with `CORS_ORIGINS = ['*']` must set `DASHBOARD_URL`.
- **OpenID Connect:** a missing `email_verified` claim now means unverified. An unverified e-mail address does not link to an existing account (403), and grants no `ADMIN_USERS` admin role, `ALLOWED_EMAIL_DOMAINS` domain or customer. Microsoft Entra ID never sends the claim: single-tenant deployments can set the new `OIDC_ASSUME_EMAIL_VERIFIED = True`. Do not set it for multi-tenant applications.
- **Alert status:** a client can no longer create an alert with the suppressed status (`blackout`, or `OOSRV` with ISA 18.2); it is reset to the default status before the plugins run.
- **JSONP** is removed: `callback=` is ignored.
- **Paging:** a `page-size` or `limit` of 0 or less gives 400, and larger values are capped at the new `MAX_PAGE_SIZE` (default 1000).
- **E-mail addresses** need exactly one `@`, and login, sign-up and password reset give 400 for a non-string user name, e-mail or password.

### Fix

- **security**: change, delete and read notes of records by their exact ID only, and look alerts up within the caller's customers in the bulk action task (GHSA-c795-jjp4-3frg)
- **security**: encode IDs in the forwarder's peer URLs and refuse unsafe ones; limit HMAC-signed requests to `HMAC_AUTH_SCOPES` and refuse replays (GHSA-pfjq-h54m-fvfr)
- **security**: delegated admin scopes cannot grant more than the caller holds (GHSA-55r7-jr4p-w6f4)
- **security**: SAML posts the token only to an allowed origin, and reports a failed user creation (GHSA-xx9x-q85q-6fx6)
- **security**: deleted and disabled users lose API access (GHSA-3q32-87f6-5w56)
- **security**: OpenID Connect trusts only verified e-mail addresses (GHSA-rxpq-mcxh-pp6g)
- **security**: a client-supplied suppressed status no longer skips pre-receive plugins (GHSA-78pq-cvgm-hxp8)
- **security**: close cross-customer disclosures in anonymous read-only access, environments, services, groups, MongoDB note edits and the healthcheck (GHSA-83h4-xjph-75qj)
- **security**: hide database and exception detail in 500 responses
- **security**: redact passwords, keys and tokens in request logs, and in the audit trail when `AUDIT_LOG_REDACT` is on
- **security**: do not echo a rejected API key in the 401 response
- **security**: return 401 for every invalid JWT, and refuse tokens without `exp`
- **security**: anchor the default CORS origin pattern
- **security**: the MCP server refuses IDs with path, query or escape characters
- invalid regular expressions in filters give 400, and negative housekeeping thresholds give 400

### Feat

- warn at start-up when anyone can sign up and get the default roles

### Upgrade notes

- Records created before 9.4.0 can have IDs that 9.4.0 would refuse. Find them with `SELECT id FROM alerts WHERE id !~ '^[A-Za-z0-9_.:-]{1,128}$'` (PostgreSQL; also `heartbeats`, `blackouts`, `users`, `keys`) or `db.alerts.find({_id: {$not: /^[A-Za-z0-9_.:-]{1,128}$/}})` (MongoDB).
- API keys of users deleted before 9.4.0 are not removed. Review keys whose user no longer exists.

## v9.3.1 (2026-12-26)

### BREAKING CHANGE

- Without `EMAIL_VERIFICATION`, users cannot change their own e-mail address: `PUT /user/me` returns 403. An admin can still change it (GHSA-jcrx-9rvj-6fmf).

### Fix

- **security**: sign-up uses only `name`, `email`, `password`, `text` and `attributes`, so a sign-up can no longer choose its own login, customer or admin role (GHSA-wff3-66r4-hqq2)
- **security**: take an e-mail address's domain from after its last `@`, and a domain from a `DOMAIN\user` login only when the login is not the e-mail address (GHSA-wff3-66r4-hqq2)
- **security**: a confirmation or reset link works only for the address it was sent to, and changing the address clears it (GHSA-jcrx-9rvj-6fmf)
- **security**: a blackout created through the Telegram webhook gets the alert's customer and the caller as its user (GHSA-8w97-hj9p-vqhf)

## v9.3.0 (2026-12-23)

### BREAKING CHANGE

- Python 3.11 or later is required (#2107).
- With `AUTH_REQUIRED = True`, the server refuses to start while `SECRET_KEY` is unset, empty or `changeme`. Set a random `SECRET_KEY` before upgrading; the alerta-web Docker image already generates one (#2103).
- `PUT /user/me` needs `currentPassword` to change your own password or e-mail: 400 without it, 403 if it is wrong (#2114). python-alerta-client 8.6.0 sends it with `alerta me --current-password`.
- `PUT /alert/{id}/status` and `PUT /_bulk/alerts/status` return 400 for a status the alarm model does not define (#2123).

### Feat

- **auth**: exchange an OpenID Connect access token for an Alerta token at `/auth/openid` and the other OIDC endpoints; off unless `OIDC_ACCEPT_ACCESS_TOKENS = True` (#2105)
- **auth**: `GET /auth/proxy` issues a token to a user authenticated by a proxy (`AUTH_PROXY`), so the web UI can log in silently (#2124)
- `OIDC_SCOPES` setting for the scopes the web UI requests, e.g. `groups` for Dex (#2122)
- `search` parameter on `GET /alerts` and the endpoints built on its filters: a case-insensitive match on any alert field or attribute value (#2117)
- page `GET /alerts/history` (`page`, `page-size`, `total`, `more`) and filter it by history time with `from-date` and `to-date` (#2119)
- `TAGS_ON_DUPLICATE = 'replace'` replaces a duplicate alert's tags instead of merging them (#2118)
- `HISTORY_ON_DUPLICATE` adds a `duplicate` history entry for every duplicate alert (#2120)
- `PROMETHEUS_TEXT_ANNOTATIONS` chooses which Prometheus annotations become the alert text (#2121)
- `REQUIRE_NOTE_FOR_ACTIONS` makes the listed actions, e.g. `close`, need a note (#2125)
- **acked_by**: keep the ack text in an `ack-text` attribute (#2116)

### Fix

- allow `:` in passwords for HTTP Basic auth (#2100)
- end an alert's blackout status when the blackout ends; housekeeping no longer returns 500 under ISA 18.2 (#2101)
- housekeeping no longer un-expires acked or shelved alerts (#2102)
- correlate with exactly one alert when several match (#2115)
- Celery bulk actions work with the default plugins, and a plugin's change to one alert's action no longer carries over to the next alert (#2127)
- **mcp**: `create_api_key` no longer returns the new key's secret (#2127)
- **deps**: bump python-dateutil to 4.0.0 (#2110)

## v9.2.0 (2026-12-20)

### Feat

- **mcp**: add an MCP server, `alerta-mcp`, for LLMs and MCP clients (#2053). Install with `pip install 'alerta-server[mcp]'` and set `ALERTA_ENDPOINT` and `ALERTA_API_KEY`. It runs over stdio, and its tools only read unless `ALERTA_MCP_ALLOW` is set to `write`, or to `admin` for users, groups, customers, permissions and API keys (#2097).

### Fix

- reject empty passwords: `POST /user`, sign-up, user updates and password reset need a non-empty password, and login never accepts an empty one. Accounts that have an empty password must have one set by an admin before they can log in (#2098).

Also includes the fixes released in v9.1.3 and v9.1.4.

## v9.1.4 (2026-12-20)

### Fix

- **security**: users cannot change their own e-mail to an `ADMIN_USERS` address (GHSA-cm2h-6c2x-x5p3)

## v9.1.3 (2026-12-20)

### Fix

- return every tag from /alerts/tags (#2074)
- **mongodb**: close the request's own client, not the shared one (#2077)
- no double slash in absolute URLs when the base URL ends in a slash (#2096)

### Perf

- **postgres**: enable autocommit to remove idle-in-transaction on the ingest path (#2065)

## v9.1.2 (2026-12-20)

### BREAKING CHANGE

- Password-reset and e-mail verification links are now built from the new `DASHBOARD_URL` setting, never from request headers. Set `DASHBOARD_URL` to the web UI's URL when upgrading; without it the server refuses to send these e-mails.

### Fix

- **security**: keep request parameters out of Postgres SQL text and MongoDB search filters (GHSA-475x-jwr5-pv97)
- **security**: enforce customer views on heartbeats, blackouts, notes, bulk endpoints, oEmbed and the Grafana webhook, and match IDs literally (GHSA-3j6p-82h2-7v87)
- **security**: only admins may change an API key's user, and key updates keep the expiry (GHSA-p386-v34x-pg9w)
- **security**: build e-mailed links from `DASHBOARD_URL`, not the `Referer` header, and answer `/auth/forgot` the same for every address (GHSA-359x-2985-9wrq)
- use update_many and delete_many for MongoDB bulk tag, untag and delete (#2091)
- return 501 for bulk actions when Celery is not installed (#2092)
- fail sign-up and user creation when the user is not saved (#2093)
- **deps**: bump pymongo from 4.16.0 to 4.20.3 (#2094)

## v9.1.1 (2026-12-19)

### Fix

- **security**: enforce route scope for anonymous read-only access (GHSA-6mmw-cxmg-7xx3)
- **security**: stop trusting App Engine cron headers (GHSA-pvpr-jxjh-r626)
- use signature inspection instead of except TypeError for plugin compat (#2055)

## v9.1.0 (2026-03-28)

### Feat

- add counters for rejected, rate-limited, and blackout alerts (#2049)
- **auth**: add CAS authentication provider (#2045)
- Allow LDAP users with no email set to log in (#2038)
- add SMTP_SKIP_SSL_VERIFY option (#1955)
- add pagination support to environments endpoint (#2029)

### Fix

- remove default query limit cap on internal Postgres queries (#2051)
- blackout matching fails when service/tags are NULL after update (#2050)
- unack fails when ack entry evicted from history by HISTORY_LIMIT (#2048)
- **security**: restrict self-update endpoint to allowlisted fields (#2047)
- add missing StrEnum dependency, replace print with logging, fix schema injection (#2046)
- mongodb querybuilder missing the valid_filter_params check (#2039)
- **security**: parameterize Postgres query parser to prevent SQL injection (#2040)
- **deps**: replace pkg_resources with importlib.metadata (#2041)
- **db**: change keys.count field type from integer to bigint (#1976)

## v9.0.4 (2024-09-04)

### Feat

- implement "post_action" for post processing actions. (#1899)

### Fix

- add setuptools to requirements to make tests pass in 3.12 (#1965)

## v9.0.3 (2024-04-12)

## v9.0.2 (2024-04-09)

### Feat

- Added pagination support to environments endpoint (#1665)
- Add query string for blackouts (#1864)
- Reject alerts that do not regex.fullmatch any configured allowed envi… (#1862)

### Fix

- lint errors on grafana webhook
- **docker**: manifest endpoint build info
- **codescan**: Sanitize username used in ldap filter (#1904)
- **codescan**: info exposure via exception #1 (#1903)
- **codescan**: info exposure via exception (#1902)
- Address breaking change in Python 3.11 for Enums with `str` mixins (#1885)
- issues if last plugin returns none or raises. (#1890)

## v9.0.1 (2023-06-22)

### Feat

- Add support for ACTION_UNACK to ISA 18.2 alarm model (#1715)
- add db schema (#1839)

### Fix

- `token_endpoint_auth_methods_supported` is optional (#1856)

## v9.0.0 (2023-03-17)

### Feat

- Add support for AuthProxy auth (#1657)
- show/hide API server version info (#1821)
- **plugin**: add alertname in labels when annotations.alertname (#1801)
- Add userAgent to audit log (#1656)

### Fix

- Bulk operations did not work properly (#1825)
- Replace FLASK_ENV with FLASK_DEBUG (#1824)
- Change ORDER BY no-op for Postgres 15 (#1820)
- **security**: do not expose exception errors to end users (#1811)
- **auth**: auth bypass via registering when AUTH_PROVIDER != basic (#1782)
- **plugin**: fixes an issue if the last plugin in the order (#1798)
- Do not 400 error if content type not application/json (#1756)
- Keycloak url base (#1683)
- Audit log should handle empty body on http delete (#1655)

### Refactor

- **db**: Use Psql 9.6 syntax for ADD COLUMN (#1653)

### Perf

- Add load test workflow

## v8.7.0 (2021-12-06)

## v8.6.5 (2021-12-05)

### Feat

- Support all OpenID client_secret_* token endpoint auth methods (#1641)

### Fix

- Switch docker build from alpine to debian buster
- Empty blackout values should be null (#1643)
- Allow unack when status set to ack in plugin (#1642)
- Do not hardcode inform severity (#1640)
- Housekeeping config variable precedence (#1639)
- **deps**: PyMongo 4.0 is currently not supported (#1636)

## v8.6.4 (2021-12-01)

### Feat

- Optionally print warnings if db create fails (#1627)
- Use GitHub teams for role lookup (#1625)

### Fix

- Customer lookup failed when no user email (#1629)
- special handling of sorting by custom attributes (#1628)

## v8.6.3 (2021-11-25)

## v8.6.2 (2021-11-21)

## v8.6.1 (2021-11-20)

### Feat

- add uptime stat to prometheus metrics (#1546)

## v8.6.0 (2021-05-20)

### Refactor

- convert formatted strings to f-strings (more) (#1522)
- convert tests to use f-strings (#1521)
- convert formatted strings to f-strings (#1520)

### Feat

- add escalate severity custom action plugin (#1519)
- Add support for user-defined API key (#1518)
- log dismissing notes to alert history (#1507)
- add default blackout duration to config endpoint (#1506)
- support readonly users (#1505)

### Fix

- change housekeeping delete threshold to seconds (#1508)
- config setting default environment for webhooks (#1510)
- read LDAP_BIND_PASSWORD from environment variable (#1509)

## v8.5.0 (2021-04-18)

### Fix

- **grafana**: ensure tags work on multi timeseries alert (#1450) (#1490)
- add related id to note reponse (#1499)
- **deps**: bump lxml from 4.6.2 to 4.6.3 (#1486)

### Refactor

- create "query builders" for all data models (#1446)

### Feat

- support custom top10 report sizes (#1498)
- add alert origin to blackout options (#1497)
- add support for custom auth scopes (#1479)

## v8.4.1 (2021-02-28)

### Fix

- **deps**: bump multiple package dependencies (#1470)

## v8.4.0 (2021-02-27)

### Fix

- **auth**: HMAC was falling thru to catchall if auth required (#1470)
- **tests**: enforce authentication for forwarder test (#1471)
- **deps**: update PyJWT to v2.0.0 (#1441)
- request filter fixes in logging.py (#1442)

### Refactor

- use more enums and class properties (#1444)

### Feat

- **plugin,webhook**: Add support for custom error responses (#1466)
- add pagination support to collection responses (#1443)
- **plugin**: add timeout policy plugin to enforce ack and shelve timeouts (#1410)

## v8.3.3 (2021-01-06)

### Fix

- move root logger config key back to top level (#1438)

## v8.3.2 (2021-01-02)

### Fix

- log level not set correctly if DEBUG enabled (#1437)
- do not override envvar config for GitLab and Keycloak (#1431)

## v8.3.1 (2020-12-13)

### Fix

- **search**: use phrase token when searching arrays (#1426)
- **tests**: only temporarily modify the os.environ (#1423)
- **build**: run tests against correct branch
- read built-in plugin config from env vars (#1422)

### Refactor

- **config**: simplify config settings from env vars (#1424)

## v8.3.0 (2020-12-12)

### Feat

- add allowed environments to config endpoint (#1421)
- add colors for Ack and Shelved statuses (#1420)
- add syslog logging output format (#1417)

### Fix

- remove redundant logging messages
- use string enumerated types where possible (#1419)
- add "X-Request-ID" as CORS header (#1418)
- add requestId to error responses (#1415)
- **webhook**: set alert status from action, not directly (#1409)
- **mongodb**: optional query for raw_data and history (#1408)
- **postgres**: optional query for raw_data and history (#1407)
- set alert heartbeat timeout from alert timeout

### Perf

- **db**: Do not query for rawData or history if not required
