import { json, requireMfaAdmin } from "../lib/admin-auth.mjs";

export default async (request) => {
  if (request.method !== "POST") return json(405, { error: "Method not allowed." });

  const auth = await requireMfaAdmin(request);
  if (auth.response) return auth.response;

  let body;
  try {
    body = await request.json();
  } catch {
    return json(400, { error: "Invalid request body." });
  }
  if (!body || typeof body !== "object" || Array.isArray(body)) {
    return json(400, { error: "Invalid request body." });
  }
  const email = typeof body.email === "string" ? body.email.trim().toLowerCase() : "";
  if (email.length > 254 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
    return json(400, { error: "Enter a valid email address." });
  }

  const redirectTo = new URL("/", request.url).toString();
  const { error } = await auth.adminClient.auth.admin.inviteUserByEmail(
    email,
    { redirectTo },
  );
  if (error) return json(400, { error: error.message });
  return json(200, { ok: true });
};
