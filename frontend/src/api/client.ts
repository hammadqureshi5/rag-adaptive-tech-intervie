export class ApiError extends Error {
  constructor(
    message: string,
    /** HTTP status, or 0 when the server could not be reached. */
    readonly status: number,
  ) {
    super(message);
  }
}

const OFFLINE = "The server could not be reached. Check your connection and try again.";
const GENERIC = "Something went wrong. Please try again.";

type Options = RequestInit & { json?: unknown };

export async function request<T>(path: string, init: Options = {}): Promise<T> {
  const response = await send(path, init);
  return (response.status === 204 ? undefined : await response.json()) as T;
}

export async function send(path: string, init: Options = {}): Promise<Response> {
  const { json, ...options } = init;
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      ...options,
      ...(json !== undefined && {
        body: JSON.stringify(json),
        headers: { ...options.headers, "Content-Type": "application/json" },
      }),
    });
  } catch {
    throw new ApiError(OFFLINE, 0);
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    // FastAPI sends a string for our own errors and a list for schema errors.
    const message = typeof body?.detail === "string" ? body.detail : response.status >= 502 ? OFFLINE : GENERIC;
    throw new ApiError(message, response.status);
  }
  return response;
}
