# Google Calendar

`GOOGLE_CREDENTIALS` is the path of one of these files:

- **An OAuth client file** of the type "Desktop app", from the Google Cloud
  console. Open <http://localhost:7042/> and choose "Sign in with Google" once.
- **An `authorized_user` file** with `type`, `client_id`, `client_secret` and
  `refresh_token`. It is a complete login and needs no sign-in. Set
  `GOOGLE_CLIENT_FILE` to an OAuth client file if you also want the sign-in
  button as a fallback.

## Sign-in

The sign-in asks for read-only access to your calendars. It is stored as
`google-token.json` next to `GOOGLE_CREDENTIALS`, or at `GOOGLE_TOKEN_FILE`,
and is preferred over the login in `GOOGLE_CREDENTIALS`.

The button appears when Google accepts none of the stored logins. To switch to
a different login before that, use the button on
<http://localhost:7042/settings/>.

A "Desktop app" client only accepts a sign-in through `localhost`. For jcalapi
behind a reverse proxy, use a client of the type "Web application", allow the
public address of `/auth/google/callback` there, and set `GOOGLE_REDIRECT_URL`
to that address.

## Choosing calendars

`GOOGLE_CALENDAR_REGEX` limits which calendars are loaded, by name.
