# Signing in, and staying signed in

People sign in with an emailed link, once on each device, and stay signed in
while they use Diadi. Code: `core/sessions.py` (sessions), `app/middleware.py`
(the cookie), `app/diadi_auth.py` (links), `app/device_routes.py` (devices),
`web/src/proxy.ts` (one address), `web/src/components/account/sign-in-gate.tsx`
(asking to sign in).

## How long

| | Limit | Why |
|---|---|---|
| Not used | 30 days | Someone who opens Diadi once a month is never asked. A laptop sold, lost or lent closes by itself within a month. |
| Since the link was opened | 180 days, however much it is used | A stolen cookie can't live for ever, and signing in twice a year is little to ask. |
| The link before deleting the account or changing its email | 30 minutes | Time to open the mail and finish; too short for someone who finds the laptop open. |
| The emailed link itself | 15 minutes, once | As before. |

These are the server's limits: it refuses the cookie whatever the browser
does. They are far longer than OWASP's examples (idle for 15 to 30 minutes on
low-risk sites, a working day in all) and longer than the 30 days NIST suggests
at its lowest level. Those fit shared computers and passwords typed from
memory. Here the way back in is an email, a private chat app that asks daily
teaches people to click links without looking, and what would do lasting harm
asks again anyway. To shorten them, change `IDLE_LIMIT` and `SIGN_IN_LIMIT`.

A browser that never signed in has no limit but its cookie's year, because it
has no other way back to its calls.

## One address

Cloud Run gives the web app two `run.app` names, and a cookie on one doesn't
count on the other. `DIADI_APP_URL` is the one address. Pages opened on any
other name go there with the path and query kept (307, never cached). `/api`,
WebSockets, static files and pages already open stay as they are, and the
backend's own addresses (webhooks, the bot's pages) aren't involved.

Production uses the service's `status.url`, unless the repository variable
`DIADI_APP_URL` says otherwise. It is the address sign-in emails have always
opened, so it is where everyone's sign-in already is. The deploy checks that it
answers by itself, and takes the setting off if it doesn't.

One exception: a browser with calls, people or notes of its own at another
name, and no account, stays there, or it would lose them. It can't take them
into an account: the emailed link opens at the one address, where the browser
is a new one.

**Moving to your own domain:** point it at the web app, set the repository
variable `DIADI_APP_URL` to it (`https://…`, no slash at the end) and deploy.
Old links and bookmarks lead there. Everyone signs in once more, because a
cookie can't follow to another domain. Do it before many people have joined.
If something in front rewrites `Host`, it must pass the domain on in
`X-Forwarded-Host`.

## What was followed

From OWASP's
[session management guidance](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html):
for everyone signed in, a random 256-bit secret in an `HttpOnly`, `Secure`,
`SameSite=Lax` cookie, and only its SHA-256 in the database; changes accepted
from Diadi's own pages only (`Sec-Fetch-Site`, or `Origin` from a browser too
old to send it, beside `SameSite`); a new session at sign-in and sign-out, with
the old one ended on the server; idle and absolute limits enforced there; a
list of devices, with sign-out for one or all others; a fresh link before
critical changes; no session id in the logs. Signing in or out, changing the
email and deleting the account ask for a copy of the database within seconds
(`core/db_backup.py`), so a crash doesn't undo them. A deploy still can, for what was done in its last minute: the new server
starts from its copy before the old one stops. Changing the account's email signs out
every device but the one that asked, and the one the link was opened on if it
is signed in to that account.

What was not, and why:

- **A new cookie now and then in mid-session.** Requests that cross with the
  change get signed out, and the two limits already bound a stolen cookie.
- **The `__Host-` cookie name.** It stops a neighbouring subdomain from setting
  the cookie. `run.app` names can't do that to each other: browsers treat each
  as a site of its own (`*.run.app` in the Public Suffix List). Take it up with
  the move to your own domain, when everyone signs in again anyway.
- **`SameSite=Strict`.** A link in an email would open Diadi signed out.
- **Tying a session to an address or browser version.** Phones change networks
  all day. Neither is kept: a device is a browser's and a system's name.
- **An email about each new sign-in.** The sign-in is itself an email to that
  address.

## Sessions from before

Nobody who is within the two limits is signed out by the change. A browser
signed in before it gets a new cookie on its first visit, and ten minutes later
the old one opens nothing. One that never comes back stops at 30 days like any
other, or at once with "Sign out everywhere else" in Settings, which lists it
as an unknown device.

A browser that signs in leaves the session its calls were made in, and that
session ends. Every start also ends any that are still open though their calls
or people belong to an account, unless they have some of their own too:
such a session goes on opening both.

A deploy starts the server a few times in a row, each time from a copy of the
database that can be a minute old, so that first visit may be forgotten again.
The new cookie therefore starts with the session's id: a server that finds the
session without a hash takes the cookie and writes its hash once more. With a
hash there, the id alone opens nothing.

**A browser without an account** keeps the kind of cookie it always had, the
session's id. That cookie is its only way to its calls, so nothing that can be
undone or forgotten may change it. Signing in always starts a new session with
a cookie of the kind above, so an id never opens an account.

**Going back to the version before.** The database only gets new columns, so
that version runs on the same file and deletes nothing. People with an account
sign in once more there; a browser without one goes on as it was, whenever it
started. A sign-in ended here stays ended there. Going back with the backend
alone, remove `DIADI_APP_URL` from the web service first: that version can't
say which browsers have calls of their own at another name, so they would be
moved away from them. The redirect alone can be switched off the same way
without going back (the next deploy sets it again).

## The link

Opening the link's page never uses it up, so mail scanners can't. The browser
that asked goes straight on; any other is asked first, and shown whose account
it is.
