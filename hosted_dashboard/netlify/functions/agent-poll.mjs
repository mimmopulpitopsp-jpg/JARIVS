import { createClient } from "@supabase/supabase-js";
import { agentAuthorized, json } from "../lib/admin-auth.mjs";

export default async (request) => {
  if (request.method !== "GET") return json(405, { error: "Method not allowed." });
  if (!agentAuthorized(request)) return json(401, { error: "Unauthorized agent." });

  const url = process.env.SUPABASE_URL;
  const serviceKey = process.env.SUPABASE_SERVICE_ROLE_KEY;
  if (!url || !serviceKey) return json(503, { error: "Agent service is not configured." });

  const client = createClient(url, serviceKey, {
    auth: { persistSession: false, autoRefreshToken: false },
  });
  const { data, error } = await client.rpc("claim_next_hosted_command");
  if (error) return json(503, { error: "Could not check the remote command queue." });
  const row = Array.isArray(data) ? data[0] : data;
  if (!row) return json(200, { command: null });
  return json(200, {
    command: { id: row.id, kind: row.kind, payload: row.payload },
  });
};
