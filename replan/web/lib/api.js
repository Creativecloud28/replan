/** Talk to the server. Every problem comes back as an error whose message can be shown. */
export async function api(path, body) {
  const options = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  };
  let reply;
  try { reply = await fetch(path, options); } catch { throw new Error("Can't reach the server. Is it still running?"); }
  const data = await reply.json().catch(() => ({}));
  if (!reply.ok) {
    const error = new Error(typeof data.detail === "string" ? data.detail : "That didn't work. Try again.");
    error.status = reply.status;
    throw error;
  }
  return data;
}
