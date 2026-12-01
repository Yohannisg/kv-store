# Persistent Key-Value Store

Student: Yohannis Girma (EUID: ybg0010)

## Run

Requires Python 3.11 or newer. From this directory run `python3 database.py`.
Commands are whitespace-delimited; no prompts are printed. EXIT terminates without output.

## Command responses

| Command | Output |
|---|---|
| SET key value | OK |
| GET key | value or (nil) |
| DEL key | 1 if deleted, otherwise 0 |
| EXISTS key | 1 or 0 |
| MSET k1 v1 k2 v2 | OK |
| MGET k1 k2 | space-separated values, including (nil) for missing keys |
| EXPIRE key seconds | 1 or 0 |
| TTL key | seconds remaining, -1 for no expiry, -2 for missing |
| RANGE start end | sorted keys, inclusive, space-separated |
| BEGIN / COMMIT / ABORT | OK |
| HSET hash field value | 1 for new field, 0 for replacement |
| HGET hash field | value or (nil) |
| HGETALL hash | space-separated field/value pairs |
| LPUSH / RPUSH key value | new list length |
| LRANGE key start stop | space-separated values, inclusive; negative indices supported |
| INCR / DECR key | updated integer |
| FLUSHDB | OK |
| EXIT | no output |

Invalid commands return ERR followed by a message. Values are single whitespace-delimited tokens. The assignment does not specify exact response formatting, so the conventions above must be checked against Gradebot.

## Architecture

The custom index is a list of records searched linearly. Hash fields are also stored in lists, not dictionaries. Each mutation is appended to data.db as one newline-terminated JSON array of changes, flushed and fsynced before acknowledgement. Startup replays complete records and removes an incomplete trailing record. Expirations use absolute timestamps. Transaction changes are visible within the session but persisted together only on COMMIT; ABORT restores a snapshot. FLUSHDB appends a logical clear record rather than truncating the log, preserving append-only semantics. This is a single-process database, not a concurrent server.

## Tests and linting

```sh
python3 -m unittest -v
python3 -m pip install ruff
python3 -m ruff check .
```

GitHub Actions runs tests and Ruff on pushes and pull requests.

## Gradebot and submission

Select the KV Store project suite in the course-provided Gradebot interface. Set the working directory to this repository and the command to `python3 database.py`. Run the suite, inspect the results and reconcile any output-format differences. Capture the real rubric table with your EUID visible and save it at the repository root as `gradebot_screenshot.png`.

Create a public GitHub repository, commit the source, tests, CI and screenshot, then tag the final commit `project` and push that tag. Do not submit until the screenshot and final tag are present. No Gradebot screenshot is included in this starter package because the official grader has not been run.
