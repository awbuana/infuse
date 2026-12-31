# Mac handoff

For the coding agent that continues Infuse on an Apple Silicon Mac. Do the steps in order.

## Agreed design

- One native Mac app, used equally by a person and a coding agent, sharing one live workspace.
- HTTP and Postgres only. Private SQLite storage, JSON export, mocks over plain HTTP.
- The agent has full read and write access on any saved connection. This was the owner's explicit choice. Do not add limits without asking; keep the SQL log.
- Not in v1: GraphQL, gRPC, WebSocket, other databases, CI or hidden mode, local HTTPS, OpenAPI export, traffic recording, tabs, themes, drag and drop, Windows and Linux windows.
- If one Blood library falls short, call a macOS C library for that piece only. If two or more do, stop and ask the owner about TypeScript or Rust.

## State

Proven on Linux and on a Mac: RS256 signing, Postgres, MCP, and the whole `POST /orders` flow. The Linux build has not been rerun since the Keychain was added.

Not tested: a successful Postgres query over TLS.

## 1. Confirm the engine on the Mac: done

Needs Command Line Tools 16.3 or newer: Apple clang 16 fails to link with `_inline-asm`. Found: TLS 1.3 only, no private certificate authorities, responses over 8 MB refused.

## 2. Prove screenshots: done

`spikes/screenshot` saves a window with `ui.Window.read_pixels` and `image.png_encode`, shown, hidden or headless, with no Screen Recording permission. The pixels are the last drawn frame, so redraw before capturing a change.

## 3. Keychain: done

`src/keychain.c` through FFI, one entry per workspace. `move_secrets` in `src/store.blood` moves an old `secrets.json` and deletes it. An unsigned build is a new program to macOS after each rebuild, so it asks again; a signing certificate would stop that.

## 4. Window: done

`app/` is its own package, so the Linux build needs no window library. The engine, a watcher and four workers run beside the window; the watcher sends a new overview when the workspace changes. `infuse drive` reads clicks, keys and `shot FILE.png` from stdin and works the same window without a screen: see `app/src/drive.blood`.

Not tested: a real keyboard, input methods and the clipboard in the on-screen window. It is not an app bundle, so automation tools cannot reach it.

Its look follows Arc UI (uiarc.dev), without its code. All colors and controls are in `app/src/look.blood`; `view.blood` and `panels.blood` only arrange them. `e2e/run.py` clicks at fixed points of a 1240 × 800 window, so moving a control means changing them there.

## 5. Screenshots and docs: done

`src/shots.blood` builds one JSON scene, runs all of it through `infuse.mask`, and hands it to the `Camera`. `app/src/booth.blood` draws it in a separate window without a screen that knows only that scene, so nothing is ever painted over. The app's main thread does the drawing, because `ui.WindowHost` cannot be used from another. The end-to-end test compares pictures byte for byte: one that hides a secret equals one of the mask itself.

## 6. Notebooks: done

Tests carry `project` and `feature`, and each run keeps its steps as they were written, masked. `infuse.suite.run` can run one step: `carry` takes the variables from the last run and repeats sign-ins, whose values are never stored. Pages are listed as `doc` items with a hash of what was written, so a file edited by hand is never overwritten.

Blood's `ui` has one style per text and no Markdown, so `app/src/rich.blood` lays out words itself with `measure_text` and `paint_text`. There is no italic face; soft emphasis is medium weight. The `run` picture is drawn taller than needed and cut at the first empty rows.

## Done when

An agent, over MCP, gets a mock Keycloak token, calls `POST /orders`, checks the Postgres row, and writes a Markdown page with screenshots.

This works on a Mac and is part of `e2e/run.py`.

## Blood notes

- Files named `tests.blood` or `*_tests.blood` are test-only and left out of builds.
- A postfix `catch` must be on the same line as the expression.
- State in a layer shared across tasks must be owned, not borrowed.
- `http.serve_on` runs handlers inline, so each listener is served by several workers.
- A runtime trap ends the whole process. Use `checked_*`, `.get_view` and `??` on outside input.
- A headless `ui.app.Runner` beside a real window waits up to two seconds per idle turn. Set `set_idle_wait_ms(1)`.
- `Style.transition` on a list row can leave the old background behind after a change. Rows switch color at once instead.
- Without a screen, animations only move when something is drawn. `infuse drive` redraws during `wait`.
- `paint_rect` and `paint_text` must come before the children of their group.
- A shortcut set on the root does not reach a text field inside a dialog. Set it on the dialog too.
- Blood's `ui` does not report the Mac's "Reduce motion" setting, so keep motion small.
