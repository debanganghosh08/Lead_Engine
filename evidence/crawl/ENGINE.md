# How the crawler behaves, and which test proves it

Code: `src/lead_engine/fetch/` and `src/lead_engine/frontier/crawl.py`. Every test runs against a fake web on this laptop
(`tests/fakeweb.py`), and the server's own log is the judge. Run them all: `source ./env.sh && $PY -I -X utf8 -m pytest -q tests`

**Asking first.** Before the first page of any address we read its `robots.txt`. A clear "not found" means allowed. A refusal, a
server error, half a file or silence means closed. Misspelt or unclear lines are read the strict way.
A file that several addresses share through a redirect is asked for once.
`test_answers_of_the_file`, `test_matching`, `test_every_way_to_ask_for_slowness`, `test_every_origin_has_its_own_file`

**Pacing.** One request at a time per site, and at least one second between two starts. A site is the registered name, so
`a.shop.com` and `b.shop.com` share one second; `robots.txt` and redirects count too. If a site asks for a longer pause it gets it;
over 120 seconds we leave it alone. The longest pause known for a site holds for all its addresses for 24 hours. All programs on the laptop write to one shared file, `data/ledger.sqlite`: the start is booked
there before anything is sent, and the second is counted from the moment the request really left.
`test_subdomains_redirects_and_robots_share_one_second`, `test_two_processes_share_the_second`,
`test_a_busy_ledger_never_shortens_the_second`, `test_crawl_delay`, `test_a_known_delay_holds_for_the_whole_site`

**Fifty in total.** At most 50 requests are open on the whole laptop, over all programs. Requests of dead programs do not count.
`test_fifty_in_total_over_all_processes`, `test_dead_processes_use_no_slots`, `test_the_limit_can_not_be_raised`

**Parking.** The first 429, 503 or "are you a robot" page closes the site for the rest of the run. A 401 or 403 drops that page:
it is not asked again in that run, also not through a redirect, another spelling or another program. Two in a row close the site. The refusal is written down before the site is free for the next request, even if the page behind it
never arrives. `test_first_refusal_parks_the_site`, `test_a_refusal_whose_page_never_arrives_is_a_refusal`,
`test_a_refusal_is_on_disk_before_the_site_is_free`, `test_a_refused_address_is_never_asked_again`, `test_waiting_requests_are_not_sent_after_the_refusal`

**Silence is not a refusal.** A site that does not answer waits some minutes and gets one more chance, two when our own line is in
doubt. No page is fetched without a `robots.txt` answer. If 30 % of the last 40 first contacts time out, the crawl stops sending,
tests the line, and goes on with half as many requests. `test_second_chance`, `test_a_bad_line_costs_no_site`,
`test_nothing_is_sent_while_the_line_is_checked`, `test_dead_name_and_silent_dns`

**Kill safety.** Every answer is saved at once. Starting the same run name again goes on where it stopped: saved pages stay, no
address is lost, closed sites stay closed. After a hard kill a site waits one more full second, because the dead program can no
longer say when its last request left. What a kill can cost: the requests that were open (50 at most) are asked once more. That
includes a refusal which was still on its way to us. `test_five_hard_kills` (five kills at random moments, new moments each time),
`test_a_dead_process_took_its_last_send_time_with_it`, `test_page_limit_counts_pages_from_before_a_kill`

**The ladder.** A run starts with 6 requests at a time and climbs to 12, 25 and 50, one step per clean 20 seconds. It steps down when
name look-ups or reads time out, when our line fails, or when less than 3 GB of memory is free. Every step is a row in the run's
table `step`. `test_the_ladder`, `test_clean_stop`

**Doors that stay shut.** Private and local addresses are refused in every spelling, also behind names and redirects. LinkedIn, X,
Instagram, Facebook, Threads and Google Maps are never asked. No proxies, cookies or false names, and no switch that changes this.
`test_private`, `test_never`, `test_disguises_are_refused`, `test_no_resolver_switch`, `test_no_disguise`

**Traps.** Endless redirects, huge or packed-up pages, slow drips and sites that invent addresses cost one page or one page limit,
never the run. `test_all_at_once`, `test_unpacking`, `test_traps_with_links`

**Not proven here:** how real sites react, a power cut (only killed programs were tested), and big finished runs: the largest one that
ended on the fake web had 400 sites; queues of 5,000 sites were only timed for half a minute per step.
