import { createClient } from "@supabase/supabase-js";
import crypto from "node:crypto";

export function json(statusCode, body) {
  return new Response(JSON.stringify(body), {
    status: statusCode,
    headers: { "content-type": "application/json; charset=utf-8" },
  });
}

function tokenClaims(token) {
  const payload = token.split(".")[1];
  if (!payload) return null;
  try {
    return JSON.parse(Buffer.from(payload, "base64url").toString("utf8"));
  } catch {
    return null;
  }
}

export async function requireMfaAdmin(request) {
  const token = (request.headers.get("authorization") || "").replace(/^Bearer\s+/i, "");
  if (!token) return { response: json(401, { error: "Sign in first." }) };
  const claims = tokenClaims(token);
  if (!claims || claims.aal !== "aal2") {
    return { response: json(403, { error: "Admin MFA is required." }) };
  }

  const url = process.env.SUPABASE_URL;
  const anonKey = process.env.SUPABASE_ANON_KEY;
  const serviceKey = process.env.SUPABASE_SERVICE_ROLE_KEY;
  if (!url || !anonKey || !serviceKey) {
    return { response: json(503, { error: "Account service is not configured." }) };
  }

  const publicClient = createClient(url, anonKey, {
    auth: { persistSession: false, autoRefreshToken: false },
  });
  const { data: userData, error: authError } = await publicClient.auth.getUser(token);
  if (authError || !userData.user) {
    return { response: json(401, { error: "Sign in again." }) };
  }

  const adminClient = createClient(url, serviceKey, {
    auth: { persistSession: false, autoRefreshToken: false },
  });
  const { data: profile, error: profileError } = await adminClient
    .from("profiles")
    .select("role")
    .eq("id", userData.user.id)
    .single();
  if (profileError) {
    return { response: json(503, { error: "Could not verify admin role." }) };
  }
  if (profile.role !== "admin") {
    return { response: json(403, { error: "Admin access required." }) };
  }

  return { adminClient, user: userData.user };
}

export function agentAuthorized(request) {
  const expected = process.env.JARVIS_AGENT_SECRET || "";
  const supplied = request.headers.get("x-jarvis-agent-secret") || "";
  if (!expected || !supplied) return false;
  const left = Buffer.from(expected);
  const right = Buffer.from(supplied);
  return left.length === right.length && crypto.timingSafeEqual(left, right);
}
