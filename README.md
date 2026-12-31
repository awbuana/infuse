# Infuse

API client, HTTP mocks, a Keycloak mock and a Postgres client that you and your coding agent share. Written in Blood 0.0.26.

A Mac window, an engine and an MCP bridge in one program. How it was built: [MAC_HANDOFF.md](MAC_HANDOFF.md).

> For local development only. Blood is pre-alpha and its cryptography is unaudited. The Keycloak mock signs tokens with a test key; never trust it outside your machine.

## Download

[Releases](https://github.com/awbuana/infuse/releases) have a build for Apple Silicon Macs with macOS 15 or newer. It is not signed by an Apple developer account, so macOS blocks it after a download in a browser. If you trust it, allow it once, in the unpacked folder:

```sh
xattr -d com.apple.quarantine infuse
```

Or build it yourself:

## Build

Needs Clang 16 or newer. On a Mac, install the Xcode Command Line Tools and Blood 0.0.26 (`tools/install/install.sh --version 0.0.26` from https://github.com/anomalyco/blood).

```sh
blood test
blood build infuse.app.main -o infuse
```

On Linux, build `infuse.main` instead: the same program without the window.

## Set up

```sh
./infuse connect shop postgres://USER@localhost:5432/DATABASE   # type the password, then Ctrl-D
./infuse docs-dir /path/to/your/api/docs
./infuse secret local api_key                                   # optional; type the value, then Ctrl-D
```

The password is visible while you type it. To avoid that, pipe it in from a password manager.

Add Infuse to your coding agent as an MCP server that runs `/path/to/infuse mcp`. For Claude Code:

```sh
claude mcp add infuse -- /path/to/infuse mcp
```

The bridge opens the Infuse window when needed. Without a window, run `./infuse serve` first.

## Use the window

```sh
./infuse app
```

- Edit requests, SQL, mocks, connections and environments. Run tests, read docs, and watch mock calls and history. Your agent's changes appear by themselves.
- If the agent changes something you are editing, your text stays and a notice offers the other version. Saving replaces it.
- Cmd+S saves, Cmd+Return sends or runs, Cmd+N makes a new item, Cmd+F filters the list, Cmd+1 to Cmd+9 switch sections.
- Databases that are not on this Mac are shown in amber.
- A saved name cannot be changed. You can run, move and delete tests, but only the agent edits their steps. Only the agent edits Keycloak realms.
- **Closing the window stops the mocks and the agent's tools.** The bridge opens it again at the next call.

## Tests as notebooks

Ask your agent something like "verify the order checkout change with Infuse". It files one test per case under a project and a feature:

```
shop
  Order checkout
    creates an order
    refuses an unknown item
    survives a payment outage
```

- A test reads from top to bottom: notes, requests, SQL and mocks, each with its result and checks under it.
- Run a whole feature, one test, or one step. A step run alone uses the values saved by the last run and signs in again if it needs a token. **Running a step repeats what it does**, such as creating another order.
- A single step does not change whether its test counts as passed. Only a full run does.
- Copy a request as curl, or open it or a query in its editor.
- **Runs** lists every earlier run, shown as the test was then.

Besides requests, SQL, tokens and mocks, a step can be a `note` in Markdown. `wait_ms` repeats a step until its checks pass, for work that takes a while. `always` runs a step even after a failure, for cleaning up.

## Docs

**Write a page** on a feature saves its results as a Markdown file in your docs folder. The agent does the same with `write_doc`. **Docs** shows these pages with their tables, code and pictures. **Run again** repeats the tests and renews the page, unless you edited the file by hand. Links are shown but do not open.

### Pictures

Your agent can save pictures with `screenshot` and put them in a page. Both land in the docs folder.

- `request`, `response`, `db`, `mocks` and `run` show one panel, usually from a test run. `window` shows what you have open, without unsaved changes.
- Pictures need the window: they do not work while only `infuse serve` runs.
- Secrets are masked before anything is drawn: saved secrets wherever they appear, and values named like a password, token, secret or API key. **Anything else is shown as it is**, such as personal data in rows, so look at pictures before you share them.
- A new picture replaces an older one of the same name.

## Point your API at the mocks

- Keycloak issuer: `http://localhost:4181/realms/REALM`
- Any other service: `http://localhost:4181`

The issuer must be spelled the same way everywhere. `127.0.0.1` and `localhost` count as different issuers.

## Know before you use it

- **`run_sql` can change or delete anything** the database user can, on every connection you save. There is no undo and no confirmation. Every statement is logged.
- On a Mac, saved passwords and secret variables are in your login Keychain, one entry per workspace: `Infuse`, with the workspace folder as its account. A `secrets.json` from an earlier version moves there the next time the engine starts. Moving the workspace folder leaves them behind, so save them again. Elsewhere they stay in `secrets.json`, readable only by you.
- **After you rebuild Infuse, macOS asks before letting it read existing secrets**, because an unsigned build counts as a new program. Choose Always Allow. Calls that need a secret wait until you answer.
- Values in logged SQL and returned rows are not masked, apart from saved secrets and columns named like passwords or tokens.
- Mock users' passwords and client secrets count as test data: they are included in exports.
- Each `run_sql` call is its own database session, so `BEGIN` and `COMMIT` must be in one call.
- Mocks answer over plain HTTP, on this machine only, up to 8 delayed calls at once.

## Layout

| File | Job |
| --- | --- |
| `src/tools.blood` | The 19 tools, used by the bridge and the window |
| `src/server.blood` | Local servers: tools on 4180 (needs a token), mocks on 4181 |
| `src/bridge.blood` | MCP over stdin and stdout |
| `src/suite.blood` | Runs tests, features and single steps |
| `src/keycloak.blood`, `src/rsa.blood` | Realm endpoints and RS256 signing |
| `src/mocks.blood`, `src/client.blood`, `src/db.blood`, `src/docs.blood` | Mocks, HTTP client, Postgres, Markdown |
| `src/store.blood` | SQLite workspace, secrets, environments |
| `src/keychain.blood`, `src/keychain.c` | The Mac Keychain |
| `src/shots.blood` | The `screenshot` tool: gathers and masks what a picture shows |
| `src/desk.blood` | What only the window can do: passwords, deleting, the overview |
| `app/` | The Mac window: `state` decides, `view` and `pages` draw, `book` turns tests into notebooks, `rich` draws Markdown, `look` holds the colors and controls, `code` is the text box, `booth` and `panels` take the pictures, `drive` works it without a screen for tests |
| `e2e/` | A sample orders API and the full agent flow over MCP |

The end-to-end check opens the real window for about a minute. You need Python with `flask`, `pyjwt[crypto]` and `pg8000`, and a disposable Postgres on port 5544 with user `infuse`, password `infuse-test`, and a `shop` database holding this table. **It empties the table.**

```sql
CREATE TABLE orders(id serial PRIMARY KEY, customer text NOT NULL, item text NOT NULL, qty int NOT NULL, status text NOT NULL DEFAULT 'new', created_at timestamptz DEFAULT now());
```

```sh
python3 e2e/run.py ./infuse
```

## License

[MIT](LICENSE)
