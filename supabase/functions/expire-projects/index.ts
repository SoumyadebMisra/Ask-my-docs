import { createClient } from "npm:@supabase/supabase-js@2";

const secret = Deno.env.get("PROJECT_CLEANUP_TOKEN");
const keys = JSON.parse(Deno.env.get("SUPABASE_SECRET_KEYS") ?? "{}");
const db = createClient(
  Deno.env.get("SUPABASE_URL")!,
  keys.default ?? Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!,
);

Deno.serve(async (request) => {
  if (request.method !== "POST" || !secret ||
      request.headers.get("Authorization") !== `Bearer ${secret}`) {
    return new Response("Unauthorized", { status: 401 });
  }

  const { data: due, error: listError } = await db.from("workspace_blobs")
    .select("object_path")
    .lte("retire_at", new Date().toISOString())
    .order("retire_at")
    .limit(200);
  if (listError) return new Response("Could not list expired snapshots", { status: 503 });

  let failed = false;
  for (const { object_path } of due) {
    const { error: storageError } = await db.storage.from("ask-docs-projects").remove([object_path]);
    if (storageError) {
      failed = true;
      continue;
    }
    const { error } = await db.from("workspace_blobs").delete().eq("object_path", object_path);
    if (error) failed = true;
  }
  const { error: cleanupError } = await db.rpc("remove_empty_expired_workspaces");
  const { error: rateError } = await db.rpc("prune_workspace_rates");
  return Response.json({ examined: due.length }, { status: failed || cleanupError || rateError ? 503 : 200 });
});
