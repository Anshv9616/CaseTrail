export async function request(path, body, signal) {
  const response = await fetch("/api" + path, {
    signal,
    ...(body && {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  });
  const data = await response.json().catch(() => null);
  if (!response.ok || !data) {
    throw new Error(
      typeof data?.detail === "string"
        ? data.detail
        : "Could not reach CaseTrail. Check the API and retry.",
    );
  }
  return data;
}
export const clock = (iso) => iso.slice(11, 19);
export const date = (iso) =>
  new Date(iso).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  });
export const elapsed = (m) => String(m).padStart(2, "0") + ":00";
