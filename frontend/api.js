const pad = (number) => String(number).padStart(2, "0");

// Today as YYYY-MM-DD in the user's own time zone.
export function localDate(now = new Date()) {
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

export class ApiError extends Error {
  constructor(message, data = {}) {
    super(message);
    this.field = data.field;
    this.data = data;
  }
}

export async function api(path, { method = "GET", body } = {}) {
  const headers = { "X-Local-Date": localDate() };
  const isForm = body instanceof FormData;
  if (body && !isForm) headers["Content-Type"] = "application/json";
  let response;
  try {
    response = await fetch(`${window.RECIPE_BOX_API}/api${path}`, {
      method,
      headers,
      body: isForm ? body : body && JSON.stringify(body),
    });
  } catch {
    throw new ApiError("Can't reach the server. Check that it's running and try again.");
  }
  if (response.status === 204) return null;
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new ApiError(data.error || "Something went wrong on the server. Try again.", data);
  }
  return data;
}
