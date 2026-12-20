const API_BASE_URL = import.meta.env.VITE_API_BASE_URL;

if (!API_BASE_URL) {
  throw new Error("VITE_API_BASE_URL is not configured.");
}

async function apiRequest(method, endpoint, data = null) {
  const baseUrl = API_BASE_URL.replace(/\/+$/, "");
  const path = endpoint.replace(/^\/+/, "");
  const url = `${baseUrl}/${path}`;
  const normalizedMethod = method.toUpperCase();

  const options = {
    method: normalizedMethod,
    credentials: "include",
    headers: {
      Accept: "application/json",
    },
  };

  if (data !== null && data !== undefined && !["GET", "HEAD"].includes(normalizedMethod)) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(data);
  }

  let response;

  try {
    response = await fetch(url, options);
  } catch (cause) {
    throw new Error("Unable to connect to the server.", { cause });
  }

  let responseData = null;

  if (response.status !== 204 && normalizedMethod !== "HEAD") {
    const responseText = await response.text();
    const contentType = response.headers.get("content-type") || "";

    if (responseText && (contentType.includes("application/json") || contentType.includes("+json"))) {
      try {
        responseData = JSON.parse(responseText);
      } catch {
        responseData = responseText;
      }
    } else if (responseText) {
      responseData = responseText;
    }
  }

  if (!response.ok) {
    const errorMessage =
      responseData?.error?.message ??
      responseData?.message ??
      (typeof responseData?.error === "string" ? responseData.error : null) ??
      `Request failed with status ${response.status}`;
    const error = new Error(errorMessage);

    error.status = response.status;
    error.data = responseData;
    throw error;
  }

  return responseData;
}

export default apiRequest;
