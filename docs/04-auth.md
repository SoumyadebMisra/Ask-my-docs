# 04 Authentication

Choose **Log in** or **Sign up** on the home page to open the corresponding Auth0 Universal Login screen. **Continue as guest** opens a temporary workspace. Without Auth0 credentials, the account buttons are disabled and guest access stays available.

In Auth0, set up a Regular Web Application with New Universal Login. Enable Google and the managed Database connection, allow signup, and require a username for password accounts. Use production Google OAuth credentials with the Auth0 social connection. Auth0 manages passwords, signup, and account recovery.

Set these values in Streamlit Secrets or the ignored local secrets file.

```toml
[auth]
redirect_uri = "http://localhost:8501/oauth2callback"
cookie_secret = "<random secret>"
client_id = "<Auth0 application client ID>"
client_secret = "<Auth0 application client secret>"
server_metadata_url = "https://<tenant-domain>/.well-known/openid-configuration"

[auth.signup]
client_id = "<same Auth0 application client ID>"
client_secret = "<same Auth0 application client secret>"
server_metadata_url = "https://<same tenant-domain>/.well-known/openid-configuration"

[auth.signup.authorize_params]
screen_hint = "signup"
prompt = "login"
```

The top-level `[auth]` settings enable **Log in**. Add `[auth.signup]` with the same Auth0 tenant and application credentials to enable **Sign up**. Streamlit shares the callback and cookie secret across both flows. Auth0 uses `screen_hint` to open the signup screen and `prompt` to show that screen even when the browser has an existing Auth0 session.

For the hosted demo, set `redirect_uri = "https://just-ask-me.streamlit.app/oauth2callback"`. Register the exact callback in Auth0 along with the required app origins and logout destinations. Enable both connections for the same Auth0 application. Verify both login methods, signup, email recovery, and logout in staging. Keep credentials out of Git. Accounts from distinct provider subjects remain separate.

Project authorization uses the verified issuer and subject and checks the identity expiry. The app releases the active workspace on sign-in, sign-out, or account changes.

Signed-in users can choose **Sign out** from the **⋮** account menu next to their avatar at the top right of the app header. The avatar shows their Google profile picture when available, with the first letter of their name as a fallback.

[Streamlit OIDC setup](https://docs.streamlit.io/develop/concepts/connections/authentication) · [Auth0 hosted signup](https://support.auth0.com/center/s/article/How-to-Redirect-Users-directly-to-the-Hosted-Signup-Page) · [Auth0 Google setup](https://auth0.com/docs/authenticate/identity-providers/social-identity-providers/google) · [Auth0 usernames](https://auth0.com/docs/authenticate/database-connections/require-username)
