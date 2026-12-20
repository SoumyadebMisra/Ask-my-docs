# 04 Authentication

The home page offers **Log in**, **Sign up**, and **Continue as guest**. Auth0 Universal Login handles accounts and passwords. The top-right account avatar opens **Sign out**. Users who have a Google profile picture see it in the avatar, with their initial as the fallback.

Configure an Auth0 Regular Web Application with New Universal Login and enable the Google and Database connections. Reuse the tenant and connections for existing accounts. The verified issuer and subject determine project ownership, so the same identities can open existing saved projects.

Set the three server variables together:

- `AUTH0_DOMAIN` contains the hostname of the Auth0 tenant.
- `AUTH0_CLIENT_ID` and `AUTH0_CLIENT_SECRET` identify the Regular Web Application.
- For a hosted workspace, also set `WORKSPACE_OIDC_SECRET` to a random secret used for the short-lived OAuth session.

Register the exact callback in Auth0. For local Vite development it is `http://localhost:5173/auth/callback`. For a hosted app it is the app's HTTPS origin followed by `/auth/callback`. FastAPI keeps application sessions in a server-side registry and uses HTTP-only cookies. The frontend receives the public profile fields needed to render the avatar.

Verify login, signup, sign-out and project ownership in staging using two accounts. Register the React callback separately before switching traffic.

[Auth0 FastAPI guide](https://developer.auth0.com/resources/guides/web-app/fastapi/basic-authentication) · [Auth0 Google setup](https://auth0.com/docs/authenticate/identity-providers/social-identity-providers/google)
