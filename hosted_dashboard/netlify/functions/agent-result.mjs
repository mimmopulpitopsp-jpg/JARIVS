import { createClient } from "@supabase/supabase-js";
import { agentAuthorized, json } from "../lib/admin-auth.mjs";

export default async (request) => {
  if (request.method !== "POST") return json(405, { error: "Method not allowed." });
  if (!agentAuthorized(request)) return json(401, { error: "Unauthorized agent." });

  const url = process.env.SUPABASE_URL;
  const serviceKey = process.env.SUPABASE_SERVICE_ROLE_KEY;
  if (!url || !serviceKey) return json(503, { error: "Agent service is not configured." });

  let body;
  try {
    body = await request.json();
  } catch {
    return json(400, { error: "Invalid request body." });
  }
  const validId = typeof body?.id === "string"
    && /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(body.id);
  if (!validId || !body.result || typeof body.result !== "object"
      || Array.isArray(body.result) || JSON.stringify(body.result).length > 900000) {
    return json(400, { error: "Invalid command result." });
  }

  const client = createClient(url, serviceKey, {
    auth: { persistSession: false, autoRefreshToken: false },
  });
  const { data, error } = await client
    .from("remote_commands")
    .update({ status: "completed", result: body.result, completed_at: new Date().toISOString() })
    .eq("id", body.id)
    .eq("status", "processing")
    .select("id")
    .maybeSingle();
  if (error) return json(503, { error: "Could not store command result." });
  if (!data) return json(404, { error: "Command is not currently claimed." });
  return json(200, { ok: true });
};
