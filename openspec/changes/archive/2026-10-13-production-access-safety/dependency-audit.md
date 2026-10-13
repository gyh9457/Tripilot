# Dependency safety assessment — production-access-safety 5.2

Assessed 2026-10-13. Read-only source/lockfile assessment; only this report was written. Inputs: 2026-10-13 `npm audit --json` and `pip-audit --no-deps --disable-pip` (runtime requirements exported with `uv export --locked --no-dev --no-emit-project`), `frontend/package-lock.json`, `backend/uv.lock`, application source and installed framework code. Audit records are package matches, not proof of exploitable request paths. No exploit was attempted.

## Decision

**No confirmed runtime-reachable high/critical advisory requires a dependency patch for the current application under a non-Windows production filesystem.** Keep the existing package versions for this task. Reassess if deploying on Windows, adding image uploads/optimization sources, enabling MCP OAuth/server functionality, or running a LiteLLM proxy. The delivery discussion targets Linux; validation workstation is macOS and an actual production deployment has not yet been accepted. Windows deployment would make Next.js upgrade mandatory.

This conclusion applies to the supplied audits, not all possible defects. It is backed by the actual triggers below, rather than npm `dev` labels. In particular, shadcn is in dependencies but its JavaScript CLI/MCP stack is not imported by the application; only its stylesheet is imported.

## Frontend framework evidence

- Next.js locked **16.3.1**, sharp **0.35.3**, React/React DOM **19.2.8**. All application pages are App Router pages; no Pages Router, middleware, `use server`, `ImageResponse`, `use cache`, Draft Mode, or `generateStaticParams` use was found.
- `frontend/next.config.ts` contains only the Turbopack root. There are no `images.remotePatterns`, image domains, custom loader, rewrites, or `dangerouslyAllowSVG` settings.
- `/ _next/image` (without the space) is still a framework endpoint even without `next/image` imports. Installed `next/dist/server/image-optimizer.js` checks remote URLs against empty remotePatterns; `match-local-pattern.js` permits local paths when localPatterns is absent. The public directory has five fixed SVG files; app assets include favicon.ico. There is no upload route, route.ts image responder, AVIF asset, or attacker-generated local image route. The optimizer rejects SVG when dangerouslyAllowSVG is false (`image-optimizer.js:1093`). Therefore an attacker cannot supply the AVIF/SVG bytes required by the critical native-library advisories using the checked application routes.
- Trip covers use browser `<img>` elements (`frontend/src/components/trips/plan-day-section.tsx`), not server-side optimization. Changing a cover URL does not send it through sharp.

| Next advisory | Exact smallest fixed 16.x | Current trigger assessment |
| --- | --- | --- |
| [Windows filesystem RCE](https://github.com/vercel/next.js/security/advisories/GHSA-p293-qw3h-jr36) | 16.3.3 | App Router is present, but Windows filesystem is required. Not reachable on the assessed macOS/non-Windows assumption; mandatory patch if production is Windows. |
| [AVIF image optimization RCE](https://github.com/vercel/next.js/security/advisories/GHSA-2xp9-vwfh-vxw4) | 16.3.3 | Optimizer exists; attacker-controlled AVIF source is absent. |
| [Node ImageResponse RCE](https://github.com/vercel/next.js/security/advisories/GHSA-vcvr-r3jv-pc5j) | 16.3.6 | Requires attacker-controlled SVG values passed to next/og ImageResponse; no such import or route exists. |
| [Image optimization SSRF](https://github.com/vercel/next.js/security/advisories/GHSA-cjq9-62q9-8jv4) | 16.3.8 per reviewed database/audit | Maintainer explicitly says apps without remotePatterns are unaffected; none configured. |
| [Draft Mode cache leak](https://github.com/vercel/next.js/security/advisories/GHSA-3w37-wq28-93x7) | 16.3.8 per audit | Requires Cache Components/useCache plus draft-dependent cached functions; absent. Moderate. |
| [Pages Router SSG/ISR cache poisoning](https://github.com/vercel/next.js/security/advisories/GHSA-4jqv-mc3x-m676) | 16.3.8 | Pages Router absent. Moderate. |
| [Root catch-all cache poisoning](https://github.com/vercel/next.js/security/advisories/GHSA-mcj8-r9mp-w47p) | 16.3.8 per audit | Root catch-all route absent. Moderate. |
| [Metadata dynamicParams bypass](https://github.com/vercel/next.js/security/advisories/GHSA-f87g-xv8r-7p7x) | 16.3.8 | Requires webpack metadata image routes and excluded static params; absent. Moderate. |
| [Development MCP disclosure](https://github.com/vercel/next.js/security/advisories/GHSA-39w2-rjm5-chcv) | 16.3.8 per audit | Development server issue; production script is next start. |

Maintainer September advisories sometimes still show placeholder patch version `16.3.?`; the reviewed advisory database and supplied audit use 16.3.8. Optional future hygiene update: **next 16.3.8**, matching eslint-config-next 16.3.8, and ensure sharp resolves to **0.35.5 or later**. 16.4.0 is npm's proposed available version, not the smallest fixed Next version. No downgrade or audit fix --force is warranted.

Sharp's [libheif advisory](https://github.com/lovell/sharp/security/advisories/GHSA-rgj7-g3m4-5g8c) is fixed in 0.35.4; [librsvg advisory](https://github.com/lovell/sharp/security/advisories/GHSA-wq5f-xc86-pv6w) in 0.35.5. Both need the corresponding malicious image input; neither is found on current application paths.

## Frontend tools and transitive matches

`frontend/src/app/globals.css:3` imports `shadcn/tailwind.css`; no source imports shadcn JavaScript, its MCP SDK, Express, undici, ts-morph, fast-uri, js-yaml, or source-map-js. The lockfile dependency edges place MCP SDK under shadcn, proxy-addr under Express (MCP tooling), fast-uri under Ajv config/schema consumers, undici under shadcn/dotenvx/jsdom, js-yaml under ESLint/cosmiconfig. source-map-js is used by PostCSS/Tailwind build processing. There is no user-uploaded source-map/YAML/glob processing service.

| Locked package(s) | Smallest fixes covering supplied relevant matches | Classification / primary evidence |
| --- | --- | --- |
| @modelcontextprotocol/sdk 1.30.0 | 1.31.0 | shadcn CLI OAuth only; [maintainer advisory](https://github.com/modelcontextprotocol/typescript-sdk/security/advisories/GHSA-6qxp-vccf-f47h). |
| proxy-addr 2.0.7 | 2.0.8 | Needs Express trusted subnet configuration, specifically IPv4-mapped IPv6 short prefix; app runs Next/FastAPI, no Express trust setting. [Maintainer advisory](https://github.com/jshttp/proxy-addr/security/advisories/GHSA-jqcg-44mw-7w3h). |
| undici 7.29.0 | 7.29.1 | CLI/test transitive; no app import, WebSocket, BalancedPool or retry/cache interceptors. [TLS advisory](https://github.com/nodejs/undici/security/advisories/GHSA-w293-vg96-wgc3); other primary URLs in annex. This npm package audit does not establish the status of Node's separately bundled undici. |
| js-yaml 4.3.1 | 4.3.2 | Build/config YAML, no untrusted YAML input. [Maintainer advisory](https://github.com/nodeca/js-yaml/security/advisories/GHSA-2883-xcg3-v3hh). |
| source-map-js 1.2.1 | 1.2.2 | Trusted build source maps only. [Original report](https://github.com/7rulnik/source-map-js/issues/76). |
| brace-expansion 1.1.18 / 5.0.9 | 1.1.21 / 5.0.12 | Lint/file glob processing; no request-controlled glob pattern. [Recursion](https://github.com/juliangruber/brace-expansion/security/advisories/GHSA-qhr7-859c-m2p7), [parseCommaParts](https://github.com/juliangruber/brace-expansion/security/advisories/GHSA-6j4f-fj2g-mc7p). |
| braces 3.0.3 | No published fixed version in supplied advisory | Build globs only. [Original issue](https://github.com/micromatch/braces/issues/70). |
| fast-uri 3.1.5 | 3.1.8 covers all reported issues | Config/schema transitive; not the browser cover-image host allowlist. [Maintainer IPv6 advisory](https://github.com/fastify/fast-uri/security/advisories/GHSA-f65p-4m7j-42xc). |
| eslint-config-next/@next/eslint-plugin-next 16.3.1; @ts-morph/common 0.27.0; ts-morph 26.0.0; fast-glob 3.3.1/3.3.3; micromatch 4.0.8; shadcn 4.18.0 | Parent advisories, not separate vulnerabilities | npm propagates vulnerable child status. Suggested shadcn 1.0.0 and ESLint config 14.2.35 are downgrades, not acceptable recommendations. |
| hono 4.13.3; ip-address 10.5.0; qs 6.15.3; postcss-selector-parser 7.1.5 | 4.13.7; 10.7.1 inferred from range; 6.16.0; 7.1.6 | Moderate tools/config/test matches; no production application usage of affected functions found. Fix targets except published audit bounds require registry confirmation before a future update. |

## Backend evidence

The backend audit contains five vulnerable package names and 20 distinct advisory IDs (duplicate records deduplicated). Actual lock versions match the audit.

| Locked package | Fixed version | Current request-path assessment |
| --- | --- | --- |
| python-jose 3.5.0 | None supplied | **Critical algorithm confusion is unreachable:** `backend/src/infrastructure/auth/jwt.py` always uses HS256 with a configured shared secret and explicitly `algorithms=[ALGORITHM]`; no DER/public asymmetric key or mixed algorithm allowlist. [Original project issue](https://github.com/mpdavis/python-jose/issues/414). |
| ecdsa 0.19.2 | None planned | Transitive python-jose; no ECDSA signing/key generation/ECDH call. HS256 signing does not invoke ECDSA. Maintainer says verification unaffected: [primary advisory](https://github.com/tlsfuzzer/python-ecdsa/security/advisories/GHSA-wj6h-64fc-37mp). |
| PyJWT 2.13.0 | 2.14.0 for most; 2.15.0 for payload-recursion and OKP JWK issues; no fix supplied for options mutation | Application imports jose, not PyJWT. Installed MCP imports PyJWT only in client auth extensions; `mcp_bridge.py` opens fixed Amap URL with API key and calls streamable_http_client(url) with no OAuth provider. LiteLLM proxy JWT handlers exist in installed package but app only calls acompletion; no LiteLLM proxy is started. Thus none of the PyJWT decode/JWK triggers run on app auth paths. Primary advisory links in annex. |
| multidict 6.7.1 | 6.9.1 | Used through aiohttp 3.14.3/LiteLLM. Bug requires reflected items-view union or items-view subtraction; no such call in app or installed aiohttp source was found. Ordinary header/query parsing is insufficient. [Primary advisory](https://github.com/aio-libs/multidict/security/advisories/GHSA-54p9-h82j-f925). |
| urllib3 2.7.0 | 2.8.0 | Requests transitive, not application's HTTP transport: MCP uses httpx2; LLM acompletion uses async transport with stream=False. No application urllib3/requests import, chunked streaming consumption, HTTPS-proxy SSL context customization. [Unbounded chunk line](https://github.com/urllib3/urllib3/security/advisories/GHSA-vxq7-64xx-v4gw), [Deflate loop](https://github.com/urllib3/urllib3/security/advisories/GHSA-gh4c-6fx4-qh6g), [proxy TLS](https://github.com/urllib3/urllib3/security/advisories/GHSA-8988-9cw3-xx77). |

Minimal required patch recommendation: **none under current paths and non-Windows deployment**. Record these accepted reachability decisions. Future dependency maintenance may upgrade patched transitive packages selectively, but migrating JWT libraries or forcing all audit counts to zero would exceed this task and not establish a production risk reduction for the existing paths.

## Advisory inventory

The following inventory preserves all machine findings and exact locked versions. Primary maintainer URLs were opened for the high/critical advisory families described above; moderate-only annex records retain the supplied database URL. Propagated package matches have no independent advisory.

### Frontend

- **@modelcontextprotocol/sdk 1.30.0** (high)
  - [GHSA-6qxp-vccf-f47h](https://github.com/modelcontextprotocol/typescript-sdk/security/advisories/GHSA-6qxp-vccf-f47h): affected `>=1.12.0 <1.31.0`.
- **@next/eslint-plugin-next 16.3.1** (high)
- **@ts-morph/common 0.27.0** (high)
- **brace-expansion 1.1.18, 5.0.9** (high)
  - [GHSA-q2hr-2g5m-vwhr](https://github.com/juliangruber/brace-expansion/security/advisories/GHSA-q2hr-2g5m-vwhr): affected `<1.1.21`.
  - [GHSA-qhr7-859c-m2p7](https://github.com/juliangruber/brace-expansion/security/advisories/GHSA-qhr7-859c-m2p7): affected `<1.1.20`.
  - [GHSA-6j4f-fj2g-mc7p](https://github.com/juliangruber/brace-expansion/security/advisories/GHSA-6j4f-fj2g-mc7p): affected `<1.1.19`.
- **braces 3.0.3** (high)
  - [GHSA-vfj7-8cjw-p6xm](https://github.com/advisories/GHSA-vfj7-8cjw-p6xm): affected `<=3.0.3`.
- **eslint-config-next 16.3.1** (high)
- **fast-glob 3.3.1, 3.3.3** (high)
- **fast-uri 3.1.5** (high)
  - [GHSA-5jgf-p345-68v8](https://github.com/fastify/fast-uri/security/advisories/GHSA-5jgf-p345-68v8): affected `>=3.1.3 <3.1.6`.
  - [GHSA-f65p-4m7j-42xc](https://github.com/fastify/fast-uri/security/advisories/GHSA-f65p-4m7j-42xc): affected `>=3.0.0 <3.1.6`.
  - [GHSA-fph4-wmhf-6fwf](https://github.com/fastify/fast-uri/security/advisories/GHSA-fph4-wmhf-6fwf): affected `>=3.1.2 <3.1.6`.
  - [GHSA-jqff-g426-hqxp](https://github.com/fastify/fast-uri/security/advisories/GHSA-jqff-g426-hqxp): affected `>=3.0.0 <3.1.6`.
  - [GHSA-qw65-cvwx-89v3](https://github.com/fastify/fast-uri/security/advisories/GHSA-qw65-cvwx-89v3): affected `>=3.0.0 <3.1.7`.
  - [GHSA-hrr3-gc8f-f4qj](https://github.com/fastify/fast-uri/security/advisories/GHSA-hrr3-gc8f-f4qj): affected `>=3.0.0 <3.1.8`.
- **hono 4.13.3** (moderate)
  - [GHSA-gqvv-2mrq-wpjv](https://github.com/advisories/GHSA-gqvv-2mrq-wpjv): affected `<4.13.5`.
  - [GHSA-g6gw-c38x-mqfc](https://github.com/advisories/GHSA-g6gw-c38x-mqfc): affected `<4.13.5`.
  - [GHSA-crvj-82cr-hjcx](https://github.com/advisories/GHSA-crvj-82cr-hjcx): affected `<4.13.5`.
  - [GHSA-hxh3-vqpv-xpqv](https://github.com/advisories/GHSA-hxh3-vqpv-xpqv): affected `<4.13.7`.
- **ip-address 10.5.0** (moderate)
  - [GHSA-rpw4-54j3-4h4q](https://github.com/advisories/GHSA-rpw4-54j3-4h4q): affected `<=10.5.0`.
  - [GHSA-2vr4-cq9g-pvrc](https://github.com/advisories/GHSA-2vr4-cq9g-pvrc): affected `>=10.2.0 <=10.5.0`.
  - [GHSA-j6r3-76f7-8jcv](https://github.com/advisories/GHSA-j6r3-76f7-8jcv): affected `<=10.7.0`.
  - [GHSA-h3mg-xc3c-68pw](https://github.com/advisories/GHSA-h3mg-xc3c-68pw): affected `<=10.7.0`.
- **js-yaml 4.3.1** (high)
  - [GHSA-2883-xcg3-v3hh](https://github.com/nodeca/js-yaml/security/advisories/GHSA-2883-xcg3-v3hh): affected `>=4.0.0 <4.3.2`.
- **micromatch 4.0.8** (high)
- **next 16.3.1** (critical)
  - [GHSA-p293-qw3h-jr36](https://github.com/vercel/next.js/security/advisories/GHSA-p293-qw3h-jr36): affected `>=16.0.0 <16.3.3`.
  - [GHSA-2xp9-vwfh-vxw4](https://github.com/vercel/next.js/security/advisories/GHSA-2xp9-vwfh-vxw4): affected `>=16.0.0 <16.3.3`.
  - [GHSA-vcvr-r3jv-pc5j](https://github.com/vercel/next.js/security/advisories/GHSA-vcvr-r3jv-pc5j): affected `>=16.2.0 <16.3.6`.
  - [GHSA-3w37-wq28-93x7](https://github.com/vercel/next.js/security/advisories/GHSA-3w37-wq28-93x7): affected `>=16.3.0 <16.3.8`.
  - [GHSA-4jqv-mc3x-m676](https://github.com/vercel/next.js/security/advisories/GHSA-4jqv-mc3x-m676): affected `>=16.0.0 <16.3.8`.
  - [GHSA-39w2-rjm5-chcv](https://github.com/vercel/next.js/security/advisories/GHSA-39w2-rjm5-chcv): affected `>=16.0.0 <16.3.8`.
  - [GHSA-f87g-xv8r-7p7x](https://github.com/vercel/next.js/security/advisories/GHSA-f87g-xv8r-7p7x): affected `>=16.0.0 <16.3.8`.
  - [GHSA-mcj8-r9mp-w47p](https://github.com/vercel/next.js/security/advisories/GHSA-mcj8-r9mp-w47p): affected `>=16.0.0 <16.3.8`.
  - [GHSA-cjq9-62q9-8jv4](https://github.com/vercel/next.js/security/advisories/GHSA-cjq9-62q9-8jv4): affected `>=16.0.0 <16.3.8`.
- **postcss-selector-parser 7.1.5** (moderate)
  - [GHSA-rj75-hqrm-r3gf](https://github.com/advisories/GHSA-rj75-hqrm-r3gf): affected `<7.1.6`.
- **proxy-addr 2.0.7** (critical)
  - [GHSA-jqcg-44mw-7w3h](https://github.com/jshttp/proxy-addr/security/advisories/GHSA-jqcg-44mw-7w3h): affected `>=1.1.0 <2.0.8`.
- **qs 6.15.3** (moderate)
  - [GHSA-x5fp-wj9c-mxmx](https://github.com/advisories/GHSA-x5fp-wj9c-mxmx): affected `>=6.14.2 <=6.15.3`.
  - [GHSA-4mjr-xmp4-gh2g](https://github.com/advisories/GHSA-4mjr-xmp4-gh2g): affected `>=2.2.5 <6.16.0`.
- **shadcn 4.18.0** (high)
- **sharp 0.35.3** (high)
  - [GHSA-rgj7-g3m4-5g8c](https://github.com/lovell/sharp/security/advisories/GHSA-rgj7-g3m4-5g8c): affected `<0.35.4`.
  - [GHSA-wq5f-xc86-pv6w](https://github.com/lovell/sharp/security/advisories/GHSA-wq5f-xc86-pv6w): affected `<0.35.5`.
- **source-map-js 1.2.1** (high)
  - [GHSA-68fv-2mgg-jv7q](https://github.com/advisories/GHSA-68fv-2mgg-jv7q): affected `>=1.0.0 <1.2.2`.
- **ts-morph 26.0.0** (high)
- **undici 7.29.0** (high)
  - [GHSA-3wwx-pv8p-q78v](https://github.com/nodejs/undici/security/advisories/GHSA-3wwx-pv8p-q78v): affected `>=7.28.0 <7.29.1`.
  - [GHSA-pmjh-fq2x-6v4x](https://github.com/nodejs/undici/security/advisories/GHSA-pmjh-fq2x-6v4x): affected `>=7.11.0 <7.29.1`.
  - [GHSA-r53p-7pc4-xj5r](https://github.com/nodejs/undici/security/advisories/GHSA-r53p-7pc4-xj5r): affected `>=7.0.0 <7.29.1`.
  - [GHSA-rfgv-xxqx-mfg5](https://github.com/nodejs/undici/security/advisories/GHSA-rfgv-xxqx-mfg5): affected `>=7.0.0 <7.29.1`.
  - [GHSA-3xpg-4rpp-hhhm](https://github.com/nodejs/undici/security/advisories/GHSA-3xpg-4rpp-hhhm): affected `>=7.15.0 <7.29.1`.
  - [GHSA-2jfj-6hjv-fm6j](https://github.com/nodejs/undici/security/advisories/GHSA-2jfj-6hjv-fm6j): affected `>=7.0.0 <7.29.1`.
  - [GHSA-2gqq-gqf2-x968](https://github.com/nodejs/undici/security/advisories/GHSA-2gqq-gqf2-x968): affected `>=7.1.0 <7.29.1`.
  - [GHSA-w293-vg96-wgc3](https://github.com/nodejs/undici/security/advisories/GHSA-w293-vg96-wgc3): affected `>=7.24.1 <7.29.1`.
  - [GHSA-8436-99hf-9mmv](https://github.com/nodejs/undici/security/advisories/GHSA-8436-99hf-9mmv): affected `>=7.0.0 <7.29.1`.
  - [GHSA-rx4f-c7p8-82vq](https://github.com/nodejs/undici/security/advisories/GHSA-rx4f-c7p8-82vq): affected `>=7.0.0 <7.29.1`.

### Backend

- **ecdsa 0.19.2**
  - [GHSA-wj6h-64fc-37mp](https://github.com/tlsfuzzer/python-ecdsa/security/advisories/GHSA-wj6h-64fc-37mp): fixed `none supplied`.
- **multidict 6.7.1**
  - [GHSA-54p9-h82j-f925](https://github.com/aio-libs/multidict/security/advisories/GHSA-54p9-h82j-f925): fixed `6.9.1`.
- **pyjwt 2.13.0**
  - [GHSA-ffc3-869f-jxw9](https://github.com/jpadilla/pyjwt/security/advisories/GHSA-ffc3-869f-jxw9): fixed `2.14.0`.
  - [GHSA-gvp8-978c-rx2q](https://github.com/jpadilla/pyjwt/security/advisories/GHSA-gvp8-978c-rx2q): fixed `none supplied`.
  - [GHSA-p4g4-x82p-q773](https://github.com/jpadilla/pyjwt/security/advisories/GHSA-p4g4-x82p-q773): fixed `2.14.0`.
  - [GHSA-w6j9-cwv2-h6wq](https://github.com/jpadilla/pyjwt/security/advisories/GHSA-w6j9-cwv2-h6wq): fixed `2.14.0`.
  - [GHSA-9v7f-9g4p-ffgj](https://github.com/jpadilla/pyjwt/security/advisories/GHSA-9v7f-9g4p-ffgj): fixed `2.14.0`.
  - [GHSA-9j54-fg26-wv3r](https://github.com/jpadilla/pyjwt/security/advisories/GHSA-9j54-fg26-wv3r): fixed `2.14.0`.
  - [GHSA-jwrc-g2q2-pq5p](https://github.com/jpadilla/pyjwt/security/advisories/GHSA-jwrc-g2q2-pq5p): fixed `2.14.0`.
  - [GHSA-2gx3-rcp4-g85q](https://github.com/jpadilla/pyjwt/security/advisories/GHSA-2gx3-rcp4-g85q): fixed `2.14.0`.
  - [GHSA-42vr-xj54-vc7v](https://github.com/jpadilla/pyjwt/security/advisories/GHSA-42vr-xj54-vc7v): fixed `2.15.0`.
  - [GHSA-hxm8-2xgr-2p9m](https://github.com/jpadilla/pyjwt/security/advisories/GHSA-hxm8-2xgr-2p9m): fixed `2.14.0`.
  - [GHSA-w2cx-738m-mc7w](https://github.com/jpadilla/pyjwt/security/advisories/GHSA-w2cx-738m-mc7w): fixed `2.14.0`.
  - [GHSA-r6x4-923q-g947](https://github.com/jpadilla/pyjwt/security/advisories/GHSA-r6x4-923q-g947): fixed `2.14.0`.
  - [GHSA-8wjv-2p76-3863](https://github.com/jpadilla/pyjwt/security/advisories/GHSA-8wjv-2p76-3863): fixed `2.14.0`.
  - [GHSA-x33g-cr3x-6449](https://github.com/jpadilla/pyjwt/security/advisories/GHSA-x33g-cr3x-6449): fixed `2.15.0`.
- **python-jose 3.5.0**
  - [GHSA-3qf3-8w2g-rqmx](https://github.com/advisories/GHSA-3qf3-8w2g-rqmx): fixed `none supplied`.
- **urllib3 2.7.0**
  - [GHSA-vxq7-64xx-v4gw](https://github.com/urllib3/urllib3/security/advisories/GHSA-vxq7-64xx-v4gw): fixed `2.8.0`.
  - [GHSA-gh4c-6fx4-qh6g](https://github.com/urllib3/urllib3/security/advisories/GHSA-gh4c-6fx4-qh6g): fixed `2.8.0`.
  - [GHSA-8988-9cw3-xx77](https://github.com/urllib3/urllib3/security/advisories/GHSA-8988-9cw3-xx77): fixed `2.8.0`.
