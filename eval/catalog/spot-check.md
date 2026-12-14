# Hand check of Jev's labels

Done 2026-12-11, before any ranking change was tuned on the labels.

**Method.** 80 (task, call) pairs drawn from the first ~8,600 version-1 labels: 24 Jev scored at 0.7 or more,
20 at 0.5–0.7, 16 at 0.3–0.5 and 20 under 0.3, so the hard middle is over-sampled. They were shown without
Jev's score, and labelled yes (the call does the task), no, or unsure. Then Jev was asked the same pairs with
the version-2 question.

**Version 1** (the call returns the data or performs the action the task asks for, for any site, vendor,
country or league the task names) agreed on 54 of the 68 firm (yes/no) labels at a 0.5 cutoff. Its worst error
was the one the key exists to catch: social-video transcript calls scored 0.75 and 0.79 for "transcribe an
audio file to text".

**Version 2** adds that the call must take what the task starts from ("an audio file, a domain, a flight
number") and that needing something else (a social-video link when the task has its own audio file) is a no.

| cutoff | version 1 agrees | version 2 agrees |
|---|---|---|
| 0.5 | 54 / 68 | **59 / 68** (87%) |
| 0.6 | 54 / 68 | 56 / 68 |
| 0.7 | 51 / 68 | 54 / 68 |

By version-2 score band (yes / no / unsure by hand): 0.7 and up 16 / 1 / 2; 0.5–0.7 9 / 4 / 3; 0.3–0.5
3 / 10 / 4; under 0.3 1 / 24 / 3. The transcript pairs fell to 0.08 and 0.05.

**Decision.** The scorer counts `does_task` ≥ 0.5 as doing the task and < 0.3 as not; 0.3–0.5 is unsure.
Because the middle bands are over-sampled, the 87% understates agreement over all labels, most of which sit
under 0.3, where Jev and the hand labels agree 24 times in 25.

**Where Jev and the hand labels still differ** (hand / version 2): a product-name task ("Alibaba Cloud PAI
Model Gallery") matched to an Alibaba video model (no / 0.75); a file upload to a VM for "host a static website"
(no / 0.60); Similarweb's similar sites for "competitive pricing landscape" (no / 0.68); Treg's routed job
search for "new jobs from 54 ATS platforms" (yes / 0.45); and a few verification calls Jev put at 0.4–0.56 for
"email reputation".

| # | task | call | hand | v1 | v2 |
|---|---|---|---|---|---|
| 1 | get the latest TikTok videos from a creator | tikhub.io: TikTok user's videos by secUid or username. Get user homepage video data V1… | yes | 0.95 | 0.94 |
| 2 | screen a person against sanctions lists | dhs.gov: sanctions search. Case-insensitive substring search over the current list's primary names, raw names and alias… | unsure | 0.53 | 0.44 |
| 3 | use for cited web answers | you.com: Answer a web question. Return a cited answer with the web results used to synthesize it.… | yes | 0.91 | 0.87 |
| 4 | use for contact enrichment via micropayment | dropcontact.com: people email verify. One verification. email lists the checked address, or a corrected one, with its qualifica… | unsure | 0.75 | 0.70 |
| 5 | recalls for my car model | nhtsa.gov: recalls decode vin. Decode a VIN through NHTSA's recalls-site VIN lookup: vPIC decode (year, make, model, vehi… | unsure | 0.61 | 0.55 |
| 6 | ai agent email inbox | agentmail: Get a specific message including headers, body (text and HTML), attachments, and metadata. (GET /v0/inboxes/{i… | unsure | 0.77 | 0.75 |
| 7 | I need to Email Reputation | scrubby.io: people email verify. One verification. result is Valid, Invalid, Risky, or Unknown. status is a detailed code … | yes | 0.51 | 0.41 |
| 8 | Generate an image from a text prompt via micropayment | replicate.com: ideogram-ai/ideogram-v3-balanced. Balance speed, quality and cost. Ideogram v3 creates images with stunning re… | yes | 0.88 | 0.79 |
| 9 | scrape a webpage and extract content | spider.cloud: Unblock and fetch a page. Fetch content from a page that resists ordinary scraping.… | yes | 0.92 | 0.90 |
| 10 | host a static website file upload | smolmachines: Upload a file to a machine (POST /v1/machines/{id}/files)… | no | 0.64 | 0.60 |
| 11 | property value and sale history for an address | data.edmonton.ca: open data property. City of Edmonton property tax assessments for the current year (Property Assessment Data, … | no | 0.18 | 0.20 |
| 12 | returns new jobs from 54 ats platforms (company career pages) via micropayment | litescrape.com: Search an employer's Workday career board with result totals and pagination. Use GET for scalar query paramete… | unsure | 0.08 | 0.07 |
| 13 | I need to Email Reputation | village.ai: people from email. The person who owns the address, under data, in the same shape as people/enrich. A 404 is n… | no | 0.42 | 0.35 |
| 14 | ads a competitor is running on meta | upspring.ai: ads similar. {data: {same_brand, same_vertical}}: the advertiser's closest other ads, and the closest ads from… | no | 0.50 | 0.53 |
| 15 | scrape web scraping abstract web scraping web via micropayment | mrscraper.com: scrape detail. Extract a product, property, hotel, job, or article detail page into typed fields. Scrape one d… | yes | 0.32 | 0.28 |
| 16 | I need to Generate an image from a text prompt | replicate.com: recraft-ai/recraft-v4-pro-svg. Generate detailed SVG vector graphics from text prompts. Recraft V4 Pro's desig… | yes | 0.84 | 0.86 |
| 17 | Alibaba Cloud PAI Model Gallery via micropayment | alibabacloud.com: video wan2 7 i2v. Animate a first frame, bridge two frames, or continue a video clip, with audio. Animate a st… | no | 0.73 | 0.75 |
| 18 | balance sheet alpha vantage alphavantage data | financialdatasets.ai: Search for stocks by filtering across financial metrics from income statements, balance sheets, and cash flow … | no | 0.05 | 0.06 |
| 19 | scrape a webpage and extract content | bytemine.ai: Analyze Single Page: Read any company page in real time and return clean structured content, links, metadata, … | yes | 0.92 | 0.90 |
| 20 | use for hotel and restaurant discovery via micropayment | litescrape.com: Get reviews written by a Google Maps contributor. Use GET for scalar query parameters or JSON POST for the com… | no | 0.06 | 0.04 |
| 21 | find the best price for a product | prisjagt.dk: prices price history. Daily lowest-price history for one product over a time range, with the store that set ea… | no | 0.54 | 0.45 |
| 22 | lookup phone intelligence abstract phone intelligence data | treg: people.phone.find — routed: best of 25 providers, own keys first. Find someone's phone number — treg picks the… | no | 0.40 | 0.26 |
| 23 | bitcoin price right now | quiverquant.com: congress and insider trading stock quote. Current price, day change and market status for a ticker from Quiver… | no | 0.01 | 0.01 |
| 24 | lookup phone intelligence abstract phone intelligence data via micropayment | findymail.com: Find phone number from a LinkedIn URL. Uses 10 finder credits if found. EU citizens excluded for legal reasons… | no | 0.55 | 0.46 |
| 25 | Capture a website screenshot via micropayment | context.dev: Capture a screenshot of a website. Supports both viewport (standard browser view) and full-page screenshots. C… | yes | 0.88 | 0.81 |
| 26 | I need to use for hotel and restaurant discovery | sofitel.accor.com: hotels list hotels. Every Sofitel hotel on the brand site's hotel directory: Accor hotel id (rid), name, city … | no | 0.64 | 0.44 |
| 27 | odds on polymarket for the next election | polymarket: tags list. List of tags. Original upstream JSON is preserved; optional fields can be null or absent. Find topi… | no | 0.03 | 0.02 |
| 28 | transcribe an audio file to text | leewou.com: Get the transcript of a video, reel or short. Get what is said in an Instagram, TikTok or YouTube video, reel … | no | 0.75 | 0.08 |
| 29 | is this company registered in the UK companies house | find.and.update.company.information.service.gov.uk: companies advanced search. Search companies by name, free-text registered-office address, dates, status, type … | yes | 0.84 | 0.67 |
| 30 | search academic papers on CRISPR | tinyfish.ai: Search research publications. Search research papers by topic, publication year, domain, language, and date.… | yes | 0.89 | 0.89 |
| 31 | screen a person against sanctions lists | opensanctions.org: sanctions screening search entities. Search OpenSanctions entities (people, companies, vessels, ...) by name w… | yes | 0.66 | 0.70 |
| 32 | ads a competitor is running on meta | upspring.ai: ads landing page. {data: page}: the page, the ads that point at it, same-type pages from other brands and simi… | no | 0.42 | 0.41 |
| 33 | daily csv snapshot kicksdb kicksdb data | marinecadastre.gov: vessel traffic records list. The daily files of one year as file records (source_record_id ais:<YYYY-MM-DD>, U… | no | 0.58 | 0.34 |
| 34 | use for document ocr | search.sunbiz.org: entities entity. Look up a Florida corporate registration by document number. Returns filing attributes, sourc… | no | 0.13 | 0.12 |
| 35 | use for document ocr via micropayment | litescrape.com: Get the text of a Wikipedia article in a selected language. Use GET for scalar query parameters or JSON POST f… | no | 0.04 | 0.04 |
| 36 | use for smart money tracking | asksurf.ai: Smart Money KOL Holdings: Returns KOLs' current portfolios in USD: total and DeFi value, the largest token hol… | yes | 0.82 | 0.84 |
| 37 | validate an email address before sending | sixtyfour.ai: Verify an email address. Check an email address's deliverability.… | yes | 0.95 | 0.96 |
| 38 | scrape web scraping abstract web scraping web | scrapegraphai.com: Extract structured data from one page. Fetch one public HTML page and use a natural-language prompt to return … | yes | 0.65 | 0.55 |
| 39 | email delivery micropayment | hunter.io: List a campaign's recipients. Recipients enrolled in an email sequence and their sending status… | no | 0.04 | 0.04 |
| 40 | Alibaba Cloud Model Studio Embeddings via micropayment | openrouter.ai: model marketplace get docs page. One page of the OpenRouter documentation as Markdown (`GET /docs/{path}.md`, … | no | 0.01 | 0.02 |
| 41 | find homes for sale in austin texas | zillow.com: properties search.… | yes | 0.64 | 0.68 |
| 42 | EDGAR Full-Text Search | sec.gov: filings ownership 13d13g changes. Schedule 13D/13G filings added day by day over since..until, from the EDGAR … | no | 0.63 | 0.57 |
| 43 | I need to lookup phone intelligence abstract phone intelligence data | upcell.io: Find a person's mobile number. Find a person's mobile number from a LinkedIn profile, an email, or their name … | no | 0.47 | 0.41 |
| 44 | Search homes and rentals for sale | streeteasy.com: properties rental search. Search StreetEasy's active NYC rental listings by area (neighborhood or borough), re… | unsure | 0.60 | 0.35 |
| 45 | Enrich company data from a domain | leadmagic.io: Enrich a company by domain or name — headcount, revenue. Enrich a company from domain, name or profile URL — i… | yes | 0.97 | 0.98 |
| 46 | Enrich company data from a domain via micropayment | abstract: Get detailed company information from a domain including name, logo, headcount, location, industry, and more. … | yes | 0.90 | 0.94 |
| 47 | use for restaurant and business search via micropayment | wongnai.com: restaurants search restaurants. Search restaurants on Wongnai by keyword (Thai or English) and/or region, with… | unsure | 0.86 | 0.62 |
| 48 | balance sheet alpha vantage alphavantage data via micropayment | financialdatasets.ai: Returns a list of available tickers for the price snapshot endpoint. This endpoint is free and does not requir… | no | 0.01 | 0.01 |
| 49 | Host files and static websites via micropayment | smolmachines: Upload a file to a machine (POST /v1/machines/{id}/files)… | no | 0.33 | 0.31 |
| 50 | bitcoin spot price usd | asksurf.ai: exchange depth. Returns order book bid/ask levels with computed stats. Returns order book bid/ask levels with … | unsure | 0.45 | 0.33 |
| 51 | Alibaba Cloud Information Query Service | getanyapi.com: List the first page of public answers to a Zhihu question with normalized authors and engagement data. Paginat… | no | 0.03 | 0.03 |
| 52 | daily csv snapshot kicksdb kicksdb data via micropayment | mobilitydatabase.org: transit feeds records list. Rows of one GTFS table (agency, routes, stops, trips, stop_times, shapes, calendar… | no | 0.45 | 0.27 |
| 53 | known vulnerabilities for a npm package | osv.dev: vulnerabilities vuln. One full OSV record from OSV.dev GET /v1/vulns/{id} by OSV, GHSA, CVE, PYSEC, GO, RUSTSE… | unsure | 0.33 | 0.27 |
| 54 | Alibaba Cloud Information Query Service via micropayment | caa123.org.cn: industry statistics list asset listings. Asset / investment solicitation listings (招商信息) from the 中拍平台 feed pr… | no | 0.44 | 0.20 |
| 55 | Host files and static websites | gis.fema.hub.arcgis.com: building footprints source status. Cheap version check of the USA Structures publication. Reads the hub downlo… | no | 0.08 | 0.07 |
| 56 | find discounted electronics deals | flipp.com: deals list flyers. The weekly ads and circulars Flipp carries near a US ZIP or Canadian postal code: flyer id,… | unsure | 0.76 | 0.60 |
| 57 | convert exchange rates abstract exchange rates data via micropayment | getanyapi.com: Get the current top cryptocurrencies from CoinMarketCap (rank, price, market cap, volume, and 24h change) as n… | no | 0.03 | 0.03 |
| 58 | Aircraft types lookup via micropayment | faa.gov: aviation records aircraft documents. FAA registry document index for one N-number: conveyance and lien documen… | no | 0.12 | 0.10 |
| 59 | use for cited web answers via micropayment | exa.ai: Answer a question with citations. Get an LLM answer to a question informed by Exa search results. Fully compat… | yes | 0.54 | 0.55 |
| 60 | is this company registered in the UK companies house | corpoapi.com: Get a company's official register record. Look up one company by jurisdiction and registration number… | yes | 0.35 | 0.38 |
| 61 | I need to Email Reputation | limadata.com: Verify email — catch-all, disposable and role flags. Check an email address for deliverability, risk, and mail… | yes | 0.65 | 0.56 |
| 62 | lookup phone intelligence abstract phone intelligence data | hlrlookup.com: Find which network serves a phone number. Mobile Number Portability lookup returning the original and current … | yes | 0.55 | 0.52 |
| 63 | scrape web scraping abstract web scraping web | crawl4ai.com: Extract structured data from a web page (contact, JSON). Scrape a page (crawled for you) or read your own cont… | yes | 0.62 | 0.60 |
| 64 | what is the current eth price | tiingo.com: Crypto OHLCV bars by currency pair — 1min to daily. OHLCV bars for crypto pairs (btcusd, ethusd …) at any resa… | yes | 0.57 | 0.56 |
| 65 | Alibaba Cloud Information Query Service | caa123.org.cn: industry statistics search companies. The association's auction enterprise register searched by name keyword (… | no | 0.26 | 0.43 |
| 66 | daily csv snapshot kicksdb kicksdb data | echo.epa.gov: water systems records list. Rows of one SDWA table for one state (PWSID prefix), paginated by row offset with … | no | 0.36 | 0.26 |
| 67 | take a screenshot of a website | dataforseo.com: onpage page screenshot. Take a full-page screenshot of a URL and get an image link. Screenshot of a single URL… | yes | 0.97 | 0.97 |
| 68 | lookup phone intelligence abstract phone intelligence data | aviato.co: Find a person's phone number. Get person phone numbers using a profile or social identifier… | no | 0.42 | 0.34 |
| 69 | use for hotel and restaurant discovery | agoda.com: hotels search. Dated property listing near a landmark (`landmark_id`) or in a city (`city_id`) through Agoda's… | yes | 0.60 | 0.64 |
| 70 | Enrich company data from a domain | dropleads: companies enrich. data.companies holds the matches. data.notFoundDomains and data.notFoundNames list unmatched… | yes | 0.98 | 0.97 |
| 71 | transcribe an audio file to text | getanyapi.com: Transcribe any public Instagram reel or video post: the full speech transcript, speaker labels, and word-level… | no | 0.79 | 0.05 |
| 72 | use for contact enrichment via micropayment | contactout.com: people enrich personal email. Match a person by any identifier mix; contact reveal bills personal email credit… | yes | 0.89 | 0.86 |
| 73 | Email Reputation | enrichlayer.com: Disposable email check. Check whether an email domain is disposable.… | unsure | 0.33 | 0.35 |
| 74 | Search homes and rentals for sale | zumper.com: rents market. Rent research for one city or neighborhood: headline statistics (median and average rent, month-… | no | 0.26 | 0.21 |
| 75 | daily csv snapshot kicksdb kicksdb data via micropayment | bytemine.ai: Save Intelligence Snapshot: Store a point-in-time snapshot of a company page so you can monitor it over time. … | no | 0.07 | 0.14 |
| 76 | Alibaba Cloud Model Studio Embeddings via micropayment | litescrape.com: Retrieve public Instagram embed data. Use GET for scalar query parameters or JSON POST for the complete reques… | no | 0.01 | 0.01 |
| 77 | Get cryptocurrency spot price | coinmarketcap.com: crypto historical snapshot. Ranked cryptocurrency snapshot as CoinMarketCap recorded it at 00:00 UTC on a past… | no | 0.30 | 0.28 |
| 78 | directions mapbox mapbox data via micropayment | amap.com: places route transit. Public transit itineraries between two GCJ-02 coordinates from AMap's SSR API (/ssr/api/… | unsure | 0.08 | 0.05 |
| 79 | returns new jobs from 54 ats platforms (company career pages) via micropayment | treg: companies.jobs.search — routed: best of 7 providers, own keys first. Search open job postings by title across … | yes | 0.46 | 0.45 |
| 80 | Competitive pricing landscape for a category via micropayment | getanyapi.com: Find the websites Similarweb ranks as most similar to any website: up to 20 competitor and alternative sites i… | no | 0.71 | 0.68 |
