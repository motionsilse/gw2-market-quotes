# Guild Wars 2 market quotes

Collect the best buy and sell prices and the two order quantities every 15 minutes. The guide's charts, item catalog and order books keep their daily schedule. Failed or incomplete collections leave the previous deployment in place.

The public feed uses `latest.json` for the observation time, row count, and SHA-256 of `quotes.json`. Prices are in copper. Each item ID maps to the best bid, lowest ask, buy quantity and sell quantity.

The `quote-interval` GitHub environment has a 15-minute wait timer. Each run collects prices immediately and waits independently before dispatching its successor. The runner is allocated after the wait. The native cron can restart the cycle if a dispatch fails. A single concurrency group serializes all main-branch runs, including manual starts. Runner delays can extend the interval.

Use **Run workflow** on main with the input empty to start or recover the cycle. The automatic successor's title links it to its parent by run ID. Disable the workflow to stop both triggers. Each publication checks the public manifest and SHA-256 against the local collection. The `pilot/` report is the historical first-day sample.
