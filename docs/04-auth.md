# 04 Authentication

One **Sign in or create account** button opens Auth0 Universal Login. Set up a Regular Web Application, enable Google and the managed Database connection, and require a username at signup. Use the production Google OAuth credentials with the Auth0 social connection. Auth0 owns passwords, signup, and account recovery. There is no password storage in Ask My Docs.

Set these values in Streamlit Secrets or the ignored local secrets file.

```toml
[auth]
redirect_uri = "http://localhost:8501/oauth2callback"
cookie_secret = "<random secret>"
client_id = "<Auth0 application client ID>"
client_secret = "<Auth0 application client secret>"
server_metadata_url = "https://<tenant-domain>/.well-known/openid-configuration"
```

Use the public app's HTTPS origin for its callback. Register the exact callback in Auth0. Also register the app origins and logout destinations required by Auth0. Enable both connections for the same Auth0 application. Verify both login methods, email recovery, and logout in the staging app. Keep credentials out of Git. Accounts from distinct provider subjects remain separate.

Project authorization uses the verified issuer and subject and checks the identity expiry. The app releases the active workspace on sign-in, sign-out, or account changes.

[Streamlit OIDC setup](https://docs.streamlit.io/develop/concepts/connections/authentication) · [Auth0 Google setup](https://auth0.com/docs/authenticate/identity-providers/social-identity-providers/google) · [Auth0 usernames](https://auth0.com/docs/authenticate/database-connections/require-username)
