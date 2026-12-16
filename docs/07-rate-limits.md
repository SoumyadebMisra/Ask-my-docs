# 07 Rate limits

| Operation | Guest | Member |
|---|---|---|
| Questions | 5/minute and 20/day | 15/minute and 100/day |
| Index or open project | 2/minute and 10/day | 4/minute and 20/day |
| AI edit drafts | Unavailable | 3/minute and 20/day |

The shared guest limits are 300 questions and 80 indexing operations a day. Guest identity is per session, and signed-in identity comes from Auth0. Daily windows reset at midnight UTC. The guard runs before retrieval, indexing, or generation. A rejected operation consumes no secondary quota. Adjust defaults with server settings such as `ASK_DOCS_RATE_GUEST_ASK_DAY` and `ASK_DOCS_RATE_GUEST_GLOBAL_ASK_DAY`.

Apply `supabase/migrations/002_rate_limits.sql` before deploying this app and redeploy the cleanup function to prune expired counters. With Supabase configured the limits are atomic across app instances, and questions fail closed if the limiter is unavailable. Without Supabase the counters work only within one process and reset on restart.

Run the test suite and walk through step 06 in staging. Exercise a limit using small configured values. Confirm blocked questions make no model request, and a fresh guest session still respects the shared cap.

## Local verification

The suite covers file-scoped guest search, member diff approval and ZIP export, stale edit rejection, the AI editor response contract, and the short circuit before retrieval when a question is rate-limited. Both migrations were also exercised in an in-process PostgreSQL engine with Supabase roles and a minimal Storage catalog. Those checks covered the five-project cap, cross-account access, stale revisions, expiry, anonymous database access, and rate counters. Live OAuth, Storage upload and download, and scheduled cleanup still require the staging credentials and smoke checks from steps 04–06.
