import axios from "axios";

export function extractErrorMessage(
  err: unknown,
  fallback = "An unexpected error occurred. Please try again."
): string {
  if (axios.isAxiosError(err)) {
    const data = err.response?.data as
      | { detail?: string | Array<{ msg?: string; loc?: Array<string | number> }>; message?: string }
      | undefined;

    if (data?.detail) {
      if (typeof data.detail === "string") {
        return data.detail;
      }
      if (Array.isArray(data.detail) && data.detail.length > 0) {
        return data.detail
          .map((item) => item?.msg || "Invalid input")
          .filter(Boolean)
          .join("; ");
      }
    }
    if (typeof data?.message === "string" && data.message.trim()) {
      return data.message;
    }
    if (err.response?.status === 429) {
      return "Too many requests. Please wait a moment and try again.";
    }
    if (!err.response) {
      return "Cannot reach the PlanNex server. Please check your connection.";
    }
  }
  if (err instanceof Error && err.message) {
    return err.message;
  }
  return fallback;
}

export function extractErrorStatus(err: unknown): number | undefined {
  if (axios.isAxiosError(err)) {
    return err.response?.status;
  }
  return undefined;
}
