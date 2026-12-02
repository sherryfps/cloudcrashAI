export const API = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
  });
  const text = await response.text();
  const contentType = response.headers.get("content-type") || "";
  const body = text && contentType.includes("application/json") ? JSON.parse(text) : text;
  if (!response.ok) {
    const value = typeof body === "object" && body && "detail" in body ? body.detail : text;
    const detail = Array.isArray(value)
      ? value.map((item: { loc?: (string | number)[]; msg?: string }) => `${item.loc?.filter((part) => part !== "body").join(".") || "Request"}: ${item.msg || "Invalid value"}`).join("; ")
      : typeof value === "string" ? value : JSON.stringify(value);
    throw new Error(detail || response.statusText);
  }
  return body as T;
}
